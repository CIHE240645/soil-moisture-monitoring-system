"""Dry alert service (FR5).

An alert is raised when a zone *changes* to Dry, and at most once per cooldown
period per sensor, so a zone hovering around the threshold does not flood the
grower's inbox. Alerts are sent whether or not anyone opens the dashboard.
"""
from datetime import timedelta
from email.message import EmailMessage
import json
import smtplib
import sqlite3
from pathlib import Path

from .db import from_iso, to_iso, utc_now
from .ingestion import IngestResult

DEFAULT_COOLDOWN = timedelta(minutes=60)
MAX_ALERT_AGE = timedelta(hours=2)   # buffered readings older than this do not alert


class EmailSender:
    """Sends email via SMTP when configured; otherwise writes to an outbox file.

    The outbox keeps the prototype runnable without mail credentials and gives
    testers a record they can inspect.
    """

    def __init__(self, smtp_host: str | None = None, smtp_port: int = 587,
                 username: str | None = None, password: str | None = None,
                 sender: str = "alerts@soilwatch.local", outbox: str = "instance/outbox.jsonl"):
        self.smtp_host, self.smtp_port = smtp_host, smtp_port
        self.username, self.password = username, password
        self.sender, self.outbox = sender, Path(outbox)

    def send(self, to: str, subject: str, body: str) -> bool:
        try:
            if self.smtp_host:
                msg = EmailMessage()
                msg["From"], msg["To"], msg["Subject"] = self.sender, to, subject
                msg.set_content(body)
                with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=10) as smtp:
                    smtp.starttls()
                    if self.username:
                        smtp.login(self.username, self.password or "")
                    smtp.send_message(msg)
            else:
                self.outbox.parent.mkdir(parents=True, exist_ok=True)
                with self.outbox.open("a") as fh:
                    fh.write(json.dumps({"sent_at": to_iso(utc_now()), "to": to,
                                         "subject": subject, "body": body}) + "\n")
            return True
        except (OSError, smtplib.SMTPException):
            return False


def should_alert(db: sqlite3.Connection, result: IngestResult,
                 cooldown: timedelta = DEFAULT_COOLDOWN) -> bool:
    if result.duplicate or result.status != "Dry":
        return False
    if result.previous_status == "Dry":
        return False  # still dry: already alerted on the transition
    reading = db.execute("SELECT recorded_at FROM reading WHERE reading_id = ?",
                         (result.reading_id,)).fetchone()
    if utc_now() - from_iso(reading["recorded_at"]) > MAX_ALERT_AGE:
        return False  # old buffered reading: alerting now would describe a past state
    newer = db.execute("SELECT 1 FROM reading WHERE sensor_id = ? AND recorded_at > ?",
                       (result.sensor_id, reading["recorded_at"])).fetchone()
    if newer:
        return False  # out-of-order arrival; a newer reading already describes the zone
    last = db.execute(
        "SELECT created_at FROM alert WHERE sensor_id = ? AND delivery_status = 'sent' "
        "ORDER BY created_at DESC LIMIT 1",
        (result.sensor_id,),
    ).fetchone()
    if last and utc_now() - from_iso(last["created_at"]) < cooldown:
        return False
    return True


def process_alert(db: sqlite3.Connection, result: IngestResult, sender: EmailSender,
                  cooldown: timedelta = DEFAULT_COOLDOWN) -> int:
    """Send Dry alerts to every active grower on the sensor's site. Returns count sent."""
    if not should_alert(db, result, cooldown):
        return 0
    info = db.execute(
        "SELECT s.zone_name, d.site_id, st.name AS site_name, r.recorded_at "
        "FROM sensor s JOIN device d ON d.device_id = s.device_id "
        "JOIN site st ON st.site_id = d.site_id "
        "JOIN reading r ON r.reading_id = ? WHERE s.sensor_id = ?",
        (result.reading_id, result.sensor_id),
    ).fetchone()
    recipients = db.execute(
        "SELECT u.user_id, u.email, u.full_name FROM user u "
        "JOIN user_site us ON us.user_id = u.user_id "
        "WHERE us.site_id = ? AND u.role = 'grower' AND u.is_active = 1",
        (info["site_id"],),
    ).fetchall()
    sent = 0
    for user in recipients:
        subject = f"SoilWatch: {info['zone_name']} is Dry"
        body = (f"Hello {user['full_name']},\n\n"
                f"{info['zone_name']} at {info['site_name']} reads {result.moisture_pct}% "
                f"(recorded {info['recorded_at']} UTC), which is below its Dry threshold.\n"
                "Please check the zone and decide whether to water.\n\n"
                "This is decision support only; SoilWatch does not control irrigation.")
        ok = sender.send(user["email"], subject, body)
        db.execute(
            "INSERT INTO alert (sensor_id, reading_id, recipient_id, channel, delivery_status, "
            "created_at) VALUES (?, ?, ?, 'email', ?, ?)",
            (result.sensor_id, result.reading_id, user["user_id"],
             "sent" if ok else "failed", to_iso(utc_now())),
        )
        sent += ok
    db.commit()
    return sent