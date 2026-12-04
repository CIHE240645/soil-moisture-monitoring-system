"""Ingestion service: validates, de-duplicates, calibrates and classifies readings.

Status is evaluated once, here, at ingestion (design decision in the ICT307
report, section 2.3), so the dashboard, history and alerts all share the same
classification and the same threshold version.
"""
from dataclasses import dataclass
from datetime import timedelta
import sqlite3

from werkzeug.security import check_password_hash

from .db import from_iso, to_iso, utc_now

REQUIRED_FIELDS = ("device_id", "sensor_id", "raw_value", "recorded_at", "message_id")
ADC_MIN, ADC_MAX = 0, 4095            # ESP32 12-bit ADC range
MAX_FUTURE_SKEW = timedelta(minutes=5)  # tolerate small clock drift on the controller
MAX_BUFFER_AGE = timedelta(days=7)      # oldest buffered reading we accept


class IngestError(Exception):
    """Raised when a message is rejected. `outcome` is stored in ingest_log."""

    def __init__(self, outcome: str, detail: str, http_status: int = 400):
        super().__init__(detail)
        self.outcome = outcome
        self.detail = detail
        self.http_status = http_status


@dataclass
class IngestResult:
    reading_id: int
    sensor_id: str
    moisture_pct: float
    status: str
    previous_status: str | None
    duplicate: bool = False


def calibrate(raw: int, dry_raw: int, wet_raw: int) -> float:
    """Convert a raw capacitive-sensor ADC value to a 0-100 moisture index.

    Capacitive sensors read HIGHER when soil is drier, so the scale is inverted.
    The result is a normalised moisture index, not gravimetric water content.
    """
    pct = (dry_raw - raw) / (dry_raw - wet_raw) * 100.0
    return round(min(100.0, max(0.0, pct)), 1)


def classify(moisture_pct: float, dry_below: float, wet_above: float) -> str:
    """Dry if strictly below the dry threshold, Wet if strictly above the wet one."""
    if moisture_pct < dry_below:
        return "Dry"
    if moisture_pct > wet_above:
        return "Wet"
    return "Normal"


def _log(db: sqlite3.Connection, device_id, message_id, outcome: str, detail: str = "") -> None:
    db.execute(
        "INSERT INTO ingest_log (received_at, device_id, message_id, outcome, detail) "
        "VALUES (?, ?, ?, ?, ?)",
        (to_iso(utc_now()), device_id, message_id, outcome, detail[:255]),
    )


def validate_message(msg: dict) -> dict:
    if not isinstance(msg, dict):
        raise IngestError("bad_format", "message must be a JSON object")
    missing = [f for f in REQUIRED_FIELDS if f not in msg]
    if missing:
        raise IngestError("bad_format", f"missing fields: {', '.join(missing)}")

    raw = msg["raw_value"]
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise IngestError("bad_format", "raw_value must be an integer")
    if not ADC_MIN <= raw <= ADC_MAX:
        raise IngestError("out_of_range", f"raw_value {raw} outside {ADC_MIN}-{ADC_MAX}")

    try:
        recorded = from_iso(str(msg["recorded_at"]))
    except ValueError as exc:
        raise IngestError("bad_format", f"recorded_at invalid: {exc}") from exc
    now = utc_now()
    if recorded > now + MAX_FUTURE_SKEW:
        raise IngestError("bad_timestamp", "recorded_at is in the future")
    if recorded < now - MAX_BUFFER_AGE:
        raise IngestError("bad_timestamp", "recorded_at older than buffer limit")

    message_id = str(msg["message_id"])
    if not 1 <= len(message_id) <= 64:
        raise IngestError("bad_format", "message_id must be 1-64 characters")

    return {
        "device_id": str(msg["device_id"]),
        "sensor_id": str(msg["sensor_id"]),
        "raw_value": raw,
        "recorded_at": to_iso(recorded),
        "message_id": message_id,
    }


def authenticate_device(db: sqlite3.Connection, device_id: str, api_key: str | None) -> sqlite3.Row:
    device = db.execute("SELECT * FROM device WHERE device_id = ?", (device_id,)).fetchone()
    if device is None or not api_key or not check_password_hash(device["api_key_hash"], api_key):
        raise IngestError("unauthorised", "unknown device or bad key", http_status=401)
    return device


def ingest(db: sqlite3.Connection, msg: dict, api_key: str | None) -> IngestResult:
    """Process one reading message end to end. Commits on success.

    Re-sent messages (same message_id) are acknowledged as duplicates rather
    than errors, so a controller that retransmits its buffer is not penalised.
    """
    device_id = msg.get("device_id") if isinstance(msg, dict) else None
    message_id = msg.get("message_id") if isinstance(msg, dict) else None
    try:
        data = validate_message(msg)
        authenticate_device(db, data["device_id"], api_key)

        sensor = db.execute(
            "SELECT * FROM sensor WHERE sensor_id = ? AND device_id = ?",
            (data["sensor_id"], data["device_id"]),
        ).fetchone()
        if sensor is None:
            raise IngestError("unknown_sensor", "sensor not registered to this device")

        existing = db.execute(
            "SELECT * FROM reading WHERE message_id = ? OR (sensor_id = ? AND recorded_at = ?)",
            (data["message_id"], data["sensor_id"], data["recorded_at"]),
        ).fetchone()
        if existing is not None:
            _log(db, data["device_id"], data["message_id"], "duplicate")
            db.commit()
            return IngestResult(existing["reading_id"], existing["sensor_id"],
                                existing["moisture_pct"], existing["status"], None, duplicate=True)

        cal = db.execute(
            "SELECT * FROM calibration WHERE sensor_id = ? ORDER BY version DESC LIMIT 1",
            (data["sensor_id"],),
        ).fetchone()
        thr = db.execute(
            "SELECT * FROM threshold WHERE sensor_id = ? ORDER BY version DESC LIMIT 1",
            (data["sensor_id"],),
        ).fetchone()
        if cal is None or thr is None:
            raise IngestError("not_configured", "sensor has no calibration or threshold", 409)

        moisture = calibrate(data["raw_value"], cal["dry_raw"], cal["wet_raw"])
        status = classify(moisture, thr["dry_below"], thr["wet_above"])

        # Previous status = latest reading recorded before this one (handles
        # buffered readings that arrive out of order).
        prev = db.execute(
            "SELECT status FROM reading WHERE sensor_id = ? AND recorded_at < ? "
            "ORDER BY recorded_at DESC LIMIT 1",
            (data["sensor_id"], data["recorded_at"]),
        ).fetchone()

        cur = db.execute(
            "INSERT INTO reading (sensor_id, message_id, recorded_at, received_at, raw_value, "
            "moisture_pct, status, calibration_id, threshold_id) VALUES (?,?,?,?,?,?,?,?,?)",
            (data["sensor_id"], data["message_id"], data["recorded_at"], to_iso(utc_now()),
             data["raw_value"], moisture, status, cal["calibration_id"], thr["threshold_id"]),
        )
        db.execute("UPDATE device SET last_seen_at = ? WHERE device_id = ?",
                   (to_iso(utc_now()), data["device_id"]))
        _log(db, data["device_id"], data["message_id"], "accepted", f"{moisture}% {status}")
        db.commit()
        return IngestResult(cur.lastrowid, data["sensor_id"], moisture, status,
                            prev["status"] if prev else None)
    except IngestError as err:
        _log(db, device_id, message_id, err.outcome, err.detail)
        db.commit()
        raise
