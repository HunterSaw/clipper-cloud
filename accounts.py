import re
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
