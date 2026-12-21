import re
import hashlib
import secrets
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

ph = PasswordHasher()
def db(url):
    return psycopg.connect(url,connect_timeout=10,sslmode="require")

def login(url,name,password,new):
    name=name.lower().strip()
    if not re.fullmatch("[a-z0-9_]{3,32}",name) or not 10<=len(password)<=128:
        raise ValueError("Логин: 3–32 латинские буквы, цифры или _. Пароль: 10–128 символов.")
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS clipper_accounts(
            username text primary key, passhash text not null, used int not null default 0,
            until_at timestamptz, subscribed boolean not null default false)""")
        if new:
            if not c.execute("INSERT INTO clipper_accounts(username,passhash) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                             (name,ph.hash(password))).rowcount:
                raise ValueError("Логин занят.")
        else:
            row=c.execute("SELECT passhash FROM clipper_accounts WHERE username=%s",(name,)).fetchone()
            try:
                if not row:
                    raise VerifyMismatchError()
                ph.verify(row[0],password)
            except VerifyMismatchError:
                raise ValueError("Проверь логин и пароль.") from None
    return name

def prepare(url):
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS studio_sessions(
            digest text primary key, uname text not null, expires timestamptz not null)""")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_owners(uname text primary key)""")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_gifts(
            id text primary key, owner_name text, recipient text, days int,
            granted_at timestamptz default now())""")

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def issue(url,name):
    token=secrets.token_urlsafe(32)
    with db(url) as c:
        c.execute("DELETE FROM studio_sessions WHERE expires<=now()")
        c.execute("INSERT INTO studio_sessions VALUES (%s,%s,now()+interval '30 days')",
                  (digest(token),name))
    return token

def restore(url,token):
    if not token or not re.fullmatch("[a-zA-Z0-9_-]{43}",token):
        return None
    with db(url) as c:
        row=c.execute("SELECT uname FROM studio_sessions WHERE digest=%s AND expires>now()",
                      (digest(token),)).fetchone()
        return row[0] if row else None

def revoke(url,token):
    if token:
        with db(url) as c:
            c.execute("DELETE FROM studio_sessions WHERE digest=%s",(digest(token),))

def owner(url,name):
    with db(url) as c:
        return bool(c.execute("SELECT 1 FROM studio_owners WHERE uname=%s",(name,)).fetchone())

def gift(url,name,password,target,days,request_id):
    if days not in (1,7,30,90,365) or not owner(url,name):
        raise ValueError("Нет доступа или неверный срок.")
    login(url,name,password,False)
    target=target.strip().lower()
    with db(url) as c:
        if not c.execute("SELECT 1 FROM studio_owners WHERE uname=%s FOR UPDATE",(name,)).fetchone():
            raise ValueError("Нет доступа.")
        if not c.execute("""INSERT INTO studio_gifts(id,owner_name,recipient,days)
                VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (request_id,name,target,days)).rowcount:
            raise ValueError("Этот подарок уже выдан.")
        row=c.execute("""UPDATE clipper_accounts SET until_at=greatest(now(),until_at)
                +make_interval(days => %s) WHERE username=%s RETURNING until_at""",
                (days,target)).fetchone()
        if not row:
            raise ValueError("Такого логина нет. Сначала пользователь должен зарегистрироваться.")
        return row[0]
