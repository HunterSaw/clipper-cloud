"""One bounded recording round. Worker threads never access Streamlit state."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlsplit
import re
import subprocess
import streamlit as st
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError
from access import require_access


def channels(raw, limit):
    names = list(dict.fromkeys(x.strip().lower().removeprefix("@") for x in raw if x.strip()))
    if not names or any(not re.fullmatch("[a-z0-9_]{1,25}", x) for x in names):
        raise ValueError("Введите Twitch-ники без ссылок и пробелов.")
    if len(names) > min(4, limit):
        raise ValueError(f"Сейчас доступно каналов: {limit}. Уберите лишние ники.")
    return names


def record(nick, folder, seconds, budget):
    opts = dict(quiet=True, no_warnings=True, noplaylist=True, socket_timeout=10,
                extractor_retries=1, retries=1, format="b[protocol^=m3u8][height<=720]")
    try:
        with YoutubeDL(opts) as dl:
            info = dl.extract_info("https://www.twitch.tv/"+nick, download=False)
    except DownloadError as exc:
        if any(s in str(exc).lower() for s in ("offline","not currently live")):
            raise ValueError("Не в эфире") from None
        raise ValueError("Эфир недоступен или закрыт") from None
    if not info or not info.get("is_live"):
        raise ValueError("Нет активного эфира")
    stream = info["url"]
    u = urlsplit(stream)
    if u.scheme != "https" or not (u.hostname or "").endswith((".ttvnw.net",".twitch.tv",".twitchcdn.net",".cloudfront.net")):
        raise ValueError("Неизвестный источник видео")
    path = folder / (nick+".mp4")
    try:
        subprocess.run(["ffmpeg","-nostdin","-v","error","-protocol_whitelist","https,tls,tcp,crypto",
                        "-rw_timeout","15000000","-i",stream,"-t",str(seconds),"-fs",str(budget),
                        "-map","0:v:0","-map","0:a:0","-c","copy","-movflags","+faststart",str(path)],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=seconds+55)
    except (OSError,subprocess.SubprocessError):
        raise ValueError("Запись прервана. Проверьте доступность эфира.") from None
    if not 0 < path.stat().st_size < budget:
        raise ValueError("Достигнут лимит записи. Сократите интервал.")
    return path


def panel(url,name,limit,minutes,mb,process):
    st.subheader("Автопилот · Twitch LIVE")
    st.caption("Один запуск — один клип с каждого доступного эфира. Запись идёт одновременно, монтаж — по очереди. Не закрывайте вкладку.")
    if not limit:
        for note in st.session_state.get("live_notes",[]): st.caption(note)
        st.info("Лимит исчерпан. Готовые клипы можно скачать ниже.")
        return
    with st.form("live_round"):
        saved=st.session_state.get("live_saved",[])
        columns=st.columns(2)
        raw=[columns[i%2].text_input(f"Канал {i+1}",value=saved[i] if i<len(saved) else "",placeholder="Ник Twitch",max_chars=26,key=f"live_nick_{i}") for i in range(limit)]
        seconds=st.selectbox("Записать с текущего момента, сек",[s for s in (45,90,180,300) if s<minutes*60],index=0)
        lang=st.selectbox("Речь",["Русский","Авто","English"])
        camera=st.checkbox("Лицо над игрой · 9:16",value=True)
        st.caption(f"720p · субтитры · до {limit} клипов. Списываются только готовые клипы.")
        consent=st.checkbox("У меня есть права на обработку этих эфиров")
        run=st.form_submit_button("Запустить автопилот →",type="primary",use_container_width=True)
    if not run:
        for note in st.session_state.get("live_notes",[]): st.caption(note)
        return
    if not consent:
        st.warning("Подтвердите права на обработку эфиров.")
        return
    try:
        names=channels(raw,limit)
    except ValueError as exc:
        st.warning(str(exc))
        return
    require_access(url,name)
    st.session_state.live_saved=raw
    notes=st.session_state.live_notes=[]
    slots={nick:st.empty() for nick in names}
    ready=[]
    with TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=4) as pool:
        pending={pool.submit(record,n,Path(tmp),seconds,min(mb,256)*1024**2):n for n in names}
        start=monotonic()
        while pending:
            for n in pending.values():
                slots[n].info(f"@{n} · подключение и запись · {int(monotonic()-start)} с")
            done,_=wait(pending,timeout=3,return_when=FIRST_COMPLETED)
            for task in done:
                nick=pending.pop(task)
                try:
                    path=task.result()
                    slots[nick].info(f"@{nick} · ищем момент")
                    with st.expander("Монтаж · @"+nick,expanded=True):
                        clip=process(url,name,path,"LIVE",1,"9:16","720p",True,30,lang,"tiny",camera=camera,live_channel=nick)
                    ready.append(clip)
                    st.session_state.batch=(len(names),ready)
                    note=f"@{nick} · готово"
                    slots[nick].success(note)
                except (ValueError,OSError,subprocess.SubprocessError,RuntimeError) as exc:
                    note=f"@{nick} · "+(str(exc) if isinstance(exc,ValueError) else "Не удалось обработать эфир")
                    slots[nick].warning(note)
                notes.append(note)
    if ready:
        st.session_state.flash=f"Автопилот: готово {len(ready)} из {len(names)}."
        st.rerun()
    else:
        st.info("Новых клипов нет. Лимит не списан.")
