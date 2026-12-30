import re
import secrets
import time
import requests
from accounts import db, ph
from argon2.exceptions import VerifyMismatchError

def prepare_tg(url):
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS clipper_accounts(
            username text primary key, passhash text not null, used int not null default 0,
            until_at timestamptz, subscribed boolean not null default false)""")
        c.execute("""CREATE TABLE IF NOT EXISTS tg_verified(
            username text primary key references clipper_accounts(username) on delete cascade,
            uid bigint unique not null, linked_at timestamptz default now())""")
        c.execute("""CREATE TABLE IF NOT EXISTS tg_requests(
            uid bigint not null, sent timestamptz default now())""")
        c.execute("""CREATE TABLE IF NOT EXISTS tg_starts(
            token_hash text PRIMARY KEY, uid bigint NOT NULL, sent timestamptz NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS tg_ref_codes(
            ref_code text PRIMARY KEY, token_hash text NOT NULL, created_at timestamptz DEFAULT now())""")
        c.execute("CREATE INDEX IF NOT EXISTS tg_ref_codes_token ON tg_ref_codes(token_hash)")
        
        # tg_poll_state with uid column (for per-user offset tracking)
        c.execute("""CREATE TABLE IF NOT EXISTS tg_poll_state(
            id integer PRIMARY KEY, next_offset bigint NOT NULL, uid bigint)""")
        # Add uid column if table existed before without it
        c.execute("""ALTER TABLE tg_poll_state ADD COLUMN IF NOT EXISTS uid bigint""")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS tg_poll_state_uid ON tg_poll_state(uid)")

def verified(url,name):
    with db(url) as c:
        row=c.execute("SELECT uid FROM tg_verified WHERE username=%s",(name,)).fetchone()
        return row[0] if row else None

def call(settings,method,**params):
    try:
        r=requests.post("https://api.telegram.org/bot"+settings["BOT_TOKEN"]+"/"+method,json=params,timeout=15)
        if r.status_code==409:
            raise ValueError("Этот бот занят другим приложением или webhook. Обратись в поддержку.")
        r.raise_for_status()
        data=r.json()
        if not data.get("ok"):
            raise ValueError("Telegram отклонил запрос. Проверьте настройки и права бота.")
        return data["result"]
    except requests.RequestException:
        raise ValueError("Telegram недоступен. Проверь настройки бота или повтори позже.") from None

def send(url, ref_code, settings):
    from accounts import digest
    # Look up token_hash by ref_code (short-lived reference code passed in start= URL)
    with db(url) as c:
        row = c.execute("SELECT token_hash FROM tg_ref_codes WHERE ref_code=%s", (ref_code,)).fetchone()
    if not row:
        raise ValueError("Ссылка недействительна или устарела. Обнови страницу и попробуй снова.")
    token_hash = row[0]

    # Per-user offset: each caller scans updates from the beginning (offset=0)
    # and persists every valid /start with its uid. This guarantees each user
    # finds their own token regardless of concurrent callers.
    with db(url) as c:
        for _ in range(5):
            updates = call(settings, "getUpdates", offset=0, limit=100, timeout=0, allowed_updates=["message"])
            for update in updates:
                m = update.get("message", {})
                text = m.get("text", "")
                # Match /start <ref_code> where ref_code is 8-12 alphanumeric chars
                if (re.fullmatch(r"/start [A-Za-z0-9_-]{8,12}", text)
                        and m.get("chat", {}).get("type") == "private"
                        and m["chat"]["id"] == m.get("from", {}).get("id")
                        and m.get("date", 0) >= time.time() - 600):
                    # Look up token_hash from ref_code in the message
                    msg_ref = text[7:]
                    ref_row = c.execute("SELECT token_hash FROM tg_ref_codes WHERE ref_code=%s", (msg_ref,)).fetchone()
                    if ref_row:
                        c.execute("""INSERT INTO tg_starts VALUES (%s,%s,to_timestamp(%s))
                            ON CONFLICT(token_hash) DO NOTHING""", (ref_row[0], m["from"]["id"], m["date"]))
            if len(updates) < 100:
                break
        c.execute("DELETE FROM tg_starts WHERE sent<now()-interval '10 minutes'")
        c.execute("DELETE FROM tg_ref_codes WHERE created_at<now()-interval '15 minutes'")
        row = c.execute("SELECT uid FROM tg_starts WHERE token_hash=%s", (token_hash,)).fetchone()
    if not row:
        raise ValueError("Нажми Start в боте по ссылке из этой вкладки и вернись сюда за кодом.")
    uid = row[0]
    with db(url) as c:
        c.execute("SELECT pg_advisory_xact_lock(%s::bigint)", (uid,))
        c.execute("DELETE FROM tg_requests WHERE sent<now()-interval '1 hour'")
        recent, total = c.execute("""SELECT count(*) FILTER(WHERE sent>now()-interval '60 seconds'), count(*)
            FROM tg_requests WHERE uid=%s""", (uid,)).fetchone()
        if recent or total >= 5:
            raise ValueError("Повторная отправка через минуту. Максимум 5 кодов за час.")
        c.execute("INSERT INTO tg_requests(uid) VALUES (%s)", (uid,))
    code = f"{secrets.randbelow(1000000):06d}"
    from urllib.parse import urlsplit
    host = urlsplit(settings.get("APP_URL", "https://clipper-streams.streamlit.app")).hostname or "сайте Clipper"
    call(settings, "sendMessage", chat_id=uid, text=f"Код Clipper: {code}. Действует 10 минут. Вводи только на {host}. Никому не пересылай.")
    return dict(uid=uid, hashed=ph.hash(code), expires=time.time()+600, left=5)

def confirm(url,state,code,name,password=None):
    if time.time()>=state["expires"] or state["left"]<=0:
        raise ValueError("Запроси новый код.")
    state["left"]-=1
    try:
        ph.verify(state["hashed"],code.strip())
    except VerifyMismatchError:
        raise ValueError(f"Код неверный. Осталось попыток: {state['left']}.") from None
    name=name.strip().lower()
    if password is not None and (not re.fullmatch("[a-z0-9_]{3,32}",name) or not 10<=len(password)<=128):
        raise ValueError("Логин: 3–32 латинские буквы, цифры или _. Пароль: 10–128 символов.")
    uid=state["uid"]
    with db(url) as c:
        if c.execute("SELECT 1 FROM clipper_accounts WHERE username=%s AND blocked",(name,)).fetchone():
            raise ValueError("Аккаунт заблокирован. Обратитесь в поддержку.")
        if c.execute("SELECT 1 FROM studio_bonus WHERE (tg=%s AND uname<>%s) OR (uname=%s AND tg<>%s)",
                     (uid,name,name,uid)).fetchone():
            raise ValueError("Используй тот же аккаунт и Telegram, с которыми получал бонус.")
        if password is not None:
            if not c.execute("INSERT INTO clipper_accounts(username,passhash) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                             (name,ph.hash(password))).rowcount:
                raise ValueError("Логин занят. Войди или выбери другой.")
        if not c.execute("INSERT INTO tg_verified(username,uid) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                         (name,uid)).rowcount:
            raise ValueError("Этот Telegram или логин уже привязан. Войди в существующий аккаунт.")
    state["left"]=0
    return name
