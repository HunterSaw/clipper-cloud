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
        c.execute("CREATE TABLE IF NOT EXISTS tg_poll_state(id integer PRIMARY KEY, next_offset bigint NOT NULL)")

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

def send(url,token,settings):
    from accounts import digest
    # One collector for all browser sessions. Persist /start before acknowledging
    # an offset so concurrent users cannot consume each other's binding requests.
    with db(url) as c:
        c.execute("SELECT pg_advisory_xact_lock(748392109)")
        c.execute("INSERT INTO tg_poll_state VALUES (1,0) ON CONFLICT DO NOTHING")
        offset=c.execute("SELECT next_offset FROM tg_poll_state WHERE id=1").fetchone()[0]
        for _ in range(5):
            updates=call(settings,"getUpdates",offset=offset,limit=100,timeout=0,allowed_updates=["message"])
            for update in updates:
                offset=max(offset,update["update_id"]+1)
                m=update.get("message",{})
                text=m.get("text","")
                if (re.fullmatch(r"/start [A-Za-z0-9_-]{32}",text)
                        and m.get("chat",{}).get("type")=="private"
                        and m["chat"]["id"]==m.get("from",{}).get("id")
                        and m.get("date",0)>=time.time()-600):
                    c.execute("""INSERT INTO tg_starts VALUES (%s,%s,to_timestamp(%s))
                        ON CONFLICT(token_hash) DO NOTHING""",(digest(text[7:]),m["from"]["id"],m["date"]))
            if len(updates)<100:
                break
        c.execute("UPDATE tg_poll_state SET next_offset=%s WHERE id=1",(offset,))
        c.execute("DELETE FROM tg_starts WHERE sent<now()-interval '10 minutes'")
        row=c.execute("SELECT uid FROM tg_starts WHERE token_hash=%s",(digest(token),)).fetchone()
    if not row:
        raise ValueError("Нажми Start в боте по ссылке из этой вкладки и вернись сюда за кодом.")
    uid=row[0]
    with db(url) as c:
        c.execute("SELECT pg_advisory_xact_lock(%s::bigint)",(uid,))
        c.execute("DELETE FROM tg_requests WHERE sent<now()-interval '1 hour'")
        recent,total=c.execute("""SELECT count(*) FILTER(WHERE sent>now()-interval '60 seconds'), count(*)
            FROM tg_requests WHERE uid=%s""",(uid,)).fetchone()
        if recent or total>=5:
            raise ValueError("Повторная отправка через минуту. Максимум 5 кодов за час.")
        c.execute("INSERT INTO tg_requests(uid) VALUES (%s)",(uid,))
    code=f"{secrets.randbelow(1000000):06d}"
    from urllib.parse import urlsplit
    host=urlsplit(settings.get("APP_URL","https://clipper-streams.streamlit.app")).hostname or "сайте Clipper"
    call(settings,"sendMessage",chat_id=uid,text=f"Код Clipper: {code}. Действует 10 минут. Вводи только на {host}. Никому не пересылай.")
    return dict(uid=uid,hashed=ph.hash(code),expires=time.time()+600,left=5)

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
