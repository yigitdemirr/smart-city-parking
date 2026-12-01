"""HTTP-level tests with FastAPI's TestClient (needs fastapi + httpx)."""
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

from conftest import FAC_FABRYCZNA, TEST_DATABASE_URL, connect, period, space_id  # noqa: E402

API = "/api/v1"


class TestDatabase:
    @contextmanager
    def connection(self):
        c = connect()
        try:
            yield c
        finally:
            c.close()

    def close(self):
        pass


@pytest.fixture
def client(conn):
    settings = Settings(database_url=TEST_DATABASE_URL, jwt_secret="test-secret", expiry_interval_seconds=0)
    with TestClient(create_app(settings, TestDatabase())) as c:
        yield c


def signup(client, email="ola@example.com"):
    r = client.post(f"{API}/auth/register", json={"email": email, "password": "S3cure!pass", "displayName": "Ola"})
    assert r.status_code == 201, r.text
    r = client.post(f"{API}/auth/login", json={"email": email, "password": "S3cure!pass"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}


def make_admin(conn, client, email="boss@example.com"):
    headers = signup(client, email)
    conn.execute("UPDATE users SET role = 'ADMIN' WHERE email = %s", (email,))
    return headers


def test_health(client):
    body = client.get(f"{API}/health").json()
    assert body["status"] == "ok" and body["db"] == "ok" and body["serverTime"].endswith("Z")


def test_error_format_and_validation(client):
    r = client.post(f"{API}/auth/register", json={"email": "bad", "password": "x"})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR" and {"email", "password", "displayName"} <= set(err["details"]["fields"])
    r = client.post(f"{API}/auth/login", json={"email": "nobody@example.com", "password": "whatever"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_protected_routes_need_token(client):
    assert client.get(f"{API}/reservations").json()["error"]["code"] == "UNAUTHENTICATED"
    r = client.get(f"{API}/reservations", headers={"Authorization": "Bearer forged"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "INVALID_TOKEN"


def test_admin_routes_are_enforced_on_the_service(conn, client):
    driver = signup(client)
    r = client.get(f"{API}/admin/facilities", headers=driver)
    assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"
    admin = make_admin(conn, client)
    assert len(client.get(f"{API}/admin/facilities", headers=admin).json()["facilities"]) == 3


def test_search_hold_pay_flow_with_idempotency_headers(conn, client):
    h = signup(client)
    start, end = period()
    q = {"lat": 51.77, "lon": 19.46, "observedAt": (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(),
         "accuracyM": 15, "radiusM": 1000, "from": start.isoformat(), "to": end.isoformat()}
    near = client.get(f"{API}/facilities/nearby", params=q, headers=h).json()
    assert near["results"][1]["facilityId"] == FAC_FABRYCZNA and near["query"]["position"]["lat"] == 51.77

    spaces = client.get(f"{API}/facilities/{FAC_FABRYCZNA}/spaces",
                        params={"from": start.isoformat(), "to": end.isoformat()}, headers=h).json()
    free = next(s for s in spaces["spaces"] if s["available"])

    body = {"spaceId": free["spaceId"], "startTime": start.isoformat(), "endTime": end.isoformat()}
    missing = client.post(f"{API}/reservations", json=body, headers=h)
    assert missing.status_code == 422 and "Idempotency-Key" in missing.json()["error"]["details"]["fields"]

    op = str(uuid.uuid4())
    r1 = client.post(f"{API}/reservations", json=body, headers={**h, "Idempotency-Key": op})
    r2 = client.post(f"{API}/reservations", json=body, headers={**h, "Idempotency-Key": op})
    assert r1.status_code == 201 and "Idempotent-Replay" not in r1.headers
    assert r2.status_code == 201 and r2.headers["Idempotent-Replay"] == "true" and r2.json() == r1.json()
    rid = r1.json()["reservationId"]

    status = client.get(f"{API}/operations/{op}", headers=h).json()
    assert status["outcome"] == "SUCCEEDED" and status["response"]["reservationId"] == rid
    assert client.get(f"{API}/operations/{uuid.uuid4()}", headers=h).status_code == 404

    pay = client.post(f"{API}/reservations/{rid}/payment", json={"simulateOutcome": "SUCCESS"},
                      headers={**h, "Idempotency-Key": str(uuid.uuid4())})
    assert pay.status_code == 200 and pay.json()["reservation"]["status"] == "CONFIRMED"

    hist = client.get(f"{API}/reservations", headers=h).json()
    assert hist["total"] == 1 and hist["items"][0]["status"] == "CONFIRMED" and hist["generatedAt"]


def test_other_user_cannot_see_reservation(conn, client):
    a, b = signup(client, "a@example.com"), signup(client, "b@example.com")
    start, end = period()
    body = {"spaceId": str(space_id(conn, "C-01")), "startTime": start.isoformat(), "endTime": end.isoformat()}
    rid = client.post(f"{API}/reservations", json=body,
                      headers={**a, "Idempotency-Key": str(uuid.uuid4())}).json()["reservationId"]
    assert client.get(f"{API}/reservations/{rid}", headers=b).status_code == 404
    r = client.post(f"{API}/reservations/{rid}/cancel", headers={**b, "Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 404
