"""Tests for Dry alerts (FR5), login and site-based access (FR7), and the dashboard (FR3)."""
from werkzeug.security import generate_password_hash

from tests.conftest import KEY, login, make_msg

DRY_RAW_VALUE = 2400   # -> 35.3 %, below the 45 % Dry threshold
NORMAL_RAW_VALUE = 2000  # -> 58.8 %


def post(client, raw, minutes_ago=0, sensor="z1"):
    return client.post("/api/readings", json=make_msg(raw, minutes_ago, sensor), headers=KEY).get_json()


def test_alert_sent_on_transition_to_dry_without_dashboard(client, app):
    post(client, NORMAL_RAW_VALUE, minutes_ago=15)
    body = post(client, DRY_RAW_VALUE)
    assert body["status"] == "Dry" and body["alerts_sent"] == 1
    to, subject, _ = app.sender.sent[0]
    assert to == "grower@soilwatch.test" and "Zone 1" in subject


def test_no_repeat_alert_while_zone_stays_dry(client, app):
    post(client, DRY_RAW_VALUE, minutes_ago=30)
    assert post(client, DRY_RAW_VALUE, minutes_ago=15)["alerts_sent"] == 0
    assert post(client, DRY_RAW_VALUE)["alerts_sent"] == 0
    assert len(app.sender.sent) == 1


def test_cooldown_blocks_flapping_alerts(client, app):
    post(client, DRY_RAW_VALUE, minutes_ago=30)      # alert
    post(client, NORMAL_RAW_VALUE, minutes_ago=15)   # recovers
    assert post(client, DRY_RAW_VALUE)["alerts_sent"] == 0   # Dry again inside 60-min cooldown
    assert len(app.sender.sent) == 1


def test_failed_email_is_recorded(client, app, db):
    app.config["EMAIL_SENDER"].fail = True
    post(client, DRY_RAW_VALUE)
    assert db.execute("SELECT delivery_status FROM alert").fetchone()[0] == "failed"


def test_login_required_for_dashboard(client):
    r = client.get("/")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_bad_password_gives_generic_error(client):
    r = login(client, password="wrong")
    assert r.status_code == 401 and b"Email or password is incorrect" in r.data


def test_dashboard_lists_dry_zone_first(client):
    post(client, NORMAL_RAW_VALUE, sensor="z1")
    post(client, DRY_RAW_VALUE, sensor="z3")
    login(client)
    html = client.get("/").get_data(as_text=True)
    assert html.index("Zone 3") < html.index("Zone 1")
    assert "1 zone needs attention" in html


def test_stale_zone_shows_no_data(client):
    post(client, NORMAL_RAW_VALUE, minutes_ago=120, sensor="z2")
    login(client)
    zones = {z["sensor_id"]: z for z in client.get("/api/zones").get_json()["zones"]}
    assert zones["z2"]["display_status"] == "No data"


def test_grower_cannot_see_other_site(client, db):
    other = db.execute("INSERT INTO site (name) VALUES ('Other farm')").lastrowid
    db.execute("INSERT INTO device (device_id, site_id, api_key_hash) VALUES ('ctrl-99', ?, ?)",
               (other, generate_password_hash("x")))
    db.execute("INSERT INTO sensor (sensor_id, device_id, zone_name, channel) "
               "VALUES ('x1', 'ctrl-99', 'Secret zone', 1)")
    db.commit()
    login(client)
    assert client.get("/zone/x1").status_code == 404
    assert "Secret zone" not in client.get("/").get_data(as_text=True)


def test_zone_page_shows_history_chart(client):
    for m in (60, 45, 30, 15, 0):
        post(client, NORMAL_RAW_VALUE + m, minutes_ago=m)
    login(client)
    html = client.get("/zone/z1").get_data(as_text=True)
    assert "<svg" in html and "Dry below 45%" in html


def test_old_buffered_dry_reading_does_not_alert(client, app):
    """A Dry reading recorded 3 h ago and delivered late describes a past state."""
    assert post(client, DRY_RAW_VALUE, minutes_ago=180)["alerts_sent"] == 0
    assert app.sender.sent == []
