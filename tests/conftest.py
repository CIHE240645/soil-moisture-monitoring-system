import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from soilwatch import create_app  # noqa: E402
from soilwatch.db import get_db, to_iso, utc_now  # noqa: E402
import seed as seed_module  # noqa: E402


class FakeSender:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send(self, to, subject, body):
        if self.fail:
            return False
        self.sent.append((to, subject, body))
        return True


@pytest.fixture
def app(tmp_path):
    sender = FakeSender()
    app = create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db"),
                      "SECRET_KEY": "test", "EMAIL_SENDER": sender})
    with app.app_context():
        seed_module.seed()
    app.sender = sender
    return app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def db(app):
    with app.app_context():
        yield get_db()


def make_msg(raw, minutes_ago=0, sensor="z1", mid=None):
    import uuid
    return {"device_id": "ctrl-01", "sensor_id": sensor, "raw_value": raw,
            "recorded_at": to_iso(utc_now() - timedelta(minutes=minutes_ago)),
            "message_id": mid or str(uuid.uuid4())}


KEY = {"X-Device-Key": "dev-key-ctrl-01"}


def login(client, email="grower@soilwatch.test", password="Grower123!"):
    return client.post("/login", data={"email": email, "password": password})
