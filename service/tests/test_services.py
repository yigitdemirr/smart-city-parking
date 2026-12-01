"""Service + database tests (real PostgreSQL). Scenario ids refer to
docs/network-scenarios.md (NS-xx)."""
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.errors import ApiError
from app.services import admin, expiry, operations, reservations, search, users

from conftest import (FAC_FABRYCZNA, FAC_PIOTRKOWSKA, NEAR_CENTRE, connect, make_user, period, run,
                      space_id)


def hold(conn, user, label="C-01", p=None, op_id=None, minutes=10):
    start, end = p or period()
    sid = space_id(conn, label)
    body = {"spaceId": str(sid), "startTime": start.isoformat(), "endTime": end.isoformat()}
    oid = op_id or uuid.uuid4()
    action = reservations.hold_action(user_id=user["id"], operation_id=oid, space_id=sid,
                                      start=start, end=end, hold_minutes=minutes)
    return run(conn, user, "HOLD_SPACE", "/reservations", body, action, op_id=oid)


def pay(conn, user, reservation_id, outcome="SUCCESS", op_id=None):
    oid = op_id or uuid.uuid4()
    action = reservations.pay_action(user_id=user["id"], operation_id=oid, reservation_id=reservation_id,
                                     simulate_outcome=outcome, method="SIMULATED_CARD")
    return run(conn, user, "PAY_RESERVATION", f"/reservations/{reservation_id}/payment",
               {"method": "SIMULATED_CARD", "simulateOutcome": outcome}, action, op_id=oid)


def cancel(conn, user, reservation_id, op_id=None):
    action = reservations.cancel_action(user_id=user["id"], reservation_id=reservation_id)
    return run(conn, user, "CANCEL_RESERVATION", f"/reservations/{reservation_id}/cancel", None, action,
               op_id=op_id)


def expire_hold_now(conn, reservation_id):
    conn.execute("UPDATE reservations SET hold_expires_at = now() - interval '1 second' WHERE id = %s",
                 (reservation_id,))


# ------------------------------------------------------------------ users --

def test_register_and_login(conn):
    users.register(conn, "Ola@Example.com", "S3cure!pass", "Ola")
    assert users.authenticate(conn, "ola@example.com", "S3cure!pass")["role"] == "DRIVER"
    with pytest.raises(ApiError) as e:
        users.register(conn, "ola@example.COM", "another-pass", "Ola 2")       # NS-02
    assert e.value.status == 409 and e.value.code == "EMAIL_TAKEN"
    with pytest.raises(ApiError) as e:
        users.authenticate(conn, "ola@example.com", "wrong-pass")
    assert e.value.code == "INVALID_CREDENTIALS"


def test_seed_placeholder_hash_cannot_log_in_until_password_set(conn):
    with pytest.raises(ApiError):
        users.authenticate(conn, "driver@parking.local", "anything-123")
    assert users.set_password(conn, "driver@parking.local", "driver-pass-1")
    assert users.authenticate(conn, "driver@parking.local", "driver-pass-1")["display_name"] == "Demo Driver"


# ----------------------------------------------------------------- search --

def nearby(conn, accuracy=15.0, radius=1000, p=None):
    start, end = p or period()
    return search.nearby(conn, lat=NEAR_CENTRE[0], lon=NEAR_CENTRE[1],
                         observed_at=datetime.now(timezone.utc) - timedelta(seconds=30),
                         accuracy_m=accuracy, radius_m=radius, start=start, end=end, limit=10)


def test_nearby_sorted_by_haversine_distance_within_radius(conn):
    res = nearby(conn)
    names = [(r["name"], r["distanceM"]) for r in res["results"]]
    # Manufaktura (~1.4 km) is outside the 1000 m radius
    assert [n for n, _ in names] == ["Piotrkowska Centrum", "Łódź Fabryczna"]
    assert dict(names)["Łódź Fabryczna"] == 622
    assert res["query"]["distanceModel"] == "STRAIGHT_LINE_HAVERSINE"
    assert res["query"]["position"]["accuracyM"] == 15.0 and 25 <= res["query"]["positionAgeS"] <= 40
    fab = res["results"][1]
    assert fab["freeSpaces"] == 2 and fab["minPricePerHour"] == 3.5 and fab["withinAccuracy"] is False
    assert len(nearby(conn, radius=5000)["results"]) == 3


def test_uncertainty_circle_marks_facilities_about_here(conn):
    res = nearby(conn, accuracy=550)
    flags = {r["name"]: r["withinAccuracy"] for r in res["results"]}
    assert flags == {"Piotrkowska Centrum": True, "Łódź Fabryczna": False}


def test_fully_held_facility_disappears_from_search(conn):
    a, b = make_user(conn, "a@test.pl"), make_user(conn, "b@test.pl")
    p = period()
    hold(conn, a, "C-01", p)
    assert next(r for r in nearby(conn, p=p)["results"] if r["name"] == "Łódź Fabryczna")["freeSpaces"] == 1
    hold(conn, b, "C-02", p)
    assert "Łódź Fabryczna" not in [r["name"] for r in nearby(conn, p=p)["results"]]
    # but a later, non-overlapping period is free again
    later = (p[1], p[1] + timedelta(hours=1))
    assert "Łódź Fabryczna" in [r["name"] for r in nearby(conn, p=later)["results"]]


def test_facility_spaces_availability(conn):
    a = make_user(conn, "a@test.pl")
    p = period()
    hold(conn, a, "C-01", p)
    res = search.facility_spaces(conn, FAC_FABRYCZNA, *p)
    assert {s["label"]: s["available"] for s in res["spaces"]} == {"C-01": False, "C-02": True}
    assert res["generatedAt"].endswith("Z")
    with pytest.raises(ApiError) as e:
        search.facility_spaces(conn, uuid.uuid4(), *p)
    assert e.value.status == 404


# ------------------------------------------------------------------- hold --

def test_hold_creates_held_reservation_with_server_computed_amount(conn):
    a = make_user(conn, "a@test.pl")
    resp = hold(conn, a, "C-01")
    assert resp.http_status == 201 and not resp.replayed
    r = resp.body
    assert r["status"] == "HELD" and r["spaceLabel"] == "C-01" and r["facilityName"] == "Łódź Fabryczna"
    assert r["totalAmount"] == 7.0 and r["currency"] == "PLN"     # 3.50 PLN/h x 2 h
    held_for = datetime.fromisoformat(r["holdExpiresAt"].replace("Z", "+00:00")) - datetime.now(timezone.utc)
    assert timedelta(minutes=9) < held_for <= timedelta(minutes=10)


def test_retry_with_same_operation_id_is_replayed(conn):            # NS-12
    a = make_user(conn, "a@test.pl")
    oid = uuid.uuid4()
    p = period()
    first = hold(conn, a, "C-01", p, op_id=oid)
    second = hold(conn, a, "C-01", p, op_id=oid)
    assert second.replayed and second.http_status == 201 and second.body == first.body
    assert conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"] == 1


def test_lost_response_recovery_through_operation_status(conn):     # NS-10, NS-11
    a = make_user(conn, "a@test.pl")
    oid = uuid.uuid4()
    resp = hold(conn, a, "C-01", op_id=oid)                # the phone never receives this
    status = operations.get_operation(conn, a["id"], oid)
    assert status["outcome"] == "SUCCEEDED" and status["httpStatus"] == 201
    assert status["response"] == resp.body and status["resourceType"] == "RESERVATION"
    with pytest.raises(ApiError) as e:                      # request never arrived -> 404
        operations.get_operation(conn, a["id"], uuid.uuid4())
    assert e.value.status == 404 and e.value.details["executed"] is False


def test_operation_id_reused_for_other_request_or_by_other_user(conn):   # NS-14
    a, b = make_user(conn, "a@test.pl"), make_user(conn, "b@test.pl")
    oid = uuid.uuid4()
    hold(conn, a, "C-01", op_id=oid)
    with pytest.raises(ApiError) as e:
        hold(conn, a, "C-02", op_id=oid)
    assert e.value.status == 422 and e.value.code == "IDEMPOTENCY_KEY_REUSED"
    with pytest.raises(ApiError) as e:
        hold(conn, b, "C-01", op_id=oid)
    assert e.value.status == 404
    with pytest.raises(ApiError):
        operations.get_operation(conn, b["id"], oid)


def test_competing_hold_gets_space_unavailable_with_alternatives(conn):   # NS-13
    a, b = make_user(conn, "a@test.pl"), make_user(conn, "b@test.pl")
    start, end = period()
    hold(conn, a, "C-01", (start, end))
    oid = uuid.uuid4()
    lost = hold(conn, b, "C-01", (start + timedelta(hours=1), end + timedelta(hours=1)), op_id=oid)
    assert lost.http_status == 409 and lost.body["error"]["code"] == "SPACE_UNAVAILABLE"
    assert [x["label"] for x in lost.body["error"]["details"]["alternatives"]] == ["C-02"]
    # the rejection is stored: a retry gets the same answer, not a new attempt
    again = hold(conn, b, "C-01", (start + timedelta(hours=1), end + timedelta(hours=1)), op_id=oid)
    assert again.replayed and again.http_status == 409
    assert operations.get_operation(conn, b["id"], oid)["outcome"] == "REJECTED"


def test_half_open_periods_do_not_overlap(conn):
    a, b = make_user(conn, "a@test.pl"), make_user(conn, "b@test.pl")
    start, end = period()
    assert hold(conn, a, "C-01", (start, end)).http_status == 201
    assert hold(conn, b, "C-01", (end, end + timedelta(hours=2))).http_status == 201


def test_overdue_hold_is_expired_lazily_and_space_released(conn):
    a, b = make_user(conn, "a@test.pl"), make_user(conn, "b@test.pl")
    p = period()
    first = hold(conn, a, "C-01", p).body
    expire_hold_now(conn, first["reservationId"])
    assert hold(conn, b, "C-01", p).http_status == 201
    assert reservations.get_reservation(conn, a["id"], first["reservationId"])["status"] == "EXPIRED"


def test_invalid_period_is_rejected_and_recorded(conn):
    a = make_user(conn, "a@test.pl")
    start = datetime.now(timezone.utc) + timedelta(hours=1)
    resp = hold(conn, a, "C-01", (start, start + timedelta(hours=30)))
    assert resp.http_status == 422 and "endTime" in resp.body["error"]["details"]["fields"]


def test_hold_inactive_or_unknown_space(conn):
    a, adm = make_user(conn, "a@test.pl"), make_user(conn, "adm@test.pl", "ADMIN")
    sid = space_id(conn, "C-01")
    run(conn, adm, "ADMIN_UPSERT_SPACE", f"/admin/spaces/{sid}", {"isActive": False, "version": 1},
        admin.update_space_action(space_id=sid, version=1, price_per_hour=None, is_active=False), method="PATCH")
    assert hold(conn, a, "C-01").body["error"]["code"] == "SPACE_INACTIVE"


def test_parallel_holds_on_same_space_only_one_wins(conn):         # NS-13, isolation
    users_ = [make_user(conn, f"u{i}@test.pl") for i in range(5)]
    sid = space_id(conn, "C-01")
    start, end = period()
    statuses, barrier = [], threading.Barrier(len(users_))

    def worker(u):
        c = connect()
        try:
            oid = uuid.uuid4()
            barrier.wait()
            r = operations.execute(
                c, user_id=u["id"], operation_id=oid, operation_type="HOLD_SPACE", method="POST",
                path="/reservations", body={"spaceId": str(sid)},
                action=reservations.hold_action(user_id=u["id"], operation_id=oid, space_id=sid,
                                                start=start, end=end, hold_minutes=10))
            statuses.append(r.http_status)
        finally:
            c.close()

    threads = [threading.Thread(target=worker, args=(u,)) for u in users_]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(statuses) == [201, 409, 409, 409, 409]
    assert conn.execute("SELECT count(*) AS n FROM reservations WHERE status = 'HELD'").fetchone()["n"] == 1


def test_parallel_duplicates_of_one_operation_execute_once(conn):
    a = make_user(conn, "a@test.pl")
    sid = space_id(conn, "C-02")
    start, end = period()
    oid = uuid.uuid4()
    body = {"spaceId": str(sid), "startTime": start.isoformat(), "endTime": end.isoformat()}
    results, barrier = [], threading.Barrier(4)

    def worker():
        c = connect()
        try:
            barrier.wait()
            r = operations.execute(
                c, user_id=a["id"], operation_id=oid, operation_type="HOLD_SPACE", method="POST",
                path="/reservations", body=body,
                action=reservations.hold_action(user_id=a["id"], operation_id=oid, space_id=sid,
                                                start=start, end=end, hold_minutes=10))
            results.append((r.http_status, r.replayed))
        finally:
            c.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [(201, False), (201, True), (201, True), (201, True)]
    assert conn.execute("SELECT count(*) AS n FROM reservations").fetchone()["n"] == 1


# ---------------------------------------------------------------- payment --

def test_simulated_payment_confirms_reservation_once(conn):        # F7, NS-15
    a = make_user(conn, "a@test.pl")
    rid = hold(conn, a).body["reservationId"]
    oid = uuid.uuid4()
    paid = pay(conn, a, rid, op_id=oid)
    assert paid.http_status == 200 and paid.body["simulated"] is True and paid.body["amount"] == 7.0
    assert paid.body["reservation"]["status"] == "CONFIRMED"
    assert pay(conn, a, rid, op_id=oid).replayed                     # lost response -> retry
    second = pay(conn, a, rid)                                       # a NEW intent
    assert second.http_status == 409 and second.body["error"]["code"] == "ALREADY_PAID"
    n = conn.execute("SELECT count(*) AS n FROM payments WHERE status = 'SUCCEEDED'").fetchone()["n"]
    assert n == 1


def test_declined_payment_keeps_hold_then_new_attempt_succeeds(conn):   # NS-17
    a = make_user(conn, "a@test.pl")
    rid = hold(conn, a).body["reservationId"]
    declined = pay(conn, a, rid, "DECLINE")
    assert declined.http_status == 402 and declined.body["error"]["code"] == "PAYMENT_DECLINED"
    assert reservations.get_reservation(conn, a["id"], rid)["status"] == "HELD"
    assert pay(conn, a, rid).http_status == 200
    rows = conn.execute("SELECT status FROM payments ORDER BY created_at").fetchall()
    assert [r["status"] for r in rows] == ["DECLINED", "SUCCEEDED"]


def test_payment_after_hold_expiry_is_refused_by_server_clock(conn):   # NS-16
    a = make_user(conn, "a@test.pl")
    rid = hold(conn, a).body["reservationId"]
    expire_hold_now(conn, rid)
    resp = pay(conn, a, rid)
    assert resp.http_status == 409 and resp.body["error"]["code"] == "HOLD_EXPIRED"
    assert reservations.get_reservation(conn, a["id"], rid)["status"] == "EXPIRED"
    assert conn.execute("SELECT count(*) AS n FROM payments").fetchone()["n"] == 0


def test_cannot_pay_someone_elses_reservation(conn):
    a, b = make_user(conn, "a@test.pl"), make_user(conn, "b@test.pl")
    rid = hold(conn, a).body["reservationId"]
    assert pay(conn, b, rid).http_status == 404


# ----------------------------------------------------------------- cancel --

def test_cancel_and_retries(conn):                                  # F8, NS-19
    a = make_user(conn, "a@test.pl")
    rid = hold(conn, a).body["reservationId"]
    oid = uuid.uuid4()
    assert cancel(conn, a, rid, op_id=oid).body["status"] == "CANCELLED"
    assert cancel(conn, a, rid, op_id=oid).replayed
    again = cancel(conn, a, rid)
    assert again.http_status == 409 and again.body["error"]["code"] == "ALREADY_CANCELLED"


def test_cancel_confirmed_before_start_and_expired_hold(conn):      # NS-20
    a = make_user(conn, "a@test.pl")
    rid = hold(conn, a, "C-01").body["reservationId"]
    pay(conn, a, rid)
    assert cancel(conn, a, rid).body["status"] == "CANCELLED"
    rid2 = hold(conn, a, "C-02").body["reservationId"]
    expire_hold_now(conn, rid2)
    resp = cancel(conn, a, rid2)
    assert resp.http_status == 409 and resp.body["error"]["details"]["status"] == "EXPIRED"


# ------------------------------------------------------------ history/job --

def test_history_is_per_user_newest_first(conn):
    a, b = make_user(conn, "a@test.pl"), make_user(conn, "b@test.pl")
    first = hold(conn, a, "C-01").body["reservationId"]
    second = hold(conn, a, "C-02").body["reservationId"]
    hold(conn, b, "B-01")
    page = reservations.list_reservations(conn, a["id"], None, 1)
    assert [i["reservationId"] for i in page["items"]] == [second, first] and page["total"] == 2
    assert reservations.list_reservations(conn, a["id"], "CONFIRMED", 1)["total"] == 0
    with pytest.raises(ApiError):
        reservations.get_reservation(conn, b["id"], first)


def test_expiry_job(conn):                                           # F12, NS-23
    a = make_user(conn, "a@test.pl")
    held = hold(conn, a, "C-01").body["reservationId"]
    confirmed = hold(conn, a, "C-02").body["reservationId"]
    pay(conn, a, confirmed)
    expire_hold_now(conn, held)
    conn.execute("UPDATE reservations SET start_time = now() - interval '3 hours', "
                 "end_time = now() - interval '1 hour' WHERE id = %s", (confirmed,))
    assert expiry.run_once(conn) == {"expired": 1, "completed": 1}
    assert expiry.run_once(conn) == {"expired": 0, "completed": 0}


# ------------------------------------------------------------------ admin --

def test_admin_create_facility_space_and_optimistic_locking(conn):  # F11, NS-24, NS-25
    adm = make_user(conn, "adm@test.pl", "ADMIN")
    oid = uuid.uuid4()
    body = {"name": "Manufaktura P2", "address": "ul. Ogrodowa 17", "latitude": "51.7790", "longitude": "19.4500"}
    fac = run(conn, adm, "ADMIN_CREATE_FACILITY", "/admin/facilities", body,
              admin.create_facility_action(name=body["name"], address=body["address"],
                                           latitude=body["latitude"], longitude=body["longitude"]), op_id=oid)
    assert fac.http_status == 201
    fid = fac.body["facilityId"]
    sp_body = {"label": "D-01", "spaceType": "EV", "pricePerHour": "6.00"}
    sp_op = uuid.uuid4()
    action = admin.create_space_action(facility_id=fid, label="D-01", space_type="EV", price_per_hour="6.00")
    sp = run(conn, adm, "ADMIN_UPSERT_SPACE", f"/admin/facilities/{fid}/spaces", sp_body, action, op_id=sp_op)
    assert sp.http_status == 201 and sp.body["version"] == 1
    assert run(conn, adm, "ADMIN_UPSERT_SPACE", f"/admin/facilities/{fid}/spaces", sp_body, action,
               op_id=sp_op).replayed                                  # NS-25: no duplicate
    dup = run(conn, adm, "ADMIN_UPSERT_SPACE", f"/admin/facilities/{fid}/spaces", sp_body, action)
    assert dup.http_status == 409 and dup.body["error"]["code"] == "LABEL_TAKEN"

    sid = sp.body["spaceId"]
    upd = lambda version, price: run(  # noqa: E731
        conn, adm, "ADMIN_UPSERT_SPACE", f"/admin/spaces/{sid}", {"pricePerHour": price, "version": version},
        admin.update_space_action(space_id=sid, version=version, price_per_hour=price, is_active=None),
        method="PATCH")
    assert upd(1, "6.50").body["version"] == 2
    stale = upd(1, "7.00")                                            # second admin with old version
    assert stale.http_status == 409 and stale.body["error"]["code"] == "VERSION_CONFLICT"
    assert stale.body["error"]["details"]["currentVersion"] == 2
    listing = admin.list_facilities(conn)
    assert any(f["name"] == "Manufaktura P2" and f["spaces"][0]["pricePerHour"] == 6.5 for f in listing)


def test_deactivated_space_not_offered(conn):
    adm = make_user(conn, "adm@test.pl", "ADMIN")
    for label in ("B-01", "B-02"):
        sid = space_id(conn, label)
        run(conn, adm, "ADMIN_UPSERT_SPACE", f"/admin/spaces/{sid}", {"isActive": False, "version": 1},
            admin.update_space_action(space_id=sid, version=1, price_per_hour=None, is_active=False),
            method="PATCH")
    assert "Piotrkowska Centrum" not in [r["name"] for r in nearby(conn)["results"]]
    assert search.facility_spaces(conn, FAC_PIOTRKOWSKA, *period())["spaces"] == []
