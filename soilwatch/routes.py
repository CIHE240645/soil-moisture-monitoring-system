"""Web dashboard, zone detail page and JSON API."""
from datetime import timedelta
import secrets
import sqlite3

from flask import Blueprint, abort, current_app, g, jsonify, render_template, request, flash, redirect, session, url_for

from .alerts import process_alert
from .auth import login_required, user_site_ids
from .db import from_iso, get_db, utc_now
from .ingestion import IngestError, ingest 


bp = Blueprint("main", __name__)

STATUS_ORDER = {"Dry": 0, "No data": 1, "Normal": 2, "Wet": 3}
STATUS_SYMBOL = {"Dry": "▼", "Normal": "●", "Wet": "▲", "No data": "?"}


def zone_summaries(site_ids: list[int]) -> list[dict]:
    """Latest reading per zone, Dry zones first. Stale zones show 'No data'."""
    if not site_ids:
        return []
    db = get_db()
    stale_after = timedelta(minutes=current_app.config["STALE_AFTER_MINUTES"])
    marks = ",".join("?" * len(site_ids))
    rows = db.execute(
        f"""SELECT s.sensor_id, s.zone_name, st.name AS site_name, s.device_id,
                   r.moisture_pct, r.status, r.recorded_at,
                   t.dry_below, t.wet_above
            FROM sensor s
            JOIN device d ON d.device_id = s.device_id
            JOIN site st ON st.site_id = d.site_id
            LEFT JOIN reading r ON r.reading_id = (
                SELECT reading_id FROM reading WHERE sensor_id = s.sensor_id
                ORDER BY recorded_at DESC LIMIT 1)
            LEFT JOIN threshold t ON t.threshold_id = r.threshold_id
            WHERE d.site_id IN ({marks})""",
        site_ids,
    ).fetchall()
    now = utc_now()
    zones = []
    for r in rows:
        z = dict(r)
        if r["recorded_at"] is None or now - from_iso(r["recorded_at"]) > stale_after:
            z["display_status"] = "No data"
        else:
            z["display_status"] = r["status"]
        z["symbol"] = STATUS_SYMBOL[z["display_status"]]
        zones.append(z)
    zones.sort(key=lambda z: (STATUS_ORDER[z["display_status"]], z["zone_name"]))
    return zones


def history_svg(points: list[dict], dry_below: float | None, wet_above: float | None,
                width: int = 720, height: int = 240) -> str:
    """Render a small inline SVG line chart with threshold lines (no JS libraries)."""
    pad_l, pad_r, pad_t, pad_b = 40, 10, 10, 28
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    if len(points) < 2:
        return "<p class='muted'>Not enough readings yet to draw a chart.</p>"
    t0 = from_iso(points[0]["recorded_at"]).timestamp()
    t1 = from_iso(points[-1]["recorded_at"]).timestamp()
    span = max(t1 - t0, 1)

    def x(p):
        return pad_l + (from_iso(p["recorded_at"]).timestamp() - t0) / span * w

    def y(v):
        return pad_t + (100 - v) / 100 * h

    path = " ".join(f"{'M' if i == 0 else 'L'}{x(p):.1f},{y(p['moisture_pct']):.1f}"
                    for i, p in enumerate(points))
    parts = [f"<svg viewBox='0 0 {width} {height}' role='img' class='chart' "
             f"aria-label='Moisture history with thresholds'>"]
    for v in (0, 25, 50, 75, 100):
        parts.append(f"<line x1='{pad_l}' x2='{width - pad_r}' y1='{y(v):.1f}' y2='{y(v):.1f}' class='grid'/>"
                     f"<text x='{pad_l - 6}' y='{y(v) + 4:.1f}' class='axis' text-anchor='end'>{v}</text>")
    if dry_below is not None:
        parts.append(f"<line x1='{pad_l}' x2='{width - pad_r}' y1='{y(dry_below):.1f}' y2='{y(dry_below):.1f}' class='thr-dry'/>"
                     f"<text x='{width - pad_r - 4}' y='{y(dry_below) - 5:.1f}' class='axis' text-anchor='end'>Dry below {dry_below:g}%</text>")
    if wet_above is not None:
        parts.append(f"<line x1='{pad_l}' x2='{width - pad_r}' y1='{y(wet_above):.1f}' y2='{y(wet_above):.1f}' class='thr-wet'/>"
                     f"<text x='{width - pad_r - 4}' y='{y(wet_above) - 5:.1f}' class='axis' text-anchor='end'>Wet above {wet_above:g}%</text>")
    parts.append(f"<path d='{path}' class='line'/>")
    for label_point in (points[0], points[-1]):
        anchor = "start" if label_point is points[0] else "end"
        parts.append(f"<text x='{x(label_point):.1f}' y='{height - 8}' class='axis' text-anchor='{anchor}'>"
                     f"{label_point['recorded_at'][5:16].replace('T', ' ')} UTC</text>")
    parts.append("</svg>")
    return "".join(parts)


@bp.route("/")
@login_required
def dashboard():
    zones = zone_summaries(user_site_ids(g.user))
    alerts = get_db().execute(
        """SELECT a.created_at, s.zone_name, r.moisture_pct FROM alert a
           JOIN sensor s ON s.sensor_id = a.sensor_id
           JOIN reading r ON r.reading_id = a.reading_id
           WHERE a.recipient_id = ? ORDER BY a.created_at DESC LIMIT 5""",
        (g.user["user_id"],),
    ).fetchall()
    devices = [d for d in get_db().execute(
        "SELECT d.*, st.name AS site_name FROM device d JOIN site st ON st.site_id=d.site_id"
    ) if d["site_id"] in user_site_ids(g.user)]
    token = session.setdefault("zone_csrf", secrets.token_hex(32))
    return render_template("dashboard.html", zones=zones, alerts=alerts, devices=devices, token=token)
def check_zone_token():
    token = session.get("zone_csrf")
    if not token or not secrets.compare_digest(token, request.form.get("csrf", "")):
        abort(403)


@bp.post("/zones/add")
@login_required
def add_zone():
    check_zone_token()
    db = get_db()
    name = request.form.get("zone_name", "").strip()
    device_id = request.form.get("device_id", "")
    channel = request.form.get("channel", type=int)
    device = db.execute("SELECT * FROM device WHERE device_id=?", (device_id,)).fetchone()

    if device is None or device["site_id"] not in user_site_ids(g.user):
        abort(404)

    if not name or len(name) > 80 or channel not in range(1, 5):
        flash("Enter a valid zone name and channel 1-4.")
        return redirect(url_for("main.dashboard"))

    sensor_id = request.form.get("sensor_id", "").strip()

    if not sensor_id or len(sensor_id) > 80 or not all(c.isascii() and (c.isalnum() or c in "-_") for c in sensor_id):
        flash("Enter a valid sensor ID.")
        return redirect(url_for("main.dashboard"))

    try:
        with db:
            db.execute("INSERT INTO sensor (sensor_id, device_id, zone_name, channel) VALUES (?,?,?,?)", (sensor_id, device_id, name, channel))
            db.execute("INSERT INTO calibration (sensor_id, version, dry_raw, wet_raw, created_by) VALUES (?,1,3000,1300,?)", (sensor_id, g.user["user_id"]))
            db.execute("INSERT INTO threshold (sensor_id, version, dry_below, wet_above, created_by) VALUES (?,1,45,80,?)", (sensor_id, g.user["user_id"]))
    except sqlite3.IntegrityError:
        flash("Sensor ID or channel already in use.")
    else:
        flash("Zone added successfully.")

    return redirect(url_for("main.dashboard"))
@bp.post("/zones/<sensor_id>/delete")
@login_required
def delete_zone(sensor_id):
    check_zone_token()
    db = get_db()

    sensor = db.execute(
        "SELECT d.site_id FROM sensor s JOIN device d ON d.device_id=s.device_id WHERE s.sensor_id=?",
        (sensor_id,)
    ).fetchone()

    if sensor is None or sensor["site_id"] not in user_site_ids(g.user):
        abort(404)

    with db:
        for table in ("alert", "reading", "threshold", "calibration", "sensor"):
            db.execute(f"DELETE FROM {table} WHERE sensor_id=?", (sensor_id,))

    flash("Zone deleted successfully.")
    return redirect(url_for("main.dashboard"))
@bp.route("/zone/<sensor_id>")
@login_required
def zone(sensor_id):
    db = get_db()
    sensor = db.execute(
        "SELECT s.*, d.site_id FROM sensor s JOIN device d ON d.device_id = s.device_id "
        "WHERE s.sensor_id = ?", (sensor_id,)).fetchone()
    if sensor is None or sensor["site_id"] not in user_site_ids(g.user):
        abort(404)  # do not reveal zones on other sites
    hours = min(max(request.args.get("hours", 24, type=int), 1), 168)
    since = (utc_now() - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    points = [dict(r) for r in db.execute(
        "SELECT recorded_at, moisture_pct, status FROM reading "
        "WHERE sensor_id = ? AND recorded_at >= ? ORDER BY recorded_at", (sensor_id, since))]
    thr = db.execute("SELECT * FROM threshold WHERE sensor_id = ? ORDER BY version DESC LIMIT 1",
                     (sensor_id,)).fetchone()
    summary = next((z for z in zone_summaries([sensor["site_id"]]) if z["sensor_id"] == sensor_id), None)
    chart = history_svg(points, thr["dry_below"] if thr else None, thr["wet_above"] if thr else None)
    return render_template("zone.html", sensor=sensor, summary=summary, points=points[-10:][::-1],
                           chart=chart, hours=hours, threshold=thr)


@bp.route("/api/readings", methods=["POST"])
def api_ingest():
    """Endpoint the controller (or the MQTT bridge) publishes readings to."""
    db = get_db()
    msg = request.get_json(silent=True)
    try:
        result = ingest(db, msg if msg is not None else {}, request.headers.get("X-Device-Key"))
    except IngestError as err:
        return jsonify(ok=False, error=err.outcome, detail=err.detail), err.http_status
    alerts_sent = 0
    if not result.duplicate:
        alerts_sent = process_alert(db, result, current_app.config["EMAIL_SENDER"])
    return jsonify(ok=True, duplicate=result.duplicate, reading_id=result.reading_id,
                   moisture_pct=result.moisture_pct, status=result.status,
                   alerts_sent=alerts_sent), (200 if result.duplicate else 201)


@bp.route("/api/zones")
@login_required
def api_zones():
    return jsonify(zones=zone_summaries(user_site_ids(g.user)))


@bp.route("/health")
def health():
    return jsonify(ok=True) add
