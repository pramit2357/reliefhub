import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest

# A throwaway database, set before the app is imported. Every table in it is dropped before each test.
# TEST_DATABASE_URL points the suite at a disposable Postgres instead of SQLite.
os.environ["DATABASE_URL"] = (
    os.getenv("TEST_DATABASE_URL") or f"sqlite:///{(Path(tempfile.mkdtemp()) / 'test.db').as_posix()}"
)
os.environ["SECRET_KEY"] = "test-only-secret-key-not-used-anywhere-else"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select, update  # noqa: E402
from starlette.requests import Request  # noqa: E402

from server.auth import hash_password  # noqa: E402
from server.db import Base, HelpRequest, Hit, SessionLocal, User, engine, now  # noqa: E402
from server.logic import distance_km, match, priority  # noqa: E402
from server.main import app  # noqa: E402
from server.ratelimit import client_address  # noqa: E402

client = TestClient(app)
PASSWORD = "test-password-123"


@pytest.fixture(autouse=True)
def fresh_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def make_coordinator():
    with SessionLocal() as db:
        db.add(User(name="Boss", email="boss@example.test", phone="9000000000", role="coordinator",
                    verified=True, password_hash=hash_password(PASSWORD)))
        db.commit()
    res = client.post("/api/auth/login", json={"email": "boss@example.test", "password": PASSWORD})
    return bearer(res.json()["token"])


def make_volunteer(n=1, boss=None, **extra):
    body = {"name": f"Vol {n}", "email": f"vol{n}@example.test", "password": PASSWORD,
            "phone": "9000000001", "area": "Kothrud", "skills": ["first_aid"], **extra}
    res = client.post("/api/auth/register", json=body)
    assert res.status_code == 201, res.text
    user = res.json()["user"]
    if boss:
        client.patch(f"/api/volunteers/{user['id']}", json={"verified": True}, headers=boss)
    return bearer(res.json()["token"]), user


HELP = {"name": "Asha", "phone": "9111111111", "category": "rescue", "urgency": "critical",
        "people": 4, "vulnerable": True, "area": "Sinhagad Road", "description": "Water rising"}


def make_task(boss, **extra):
    body = {"title": "Evacuate family", "area": "Sinhagad Road", "needed": 1, "skills": ["first_aid"], **extra}
    res = client.post("/api/tasks", json=body, headers=boss)
    assert res.status_code == 201, res.text
    return res.json()


# ---------------------------------------------------------------- logic

def test_priority_orders_by_danger_and_waiting():
    assert priority("critical", "rescue", 4, True, 0) > priority("low", "food", 4, False, 0)
    assert priority("medium", "food", 1, False, 10) > priority("medium", "food", 1, False, 0)
    assert priority("medium", "food", 10_000, False, 10_000) == priority("medium", "food", 20, False, 24)


def test_distance_and_match():
    assert distance_km(18.5204, 73.8567, 19.0760, 72.8777) == pytest.approx(120, abs=3)
    assert distance_km(None, 73.8, 19.0, 72.8) is None

    class Thing:
        def __init__(self, skills, lat=18.5, lng=73.8, available=True):
            self.skills, self.lat, self.lng, self.available = skills, lat, lng, available

    task = Thing(["first_aid", "driving"])
    near_full = match(Thing(["first_aid", "driving"]), task)
    far_partial = match(Thing(["first_aid"], lat=19.9), task)
    assert near_full["score"] == 100
    assert far_partial["score"] == 40
    assert match(Thing(["first_aid", "driving"]), task, workload=2)["score"] == 80


# ---------------------------------------------------------------- access control

def test_public_cannot_read_private_data():
    for path in ("/api/requests", "/api/tasks", "/api/volunteers", "/api/stats", "/api/resources"):
        assert client.get(path).status_code == 401, path
    assert client.post("/api/alerts", json={}).status_code == 401
    assert client.get("/api/tasks", headers=bearer("not-a-token")).status_code == 401


def test_sign_up_cannot_grant_itself_power():
    headers, user = make_volunteer(role="coordinator", verified=True)
    assert user["role"] == "volunteer" and user["verified"] is False
    assert "password_hash" not in user
    assert client.get("/api/tasks", headers=headers).status_code == 403
    assert client.get("/api/volunteers", headers=headers).status_code == 403
    again = client.post("/api/auth/register", json={
        "name": "x", "email": "VOL1@example.test", "password": PASSWORD, "phone": "9000000001", "area": "x"})
    assert again.status_code == 409


def test_tracking_code_hides_personal_details():
    code = client.post("/api/requests", json=HELP).json()["code"]
    data = client.get(f"/api/requests/track/{code.lower()}").json()
    assert data["status"] == "open"
    assert not {"name", "phone", "area", "description"} & data.keys()
    assert client.get("/api/requests/track/NOPE").status_code == 404


def test_bad_input_is_rejected():
    assert client.post("/api/requests", json=HELP | {"people": 0}).status_code == 422
    assert client.post("/api/requests", json=HELP | {"phone": "call me"}).status_code == 422
    assert client.post("/api/requests", json=HELP | {"lat": 200}).status_code == 422
    boss = make_coordinator()
    full = {"name": "Hall", "area": "x", "capacity": 10, "occupancy": 11}
    assert client.post("/api/shelters", json=full, headers=boss).status_code == 422


# ---------------------------------------------------------------- workflow

def test_request_to_resolution():
    boss = make_coordinator()
    code = client.post("/api/requests", json=HELP).json()["code"]
    request = client.get("/api/requests", headers=boss).json()[0]
    assert request["priority"] > 100

    task = make_task(boss, request_id=request["id"])
    assert client.get(f"/api/requests/track/{code}").json()["status"] == "in_progress"

    volunteer, _ = make_volunteer(1, boss)
    listed = client.get("/api/tasks", headers=volunteer).json()[0]
    assert listed["contact"] is None and "assignments" not in listed

    assert client.post(f"/api/tasks/{task['id']}/join", headers=volunteer).status_code == 204
    assert client.post(f"/api/tasks/{task['id']}/join", headers=volunteer).status_code == 409
    listed = client.get("/api/tasks", headers=volunteer).json()[0]
    assert listed["contact"]["phone"] == HELP["phone"]

    done = client.patch(f"/api/tasks/{task['id']}", json={"status": "completed"}, headers=boss).json()
    assert done["assignments"][0]["status"] == "completed"
    assert client.get(f"/api/requests/track/{code}").json()["status"] == "resolved"
    assert client.get("/api/tasks", headers=volunteer).json()[0]["contact"] is None


def test_invite_decline_and_capacity():
    boss = make_coordinator()
    task = make_task(boss)
    first, first_user = make_volunteer(1, boss)
    second, second_user = make_volunteer(2, boss)

    matches = client.get(f"/api/tasks/{task['id']}/matches", headers=boss).json()
    assert {m["user_id"] for m in matches} == {first_user["id"], second_user["id"]}

    url = f"/api/tasks/{task['id']}/assign"
    assert client.post(url, json={"user_id": first_user["id"]}, headers=boss).status_code == 204
    assert client.post(url, json={"user_id": second_user["id"]}, headers=boss).status_code == 409

    assignment = client.get("/api/tasks", headers=first).json()[0]["mine"]
    patch = f"/api/assignments/{assignment['id']}"
    assert client.patch(patch, json={"status": "declined"}, headers=second).status_code == 404
    assert client.patch(patch, json={"status": "completed"}, headers=first).status_code == 409
    assert client.patch(patch, json={"status": "declined"}, headers=first).status_code == 204
    assert client.post(f"/api/tasks/{task['id']}/join", headers=second).status_code == 204


def test_simultaneous_joins_do_not_overfill():
    boss = make_coordinator()
    task = make_task(boss, needed=3)
    volunteers = [make_volunteer(n, boss)[0] for n in range(10)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(
            lambda h: client.post(f"/api/tasks/{task['id']}/join", headers=h).status_code, volunteers))
    assert sorted(codes) == [204] * 3 + [409] * 7


def test_stock_never_goes_negative():
    boss = make_coordinator()
    item = client.post("/api/resources", headers=boss, json={
        "name": "Water", "category": "water", "quantity": 10, "unit": "cans", "location": "Depot",
        "minimum": 5}).json()
    url = f"/api/resources/{item['id']}/adjust"
    assert client.post(url, json={"delta": -6}, headers=boss).json()["quantity"] == 4
    assert client.post(url, json={"delta": -5}, headers=boss).status_code == 409
    assert client.get("/api/stats", headers=boss).json()["low_stock"] == 1
    assert client.post("/api/resources/999/adjust", json={"delta": 1}, headers=boss).status_code == 404


def test_hosted_setup_fails_loudly():
    """On Vercel a missing database or secret must stop the app, never fall back to a temporary file."""
    root = Path(__file__).resolve().parent.parent
    postgres = "postgresql://u:p@localhost:1/db?sslmode=require"
    clean = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "POSTGRES_URL", "SECRET_KEY")}
    for env, expected in (
        ({}, "DATABASE_URL is not set"),
        ({"DATABASE_URL": postgres}, "SECRET_KEY is not set"),
        ({"DATABASE_URL": postgres, "SECRET_KEY": "short"}, "at least 32"),
    ):
        run = subprocess.run([sys.executable, "-c", "import server.auth"], cwd=root, text=True,
                             capture_output=True, env=clean | {"VERCEL": "1"} | env)
        assert run.returncode != 0 and expected in run.stderr, run.stderr


def test_health_and_vercel_entry_point(monkeypatch):
    # Set then delete, so the variable the entry point adds is removed again after this test.
    monkeypatch.setenv("VERCEL", "")
    monkeypatch.delenv("VERCEL")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
    import index

    assert index.app is app
    assert os.environ["VERCEL"] == "1"
    expected = "postgres" if os.getenv("TEST_DATABASE_URL") else "sqlite"
    assert client.get("/api/health").json() == {"ok": True, "storage": expected}


def test_deleting_an_incident_keeps_its_tasks():
    boss = make_coordinator()
    incident = client.post("/api/incidents", headers=boss, json={
        "title": "Flood", "kind": "flood", "severity": "high", "area": "Pune"}).json()
    assert client.get("/api/incidents").json()[0]["title"] == "Flood"
    make_task(boss, incident_id=incident["id"])
    assert client.delete(f"/api/incidents/{incident['id']}", headers=boss).status_code == 204
    assert client.get("/api/tasks", headers=boss).json()[0]["incident_id"] is None


# ---------------------------------------------------------------- rate limits

def sign_in(email="boss@example.test", password="wrong-password", forwarded_for=None):
    headers = {"x-forwarded-for": forwarded_for} if forwarded_for else {}
    return client.post("/api/auth/login", json={"email": email, "password": password}, headers=headers)


def test_password_guessing_is_blocked_until_the_window_passes():
    make_coordinator()
    assert [sign_in().status_code for _ in range(5)] == [401] * 5
    blocked = sign_in(password=PASSWORD)  # even the right password has to wait
    assert blocked.status_code == 429 and 0 < int(blocked.headers["retry-after"]) <= 900
    assert "15 minutes" in blocked.json()["detail"]
    assert sign_in(email="other@example.test").status_code == 401  # other accounts are unaffected

    with SessionLocal() as db:  # as if 15 minutes had passed
        db.execute(update(Hit).values(expires=now() - timedelta(seconds=1)))
        db.commit()
    assert sign_in(password=PASSWORD).status_code == 200


def test_successful_sign_ins_are_not_counted():
    make_coordinator()
    assert {sign_in(password=PASSWORD).status_code for _ in range(12)} == {200}
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Hit.id))) == 0


def test_one_visitor_cannot_try_many_accounts():
    codes = [sign_in(email=f"guess{n}@example.test").status_code for n in range(31)]
    assert codes == [401] * 30 + [429]


def test_simultaneous_guesses_cannot_beat_the_limit():
    make_coordinator()
    with ThreadPoolExecutor(max_workers=20) as pool:
        codes = list(pool.map(lambda _: sign_in().status_code, range(20)))
    assert sorted(codes) == [401] * 5 + [429] * 15


def test_forwarded_address_is_trusted_only_on_vercel(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    codes = [sign_in(forwarded_for=f"203.0.113.{n}").status_code for n in range(6)]
    assert codes[-1] == 429  # forging the header does not buy more guesses
    monkeypatch.setenv("VERCEL", "1")
    assert sign_in(forwarded_for="198.51.100.7").status_code == 401  # another visitor has their own count


def test_visitor_address_grouping(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")

    def seen(address):
        headers = [(b"x-forwarded-for", address.encode())]
        return client_address(Request({"type": "http", "headers": headers, "client": None}))

    assert seen("2001:db8:1:2::1") == seen("2001:db8:1:2:ffff::9") != seen("2001:db8:1:3::1")
    assert seen("::ffff:203.0.113.5") == seen("203.0.113.5") == "203.0.113.5"


def test_help_form_flood_is_refused():
    assert {client.post("/api/requests", json=HELP).status_code for _ in range(30)} == {201}
    refused = client.post("/api/requests", json=HELP)
    assert refused.status_code == 429 and "112" in refused.json()["detail"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count(HelpRequest.id))) == 30
