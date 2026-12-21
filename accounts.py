import re
import hashlib
import secrets
import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

ph = PasswordHasher()
def db(url):
    # Explicit sslmode in the DSN is honoured (e.g. a local test database).
    from psycopg.conninfo import conninfo_to_dict
    options = conninfo_to_dict(url)
    return psycopg.connect(url,connect_timeout=10,sslmode=options.get("sslmode", "require"))

def login(url,name,password,new):
    if new:
        raise ValueError("Регистрация доступна только после подтверждения Telegram.")
    name=name.lower().strip()
    if not re.fullmatch("[a-z0-9_]{3,32}",name) or not 10<=len(password)<=128:
        raise ValueError("Логин: 3–32 латинские буквы, цифры или _. Пароль: 10–128 символов.")
    # Commit the attempt even on a bad password; session resets must not bypass it.
    with db(url) as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",("auth:"+name,))
        c.execute("DELETE FROM studio_auth_attempts WHERE attempted_at<now()-interval '1 day'")
        attempts=c.execute("SELECT count(*) FROM studio_auth_attempts WHERE uname=%s AND attempted_at>now()-interval '10 minutes'",(name,)).fetchone()[0]
        if attempts>=10:
            raise ValueError("Слишком много попыток входа. Повторите через 10 минут.")
        c.execute("INSERT INTO studio_auth_attempts(uname) VALUES (%s)",(name,))
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS clipper_accounts(
            username text primary key, passhash text not null, used int not null default 0,
            until_at timestamptz, subscribed boolean not null default false)""")
        if new:
            if not c.execute("INSERT INTO clipper_accounts(username,passhash) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                             (name,ph.hash(password))).rowcount:
                raise ValueError("Логин занят.")
        else:
            row=c.execute("SELECT passhash,blocked FROM clipper_accounts WHERE username=%s",(name,)).fetchone()
            try:
                if not row or row[1]:
                    raise VerifyMismatchError()
                ph.verify(row[0],password)
            except VerifyMismatchError:
                raise ValueError("Проверь логин и пароль.") from None
        c.execute("DELETE FROM studio_auth_attempts WHERE uname=%s",(name,))
    return name

def prepare(url):
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS clipper_accounts(
            username text primary key, passhash text not null, used int not null default 0,
            until_at timestamptz, subscribed boolean not null default false)""")
        c.execute("ALTER TABLE clipper_accounts ADD COLUMN IF NOT EXISTS blocked boolean NOT NULL DEFAULT false")
        c.execute("ALTER TABLE clipper_accounts ADD COLUMN IF NOT EXISTS extra_clips integer NOT NULL DEFAULT 0")
        c.execute("ALTER TABLE clipper_accounts ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now()")
        c.execute("CREATE TABLE IF NOT EXISTS studio_auth_attempts(uname text NOT NULL, attempted_at timestamptz NOT NULL DEFAULT now())")
        c.execute("CREATE INDEX IF NOT EXISTS studio_auth_attempts_user_time ON studio_auth_attempts(uname,attempted_at)")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_sessions(
            digest text primary key, uname text not null, expires timestamptz not null)""")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_owners(uname text primary key)""")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_gifts(
            id text primary key, owner_name text, recipient text, days int,
            granted_at timestamptz default now())""")

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def issue(url,name):
    from access import require_access
    require_access(url,name)
    token=secrets.token_urlsafe(32)
    with db(url) as c:
        c.execute("DELETE FROM studio_sessions WHERE expires<=now()")
        c.execute("INSERT INTO studio_sessions VALUES (%s,%s,now()+interval '30 days')",
                  (digest(token),name))
    return token


def renew(url,token):
    """Sliding lifetime without rotating a token shared by several open tabs."""
    if not restore(url,token):
        return False
    with db(url) as c:
        return bool(c.execute("UPDATE studio_sessions SET expires=now()+interval '30 days' WHERE digest=%s AND expires<now()+interval '7 days' RETURNING digest",(digest(token),)).fetchone())

def restore(url,token):
    if not isinstance(token,str) or not re.fullmatch("[a-zA-Z0-9_-]{43}",token):
        return None
    with db(url) as c:
        row=c.execute("""SELECT s.uname FROM studio_sessions s
            JOIN clipper_accounts a ON a.username=s.uname
            JOIN tg_verified t ON t.username=s.uname
            WHERE digest=%s AND expires>now() AND NOT a.blocked""",
                      (digest(token),)).fetchone()
        return row[0] if row else None

def revoke(url,token):
    if token:
        with db(url) as c:
            c.execute("DELETE FROM studio_sessions WHERE digest=%s",(digest(token),))

def owner(url,name):
    with db(url) as c:
        return bool(c.execute("""SELECT 1 FROM studio_owners o
            JOIN clipper_accounts a ON a.username=o.uname
            JOIN tg_verified t ON t.username=o.uname WHERE o.uname=%s AND NOT a.blocked""",(name,)).fetchone())

def gift(url,name,password,target,days,request_id):
    if days not in (1,7,30,90,365) or not owner(url,name):
        raise ValueError("Нет доступа или неверный срок.")
    login(url,name,password,False)
    target=target.strip().lower()
    with db(url) as c:
        from access import check_access
        check_access(c,name,admin=True)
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
