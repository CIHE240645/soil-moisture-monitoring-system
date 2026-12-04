"""Unit and integration tests for calibration, classification and ingestion (FR1-FR3, NFR2)."""
import pytest

from soilwatch.ingestion import calibrate, classify
from tests.conftest import KEY, make_msg

# Calibration used by the seed data: dry_raw=3000 (0 %), wet_raw=1300 (100 %).


@pytest.mark.parametrize("raw, expected", [(3000, 0.0), (1300, 100.0), (2150, 50.0),
                                           (3500, 0.0), (1000, 100.0)])
def test_calibrate_maps_and_clamps(raw, expected):
    assert calibrate(raw, 3000, 1300) == expected


@pytest.mark.parametrize("pct, status", [(44.9, "Dry"), (45.0, "Normal"), (80.0, "Normal"),
                                         (80.1, "Wet"), (0, "Dry"), (100, "Wet")])
def test_classify_threshold_boundaries(pct, status):
    assert classify(pct, 45, 80) == status


def test_valid_reading_is_stored_with_versions(client, db):
    r = client.post("/api/readings", json=make_msg(2150), headers=KEY)
    assert r.status_code == 201
    body = r.get_json()
    assert body["moisture_pct"] == 50.0 and body["status"] == "Normal"
    row = db.execute("SELECT * FROM reading WHERE reading_id = ?", (body["reading_id"],)).fetchone()
    assert row["raw_value"] == 2150 and row["calibration_id"] and row["threshold_id"]


def test_duplicate_message_is_acknowledged_not_stored_twice(client, db):
    msg = make_msg(2150, mid="fixed-id-1")
    assert client.post("/api/readings", json=msg, headers=KEY).status_code == 201
    again = client.post("/api/readings", json=msg, headers=KEY)
    assert again.status_code == 200 and again.get_json()["duplicate"] is True
    assert db.execute("SELECT COUNT(*) FROM reading").fetchone()[0] == 1


def test_wrong_device_key_rejected(client, db):
    r = client.post("/api/readings", json=make_msg(2150), headers={"X-Device-Key": "nope"})
    assert r.status_code == 401
    assert db.execute("SELECT COUNT(*) FROM reading").fetchone()[0] == 0
    assert db.execute("SELECT outcome FROM ingest_log ORDER BY log_id DESC").fetchone()[0] == "unauthorised"


@pytest.mark.parametrize("change, error", [
    ({"raw_value": 5000}, "out_of_range"),
    ({"raw_value": "2000"}, "bad_format"),
    ({"recorded_at": "yesterday"}, "bad_format"),
    ({"sensor_id": "z9"}, "unknown_sensor"),
])
def test_invalid_messages_rejected_and_logged(client, db, change, error):
    msg = {**make_msg(2150), **change}
    r = client.post("/api/readings", json=msg, headers=KEY)
    assert r.status_code == 400 and r.get_json()["error"] == error
    assert db.execute("SELECT COUNT(*) FROM reading").fetchone()[0] == 0


def test_missing_fields_rejected(client):
    r = client.post("/api/readings", json={"device_id": "ctrl-01"}, headers=KEY)
    assert r.status_code == 400 and "missing fields" in r.get_json()["detail"]


def test_future_timestamp_rejected(client):
    r = client.post("/api/readings", json=make_msg(2150, minutes_ago=-30), headers=KEY)
    assert r.get_json()["error"] == "bad_timestamp"


def test_buffered_readings_accepted_out_of_order(client, db):
    """Readings retransmitted after an outage may arrive late; all must be kept."""
    for minutes in (15, 45, 30):
        assert client.post("/api/readings", json=make_msg(2150, minutes_ago=minutes),
                           headers=KEY).status_code == 201
    assert db.execute("SELECT COUNT(*) FROM reading").fetchone()[0] == 3
