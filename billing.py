import secrets
import requests
import streamlit as st
from accounts import db
from access import require_access, check_access

import config

import hashlib
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

API="https://auth.robokassa.ru/Merchant/"
def sign(*parts):
    return hashlib.sha256(":".join(parts).encode()).hexdigest()

def check_xml(body, oid, amount=100, password2=None):
    try:
        root = ET.fromstring(body)
        for node in root.iter():
            node.tag = node.tag.split("}")[-1]
        # Verify signature if password2 provided
        if password2:
            signature = root.findtext("SignatureValue")
            if not signature:
                raise ValueError("Отсутствует подпись Robokassa.")
            # Signature = SHA256(OutSum:InvId:Password2:Shp_Order=...)
            outsum = root.findtext("Info/OutSum", "0")
            inv_id = root.findtext("Info/InvId", "0")
            # Reconstruct the signed string exactly as Robokassa does
            shp_order = ""
            fields = {f.findtext("Name", "").lower(): f.findtext("Value") for f in root.findall("UserFields/Field")}
            if "shp_order" in fields:
                shp_order = f"Shp_order={fields['shp_order']}"
            sign_parts = [outsum, inv_id, password2]
            if shp_order:
                sign_parts.append(shp_order)
            expected = hashlib.sha256(":".join(sign_parts).encode()).hexdigest()
            if signature.lower() != expected.lower():
                raise ValueError("Неверная подпись Robokassa. Возможна подделка платежа.")
        code = root.findtext("Result/Code")
        if code == "3":
            return "pending"
        if code != "0":
            raise ValueError("Robokassa не подтвердила запрос. Проверь настройки магазина.")
        state = root.findtext("State/Code")
        if state in ("10", "60"):
            return "cancel"
        if state != "100":
            return "pending"
        fields = {f.findtext("Name", "").lower(): f.findtext("Value") for f in root.findall("UserFields/Field")}
        if Decimal(root.findtext("Info/OutSum", "0")) != Decimal(str(amount)) or fields.get("shp_order") != oid:
            raise ValueError("Сумма или заказ не совпадают. Не оплачивай повторно, обратись к владельцу.")
        return "paid"
    except (ET.ParseError, InvalidOperation):
        raise ValueError("Ошибка ответа Robokassa. Повтори проверку позже.") from None


def setup(url):
    with db(url) as c:
        import community
        community.setup(c)
        c.execute("""CREATE TABLE IF NOT EXISTS studio_payments(
        pid text primary key, uname text not null, oid text unique not null,
        amount_rub integer not null, confirmed_at timestamptz default now())""")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_bonus(
        uname text primary key, tg bigint unique not null)""")
        c.execute("""CREATE TABLE IF NOT EXISTS studio_orders(
        uname text primary key, oid text unique not null, pid text unique, link text)""")
        c.execute("ALTER TABLE studio_orders ADD COLUMN IF NOT EXISTS plan_key text NOT NULL DEFAULT 'pro'")
        c.execute("ALTER TABLE studio_orders ADD COLUMN IF NOT EXISTS amount_rub integer NOT NULL DEFAULT 100")
        c.execute("ALTER TABLE studio_orders ADD COLUMN IF NOT EXISTS days integer NOT NULL DEFAULT 30")
        c.execute("ALTER TABLE studio_orders ADD COLUMN IF NOT EXISTS max_batch integer NOT NULL DEFAULT 6")
        c.execute("ALTER TABLE studio_payments ADD COLUMN IF NOT EXISTS plan_key text NOT NULL DEFAULT 'pro'")
    from plans import setup_plans
    setup_plans(url)

def state(url,name):
    require_access(url,name)
    with db(url) as c:
        return c.execute("""SELECT used,until_at>now(),until_at,
        EXISTS(SELECT FROM studio_bonus WHERE uname=username),extra_clips
        FROM clipper_accounts WHERE username=%s""",(name,)).fetchone()

def finish(url,name):
    with db(url) as c:
        return charge_clip(c,name)

def charge_clip(c,name):
        # The same account lock is used by moderation and quota edits.
        c.execute("SELECT username FROM clipper_accounts WHERE username=%s FOR UPDATE",(name,))
        check_access(c,name)
        return c.execute("""UPDATE clipper_accounts SET used=CASE WHEN until_at>now()
        THEN used ELSE used+1 END WHERE username=%s AND (until_at>now()
        OR used<(SELECT free FROM studio_limits WHERE id=1)+extra_clips+CASE WHEN EXISTS(SELECT FROM studio_bonus WHERE uname=username) THEN 1 ELSE 0 END)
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

def create_order(url,name,key):
    require_access(url,name)
    with db(url) as c:
        current_key,current_batch,active=c.execute("SELECT plan_key,plan_batch,coalesce(until_at>now(),false) FROM clipper_accounts WHERE username=%s FOR UPDATE",(name,)).fetchone()
        check_access(c,name)
        row=c.execute("SELECT price_rub,days,max_batch,enabled FROM studio_plans WHERE key=%s",(key,)).fetchone()
        if not row or not row[3] or row[0] is None:
            raise ValueError("Покупка тарифа ещё не настроена администратором.")
        ranks={'pro':1,'pro_plus':2}
        if active and key!=current_key and ranks.get(key,0)<=ranks.get(current_key,0):
            raise ValueError("Понижение доступно после окончания текущего тарифа.")
        oid=secrets.token_hex(16)
        pid="rk:"+str(100000000+secrets.randbelow(900000000))
        # Freeze the price and entitlement at checkout, never trust browser amounts.
        c.execute("""INSERT INTO studio_orders(uname,oid,pid,plan_key,amount_rub,days,max_batch)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(uname) DO NOTHING""",
            (name,oid,pid,key,row[0],row[1],row[2]))


def payment(url,name,s,plan_key="pro",accepted=False):
    require_access(url,name)
    keys=("ROBOKASSA_LOGIN","ROBOKASSA_PASSWORD1","ROBOKASSA_PASSWORD2")
    if not all(s.get(k) for k in keys):
        st.info("Покупка пока не подключена. Администратор может выдать тариф вручную.")
        return
    shop,p1,p2=(str(s[k]) for k in keys)
    with db(url) as c:
        order=c.execute("SELECT oid,pid,plan_key,amount_rub,days FROM studio_orders WHERE uname=%s",(name,)).fetchone()
    if not order:
        if st.button("Перейти к оплате",type="primary",disabled=not accepted):
            create_order(url,name,plan_key)
            st.rerun()
        return
    oid,pid,key,amount,days=order
    if not pid or not pid.startswith("rk:"):
        st.warning("Остался заказ прежней кассы. Попросите владельца проверить его до новой оплаты.")
        return
    inv=pid[3:]
    outsum=f"{amount:.2f}"
    params=dict(MerchantLogin=shop,OutSum=outsum,InvId=inv,Description=f"Clipper {key} - {days} дней",
                Culture="ru",Shp_order=oid,SignatureValue=sign(shop,outsum,inv,p1,"Shp_order="+oid))
    st.link_button(f"Оплатить {amount} ₽ в Robokassa",API+"Index.aspx?"+urlencode(params))
    st.caption(f"Ожидающий заказ №{inv} · {key} · {days} дней. Цена зафиксирована при создании.")
    if st.button("Проверить оплату"):
        r=requests.get(API+"WebService/Service.asmx/OpStateExt",params={
            "MerchantLogin":shop,"InvoiceID":inv,"Signature":sign(shop,inv,p2)},timeout=15)
        r.raise_for_status()
        status=check_xml(r.content,oid,amount,p2)
        if status=="cancel":
            with db(url) as c:
                c.execute("DELETE FROM studio_orders WHERE uname=%s AND oid=%s",(name,oid))
            st.rerun()
        elif status=="paid":
            activate(url,name,oid,pid)
            st.session_state.flash="Оплата подтверждена. Тариф обновлён."
            st.rerun()
        else:
            st.info("Платёж пока не подтверждён. Если деньги списаны, не оплачивайте повторно.")


def activate(url,name,oid,pid):
    with db(url) as c:
        c.execute("SELECT username FROM clipper_accounts WHERE username=%s FOR UPDATE",(name,))
        check_access(c,name)
        row=c.execute("""DELETE FROM studio_orders WHERE uname=%s AND oid=%s AND pid=%s
            RETURNING plan_key,amount_rub,days,max_batch""",(name,oid,pid)).fetchone()
        if not row:
            return False
        key,amount,days,batch=row
        c.execute("INSERT INTO studio_payments(pid,uname,oid,amount_rub,plan_key) VALUES (%s,%s,%s,%s,%s)",
                  (pid,name,oid,amount,key))
        c.execute("""UPDATE clipper_accounts SET until_at=CASE WHEN plan_key=%s THEN greatest(now(),until_at)
            ELSE now() END+make_interval(days=>%s),plan_key=%s,plan_batch=%s WHERE username=%s""",
                  (key,days,key,batch,name))
        return True


def offers(url,name,bonus):
    require_access(url,name)
    from plans import catalog,current
    active=current(url,name)
    st.markdown("### Тарифы · покупка и продление")
    with db(url) as conn:
        free,batch,minutes,mb=conn.execute("SELECT free,batch,minutes,mb FROM studio_limits WHERE id=1").fetchone()
    st.caption(f"Все тарифы: до {minutes} мин и {mb} МБ. Продление — вручную, без автосписаний.")
    available=catalog(url,name)
    cols=st.columns(1+len(available))
    with cols[0]:
        with st.container(border=True):
            st.subheader("STARTER")
            st.metric("Стоимость","Бесплатно")
            st.write(f"Клипов: {free} + бонусы · до {batch} за запуск")
            st.caption("Все форматы кадра и субтитры. После расхода лимита выберите платный тариф.")
    for col,plan in zip(cols[1:],available):
        with col:
            with st.container(border=True):
                st.subheader(plan['name'])
                st.metric("Стоимость",f"{plan['price_rub']} ₽" if plan['price_rub'] else "Скоро")
                st.write(f"Безлимит · до {plan['max_batch']} клипов за запуск")
                st.caption(f"Срок {plan['days']} дней")
                if active['key']==plan['key']:
                    st.success("Ваш текущий тариф")
                if not plan['enabled']:
                    st.caption("Продажи временно выключены")
    ranks={'pro':1,'pro_plus':2}
    selectable=[p for p in available if p['enabled'] and p['price_rub'] is not None
                and (not active['active'] or p['key']==active['key'] or ranks.get(p['key'],0)>ranks.get(active['key'],0))]
    if selectable:
        selection=st.selectbox("Купить / продлить / повысить тариф",[p['key'] for p in selectable],
                               format_func=lambda key:next(p['name'] for p in selectable if p['key']==key))
        st.caption("Тот же тариф продлевается от текущей даты окончания. При повышении новый тариф действует с оплаты; остаток прежнего срока не переносится.")
        accepted=st.checkbox("Принимаю публичную оферту и условия выбранного тарифа")
        try:
            payment(url,name,config.get_secret,selection,accepted)
        except requests.RequestException:
            st.error("Нет подтверждения Robokassa. Повторите проверку позже, не оплачивайте повторно.")
    if not bonus:
        with st.expander("+1 клип за подписку на Telegram"):
            st.caption("Один раз на Telegram и аккаунт.")
            telegram(url,name,config.get_secret)
