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

        # Persistent clip storage: video data + metadata, with TTL
        c.execute("""CREATE TABLE IF NOT EXISTS studio_clips(
            id text PRIMARY KEY, uname text NOT NULL REFERENCES clipper_accounts(username),
            job_id text NOT NULL, clip_index integer NOT NULL,
            data bytea NOT NULL, srt text NOT NULL,
            start_sec real NOT NULL, end_sec real NOT NULL,
            ratio text NOT NULL, quality text NOT NULL,
            captions boolean NOT NULL DEFAULT false,
            ai_reason text, user_prompt text,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL DEFAULT (now() + interval '7 days'))""")
        # Add new columns if table existed before
        c.execute("ALTER TABLE studio_clips ADD COLUMN IF NOT EXISTS ai_reason text")
        c.execute("ALTER TABLE studio_clips ADD COLUMN IF NOT EXISTS user_prompt text")
        c.execute("CREATE INDEX IF NOT EXISTS studio_clips_user_time ON studio_clips(uname, created_at DESC)")
        c.execute("CREATE INDEX IF NOT EXISTS studio_clips_job ON studio_clips(job_id)")
        c.execute("CREATE INDEX IF NOT EXISTS studio_clips_expires ON studio_clips(expires_at)")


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


def save_clips(url, name, job_id, clips):
    """Save rendered clips to persistent storage."""
    require_access(url, name)
    with db(url) as c:
        for idx, clip in enumerate(clips):
            clip_id = f"{job_id}_{idx}"
            c.execute("""INSERT INTO studio_clips(id, uname, job_id, clip_index, data, srt,
                start_sec, end_sec, ratio, quality, captions, ai_reason, user_prompt)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    data=EXCLUDED.data, srt=EXCLUDED.srt,
                    start_sec=EXCLUDED.start_sec, end_sec=EXCLUDED.end_sec,
                    ratio=EXCLUDED.ratio, quality=EXCLUDED.quality, 
                    captions=EXCLUDED.captions, ai_reason=EXCLUDED.ai_reason, 
                    user_prompt=EXCLUDED.user_prompt""",
                (clip_id, name, job_id, idx,
                 clip.get("data"), clip.get("srt", ""),
                 clip.get("start"), clip.get("end"),
                 clip.get("ratio"), clip.get("quality"),
                 clip.get("captions", False),
                 clip.get("ai_reason"), clip.get("user_prompt")))


def load_clips(url, name, job_id=None):
    """Load clips from persistent storage for a user, optionally filtered by job_id."""
    require_access(url, name)
    with db(url) as c:
        c.row_factory = dict_row
        if job_id:
            return c.execute(
                "SELECT * FROM studio_clips WHERE uname=%s AND job_id=%s ORDER BY clip_index",
                (name, job_id)).fetchall()
        return c.execute(
            "SELECT * FROM studio_clips WHERE uname=%s ORDER BY created_at DESC LIMIT 50",
            (name,)).fetchall()


def cleanup_expired_clips(url):
    """Remove clips past their TTL. Call periodically."""
    with db(url) as c:
        c.execute("DELETE FROM studio_clips WHERE expires_at < now()")
