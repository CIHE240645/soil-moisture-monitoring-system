# SoilWatch — Iteration 1

IoT soil-moisture monitoring and decision support for small-scale growers
(ICT307/ICT308 capstone, CIHE). This repository holds the Iteration 1 prototype:
the sensing-to-dashboard pipeline with a simulated ESP32 controller.

## What works in Iteration 1

| Requirement | Status |
|---|---|
| FR1 Capture readings automatically | Simulated controller every 15 min (accelerated for demo); ESP32 firmware drafted |
| FR2 Store timestamped readings | Ingestion API validates, de-duplicates, calibrates and stores raw + calibrated values |
| FR3 Show Dry / Normal / Wet | Status evaluated once at ingestion; dashboard shows text, symbol and colour, Dry first, "No data" when stale |
| FR5 Alert when Dry | Email on transition to Dry with 60-minute cooldown; works without the dashboard open |
| FR6 History (partial) | Zone page: 6 h / 24 h / 3 days / 7 days chart with threshold lines |
| FR7 Login (basic) | Hashed passwords, sessions, grower/admin roles, growers limited to their own sites |
| NFR2 No silent data loss | Controller buffers during outages; duplicates rejected; every rejection logged |

Planned for Iteration 2: weather client (FR4), admin threshold/calibration pages (FR8, NFR5),
account management (FR9), MQTT broker with TLS, MySQL deployment, hardware bench test.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python seed.py --reset                                   # test-bed site, 3 zones, demo users
flask --app soilwatch run                                # http://127.0.0.1:5000
```

In a second terminal:

```bash
python simulator/controller_sim.py --backfill 24                 # one day of history
python simulator/controller_sim.py --interval 10 --force-dry z3  # live demo: Zone 3 goes Dry, alert sent
python simulator/controller_sim.py --interval 5 --offline-after 2  # demo outage + buffer flush
```

Demo logins: `grower@soilwatch.test` / `Grower123!` and `admin@soilwatch.test` / `Admin123!`.
Without SMTP settings, alert emails are written to `instance/outbox.jsonl`.
To send real email set `SOILWATCH_SMTP_HOST`, `SOILWATCH_SMTP_PORT`, `SOILWATCH_SMTP_USER`,
`SOILWATCH_SMTP_PASSWORD`.

## Tests

```bash
python -m pytest -v        # 32 tests: calibration, thresholds, ingestion, alerts, auth
```

## Layout

```
soilwatch/      Flask app: ingestion.py, alerts.py, auth.py, routes.py, templates/, static/
simulator/      controller_sim.py — simulated ESP32 controller with edge buffering
firmware/       ESP32 Arduino sketch (draft, not yet flashed)
tests/          pytest suite
schema.sql      SQLite schema (dev);  schema_mysql.sql — MySQL 8 version for deployment
seed.py         demo data
```

## Message format (controller → server)

`POST /api/readings` with header `X-Device-Key`:

```json
{"device_id": "ctrl-01", "sensor_id": "z1", "raw_value": 2150,
 "recorded_at": "2026-11-28T10:15:00Z", "message_id": "uuid"}
```

## Branching

`main` (protected, demo-ready) ← `develop` ← `feature/<jira-key>-short-name`.
Open a pull request into `develop`, get one review, then merge. Commit messages start
with the Jira key, e.g. `SW-12 Add duplicate detection`, so Jira links commits to issues.
