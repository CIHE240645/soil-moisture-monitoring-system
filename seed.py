"""Create the test-bed site, controller, three zones and two demo accounts.

Usage:  python seed.py            (idempotent; safe to run twice)
        python seed.py --reset    (delete the database first)
"""
import argparse
import os
from pathlib import Path

from werkzeug.security import generate_password_hash

from soilwatch import create_app
from soilwatch.db import get_db

DEVICE_ID = "ctrl-01"
DEVICE_KEY = os.environ.get("SOILWATCH_DEVICE_KEY", "dev-key-ctrl-01")
ZONES = [("z1", "Zone 1 · Lettuce", 1), ("z2", "Zone 2 · Tomatoes", 2), ("z3", "Zone 3 · Herbs", 3)]
USERS = [("grower@soilwatch.test", "Sam Grower", "Grower123!", "grower"),
         ("admin@soilwatch.test", "Alex Admin", "Admin123!", "admin")]


def seed():
    db = get_db()
    if db.execute("SELECT 1 FROM site").fetchone():
        print("Database already seeded.")
        return
    site_id = db.execute("INSERT INTO site (name, location) VALUES (?, ?)",
                         ("CIHE Test Bed", "Controlled soil test bed, 3 zones")).lastrowid
    user_ids = {}
    for email, name, pw, role in USERS:
        user_ids[role] = db.execute(
            "INSERT INTO user (email, full_name, password_hash, role) VALUES (?,?,?,?)",
            (email, name, generate_password_hash(pw), role)).lastrowid
        db.execute("INSERT INTO user_site (user_id, site_id) VALUES (?, ?)", (user_ids[role], site_id))
    db.execute("INSERT INTO device (device_id, site_id, api_key_hash, description) VALUES (?,?,?,?)",
               (DEVICE_ID, site_id, generate_password_hash(DEVICE_KEY), "ESP32 controller (simulated)"))
    for sensor_id, zone_name, channel in ZONES:
        db.execute("INSERT INTO sensor (sensor_id, device_id, zone_name, channel) VALUES (?,?,?,?)",
                   (sensor_id, DEVICE_ID, zone_name, channel))
        # Bench calibration of a capacitive v1.2 sensor: ~3000 in air-dry soil, ~1300 saturated.
        db.execute("INSERT INTO calibration (sensor_id, version, dry_raw, wet_raw, created_by) "
                   "VALUES (?, 1, 3000, 1300, ?)", (sensor_id, user_ids["admin"]))
        db.execute("INSERT INTO threshold (sensor_id, version, dry_below, wet_above, created_by) "
                   "VALUES (?, 1, 45, 80, ?)", (sensor_id, user_ids["admin"]))
    db.commit()
    print("Seeded site, controller ctrl-01, zones z1-z3 and demo users:")
    for email, _, pw, role in USERS:
        print(f"  {role:<6} {email} / {pw}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    app = create_app()
    if args.reset:
        Path(app.config["DATABASE"]).unlink(missing_ok=True)
        app = create_app()
    with app.app_context():
        seed() aasish 
