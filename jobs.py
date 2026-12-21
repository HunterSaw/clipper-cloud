from accounts import db
from access import require_access, check_access
from psycopg.types.json import Jsonb
from psycopg.rows import dict_row


def prepare_jobs(url):
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS studio_jobs(
            id text PRIMARY KEY, uname text NOT NULL REFERENCES clipper_accounts(username),
            source_name text NOT NULL, requested integer NOT NULL, ready integer NOT NULL DEFAULT 0,
            status text NOT NULL DEFAULT 'processing', clips jsonb NOT NULL DEFAULT '[]',
            created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz)""")
        c.execute("CREATE INDEX IF NOT EXISTS studio_jobs_user_time ON studio_jobs(uname,created_at DESC)")


def begin(url, name, job_id, source, count):
    require_access(url, name)
    with db(url) as c:
        c.execute("INSERT INTO studio_jobs(id,uname,source_name,requested) VALUES (%s,%s,%s,%s)",
                  (job_id, name, source[:250], count))


def complete(url, name, job_id, clips, status):
    with db(url) as c:
        check_access(c, name)
        c.execute("UPDATE studio_jobs SET clips=%s,ready=%s,status=%s,finished_at=now() WHERE id=%s AND uname=%s",
                  (Jsonb(clips), len(clips), status, job_id, name))


def history(url, name):
    require_access(url, name)
    with db(url) as c:
        c.row_factory = dict_row
        return c.execute("SELECT * FROM studio_jobs WHERE uname=%s ORDER BY created_at DESC LIMIT 100", (name,)).fetchall()
