-- SoilWatch schema (Iteration 1, SQLite for local development).
-- Mirrors the logical ERD from the ICT307 design report. schema_mysql.sql
-- holds the same tables for the MySQL deployment planned for Iteration 2.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS site (
    site_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    location     TEXT,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS user (
    user_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    email          TEXT NOT NULL UNIQUE,
    full_name      TEXT NOT NULL,
    password_hash  TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('grower', 'admin')),
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

-- Links users to the sites they may see (growers see only their own data).
CREATE TABLE IF NOT EXISTS user_site (
    user_id  INTEGER NOT NULL REFERENCES user(user_id),
    site_id  INTEGER NOT NULL REFERENCES site(site_id),
    PRIMARY KEY (user_id, site_id)
);

-- A device is one ESP32 controller; it serves up to four sensors (zones).
CREATE TABLE IF NOT EXISTS device (
    device_id     TEXT PRIMARY KEY,
    site_id       INTEGER NOT NULL REFERENCES site(site_id),
    api_key_hash  TEXT NOT NULL,
    description   TEXT,
    last_seen_at  TEXT
);

CREATE TABLE IF NOT EXISTS sensor (
    sensor_id   TEXT PRIMARY KEY,
    device_id   TEXT NOT NULL REFERENCES device(device_id),
    zone_name   TEXT NOT NULL,
    channel     INTEGER NOT NULL CHECK (channel BETWEEN 1 AND 4),
    UNIQUE (device_id, channel)
);

-- Calibration and threshold changes create new versions instead of editing rows,
-- so every historical reading can be explained with the settings in force.
CREATE TABLE IF NOT EXISTS calibration (
    calibration_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    sensor_id       TEXT NOT NULL REFERENCES sensor(sensor_id),
    version         INTEGER NOT NULL,
    dry_raw         INTEGER NOT NULL,   -- raw ADC value in air-dry soil (0 %)
    wet_raw         INTEGER NOT NULL,   -- raw ADC value in saturated soil (100 %)
    created_by      INTEGER REFERENCES user(user_id),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (sensor_id, version),
    CHECK (dry_raw > wet_raw)
);

CREATE TABLE IF NOT EXISTS threshold (
    threshold_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    sensor_id     TEXT NOT NULL REFERENCES sensor(sensor_id),
    version       INTEGER NOT NULL,
    dry_below     REAL NOT NULL CHECK (dry_below BETWEEN 0 AND 100),
    wet_above     REAL NOT NULL CHECK (wet_above BETWEEN 0 AND 100),
    created_by    INTEGER REFERENCES user(user_id),
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE (sensor_id, version),
    CHECK (dry_below < wet_above)
);

CREATE TABLE IF NOT EXISTS reading (
    reading_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    sensor_id         TEXT NOT NULL REFERENCES sensor(sensor_id),
    message_id        TEXT NOT NULL UNIQUE,
    recorded_at       TEXT NOT NULL,
    received_at       TEXT NOT NULL,
    raw_value         INTEGER NOT NULL,
    moisture_pct      REAL NOT NULL CHECK (moisture_pct BETWEEN 0 AND 100),
    status            TEXT NOT NULL CHECK (status IN ('Dry', 'Normal', 'Wet')),
    calibration_id    INTEGER NOT NULL REFERENCES calibration(calibration_id),
    threshold_id      INTEGER NOT NULL REFERENCES threshold(threshold_id),
    UNIQUE (sensor_id, recorded_at)
);
CREATE INDEX IF NOT EXISTS idx_reading_sensor_time ON reading (sensor_id, recorded_at);

-- Alerts are stored separately from readings so each notification can be audited.
CREATE TABLE IF NOT EXISTS alert (
    alert_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    sensor_id        TEXT NOT NULL REFERENCES sensor(sensor_id),
    reading_id       INTEGER NOT NULL REFERENCES reading(reading_id),
    recipient_id     INTEGER NOT NULL REFERENCES user(user_id),
    channel          TEXT NOT NULL DEFAULT 'email' CHECK (channel IN ('email')),
    delivery_status  TEXT NOT NULL CHECK (delivery_status IN ('sent', 'failed')),
    created_at       TEXT NOT NULL
);

-- Rejected messages are logged so data loss can be reported (NFR2).
CREATE TABLE IF NOT EXISTS ingest_log (
    log_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    received_at  TEXT NOT NULL,
    device_id    TEXT,
    message_id   TEXT,
    outcome      TEXT NOT NULL,
    detail       TEXT
);
