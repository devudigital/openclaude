import os
import sys
import tempfile
from pathlib import Path

# Isolate the test database before the app (and its db module) is imported.
os.environ["OPENCLAUDE_DATA_DIR"] = tempfile.mkdtemp(prefix="openclaude-test-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def provider(client):
    resp = client.post(
        "/api/providers",
        json={
            "name": "Mock provider",
            "kind": "openai",
            "base_url": "http://mock.local/v1",
            "api_key": "test-key",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    yield data
    client.delete(f"/api/providers/{data['id']}")
