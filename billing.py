import secrets
import requests
import streamlit as st
from accounts import db

API="https://api.yookassa.ru/v3/payments"

def setup(url):
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS studio_payments(
        pid text primary key, uname text not null, oid text unique not null,
        amount_rub integer not null, confirmed_at timestamptz default now())""")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_bonus(
        uname text primary key, tg bigint unique not null)""")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_orders(
        uname text primary key, oid text unique not null, pid text unique, link text)""")

def state(url,name):
    with db(url) as c:
        return c.execute("""SELECT used,until_at>now(),until_at,
        EXISTS(SELECT FROM studio_bonus WHERE uname=username)
        FROM clipper_accounts WHERE username=%s""",(name,)).fetchone()

def finish(url,name):
    with db(url) as c:
        return c.execute("""UPDATE clipper_accounts SET used=CASE WHEN until_at>now()
        THEN used ELSE used+1 END WHERE username=%s AND (until_at>now() OR used<2
        OR (used<3 AND EXISTS(SELECT FROM studio_bonus WHERE uname=username)))
        RETURNING used""",(name,)).fetchone()

def telegram(url,name,s):
    if not all(s.get(k) for k in ("BOT_TOKEN","BOT_NAME","CHANNEL")):
        st.caption("Бонус станет доступен после подключения Telegram.")
        return
    token=st.session_state.setdefault("challenge",secrets.token_hex(16))
    st.link_button("1 · Подписаться на канал","https://t.me/"+s["CHANNEL"].strip("@"))
    st.link_button("2 · Открыть бота и нажать Start","https://t.me/"+s["BOT_NAME"].strip("@")+"?start="+token)
    if not st.button("3 · Проверить подписку"):
        return
    def call(method,**params):
        r=requests.post("https://api.telegram.org/bot"+s["BOT_TOKEN"]+"/"+method,json=params,timeout=12)
        r.raise_for_status()
        return r.json()["result"]
    updates=call("getUpdates",offset=-100,limit=100,timeout=0)
    for update in reversed(updates):
        m=update.get("message",{})
        if m.get("text")!="/start "+token or m["chat"]["type"]!="private":
            continue
        uid=m["from"]["id"]
        member=call("getChatMember",chat_id="@"+s["CHANNEL"].strip("@"),user_id=uid)
        if member["status"] not in ("member","administrator","creator"):
            raise ValueError("Подписка не найдена. Подпишись на канал и проверь ещё раз.")
        with db(url) as c:
            ok=c.execute("INSERT INTO studio_bonus VALUES (%s,%s) ON CONFLICT DO NOTHING",(name,uid)).rowcount
        if not ok:
            raise ValueError("Бонус для этого Telegram или логина уже получен.")
        st.rerun()
    st.warning("Открой бота по кнопке выше, нажми Start и сразу повтори проверку.")

def payment(url,name,s):
    if not all(s.get(k) for k in ("SHOP_ID","SHOP_KEY","APP_URL")):
        st.caption("Оплата пока не подключена.")
        return
    auth=(str(s["SHOP_ID"]),s["SHOP_KEY"])
    with db(url) as c:
        order=c.execute("SELECT oid,pid,link FROM studio_orders WHERE uname=%s",(name,)).fetchone()
    if not order or not order[1]:
        if not st.button("Оформить за 100 ₽",type="primary"):
            return
        with db(url) as c:
            oid=c.execute("""INSERT INTO studio_orders(uname,oid) VALUES (%s,%s)
            ON CONFLICT(uname) DO UPDATE SET uname=excluded.uname RETURNING oid""",
            (name,secrets.token_hex(16))).fetchone()[0]
        r=requests.post(API,auth=auth,headers={"Idempotence-Key":oid},timeout=20,json={
            "amount":{"value":"100.00","currency":"RUB"},"capture":True,
            "description":"Clipper • безлимит на один месяц","metadata":{"order":oid},
            "confirmation":{"type":"redirect","return_url":s["APP_URL"]}})
        r.raise_for_status()
        data=r.json()
        with db(url) as c:
            c.execute("UPDATE studio_orders SET pid=%s,link=%s WHERE oid=%s AND pid IS NULL",
                      (data["id"],data["confirmation"]["confirmation_url"],oid))
        st.rerun()
    oid,pid,link=order
    st.link_button("Перейти в ЮKassa · 100 ₽",link)
    st.caption("После оплаты вернись в свой аккаунт и нажми «Проверить оплату».")
    if st.button("Проверить оплату"):
        r=requests.get(API+"/"+pid,auth=auth,timeout=15)
        r.raise_for_status()
        p=r.json()
        if p["status"]=="canceled":
            with db(url) as c:
                c.execute("DELETE FROM studio_orders WHERE uname=%s AND oid=%s",(name,oid))
            st.rerun()
        if p["status"]!="succeeded":
            st.info("Оплата ещё не завершена.")
            return
        if not (p.get("paid") and p["id"]==pid and p["metadata"]["order"]==oid
                and p["amount"]["currency"]=="RUB" and p["amount"]["value"]=="100.00"
                and p.get("test") is False and p.get("refunded_amount",{}).get("value","0.00")=="0.00"):
            raise ValueError("Проверка не пройдена. Тестовые и возвращённые платежи не дают доступ.")
        activate(url,name,oid,pid)
        st.rerun()

def activate(url,name,oid,pid):
    with db(url) as c:
        if not c.execute("DELETE FROM studio_orders WHERE uname=%s AND oid=%s AND pid=%s RETURNING oid",
                         (name,oid,pid)).fetchone():
            return False
        c.execute("INSERT INTO studio_payments(pid,uname,oid,amount_rub) VALUES (%s,%s,%s,100)",
                  (pid,name,oid))
        c.execute("""UPDATE clipper_accounts SET until_at=greatest(now(),until_at)+interval '1 month'
                  WHERE username=%s""",(name,))
        return True

def offers(url,name,bonus):
    with st.container(border=True):
        st.subheader("Безлимит · 100 ₽ / месяц")
        st.caption("Без лимита по числу клипов. Продление вручную. До 35 минут на исходник.")
        try:
            payment(url,name,st.secrets)
        except requests.RequestException:
            st.error("Нет подтверждения ЮKassa. Повтори проверку позже, не плати повторно.")
    if not bonus:
        with st.expander("+1 клип за подписку на Telegram"):
            st.caption("Один раз на Telegram и аккаунт. Для проверки сохраняется числовой ID Telegram.")
            try:
                telegram(url,name,st.secrets)
            except requests.RequestException:
                st.error("Не удалось проверить Telegram. Проверь права бота и подключение.")
