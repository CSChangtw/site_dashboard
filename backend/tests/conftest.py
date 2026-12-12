import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ.update(DATA_DIR=_tmp, EDGE_API_KEY="edge-test", SECRET_KEY="test-secret",
                  ADMIN_PASSWORD="admin-pass-1", SEED_DEMO="1",
                  WEATHER_ENABLED="0")  # 測試不連外；天氣測試以假資料模擬 Open-Meteo
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def admin(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"})
    assert r.status_code == 200
    return {"Authorization": "Bearer " + r.json()["token"]}


EDGE = {"X-Edge-Key": "edge-test"}
