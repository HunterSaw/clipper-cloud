import secrets
import streamlit as st
from accounts import db, login
from access import check_access


def setup(c):
    c.execute("""CREATE TABLE IF NOT EXISTS studio_limits(
    id int PRIMARY KEY CHECK(id=1), free int DEFAULT 2, batch int DEFAULT 3,
    minutes int DEFAULT 60, mb int DEFAULT 1024, reward int DEFAULT 1)""")
    c.execute("INSERT INTO studio_limits(id) VALUES(1) ON CONFLICT DO NOTHING")
    c.execute("""CREATE TABLE IF NOT EXISTS studio_codes(
    code text PRIMARY KEY, kind text NOT NULL, amount int NOT NULL, remaining int NOT NULL,
    inviter text UNIQUE REFERENCES clipper_accounts(username))""")
    c.execute("""CREATE TABLE IF NOT EXISTS studio_claims(
    code text REFERENCES studio_codes(code), uname text, uid bigint, referral boolean,
    PRIMARY KEY(code,uname), UNIQUE(code,uid))""")
    c.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS one_invite ON studio_claims(uid) WHERE referral"
    )
    c.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS one_invite_name ON studio_claims(uname) WHERE referral"
    )


def limits(c):
    return c.execute(
        "SELECT free,batch,minutes,mb,reward FROM studio_limits WHERE id=1"
    ).fetchone()


def redeem(url, name, code):
    code = code.strip().upper()
    with db(url) as c:
        row = c.execute(
            "SELECT kind,amount,remaining,inviter FROM studio_codes WHERE code=%s FOR UPDATE",
            (code,),
        ).fetchone()
        if not row or row[2] <= 0:
            raise ValueError("Код неверен или исчерпан.")
        kind, n, _, owner = row
        c.execute(
            "SELECT username FROM clipper_accounts WHERE username=ANY(%s) ORDER BY username FOR UPDATE",
            ([name, owner or name],),
        ).fetchall()
        uid = check_access(c, name)
        if owner:
            n = limits(c)[4]
            if (
                not n
                or owner == name
                or not c.execute(
                    """SELECT 1 FROM clipper_accounts a, clipper_accounts b
                WHERE a.username=%s AND b.username=%s AND a.created_at>b.created_at
                AND a.created_at>now()-interval '24 hours'""",
                    (name, owner),
                ).fetchone()
            ):
                raise ValueError(
                    "Приглашение доступно новому пользователю в первые 24 часа."
                )
            check_access(c, owner)
        if not c.execute(
            "INSERT INTO studio_claims VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING uid",
            (code, name, uid, bool(owner)),
        ).fetchone():
            raise ValueError("Этот бонус уже использован.")
        if kind == "PRO":
            if not c.execute(
                """UPDATE clipper_accounts SET until_at=greatest(until_at,now())+make_interval(days=>%s),
            plan_batch=CASE WHEN until_at>now() THEN plan_batch ELSE (SELECT max_batch FROM studio_plans WHERE key='pro') END,
            plan_key='pro' WHERE username=%s AND (plan_key='pro' OR until_at IS NULL OR until_at<=now())
            AND NOT EXISTS(SELECT FROM studio_orders WHERE uname=%s) RETURNING username""",
                (n, name, name),
            ).fetchone():
                raise ValueError(
                    "Сначала завершите заказ или дождитесь окончания PRO+."
                )
        else:
            c.execute(
                "UPDATE clipper_accounts SET extra_clips=extra_clips+%s WHERE username=%s",
                (n, owner or name),
            )
        c.execute(
            "UPDATE studio_codes SET remaining=remaining-1 WHERE code=%s", (code,)
        )
    return (
        "Бонус начислен пригласившему."
        if owner
        else (f"PRO: +{n} дн." if kind == "PRO" else f"Начислено клипов: {n}")
    )


def profile(url, name):
    with db(url) as c:
        check_access(c, name)
        reward = limits(c)[4]
        c.execute(
            "INSERT INTO studio_codes VALUES(%s,'invite',1,1000000,%s) ON CONFLICT(inviter) DO NOTHING",
            ("REF-" + secrets.token_hex(6).upper(), name),
        )
        code, count = c.execute(
            "SELECT code,1000000-remaining FROM studio_codes WHERE inviter=%s", (name,)
        ).fetchone()
    st.subheader("Приглашения и бонусы")
    if reward:
        st.caption(
            f"Друг вводит код в профиле в первые 24 часа после регистрации. Вам начисляется +{reward} к лимиту STARTER. Приглашено: {count}."
        )
        st.code(code, language=None)
    with st.form("claim", clear_on_submit=True):
        value = st.text_input("Приглашение или промокод", max_chars=40)
        if st.form_submit_button("Активировать"):
            try:
                st.session_state.flash = redeem(url, name, value)
            except ValueError as exc:
                st.warning(str(exc))
            else:
                st.rerun()


def manage(url, name):
    with db(url) as c:
        check_access(c, name, admin=True)
        current = limits(c)
        codes = c.execute(
            "SELECT code,kind,amount,remaining FROM studio_codes WHERE inviter IS NULL ORDER BY code LIMIT 100"
        ).fetchall()
    action = st.radio("Настройки студии", ["Лимиты", "Промокоды"], horizontal=True)
    with st.form("control_" + action):
        if action == "Лимиты":
            labels = [
                "Всего клипов STARTER",
                "STARTER за запуск",
                "Минут на запись",
                "Размер, МБ",
                "Бонус за друга (0 — выкл.)",
            ]
            values = [
                st.number_input(k, a, b, v)
                for k, a, b, v in zip(
                    labels, [0, 1, 1, 1, 0], [100, 12, 60, 1024, 10], current
                )
            ]
            st.caption(
                "Общий лимит STARTER меняется и для существующих аккаунтов. Расход сохраняется."
            )
        else:
            kind = st.selectbox("Награда", ["Клипы", "PRO"])
            amount = st.number_input("Число клипов или дней PRO", 1, 100, 1)
            uses = st.number_input("Количество активаций", 1, 10000, 1)
            values = [kind, amount, uses]
        password = st.text_input("Пароль администратора", type="password")
        reason = st.text_input("Причина изменения", max_chars=300)
        confirm = st.checkbox("Подтверждаю изменение")
        if st.form_submit_button("Сохранить"):
            if not confirm or len(reason.strip()) < 5:
                st.warning("Укажите причину и подтвердите изменение.")
                return
            login(url, name, password, False)
            with db(url) as c:
                c.execute(
                    "SELECT username FROM clipper_accounts WHERE username=%s FOR UPDATE",
                    (name,),
                )
                check_access(c, name, admin=True)
                request = st.session_state.setdefault(
                    "control_nonce", secrets.token_hex(16)
                )
                if not c.execute(
                    "INSERT INTO studio_audit(request_id,actor,target,action,detail) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id",
                    (request, name, name, action, f"{reason}: {values}"),
                ).fetchone():
                    raise ValueError("Уже сохранено.")
                if action == "Лимиты":
                    c.execute(
                        "UPDATE studio_limits SET free=%s,batch=%s,minutes=%s,mb=%s,reward=%s WHERE id=1",
                        values,
                    )
                    msg = "Лимиты обновлены."
                else:
                    code = secrets.token_hex(8).upper()
                    c.execute(
                        "INSERT INTO studio_codes VALUES(%s,%s,%s,%s,NULL)",
                        [code, *values],
                    )
                    msg = "Создан промокод: " + code
            st.session_state.pop("control_nonce", None)
            st.session_state.flash = msg
            st.rerun()
    if action == "Промокоды" and codes:
        st.dataframe(
            [dict(zip(["Код", "Тип", "Награда", "Осталось"], r)) for r in codes]
        )


def charts(url, name):
    import pandas as pd

    with db(url) as c:
        check_access(c, name, admin=True)
        rows = c.execute("""SELECT d::date,
        (SELECT count(*) FROM clipper_accounts WHERE created_at::date=d::date),
        (SELECT count(*) FROM studio_payments WHERE confirmed_at::date=d::date),
        (SELECT coalesce(sum(ready),0) FROM studio_jobs WHERE created_at::date=d::date)
        FROM generate_series(current_date-29,current_date,interval '1 day') d ORDER BY d""").fetchall()
    st.caption("За последние 30 дней")
    st.line_chart(
        pd.DataFrame(
            rows, columns=["Дата", "Регистрации", "Оплаты", "Клипы"]
        ).set_index("Дата")
    )
