"""Offline integration test: pip install pgserver; python check_plans.py"""
import tempfile
from pathlib import Path
import pgserver
import billing as b
from accounts import login, db
server=pgserver.get_server(Path(tempfile.mkdtemp(dir="/tmp")))
url=server.get_uri()
u=login(url,"test_user","temporary1234",True)
b.setup(url)
assert b.finish(url,u) and b.finish(url,u) and not b.finish(url,u)
with db(url) as c:
    c.execute("insert into studio_bonus values (%s,123)",(u,))
    assert not c.execute("insert into studio_bonus values ('other',123) on conflict do nothing").rowcount
    c.execute("insert into studio_orders values (%s,'order1','pay1','test')",(u,))
assert b.finish(url,u) and not b.finish(url,u)
assert not b.activate(url,u,"order1","wrong")
assert b.activate(url,u,"order1","pay1")
assert not b.activate(url,u,"order1","pay1")
assert b.finish(url,u) and b.state(url,u)[0]==3
with db(url) as c:
    c.execute("update clipper_accounts set until_at=now()-interval '1 day'")
assert not b.finish(url,u)
print("Quota, bonus, activation, replay and expiry: OK")
from accounts import prepare, issue, restore, revoke, gift
prepare(url)
pw="temporary1234"
admin=login(url,"Owner1",pw,True)
try:
    login(url," OWNER1 ",pw,True)
    raise AssertionError("Duplicate login")
except ValueError:
    pass
token=issue(url,u)
assert restore(url,token)==u
revoke(url,token)
assert not restore(url,token)
with db(url) as c:
    c.execute("INSERT INTO studio_owners VALUES (%s)",(admin,))
for actor,password in [(u,pw),(admin,"incorrect_password")]:
    try:
        gift(url,actor,password,u,7,"forbidden")
        raise AssertionError("Unauthorized")
    except ValueError:
        pass
end=gift(url,admin,pw,u,7,"one")
assert (gift(url,admin,pw,u,30,"two")-end).days==30
print("Login, revoke, permissions, gift extension: OK")
