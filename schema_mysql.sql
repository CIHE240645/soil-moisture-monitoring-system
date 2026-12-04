-- SoilWatch schema for MySQL 8 (planned deployment target, Iteration 2).
-- Same tables and constraints as schema.sql, in MySQL syntax.

CREATE TABLE site (
    site_id     INT AUTO_INCREMENT PRIMARY KEY,
    name        VARCHAR(120) NOT NULL,
    location    VARCHAR(200),
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE user (
    user_id        INT AUTO_INCREMENT PRIMARY KEY,
    email          VARCHAR(190) NOT NULL UNIQUE,
    full_name      VARCHAR(120) NOT NULL,
    password_hash  VARCHAR(255) NOT NULL,
    role           ENUM('grower','admin') NOT NULL,
    is_active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE user_site (
    user_id  INT NOT NULL,
    site_id  INT NOT NULL,
    PRIMARY KEY (user_id, site_id),
    FOREIGN KEY (user_id) REFERENCES user(user_id),
    FOREIGN KEY (site_id) REFERENCES site(site_id)
);

CREATE TABLE device (
    device_id     VARCHAR(40) PRIMARY KEY,
    site_id       INT NOT NULL,
    api_key_hash  VARCHAR(255) NOT NULL,
    description   VARCHAR(200),
    last_seen_at  DATETIME,
    FOREIGN KEY (site_id) REFERENCES site(site_id)
);

CREATE TABLE sensor (
    sensor_id  VARCHAR(40) PRIMARY KEY,
    device_id  VARCHAR(40) NOT NULL,
    zone_name  VARCHAR(80) NOT NULL,
    channel    TINYINT NOT NULL CHECK (channel BETWEEN 1 AND 4),
    UNIQUE (device_id, channel),
    FOREIGN KEY (device_id) REFERENCES device(device_id)
);

CREATE TABLE calibration (
    calibration_id  INT AUTO_INCREMENT PRIMARY KEY,
    sensor_id       VARCHAR(40) NOT NULL,
    version         INT NOT NULL,
    dry_raw         INT NOT NULL,
    wet_raw         INT NOT NULL,
    created_by      INT,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (sensor_id, version),
    CHECK (dry_raw > wet_raw),
    FOREIGN KEY (sensor_id) REFERENCES sensor(sensor_id),
    FOREIGN KEY (created_by) REFERENCES user(user_id)
);

CREATE TABLE threshold (
    threshold_id  INT AUTO_INCREMENT PRIMARY KEY,
    sensor_id     VARCHAR(40) NOT NULL,
    version       INT NOT NULL,
    dry_below     DECIMAL(5,2) NOT NULL CHECK (dry_below BETWEEN 0 AND 100),
    wet_above     DECIMAL(5,2) NOT NULL CHECK (wet_above BETWEEN 0 AND 100),
    created_by    INT,
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (sensor_id, version),
    CHECK (dry_below < wet_above),
    FOREIGN KEY (sensor_id) REFERENCES sensor(sensor_id),
    FOREIGN KEY (created_by) REFERENCES user(user_id)
);

CREATE TABLE reading (
    reading_id      BIGINT AUTO_INCREMENT PRIMARY KEY,
    sensor_id       VARCHAR(40) NOT NULL,
    message_id      VARCHAR(64) NOT NULL UNIQUE,
    recorded_at     DATETIME NOT NULL,
    received_at     DATETIME NOT NULL,
    raw_value       INT NOT NULL,
    moisture_pct    DECIMAL(5,2) NOT NULL CHECK (moisture_pct BETWEEN 0 AND 100),
    status          ENUM('Dry','Normal','Wet') NOT NULL,
    calibration_id  INT NOT NULL,
    threshold_id    INT NOT NULL,
    UNIQUE (sensor_id, recorded_at),
    INDEX idx_reading_sensor_time (sensor_id, recorded_at),
    FOREIGN KEY (sensor_id) REFERENCES sensor(sensor_id),
    FOREIGN KEY (calibration_id) REFERENCES calibration(calibration_id),
    FOREIGN KEY (threshold_id) REFERENCES threshold(threshold_id)
);

CREATE TABLE alert (
    alert_id         BIGINT AUTO_INCREMENT PRIMARY KEY,
    sensor_id        VARCHAR(40) NOT NULL,
    reading_id       BIGINT NOT NULL,
    recipient_id     INT NOT NULL,
    channel          ENUM('email') NOT NULL DEFAULT 'email',
    delivery_status  ENUM('sent','failed') NOT NULL,
    created_at       DATETIME NOT NULL,
    FOREIGN KEY (sensor_id) REFERENCES sensor(sensor_id),
    FOREIGN KEY (reading_id) REFERENCES reading(reading_id),
    FOREIGN KEY (recipient_id) REFERENCES user(user_id)
);

CREATE TABLE ingest_log (
    log_id       BIGINT AUTO_INCREMENT PRIMARY KEY,
    received_at  DATETIME NOT NULL,
    device_id    VARCHAR(40),
    message_id   VARCHAR(64),
    outcome      VARCHAR(30) NOT NULL,
    detail       VARCHAR(255)
);
