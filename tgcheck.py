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
        return r.json()["result"]
    except requests.RequestException:
        raise ValueError("Telegram недоступен. Проверь настройки бота или повтори позже.") from None

def send(url,token,settings):
    updates=call(settings,"getUpdates",offset=-100,limit=100,timeout=0,allowed_updates=["message"])
    for update in reversed(updates):
        m=update.get("message",{})
        if (m.get("text")=="/start "+token and m["chat"]["type"]=="private"
                and m["chat"]["id"]==m["from"]["id"] and m["date"]>=time.time()-600):
            uid=m["from"]["id"]
            break
    else:
        raise ValueError("Нажми Start в боте по ссылке из этой вкладки и вернись сюда за кодом.")
    with db(url) as c:
        c.execute("SELECT pg_advisory_xact_lock(%s::bigint)",(uid,))
        c.execute("DELETE FROM tg_requests WHERE sent<now()-interval '1 hour'")
        recent,total=c.execute("""SELECT count(*) FILTER(WHERE sent>now()-interval '60 seconds'), count(*)
            FROM tg_requests WHERE uid=%s""",(uid,)).fetchone()
        if recent or total>=5:
            raise ValueError("Повторная отправка через минуту. Максимум 5 кодов за час.")
        c.execute("INSERT INTO tg_requests(uid) VALUES (%s)",(uid,))
    code=f"{secrets.randbelow(1000000):06d}"
    call(settings,"sendMessage",chat_id=uid,text=f"Код Clipper: {code}. Действует 10 минут. Вводи только на clipper-streams.streamlit.app. Никому не пересылай.")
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
