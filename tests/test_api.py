import io
import sqlite3
import time
from datetime import date, datetime, timedelta

import httpx
import pytest
from conftest import PASSWORD, photo
from openpyxl import load_workbook

from attendance.cli import main as cli
from attendance.config import Config
from attendance.legacy import import_legacy
from attendance.notify import NotifyError, Telegram
from attendance.vision.idcard import BADGE_PREFIX

TODAY = date.today().isoformat()


def settings(client, **changes):
    prefs = client.get("/api/settings").json()["preferences"]
    return client.put("/api/settings", json={**prefs, **changes})


@pytest.fixture
def door(client):
    camera = client.post("/api/kiosk/cameras").json()["camera"]

    def _show(*args, frames=1, **kwargs):
        for _ in range(frames):
            answer = client.post(
                f"/api/kiosk/cameras/{camera}/frame", content=photo(*args, **kwargs)
            )
            assert answer.status_code == 200, answer.text
        return answer.json()

    return _show


# Signing in


def test_everything_private_needs_signing_in(anonymous):
    schema = anonymous.get("/api/openapi.json").json()
    open_paths = {"/api/auth/state", "/api/auth/setup", "/api/auth/sign-in"}
    checked = 0
    for path, methods in schema["paths"].items():
        if path in open_paths:
            continue
        for method in methods:
            url = path.replace("{day}", TODAY).replace("{kind}", "csv")
            url = url.replace("{name}", "x.jpg").replace("{key}", "k")
            for name in ("person_id", "face_id", "alert_id"):
                url = url.replace("{" + name + "}", "1")
            answer = anonymous.request(method, url)
            assert answer.status_code == 401, (method, url, answer.text)
            checked += 1
    assert checked > 25


def test_setup_happens_once(client):
    again = {"username": "intruder", "password": "long enough"}
    assert client.post("/api/auth/setup", json=again).status_code == 409


def test_old_default_password_is_too_short(anonymous):
    answer = anonymous.post("/api/auth/setup", json={"username": "admin", "password": "123"})
    assert answer.status_code == 422


def test_guessing_is_slowed_down(client):
    guess = {"username": "admin", "password": "wrong"}
    codes = [client.post("/api/auth/sign-in", json=guess).status_code for _ in range(9)]
    assert codes == [400] * 8 + [429]


def test_kiosk_lock_limits_the_browser(client):
    client.post("/api/auth/lock")
    assert client.get("/api/people").status_code == 403
    assert client.post("/api/auth/sign-out").status_code == 403
    assert client.post("/api/kiosk/cameras").status_code == 201
    assert client.post("/api/auth/unlock", json={"password": "nope"}).status_code == 400
    assert client.post("/api/auth/unlock", json={"password": PASSWORD}).status_code == 200
    assert client.get("/api/people").status_code == 200


def test_changing_the_password_signs_out_other_browsers(client, services):
    other = dict(client.cookies)
    client.post("/api/auth/sign-in", json={"username": "admin", "password": PASSWORD})
    body = {"current": PASSWORD, "new": "another password"}
    assert client.post("/api/auth/password", json=body).status_code == 200
    assert client.get("/api/people").status_code == 200
    client.cookies.clear()
    assert client.get("/api/people", cookies=other).status_code == 401


def test_other_websites_cannot_send_changes(client):
    answer = client.post("/api/people", json={"name": "X"}, headers={"Origin": "https://evil.test"})
    assert answer.status_code == 403


# People


def test_people_can_be_added_edited_and_removed(client, add):
    asha = add("Asha", department="Office")
    assert asha["code"] == "1001"
    assert client.post("/api/people", json={"name": "Ben", "code": "1001"}).status_code == 409
    body = {"name": "Asha K", "code": "A-1", "starts_on": TODAY, "active": False}
    assert client.put(f"/api/people/{asha['id']}", json=body).json()["active"] is False
    assert client.delete(f"/api/people/{asha['id']}").status_code == 204
    assert client.get(f"/api/people/{asha['id']}").status_code == 404


def test_csv_import(client, add):
    add("Asha", code="7")
    csv = "Name,Code,Department\nBen,7,Office\nCara,,Library\n,,\nDev,12,\n"
    answer = client.post("/api/people/import", content=csv.encode("utf-8-sig")).json()
    assert answer == {"added": 2, "skipped": ["Row 2: ID 7 is already in use"]}
    codes = {p["name"]: p["code"] for p in client.get("/api/people").json()}
    assert codes["Dev"] == "12" and codes["Cara"] not in ("7", "12")
    assert client.post("/api/people/import", content=b"a,b\n1,2").status_code == 422


def test_enrolment_checks_the_picture(client, add):
    asha = add("Asha", who=1)
    url = f"/api/people/{asha['id']}/faces"
    assert "No face" in client.post(url, content=photo(None)).json()["detail"]
    assert "not an image" in client.post(url, content=b"hello").json()["detail"]
    assert "straight" in client.post(url + "?pose=front", content=photo(1, 0.4)).json()["detail"]
    assert client.post(url + "?pose=left", content=photo(1, -0.3)).status_code == 422
    assert client.post(url + "?pose=left", content=photo(1, 0.3)).status_code == 201


def test_same_face_cannot_be_enrolled_twice_by_accident(client, add):
    add("Asha", who=1)
    ben = add("Ben")
    answer = client.post(f"/api/people/{ben['id']}/faces", content=photo(1))
    assert answer.status_code == 409 and "Asha" in answer.json()["detail"]
    url = f"/api/people/{ben['id']}/faces?allow_similar=true"
    assert client.post(url, content=photo(1)).status_code == 201


def test_deleting_a_person_erases_their_pictures(client, add, services, door):
    asha = add("Asha", who=1)
    settings(client, liveness=False)
    assert door(1, frames=3)["result"]["action"] == "in"
    assert len(list(services.config.data_dir.rglob("*.jpg"))) == 2
    client.delete(f"/api/people/{asha['id']}")
    assert not list(services.config.data_dir.rglob("*.jpg"))
    assert len(services.gallery) == 0


# The door


def test_checking_in_at_the_door(client, add, door):
    add("Asha", who=1)
    view = door(1, frames=3)
    assert view["step"] == "liveness" and view["name"] == "Asha"
    view = door(1, 0.4 if view["turn"] == "left" else -0.4, frames=3)
    assert view["step"] == "done" and view["result"]["action"] == "in"
    (row,) = client.get("/api/today").json()["people"]
    assert row["status"] in ("present", "late") and row["check_in"]
    assert client.get(row["snapshot"]).headers["content-type"] == "image/jpeg"


def test_deactivated_person_is_a_stranger(client, add, door):
    asha = add("Asha", who=1)
    body = {"name": "Asha", "code": asha["code"], "starts_on": TODAY, "active": False}
    client.put(f"/api/people/{asha['id']}", json=body)
    assert door(1, frames=10)["step"] == "unknown"
    alerts = client.get("/api/alerts").json()
    assert alerts["open"] == 1 and alerts["alerts"][0]["kind"] == "unknown_face"
    client.post(f"/api/alerts/{alerts['alerts'][0]['id']}/review")
    assert client.get("/api/alerts").json()["open"] == 0


def test_printed_badge_is_read_and_must_match(client, add, services, door):
    settings(client, liveness=False, id_check="badge")
    asha, ben = add("Asha", who=1), add("Ben", who=3)
    with services.session() as db:
        from attendance.db import Person

        token = {p: db.get(Person, p).badge_token for p in (asha["id"], ben["id"])}
    assert client.get(f"/api/people/{asha['id']}/badge.svg").text.startswith("<svg")
    assert door(1, frames=3)["step"] == "id"
    view = door(1, badge=BADGE_PREFIX + token[ben["id"]])
    assert view["problem"] == "wrong_badge"
    assert door(3, frames=1)["step"] == "failed"  # the result stays up briefly
    time.sleep(3.6)
    assert door(3, frames=3)["step"] == "id"
    assert door(3, badge="https://example.com")["step"] == "id"
    assert door(3, badge=BADGE_PREFIX + token[ben["id"]])["result"]["action"] == "in"


def test_replaced_badge_stops_working(client, add):
    asha = add("Asha")
    before = client.get(f"/api/people/{asha['id']}/badge.svg").text
    client.post(f"/api/people/{asha['id']}/badge")
    assert client.get(f"/api/people/{asha['id']}/badge.svg").text != before


def test_id_model_setting_needs_a_model(client):
    answer = settings(client, id_check="model")
    assert answer.status_code == 422 and "No model file" in answer.json()["detail"]


def test_bad_frames_do_not_break_the_door(client):
    camera = client.post("/api/kiosk/cameras").json()["camera"]
    url = f"/api/kiosk/cameras/{camera}/frame"
    assert client.post(url, content=b"").status_code == 422
    assert client.post(url, content=b"junk").status_code == 422
    assert client.post("/api/kiosk/cameras/none/frame", content=photo()).status_code == 410


# Corrections and reports


def test_correcting_a_day(client, add):
    asha = add("Asha", starts_on="2026-03-02")
    url = f"/api/people/{asha['id']}/days/2026-03-02"
    body = {"status": "auto", "check_in": "09:30", "check_out": "17:00", "note": "Forgot"}
    assert client.put(url, json=body).json()["status"] == "late"
    assert client.put(url, json={**body, "check_out": "08:00"}).status_code == 422
    assert client.put(url, json={"status": "auto"}).status_code == 422
    cell = client.get("/api/register?month=2026-03").json()["people"][0]["days"][1]
    assert (cell["status"], cell["note"], cell["source"]) == ("late", "Forgot", "manual")
    client.delete(url)
    cell = client.get("/api/register?month=2026-03").json()["people"][0]["days"][1]
    assert cell["status"] == "absent"
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    ahead = f"/api/people/{asha['id']}/days/{tomorrow}"
    assert client.put(ahead, json={"status": "present"}).status_code == 422
    assert client.put(ahead, json={"status": "excused"}).status_code == 200


@pytest.fixture
def march(client, add):
    """Asha is on time, late, excused, then absent. Ben joins on the Thursday."""
    asha = add("Asha", starts_on="2026-03-02", department="Office")
    add("=Ben", starts_on="2026-03-05")
    for day, body in {
        "02": {"status": "auto", "check_in": "08:55", "check_out": "17:25"},
        "03": {"status": "auto", "check_in": "09:40"},
        "04": {"status": "excused"},
    }.items():
        client.put(f"/api/people/{asha['id']}/days/2026-03-{day}", json=body)
    return "start=2026-03-02&end=2026-03-05"


def test_report_adds_up(client, march):
    report = client.get(f"/api/reports?{march}").json()
    ben, asha = report["people"]
    counts = [asha[k] for k in ("present", "late", "excused", "absent")]
    assert counts == [1, 1, 1, 1] and asha["hours"] == 8.5
    assert ben["absent"] == 1
    assert report["totals"]["rate"] == 0.5
    assert [d["absent"] for d in report["days"]] == [0, 0, 0, 2]
    assert report["arrivals"] == [{"minute": 525, "count": 1}, {"minute": 570, "count": 1}]
    early = client.get("/api/reports?start=2026-02-23&end=2026-03-05").json()
    assert early["days"] == report["days"]
    only = client.get(f"/api/reports?{march}&department=Office").json()["people"]
    assert [p["name"] for p in only] == ["Asha"]
    client.post("/api/holidays", json={"day": "2026-03-05", "name": "Closed"})
    assert client.get(f"/api/reports?{march}").json()["totals"]["absent"] == 0


def test_exports_open_and_are_safe(client, march):
    text = client.get(f"/api/reports/export.csv?{march}").content.decode("utf-8-sig")
    assert "2026-03-02,1001,Asha,Office,Present,08:55:00,17:25:00,8.5," in text
    assert "'=Ben" in text and ",=Ben" not in text
    book = load_workbook(io.BytesIO(client.get(f"/api/reports/export.xlsx?{march}").content))
    summary = {row[1]: row for row in book["Summary"].iter_rows(min_row=2, values_only=True)}
    assert summary["Asha"][3:7] == (1, 1, 1, 1)
    assert book["Day by day"].max_row == 6


def test_report_range_is_checked(client):
    assert client.get("/api/reports?start=2026-03-05&end=2026-03-01").status_code == 422
    assert client.get("/api/reports?start=2020-01-01&end=2026-03-01").status_code == 422
    assert client.get("/api/register?month=2026-13").status_code == 422


def test_images_stay_inside_their_folder(client, services):
    (services.config.data_dir / "secret.jpg").write_bytes(b"x")
    for name in ("../secret.jpg", "%2e%2e/secret.jpg", "..%2fsecret.jpg"):
        assert client.get(f"/api/images/faces/{name}").status_code == 404


# Telegram


def telegram(tmp_path, handler):
    config = Config(
        _env_file=None, data_dir=tmp_path, telegram_token="SECRET", telegram_chat_id="5"
    )
    return Telegram(config, httpx.Client(transport=httpx.MockTransport(handler)))


def test_telegram_errors_never_show_the_token(tmp_path, caplog):
    def refuse(request):
        return httpx.Response(401, json={"ok": False, "description": "Unauthorized"})

    def drop(request):
        raise httpx.ConnectError(f"no route to {request.url}")

    for handler in (refuse, drop):
        bot = telegram(tmp_path, handler)
        with pytest.raises(NotifyError) as error:
            bot.send("hello", b"jpeg")
        assert "SECRET" not in str(error.value) + caplog.text


def test_daily_summary_goes_out_once(client, add, services, tmp_path):
    seen = []
    services.telegram = telegram(
        tmp_path, lambda r: seen.append(r.content.decode()) or httpx.Response(200, json={})
    )
    add("Asha", starts_on="2026-03-02")
    settings(client, notify_summary=True)
    from attendance import preferences

    with services.session() as db:
        prefs = preferences.load(db)
        assert not services.send_summary(db, prefs, datetime(2026, 3, 2, 16, 0))
        assert services.send_summary(db, prefs, datetime(2026, 3, 2, 17, 0))
        assert not services.send_summary(db, prefs, datetime(2026, 3, 2, 17, 1))
        assert not services.send_summary(db, prefs, datetime(2026, 3, 7, 18, 0))  # Saturday
    services.telegram._pool.shutdown(wait=True)
    assert len(seen) == 1 and "Asha" in seen[0]


# Version 1


def test_legacy_import(services, tmp_path):
    old = tmp_path / "face-reco.db"
    con = sqlite3.connect(old)
    con.execute("CREATE TABLE attendance(attendanceid INTEGER,name TEXT,attendancedate TEXT)")
    rows = [(1, "Asha", "2025-02-03"), (2, "Ben", "2025-02-03"), (3, "Asha", "2025-02-04"),
            (4, "Asha", "2025-02-04"), (5, "Ben", "bad")]  # fmt: skip
    con.executemany("INSERT INTO attendance VALUES(?,?,?)", rows)
    con.commit()
    con.close()
    (tmp_path / "datasets" / "Cara").mkdir(parents=True)
    with services.session() as db:
        first = import_legacy(db, old, tmp_path / "datasets")
        again = import_legacy(db, old, tmp_path / "datasets")
    assert (first.people, first.records, first.skipped) == (3, 3, 2)
    assert (again.people, again.records) == (0, 0)


def test_reset_password(client, services, monkeypatch):
    monkeypatch.setenv("ATTENDANCE_DATA_DIR", str(services.config.data_dir))
    monkeypatch.setattr("getpass.getpass", lambda _: "brand new password")
    cli(["reset-password"])
    body = {"username": "admin", "password": "brand new password"}
    assert client.post("/api/auth/sign-in", json=body).status_code == 200
