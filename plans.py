"""Versioned tariff catalog and explicitly reauthenticated administrator actions."""
from accounts import db,login
from access import require_access,check_access
from psycopg.rows import dict_row


def setup_plans(url):
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS studio_plans(
            key text PRIMARY KEY,name text NOT NULL,price_rub integer,
            days integer NOT NULL DEFAULT 30,max_batch integer NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            CHECK(price_rub IS NULL OR price_rub>0),CHECK(days BETWEEN 1 AND 365),CHECK(max_batch BETWEEN 1 AND 12))""")
        c.execute("""INSERT INTO studio_plans(key,name,price_rub,max_batch)
            VALUES ('pro','PRO',100,6),('pro_plus','PRO+',NULL,12) ON CONFLICT DO NOTHING""")
        c.execute("ALTER TABLE clipper_accounts ADD COLUMN IF NOT EXISTS plan_key text NOT NULL DEFAULT 'pro'")
        c.execute("ALTER TABLE clipper_accounts ADD COLUMN IF NOT EXISTS plan_batch integer NOT NULL DEFAULT 6")


def catalog(url,name,*,admin=False):
    require_access(url,name,admin=admin)
    with db(url) as c:
        c.row_factory=dict_row
        return c.execute("SELECT * FROM studio_plans ORDER BY max_batch,key").fetchall()


def current(url,name):
    require_access(url,name)
    with db(url) as c:
        c.row_factory=dict_row
        row=c.execute("""SELECT a.until_at,a.plan_key,a.plan_batch,p.name,
            coalesce(a.until_at>now(),false) AS active
            FROM clipper_accounts a LEFT JOIN studio_plans p ON p.key=a.plan_key
            WHERE username=%s""",(name,)).fetchone()
        if not row['active']:
            batch=c.execute("SELECT batch FROM studio_limits WHERE id=1").fetchone()["batch"]
            return dict(key='free',name='STARTER',max_batch=batch,until_at=None,active=False)
        return dict(key=row['plan_key'],name=row['name'] or 'PRO',max_batch=row['plan_batch'],until_at=row['until_at'],active=True)


def configure(url,actor,password,key,price,days,batch,enabled,reason,request_id):
    require_access(url,actor,admin=True)
    login(url,actor,password,False)
    if key not in ('pro','pro_plus') or not isinstance(price,int) or not 1<=price<=100000 or not 1<=days<=365 or not 1<=batch<=12:
        raise ValueError('Проверьте цену (1–100000 ₽), срок (1–365 дней) и число клипов (1–12).')
    if not 5<=len(reason.strip())<=500:
        raise ValueError('Укажите причину: 5–500 символов.')
    with db(url) as c:
        c.execute('SELECT username FROM clipper_accounts WHERE username=%s FOR UPDATE',(actor,))
        check_access(c,actor,admin=True)
        if not c.execute("INSERT INTO studio_audit(request_id,actor,target,action,detail) VALUES (%s,%s,%s,'configure_plan',%s) ON CONFLICT DO NOTHING RETURNING id",(request_id,actor,key,f'{reason}; price={price}; days={days}; batch={batch}; enabled={enabled}')).fetchone():
            raise ValueError('Это изменение уже выполнено.')
        c.execute('UPDATE studio_plans SET price_rub=%s,days=%s,max_batch=%s,enabled=%s WHERE key=%s',(price,days,batch,bool(enabled),key))


def assign(url,actor,password,target,key,days,reason,request_id):
    require_access(url,actor,admin=True)
    login(url,actor,password,False)
    if key not in ('free','pro','pro_plus') or not isinstance(days,int) or not 1<=days<=365:
        raise ValueError('Некорректный тариф или срок.')
    if not 5<=len(reason.strip())<=500:
        raise ValueError('Укажите причину: 5–500 символов.')
    target=target.strip().lower()
    with db(url) as c:
        c.execute('SELECT username FROM clipper_accounts WHERE username=ANY(%s) ORDER BY username FOR UPDATE',([actor,target],))
        check_access(c,actor,admin=True)
        if not c.execute('SELECT 1 FROM clipper_accounts WHERE username=%s',(target,)).fetchone():
            raise ValueError('Пользователь не найден.')
        if key=='free' and c.execute('SELECT 1 FROM studio_owners WHERE uname=%s',(target,)).fetchone():
            raise ValueError('Нельзя понизить администратора до бесплатного тарифа.')
        plan=c.execute('SELECT max_batch FROM studio_plans WHERE key=%s',(key,)).fetchone() if key!='free' else (3,)
        if not plan:
            raise ValueError('Тариф не найден.')
        if not c.execute("INSERT INTO studio_audit(request_id,actor,target,action,detail) VALUES (%s,%s,%s,'assign_plan',%s) ON CONFLICT DO NOTHING RETURNING id",(request_id,actor,target,f'{reason}; tariff={key}; days={days}')).fetchone():
            raise ValueError('Это изменение уже выполнено.')
        if key=='free':
            c.execute('UPDATE clipper_accounts SET until_at=now() WHERE username=%s',(target,))
        else:
            c.execute("""UPDATE clipper_accounts SET until_at=CASE WHEN plan_key=%s THEN greatest(now(),until_at) ELSE now() END+make_interval(days=>%s),plan_key=%s,plan_batch=%s WHERE username=%s""",(key,days,key,plan[0],target))
