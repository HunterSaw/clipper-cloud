"""Persistent opt-in watches; no browser session state in the worker."""
import logging
import secrets
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
import streamlit as st
from yt_dlp import YoutubeDL
from accounts import db
from access import check_access
from billing import charge_clip
from autopilot import channels, record


def setup(url):
    with db(url) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS studio_watch(
            uname text REFERENCES clipper_accounts(username), nick text,
            generation text NOT NULL, enabled boolean DEFAULT true,
            due timestamptz DEFAULT now(), checked timestamptz,
            status text DEFAULT 'В очереди', broadcast text, video bytea,
            saved timestamptz, PRIMARY KEY(uname,nick))""")
        c.execute("CREATE INDEX IF NOT EXISTS watch_due ON studio_watch(due) WHERE enabled")


def configure(url,name,raw):
    with db(url) as c:
        c.execute("SELECT username FROM clipper_accounts WHERE username=%s FOR UPDATE",(name,))
        check_access(c,name)
        c.execute("UPDATE studio_watch SET enabled=false,generation=%s,status='Остановлено' WHERE uname=%s",
                  (secrets.token_hex(12),name))
        for nick in channels(raw,4) if raw else []:
            c.execute("""INSERT INTO studio_watch(uname,nick,generation) VALUES(%s,%s,%s)
                ON CONFLICT(uname,nick) DO UPDATE SET enabled=true,generation=excluded.generation,
                due=now(),status='В очереди'""",(name,nick,secrets.token_hex(12)))
        c.execute("DELETE FROM studio_watch WHERE uname=%s AND NOT enabled AND video IS NULL",(name,))


class Job:
    def __init__(self,url,name,nick,gen):
        self.url,self.name,self.nick,self.gen=url,name,nick,gen
        self.key=(name,nick,gen)

    def progress(self,*args):
        pass

    def status(self,text):
        with db(self.url) as c:
            c.execute("""UPDATE studio_watch SET checked=now(),due=now()+interval '5 minutes',
                status=%s WHERE uname=%s AND nick=%s AND generation=%s AND enabled""",(text,*self.key))

    def save(self,data):
        if len(data)>24*1024**2:
            raise ValueError("Клип слишком большой")
        with db(self.url) as c:
            c.execute("SELECT username FROM clipper_accounts WHERE username=%s FOR UPDATE",(self.name,))
            row=c.execute("""SELECT broadcast FROM studio_watch WHERE uname=%s AND nick=%s
                AND generation=%s AND enabled FOR UPDATE""",self.key).fetchone()
            if not row or row[0]==self.stream or not charge_clip(c,self.name):
                return False
            c.execute("""UPDATE studio_watch SET video=%s,broadcast=%s,saved=now(),status='Готово'
                WHERE uname=%s AND nick=%s AND generation=%s""",(data,self.stream,*self.key))
        return True


def tick(url,process,token):
    with db(url) as c:
        c.execute("""UPDATE studio_watch SET video=NULL WHERE video IS NOT NULL
                     AND saved<now()-interval '24 hours'""")
        row=c.execute("""SELECT uname,nick,broadcast FROM studio_watch WHERE enabled
            AND due<=now() ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED""").fetchone()
        if not row:
            return False
        name,nick,previous=row
        gen=secrets.token_hex(12)
        c.execute("""UPDATE studio_watch SET generation=%s,due=now()+interval '15 minutes',
            checked=now(),status='Проверяем эфир' WHERE uname=%s AND nick=%s""",(gen,name,nick))
    job=Job(url,name,nick,gen)
    try:
        with db(url) as c:
            uid=check_access(c,name)
            allowed,mb=c.execute("""SELECT coalesce(until_at>now(),false) OR
                used<free+extra_clips+CASE WHEN EXISTS(SELECT FROM studio_bonus WHERE uname=username)
                THEN 1 ELSE 0 END,mb FROM clipper_accounts CROSS JOIN studio_limits WHERE username=%s""",(name,)).fetchone()
        if not allowed:
            job.status("Пауза: нет доступных клипов")
            return True
        with YoutubeDL(dict(quiet=True,no_warnings=True,socket_timeout=8,extractor_retries=0)) as dl:
            info=dl.extract_info("https://www.twitch.tv/"+nick,download=False)
        if not info.get("is_live") or not info.get("id"):
            job.status("Не в эфире")
            return True
        job.stream=str(info["id"])
        if previous==job.stream:
            job.status("Эфир уже обработан")
            return True
        with TemporaryDirectory() as tmp:
            path=record(nick,Path(tmp),45,min(mb,128)*1024**2)
            process(url,name,path,"LIVE",1,"9:16","720p",True,30,"Авто","tiny",
                    live_channel=nick,background=job)
        job.status("Клип готов")
        if token:
            from tgcheck import call
            try:
                call({"BOT_TOKEN":token},"sendMessage",chat_id=uid,
                     text=f"Clipper: клип @{nick} готов. Скачайте в Автопилоте в течение 24 часов.")
            except ValueError:
                job.status("Клип готов · Telegram недоступен")
    except Exception as exc:
        offline=any(s in str(exc).lower() for s in ("not currently live","offline"))
        job.status("Не в эфире" if offline else "Не удалось обработать · повтор через 5 мин")
    return True


@st.cache_resource
def start(url,_process,_token):
    signal=threading.Event()
    def loop():
        while True:
            try:
                more=tick(url,_process,_token)
            except Exception:
                logging.warning("Watch scheduler temporarily unavailable")
                more=False
            signal.wait(2 if more else 60)
            signal.clear()
    threading.Thread(target=loop,name="clipper-watch",daemon=True).start()
    return signal


def controls(url,name,limit,monitor):
    with db(url) as c:
        check_access(c,name)
        rows=c.execute("""SELECT nick,enabled,status,checked,video IS NOT NULL AND
            saved>now()-interval '24 hours' FROM studio_watch WHERE uname=%s ORDER BY nick""",(name,)).fetchall()
    st.subheader("Фоновое наблюдение Twitch")
    st.caption("Можно закрыть вкладку. Проверка примерно каждые 5 минут, пока сервер работает. После сна — с пробуждения сайта. Один клип на эфир из 45 секунд записи. Последний MP4 каждого канала доступен до 24 часов.")
    active=[n for n,on,*_ in rows if on]
    if active and st.button("Остановить наблюдение"):
        configure(url,name,[])
        st.rerun()
    for nick,on,status,checked,available in rows:
        if on or available:
            st.write(f"@{nick} · {status}"+(f" · {checked:%d.%m %H:%M %Z}" if checked else ""))
        if available and st.button("Получить MP4 · @"+nick):
            with db(url) as c:
                check_access(c,name)
                row=c.execute("SELECT video FROM studio_watch WHERE uname=%s AND nick=%s AND saved>now()-interval '24 hours'",(name,nick)).fetchone()
            if row and row[0]:
                st.download_button("Скачать MP4",bytes(row[0]),nick+".mp4","video/mp4",on_click="ignore")
    with st.expander("Настроить наблюдение",expanded=not active):
        with st.form("watch_setup"):
            raw=st.text_input("Ники через запятую",", ".join(active),max_chars=120)
            consent=st.checkbox("Имею права на эфиры и разрешаю автоматическое списание за каждый готовый клип и уведомления Telegram")
            if st.form_submit_button("Включить наблюдение"):
                try:
                    if not consent: raise ValueError("Подтвердите условия фоновой обработки.")
                    configure(url,name,channels(raw.split(","),limit))
                except ValueError as exc:
                    st.warning(str(exc))
                else:
                    monitor.set()
                    st.rerun()
    st.button("Обновить статусы")
    st.divider()
