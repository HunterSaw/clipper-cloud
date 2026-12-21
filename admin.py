"""Read-only reporting and reauthenticated, audited moderation."""
import csv
import io
import secrets
from psycopg.rows import dict_row
import streamlit as st
from accounts import db, login
from access import require_access, check_access


def prepare_admin(url):
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS studio_audit(
            id bigserial PRIMARY KEY, request_id text UNIQUE NOT NULL, actor text NOT NULL,
            target text NOT NULL, action text NOT NULL, detail text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now())""")


def report(url, actor, kind, search="", filter_by="Все"):
    require_access(url, actor, admin=True)
    with db(url) as c:
        c.row_factory = dict_row
        if kind == "stats":
            return c.execute("""SELECT count(*) AS users,
                count(*) FILTER(WHERE until_at>now()) AS pro,
                count(*) FILTER(WHERE blocked) AS blocked,
                (SELECT count(*) FROM tg_verified) AS linked,
                (SELECT coalesce(sum(amount_rub),0) FROM studio_payments) AS revenue,
                (SELECT coalesce(sum(ready),0) FROM studio_jobs) AS clips FROM clipper_accounts""").fetchone()
        if kind == "users":
            return c.execute("""SELECT a.username,a.created_at,a.used,a.extra_clips,a.until_at,a.blocked,
                CASE WHEN a.until_at>now() THEN a.plan_key ELSE 'free' END AS plan_key,
                CASE WHEN a.until_at>now() THEN a.plan_batch ELSE 3 END AS plan_batch,
                t.uid AS telegram_id,t.linked_at,
                EXISTS(SELECT 1 FROM studio_owners o WHERE o.uname=a.username) AS admin,
                EXISTS(SELECT 1 FROM studio_bonus b WHERE b.uname=a.username) AS bonus
                FROM clipper_accounts a LEFT JOIN tg_verified t ON t.username=a.username
                WHERE position(%s in a.username)>0
                AND (%s='Все' OR (%s='PRO' AND a.until_at>now())
                OR (%s='Заблокированы' AND a.blocked) OR (%s='Без Telegram' AND t.uid IS NULL))
                ORDER BY a.created_at DESC,a.username LIMIT 500""",
                (search.lower().strip(), filter_by, filter_by, filter_by, filter_by)).fetchall()
        queries = {
            "payments": "SELECT pid,uname,amount_rub,confirmed_at FROM studio_payments ORDER BY confirmed_at DESC LIMIT 500",
            "orders": "SELECT uname,oid,pid FROM studio_orders ORDER BY uname LIMIT 500",
            "jobs": "SELECT uname,source_name,status,requested,ready,created_at FROM studio_jobs ORDER BY created_at DESC LIMIT 500",
            "audit": "SELECT actor,target,action,detail,created_at FROM studio_audit ORDER BY id DESC LIMIT 500",
            "activity": "SELECT created_at::date AS day,sum(ready) AS clips FROM studio_jobs WHERE created_at>now()-interval '30 days' GROUP BY 1 ORDER BY 1",
        }
        if kind not in queries:
            raise ValueError("Неизвестный отчёт.")
        return c.execute(queries[kind]).fetchall()


def moderate(url, actor, password, target, action, value, reason, request_id):
    require_access(url, actor, admin=True)
    login(url, actor, password, False)
    reason = reason.strip()
    target = target.strip().lower()
    if len(reason) < 5 or len(reason) > 500:
        raise ValueError("Укажите причину: от 5 до 500 символов.")
    if action not in ("grant_pro", "revoke_pro", "add_clips", "reset_usage", "block", "unblock", "revoke_sessions"):
        raise ValueError("Неизвестное действие.")
    if action == "grant_pro" and value not in (1, 7, 30, 90, 365):
        raise ValueError("Недопустимый срок PRO.")
    if action == "add_clips" and (not isinstance(value, int) or not 1 <= value <= 100):
        raise ValueError("Можно начислить от 1 до 100 клипов.")
    with db(url) as c:
        # Lock caller and recipient in consistent order, preventing role/revoke races.
        rows = c.execute("SELECT username FROM clipper_accounts WHERE username=ANY(%s) ORDER BY username FOR UPDATE", ([actor, target],)).fetchall()
        check_access(c, actor, admin=True)
        if not any(r[0] == target for r in rows):
            raise ValueError("Пользователь не найден.")
        is_admin = c.execute("SELECT 1 FROM studio_owners WHERE uname=%s", (target,)).fetchone()
        if is_admin and action in ("block", "revoke_pro", "reset_usage", "revoke_sessions"):
            raise ValueError("Это действие недоступно для администратора.")
        if not c.execute("""INSERT INTO studio_audit(request_id,actor,target,action,detail)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (request_id, actor, target, action, f"{reason}; значение={value}")).fetchone():
            raise ValueError("Это действие уже выполнено.")
        if action == "grant_pro":
            c.execute("UPDATE clipper_accounts SET until_at=greatest(now(),until_at)+make_interval(days=>%s) WHERE username=%s", (value, target))
        elif action == "revoke_pro":
            c.execute("UPDATE clipper_accounts SET until_at=now() WHERE username=%s", (target,))
        elif action == "add_clips":
            c.execute("UPDATE clipper_accounts SET extra_clips=extra_clips+%s WHERE username=%s", (value, target))
        elif action == "reset_usage":
            c.execute("UPDATE clipper_accounts SET used=0 WHERE username=%s", (target,))
        elif action in ("block", "unblock"):
            c.execute("UPDATE clipper_accounts SET blocked=%s WHERE username=%s", (action == "block", target))
        if action in ("block", "revoke_sessions"):
            c.execute("DELETE FROM studio_sessions WHERE uname=%s", (target,))


def csv_bytes(rows):
    out = io.StringIO()
    if rows:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            # Prevent spreadsheet formula injection from untrusted source titles.
            writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v for k, v in row.items()})
    return out.getvalue().encode("utf-8-sig")


def show_table(rows, key):
    if not rows:
        st.info("Здесь пока нет записей.")
        return
    labels={"username":"Логин","uname":"Пользователь","created_at":"Создано","used":"Расход",
            "extra_clips":"Доп. клипы","until_at":"PRO до","blocked":"Блокировка",
            "telegram_id":"Telegram ID","linked_at":"Привязка","admin":"Админ","bonus":"Бонус",
            "pid":"Платёж","amount_rub":"Сумма, ₽","confirmed_at":"Подтверждён",
            "oid":"Заказ","id":"ID задания","source_name":"Источник","requested":"Запрошено",
            "ready":"Готово","status":"Статус","finished_at":"Завершено","actor":"Администратор",
            "target":"Получатель","action":"Действие","detail":"Причина"}
    labels.update({"plan_key":"Тариф","plan_batch":"Клипов за запуск"})
    st.dataframe(rows, hide_index=True, use_container_width=True,
                 column_config={k:st.column_config.Column(v) for k,v in labels.items()})
    st.download_button("Экспорт CSV", csv_bytes(rows), f"clipper_{key}.csv", "text/csv", key="csv_" + key)


def panel(url, name):
    require_access(url, name, admin=True)
    st.markdown("### Центр управления")
    st.caption("Пользователи, доступ и работа студии — под контролем. Действия сохраняются в журнале.")
    stats = report(url, name, "stats")
    for col, label, val in zip(st.columns(4), ("Пользователей", "Активных PRO", "Готовых клипов", "Выручка, ₽"), (stats["users"], stats["pro"], stats["clips"], stats["revenue"])):
        col.metric(label, val)
    section = st.radio("Раздел управления", ["Обзор", "Пользователи", "Тарифы", "Платежи", "Задания", "Журнал", "Диагностика"], horizontal=True, label_visibility="collapsed")
    if st.button("Обновить данные", key="admin_refresh"):
        st.rerun()
    if section == "Обзор":
        st.write(f"Telegram подтверждён: {stats['linked']} · Заблокированы: {stats['blocked']}")
        activity = report(url, name, "activity")
        if activity:
            import pandas as pd
            st.bar_chart(pd.DataFrame(activity).set_index("day"), color="#b6f56b")
        else:
            st.info("Статистика появится после первых заданий.")
    elif section == "Пользователи":
        a, b = st.columns([3, 2])
        search = a.text_input("Поиск по логину", placeholder="Введите часть логина")
        filt = b.selectbox("Фильтр", ["Все", "PRO", "Заблокированы", "Без Telegram"])
        rows = report(url, name, "users", search, filt)
        show_table(rows, "users")
        if not rows:
            return
        with st.container(border=True):
            st.subheader("Управление аккаунтом")
            target = st.selectbox("Пользователь", [r["username"] for r in rows])
            labels = {"Выбрать тариф": "assign_plan", "Отключить платный тариф": "revoke_pro", "Начислить клипы": "add_clips", "Сбросить расход": "reset_usage", "Заблокировать": "block", "Разблокировать": "unblock", "Завершить сохранённые сессии": "revoke_sessions"}
            label = st.selectbox("Действие", list(labels))
            value = st.selectbox("Дней PRO", [1, 7, 30, 90, 365], index=2) if labels[label] == "grant_pro" else int(st.number_input("Количество клипов", 1, 100, 5)) if labels[label] == "add_clips" else 0
            if labels[label]=='assign_plan':
                import plans
                chosen_plan=st.selectbox('Тариф пользователя',['free','pro','pro_plus'],format_func=lambda k:{'free':'STARTER','pro':'PRO','pro_plus':'PRO+'}[k])
                chosen_days=st.selectbox('Срок тарифа, дней',[1,7,30,90,365],index=2)
            nonce = st.session_state.setdefault("admin_nonce", secrets.token_hex(16))
            with st.form("moderation"):
                reason = st.text_input("Причина изменения", max_chars=500)
                pw = st.text_input("Пароль администратора", type="password")
                agree = st.checkbox("Подтверждаю изменение выбранного аккаунта")
                if st.form_submit_button("Применить изменение", type="primary"):
                    if not agree:
                        raise ValueError("Подтвердите действие.")
                    if labels[label]=='assign_plan':
                        plans.assign(url,name,pw,target,chosen_plan,chosen_days,reason,nonce)
                    else:
                        moderate(url, name, pw, target, labels[label], value, reason, nonce)
                    del st.session_state.admin_nonce
                    st.session_state.flash = "Изменение выполнено и записано в журнал."
                    st.rerun()
    elif section == 'Тарифы':
        import plans
        st.subheader('Цены и условия тарифов')
        st.caption('Новые цены применяются только к новым заказам. Уже созданные заказы и выданные лимиты сохраняются.')
        rows=plans.catalog(url,name,admin=True)
        show_table(rows,'plans')
        key=st.selectbox('Редактировать тариф',[r['key'] for r in rows],format_func=lambda k:next(r['name'] for r in rows if r['key']==k))
        plan=next(r for r in rows if r['key']==key)
        nonce=st.session_state.setdefault('plan_nonce',secrets.token_hex(16))
        with st.form('configure_plan_'+key):
            price=st.number_input('Цена, ₽',min_value=1,max_value=100000,value=plan['price_rub'],placeholder='Укажите цену тарифа')
            days=st.number_input('Срок, дней',min_value=1,max_value=365,value=plan['days'])
            batch=st.number_input('Клипов за запуск',min_value=1,max_value=12,value=plan['max_batch'])
            enabled=st.checkbox('Доступен для покупки',value=plan['enabled'])
            reason=st.text_input('Причина изменения тарифа',max_chars=500)
            pw=st.text_input('Пароль администратора',type='password')
            agree=st.checkbox('Подтверждаю новые условия и их соответствие публичной оферте')
            if st.form_submit_button('Сохранить тариф',type='primary'):
                if not agree:
                    raise ValueError('Подтвердите изменение условий.')
                plans.configure(url,name,pw,key,price,int(days),int(batch),enabled,reason,nonce)
                del st.session_state.plan_nonce
                st.session_state.flash='Условия тарифа сохранены.'
                st.rerun()
    elif section == "Платежи":
        st.subheader("Подтверждённые платежи")
        show_table(report(url, name, "payments"), "payments")
        st.subheader("Ожидающие заказы")
        show_table(report(url, name, "orders"), "orders")
    elif section == "Задания":
        show_table(report(url, name, "jobs"), "jobs")
    elif section == "Журнал":
        show_table(report(url, name, "audit"), "audit")
    else:
        import shutil
        from importlib.metadata import version
        from source import runtime_options
        checks = {"PostgreSQL": "Подключена", "FFmpeg": "Установлен" if shutil.which("ffmpeg") else "Не установлен", "FFprobe": "Установлен" if shutil.which("ffprobe") else "Не установлен", "JS-runtime": ", ".join(runtime_options()) or "Не установлен — YouTube может не работать", "yt-dlp": version("yt-dlp"), "Telegram": "Настроен" if all(st.secrets.get(k) for k in ("BOT_NAME", "BOT_TOKEN")) else "Нет настроек", "Robokassa": "Настроена" if all(st.secrets.get(k) for k in ("ROBOKASSA_LOGIN", "ROBOKASSA_PASSWORD1", "ROBOKASSA_PASSWORD2")) else "Нет настроек"}
        st.dataframe([{"Компонент": k, "Статус": v} for k, v in checks.items()], hide_index=True, use_container_width=True)
        st.caption("Диагностика не раскрывает секреты. Статус «настроен» не означает проверку доступа к внешнему API.")
