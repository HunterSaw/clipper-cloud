import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time
import pytest
import pgserver
from accounts import db, prepare, ph, login, issue, restore, revoke, gift
from access import require_access
from tgcheck import prepare_tg, confirm, send
import tgcheck
import billing
import admin
import jobs


@pytest.fixture
def database():
    server = pgserver.get_server(Path(tempfile.mkdtemp(prefix="clipper-test-")))
    uri = server.get_uri()
    url = uri + ("&" if "?" in uri else "?") + "sslmode=disable"
    prepare(url)
    billing.setup(url)
    prepare_tg(url)
    admin.prepare_admin(url)
    jobs.prepare_jobs(url)
    for name in ("member", "unlinked", "owner"):
        with db(url) as c:
            c.execute("INSERT INTO clipper_accounts(username,passhash) VALUES (%s,%s)", (name, ph.hash("password1234")))
    with db(url) as c:
        c.execute("INSERT INTO tg_verified(username,uid) VALUES ('member',123),('owner',456)")
        c.execute("INSERT INTO studio_owners VALUES ('owner')")
    yield url


def test_gate_everywhere(database):
    url = database
    assert login(url, "unlinked", "password1234", False) == "unlinked"
    for operation in (lambda: require_access(url, "unlinked"), lambda: issue(url, "unlinked"),
                      lambda: billing.state(url, "unlinked"), lambda: billing.finish(url, "unlinked"),
                      lambda: billing.activate(url, "unlinked", "o", "p"),
                      lambda: jobs.history(url, "unlinked"), lambda: admin.report(url, "member", "stats"),
                      lambda: login(url, "bypass", "password1234", True)):
        with pytest.raises(ValueError):
            operation()


def test_quota_concurrency_and_payment(database):
    url = database
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: billing.finish(url, "member"), range(6)))
    assert sum(bool(r) for r in results) == 2
    with db(url) as c:
        c.execute("INSERT INTO studio_bonus VALUES ('member',123)")
        c.execute("INSERT INTO studio_orders(uname,oid,pid,link) VALUES ('member','order1','pay1',NULL)")
    assert billing.finish(url, "member")
    assert not billing.finish(url, "member")
    assert not billing.activate(url, "member", "order1", "wrong")
    assert billing.activate(url, "member", "order1", "pay1")
    assert not billing.activate(url, "member", "order1", "pay1")
    assert billing.finish(url, "member") and billing.state(url, "member")[0] == 3
    with db(url) as c:
        c.execute("UPDATE clipper_accounts SET until_at=now()-interval '1 day' WHERE username='member'")
    assert not billing.finish(url, "member")


def test_moderation_and_sessions(database):
    url = database
    token = issue(url, "member")
    assert restore(url, token) == "member"
    with pytest.raises(ValueError):
        admin.moderate(url, "member", "password1234", "owner", "block", 0, "reason text", "bad")
    with pytest.raises(ValueError):
        admin.moderate(url, "owner", "wrongpassword", "member", "block", 0, "reason text", "bad2")
    admin.moderate(url, "owner", "password1234", "member", "block", 0, "test blocking", "block1")
    assert restore(url, token) is None
    with pytest.raises(ValueError):
        billing.finish(url, "member")
    with pytest.raises(ValueError):
        login(url, "member", "password1234", False)
    admin.moderate(url, "owner", "password1234", "member", "unblock", 0, "test unblock", "block2")
    admin.moderate(url, "owner", "password1234", "member", "add_clips", 10, "test bonus", "bonus1")
    with pytest.raises(ValueError):
        admin.moderate(url, "owner", "password1234", "member", "add_clips", 10, "test bonus", "bonus1")
    assert billing.state(url, "member")[4] == 10
    assert len(admin.report(url, "owner", "audit")) == 3
    token = issue(url, "member")
    revoke(url, token)
    assert not restore(url, token)


def test_gifts_and_history(database):
    url = database
    end = gift(url, "owner", "password1234", "member", 7, "gift1")
    assert (gift(url, "owner", "password1234", "member", 30, "gift2") - end).days == 30
    jobs.begin(url, "member", "job1", "video.mp4", 2)
    jobs.complete(url, "member", "job1", [{"start": 0, "end": 30}], "partial")
    assert jobs.history(url, "member")[0]["ready"] == 1
    assert not jobs.history(url, "owner")
    assert admin.report(url, "owner", "stats")["clips"] == 1
    for kind in ("users", "orders", "payments", "jobs", "activity", "audit"):
        assert isinstance(admin.report(url, "owner", kind), list)


def pending(uid=789, code="123456"):
    return {"uid": uid, "hashed": ph.hash(code), "expires": time.time()+600, "left": 5}


def test_telegram_registration(database):
    url = database
    state = pending()
    with pytest.raises(ValueError, match="неверный"):
        confirm(url, state, "000000", "newmember", "password1234")
    assert state["left"] == 4
    assert confirm(url, state, "123456", "newmember", "password1234") == "newmember"
    assert require_access(url, "newmember") == 789
    with pytest.raises(ValueError):
        confirm(url, state, "123456", "another", "password1234")
    with pytest.raises(ValueError):
        confirm(url, pending(uid=789), "123456", "duplicate", "password1234")
    with db(url) as c:
        assert not c.execute("SELECT 1 FROM clipper_accounts WHERE username='duplicate'").fetchone()


def test_shared_telegram_inbox(database, monkeypatch):
    token1, token2 = "a"*32, "b"*32
    updates = [{"update_id": i, "message": {"text": "/start "+token, "date": int(time.time()), "chat": {"type": "private", "id": uid}, "from": {"id": uid}}} for i, token, uid in [(1, token1, 800), (2, token2, 801)]]
    def fake_call(settings, method, **params):
        if method == "getUpdates":
            return [u for u in updates if u["update_id"] >= params["offset"]]
        return {}
    monkeypatch.setattr(tgcheck, "call", fake_call)
    assert send(database, token1, {})["uid"] == 800
    assert send(database, token2, {})["uid"] == 801
    with pytest.raises(ValueError, match="минут"):
        send(database, token1, {})


def test_login_rate_limit(database):
    for _ in range(10):
        with pytest.raises(ValueError, match="Проверь"):
            login(database,"member","wrong-password",False)
    with pytest.raises(ValueError, match="много попыток"):
        login(database,"member","password1234",False)


def test_telegram_expiry_and_attempts(database):
    expired=pending()
    expired["expires"]=time.time()-1
    with pytest.raises(ValueError,match="новый код"):
        confirm(database,expired,"123456","newmember","password1234")
    state=pending()
    for _ in range(5):
        with pytest.raises(ValueError,match="неверный"):
            confirm(database,state,"000000","newmember","password1234")
    with pytest.raises(ValueError,match="новый код"):
        confirm(database,state,"123456","newmember","password1234")
