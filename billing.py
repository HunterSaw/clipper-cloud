import secrets
import requests
import streamlit as st
from accounts import db
from access import require_access, check_access

import hashlib
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

API="https://auth.robokassa.ru/Merchant/"
def sign(*parts):
    return hashlib.sha256(":".join(parts).encode()).hexdigest()

def check_xml(body,oid):
    try:
        root=ET.fromstring(body)
        for node in root.iter():
            node.tag=node.tag.split("}")[-1]
        code=root.findtext("Result/Code")
        if code=="3":
            return "pending"
        if code!="0":
            raise ValueError("Robokassa не подтвердила запрос. Проверь настройки магазина.")
        state=root.findtext("State/Code")
        if state in ("10","60"):
            return "cancel"
        if state!="100":
            return "pending"
        fields={f.findtext("Name","").lower():f.findtext("Value") for f in root.findall("UserFields/Field")}
        if Decimal(root.findtext("Info/OutSum","0"))!=Decimal("100") or fields.get("shp_order")!=oid:
            raise ValueError("Сумма или заказ не совпадают. Не оплачивай повторно, обратись к владельцу.")
        return "paid"
    except (ET.ParseError,InvalidOperation):
        raise ValueError("Ошибка ответа Robokassa. Повтори проверку позже.") from None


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
    require_access(url,name)
    with db(url) as c:
        return c.execute("""SELECT used,until_at>now(),until_at,
        EXISTS(SELECT FROM studio_bonus WHERE uname=username),extra_clips
        FROM clipper_accounts WHERE username=%s""",(name,)).fetchone()

def finish(url,name):
    with db(url) as c:
        # The same account lock is used by moderation and quota edits.
        c.execute("SELECT username FROM clipper_accounts WHERE username=%s FOR UPDATE",(name,))
        check_access(c,name)
        return c.execute("""UPDATE clipper_accounts SET used=CASE WHEN until_at>now()
        THEN used ELSE used+1 END WHERE username=%s AND (until_at>now()
        OR used<2+extra_clips+CASE WHEN EXISTS(SELECT FROM studio_bonus WHERE uname=username) THEN 1 ELSE 0 END)
        RETURNING used""",(name,)).fetchone()

def telegram(url,name,s):
    require_access(url,name)
    if not all(s.get(k) for k in ("BOT_TOKEN","BOT_NAME","CHANNEL")):
        st.caption("Бонус станет доступен после подключения Telegram.")
        return
    from tgcheck import verified, call
    st.link_button("Подписаться на канал","https://t.me/"+s["CHANNEL"].strip("@"))
    if not st.button("Проверить подписку"):
        return
    uid=verified(url,name)
    if not uid:
        raise ValueError("Привяжи Telegram.")
    member=call(s,"getChatMember",chat_id="@"+s["CHANNEL"].strip("@"),user_id=uid)
    if member["status"] not in ("member","administrator","creator"):
        raise ValueError("Подписка не найдена. Проверь привязанный Telegram.")
    with db(url) as c:
        ok=c.execute("INSERT INTO studio_bonus VALUES (%s,%s) ON CONFLICT DO NOTHING",(name,uid)).rowcount
    if not ok:
        raise ValueError("Бонус уже получен.")
    st.rerun()

def payment(url,name,s):
    require_access(url,name)
    keys=("ROBOKASSA_LOGIN","ROBOKASSA_PASSWORD1","ROBOKASSA_PASSWORD2")
    if not all(s.get(k) for k in keys):
        st.caption("Владелец ещё не подключил Robokassa.")
        return
    shop,p1,p2=(str(s[k]) for k in keys)
    with db(url) as c:
        order=c.execute("SELECT oid,pid FROM studio_orders WHERE uname=%s",(name,)).fetchone()
    if not order:
        if st.button("Купить PRO · 100 ₽",type="primary"):
            with db(url) as c:
                c.execute("""INSERT INTO studio_orders(uname,oid,pid) VALUES (%s,%s,%s)
                    ON CONFLICT DO NOTHING""",(name,secrets.token_hex(16),"rk:"+str(100000000+secrets.randbelow(900000000))))
            st.rerun()
        return
    oid,pid=order
    if not pid or not pid.startswith("rk:"):
        st.warning("Остался заказ прежней кассы. Попроси владельца проверить его до новой оплаты.")
        return
    inv=pid[3:]
    params=dict(MerchantLogin=shop,OutSum="100.00",InvId=inv,Description="Clipper PRO - 1 месяц",
                Culture="ru",Shp_order=oid,SignatureValue=sign(shop,"100.00",inv,p1,"Shp_order="+oid))
    st.link_button("Оплатить 100 ₽ в Robokassa",API+"Index.aspx?"+urlencode(params))
    st.caption(f"Заказ №{inv}. После оплаты вернись в этот аккаунт и нажми кнопку ниже.")
    if st.button("Проверить оплату"):
        r=requests.get(API+"WebService/Service.asmx/OpStateExt",params={
            "MerchantLogin":shop,"InvoiceID":inv,"Signature":sign(shop,inv,p2)},timeout=15)
        r.raise_for_status()
        status=check_xml(r.content,oid)
        if status=="cancel":
            with db(url) as c:
                c.execute("DELETE FROM studio_orders WHERE uname=%s AND oid=%s",(name,oid))
            st.rerun()
        elif status=="paid":
            activate(url,name,oid,pid)
            st.rerun()
        else:
            st.info("Платёж пока не подтверждён. Если деньги списаны, не плати повторно.")

def activate(url,name,oid,pid):
    with db(url) as c:
        check_access(c,name)
        if not c.execute("DELETE FROM studio_orders WHERE uname=%s AND oid=%s AND pid=%s RETURNING oid",
                         (name,oid,pid)).fetchone():
            return False
        c.execute("INSERT INTO studio_payments(pid,uname,oid,amount_rub) VALUES (%s,%s,%s,100)",
                  (pid,name,oid))
        c.execute("""UPDATE clipper_accounts SET until_at=greatest(now(),until_at)+interval '1 month'
                  WHERE username=%s""",(name,))
        return True

def offers(url,name,bonus):
    require_access(url,name)
    with st.container(border=True):
        st.subheader("Безлимит · 100 ₽ / месяц")
        st.caption("Без лимита по числу клипов. Продление вручную. До 35 минут на исходник.")
        try:
            payment(url,name,st.secrets)
        except requests.RequestException:
            st.error("Нет подтверждения Robokassa. Повтори проверку позже, не плати повторно.")
    if not bonus:
        with st.expander("+1 клип за подписку на Telegram"):
            st.caption("Один раз на Telegram и аккаунт. Для проверки сохраняется числовой ID Telegram.")
            try:
                telegram(url,name,st.secrets)
            except requests.RequestException:
                st.error("Не удалось проверить Telegram. Проверь права бота и подключение.")
