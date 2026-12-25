from pathlib import Path
import streamlit as st
import session_bridge
from streamlit.testing.v1 import AppTest
from test_integration import database


APP=str(Path(__file__).resolve().parents[1]/"cloud_app.py")


def app(monkeypatch, database, user=None):
    monkeypatch.setattr(session_bridge,'browser_session',lambda command=None:{'ready':True})
    monkeypatch.setattr(st.secrets,"_secrets",{"DATABASE_URL":database,"BOT_NAME":"clipper_test_bot","BOT_TOKEN":"test-not-a-real-token"})
    at=AppTest.from_file(APP,default_timeout=20)
    at.session_state["session_token"]=None
    if user:
        at.session_state["user"]=user
    at.run()
    assert not at.exception
    return at


def test_anonymous_gate(monkeypatch,database):
    at=app(monkeypatch,database)
    assert any(r.label=="Аккаунт" for r in at.radio)
    assert not at.get("file_uploader")
    assert not any(r.label=="Навигация" for r in at.radio)


def test_unlinked_gate(monkeypatch,database):
    at=app(monkeypatch,database,"unlinked")
    assert at.error
    assert not at.get("file_uploader")
    assert not any(r.label=="Навигация" for r in at.radio)


def test_member_studio(monkeypatch,database):
    at=app(monkeypatch,database,"member")
    assert not at.error
    assert at.get("file_uploader")
    nav=next(r for r in at.radio if r.label=="Навигация")
    assert "Админ-панель" not in nav.options
    assert not any(b.label=="Админ-панель" for b in at.button)
    nav.set_value("История").run()
    assert not at.exception
    nav=next(r for r in at.radio if r.label=="Навигация")
    nav.set_value("Тарифы и оплата").run()
    assert not at.exception and not at.error
    nav=next(r for r in at.radio if r.label=="Навигация")
    nav.set_value("Профиль").run()
    assert not at.exception and not at.error


def test_submit_link(monkeypatch, database):
    import source
    calls = []
    def download(link, folder, report, *, window, byte_limit):
        assert byte_limit == 1024**3
        assert window == (0, 900)
        calls.append(link)
        report(.5)
        raise source.SourceDownloadError("Тест загрузки", "SOURCE_HTTP_403")
    monkeypatch.setattr(source, "download", download)
    at = app(monkeypatch, database, "member")
    next(r for r in at.radio if r.label == "Источник").set_value("Ссылка").run()
    at.text_input(key="vod_link").set_value("youtu.be/dQw4w9WgXcQ")
    next(c for c in at.checkbox if "права" in c.label).check()
    next(b for b in at.button if "Создать клипы" in b.label).click().run()
    assert not at.exception and not calls
    assert any("временно отключены" in e.value for e in at.error)
    at.text_input(key="vod_link").set_value("twitch.tv/videos/123456")
    next(b for b in at.button if "Создать клипы" in b.label).click().run()
    assert not at.exception and calls == ["twitch.tv/videos/123456"]
    assert any("SOURCE_HTTP_403" in c.value for c in at.caption)


def test_edit_and_notify(monkeypatch,database):
    import source, tgcheck, sys, subprocess, shutil, pytest
    from types import SimpleNamespace as NS
    from accounts import db
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg required")
    sent=[]
    monkeypatch.setattr(tgcheck,"call",lambda settings,method,**kw:sent.append((method,kw["chat_id"])))
    def download(link,folder,report,**options):
        path=folder/"input.mp4"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=s=320x180:d=3","-f","lavfi","-i","sine=duration=3","-c:v","libx264","-c:a","aac",str(path)],check=True)
        return path
    monkeypatch.setattr(source,"download",download)
    seg=NS(end=2.7,words=[NS(start=.2,end=.9,word="Привет"),NS(start=1.2,end=2.5,word="мир!")])
    monkeypatch.setitem(sys.modules,"faster_whisper",NS(WhisperModel=lambda *a,**k:NS(transcribe=lambda *a,**k:([seg],None))))
    st.cache_resource.clear()
    at=app(monkeypatch,database,"member")
    next(r for r in at.radio if r.label=="Источник").set_value("Ссылка").run()
    at.text_input(key="vod_link").set_value("twitch.tv/videos/123456")
    for c in at.checkbox:
        if "права" in c.label or "Уведомить" in c.label: c.check()
    next(b for b in at.button if "Создать клипы" in b.label).click().run()
    assert not at.exception and not at.error and sent==[("sendMessage",123)]
    first=at.session_state["batch"][1][0]["data"]
    at.text_area[0].set_value("Привет\nTwitch!")
    next(s for s in at.slider if "Границы" in s.label).set_value((.1,2.8))
    next(b for b in at.button if "Применить без" in b.label).click().run()
    item=at.session_state["batch"][1][0]
    assert not at.exception and not at.error and item["data"]!=first and "Twitch!" in item["srt"]
    assert len(sent)==1
    with db(database) as c:
        assert c.execute("SELECT used FROM clipper_accounts WHERE username='member'").fetchone()==(1,)
    st.cache_resource.clear()


def test_admin_sections(monkeypatch,database):
    at=app(monkeypatch,database,"owner")
    next(r for r in at.radio if r.label=="Навигация").set_value("Админ-панель").run()
    assert not at.exception and not at.error
    for section in ("Пользователи","Тарифы","Платежи","Задания","Журнал","Диагностика","Лимиты и промокоды"):
        next(r for r in at.selectbox if r.label=="Раздел управления").set_value(section).run()
        assert not at.exception and not at.error,section
    at.button(key="admin_shortcut").click().run()
    assert at.get("file_uploader")
    at.button(key="admin_shortcut").click().run()
    assert any(s.label=="Раздел управления" for s in at.selectbox)
