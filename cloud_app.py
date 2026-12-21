from pathlib import Path
from tempfile import TemporaryDirectory
import math
import zipfile
import xml.etree.ElementTree as ET
import subprocess
import streamlit as st
import psycopg
from faster_whisper import WhisperModel
from accounts import login, prepare, restore, issue, revoke, owner, gift
from streamlit_cookies_controller import CookieController
import secrets
from billing import setup, state, finish, offers
from source import download
from engine import render, levels, candidates, select

st.set_page_config(page_title="Clipper • Студия",page_icon="✂",layout="centered")
st.markdown("""<style>
.stApp{background:radial-gradient(ellipse at 85% 0%,#262043,transparent 48%),#101017;color:#f5f4ff}
header[data-testid=stHeader]{background:transparent}
.block-container{padding-top:3.5rem;max-width:920px}
h1{font-size:clamp(36px,6vw,62px)!important;letter-spacing:-.05em;line-height:1.04!important}
h1 span{color:#c6fa68}
div[data-testid=stVerticalBlockBorderWrapper]{border-radius:22px}
button[kind=primary]{background:#c6fa68!important;color:#141a0d!important;border:0;font-weight:750;min-height:48px}
.stButton button,.stDownloadButton button{border-radius:14px}
.brand{font-weight:900;letter-spacing:.12em;font-size:15px}
.brand b{color:#c6fa68;font-size:23px}
.wave{display:flex;align-items:center;gap:4px;height:62px;overflow:hidden;margin:20px 0}
.wave i{flex:1;border-radius:6px;background:#514972}
.wave i:nth-child(n+32):nth-child(-n+58){background:#c6fa68}
</style>""",unsafe_allow_html=True)
st.markdown('<div class="brand"><b>◩</b> CLIPPER　 /　 СТУДИЯ</div><h1>Длинное видео.<br><span>Один яркий момент.</span></h1>',unsafe_allow_html=True)
st.write("Выберем фрагмент с речью и добавим субтитры. Весь кадр останется в ролике.")
st.markdown('<div class="wave">'+''.join(f'<i style="height:{8+int(49*abs(math.sin(i*3.8)*math.cos(i*.22)))}px"></i>' for i in range(92))+'</div>',unsafe_allow_html=True)

def offer_text(path):
    with zipfile.ZipFile(path) as doc:
        root=ET.fromstring(doc.read("word/document.xml"))
    lines=[]
    counts=[0]*9
    for p in root.findall(".//{*}p"):
        line="".join(t.text or "" for t in p.findall(".//{*}t")).strip()
        if not line:
            continue
        num=p.find("./{*}pPr/{*}numPr")
        if num is not None:
            level=int(next(iter(num.find("{*}ilvl").attrib.values())))
            if next(iter(num.find("{*}numId").attrib.values()))=="1":
                counts[level]+=1
                counts[level+1:]=[0]*(8-level)
                line=".".join(map(str,counts[:level+1]))+". "+line
            else:
                line="• "+line
        lines.append(line)
    return "\n\n".join(lines)

offer=Path(__file__).with_name("oferta.docx")
if not offer.is_file():
    st.error("В корне репозитория не хватает файла oferta.docx.")
    st.stop()
with st.expander("Публичная оферта · Читать и скачать",expanded=st.query_params.get("offer")=="1"):
    with st.container(height=380):
        st.text(offer_text(offer))
    st.download_button("Скачать оферту (.docx)",offer.read_bytes(),"oferta.docx",
                       "application/vnd.openxmlformats-officedocument.wordprocessingml.document")

@st.cache_resource
def model():
    return WhisperModel("tiny",device="cpu",compute_type="int8",cpu_threads=2)

def studio():
    try:
        url=st.secrets["DATABASE_URL"]
    except (FileNotFoundError,KeyError):
        st.warning("Для запуска студии владелец должен добавить DATABASE_URL в Secrets.")
        return
    ss=st.session_state
    if not ss.get("prepared"):
        prepare(url)
        ss.prepared=True
    cookie="__Host-clipper_login"
    if "session_token" not in ss:
        ss.session_token=st.context.cookies.get(cookie)
    if ss.pop("write_cookie",False):
        CookieController().set(cookie,ss.session_token or "deleted",
            max_age=2592000 if ss.session_token else 0,secure=True,same_site="lax")
    if ss.session_token:
        saved=restore(url,ss.session_token)
        if saved:
            ss.user=saved
        else:
            ss.clear()
            ss.session_token=None
    if "user" not in st.session_state:
        st.subheader("Два первых клипа бесплатно")
        st.caption("+1 клип за Telegram · Безлимит за 100 ₽ в месяц.")
        mode=st.radio("Аккаунт",["Войти","Создать аккаунт"],horizontal=True)
        with st.form("auth",clear_on_submit=True):
            name=st.text_input("Логин",help="Латиница, цифры и _",autocomplete="username")
            pw=st.text_input("Пароль · минимум 10 символов",type="password",autocomplete="current-password" if mode=="Войти" else "new-password")
            remember=st.checkbox("Запомнить вход на 30 дней на этом устройстве",value=True)
            if st.form_submit_button(mode,type="primary"):
                st.session_state.user=login(url,name,pw,mode=="Создать аккаунт")
                if remember:
                    ss.session_token=issue(url,ss.user)
                    ss.write_cookie=True
                st.rerun()
        return
    name=st.session_state.user
    setup(url)
    used,active,until,bonus=state(url,name)
    limit=2+int(bonus)
    left,right=st.columns([4,1])
    remaining=max(0,limit-used)
    left.metric("Осталось нарезок", "∞ Безлимит" if active else f"{remaining} из {limit}")
    if active:
        left.caption(f"{name} · PRO до {until:%d.%m.%Y %H:%M %Z} · до 6 за раз")
    else:
        left.progress(remaining/limit)
        left.caption(f"{name} · 2 стартовые нарезки · "+("бонус Telegram получен" if bonus else "+1 за Telegram"))
    if right.button("Выйти"):
        revoke(url,ss.session_token)
        st.session_state.clear()
        ss.session_token=None
        ss.write_cookie=True
        st.rerun()
    if owner(url,name):
        with st.expander("Администратор · Подарить PRO"):
            if ss.get("gift_message"):
                st.success(ss.pop("gift_message"))
            nonce=ss.setdefault("gift_nonce",secrets.token_hex(16))
            with st.form("gift_"+nonce,clear_on_submit=True):
                target=st.text_input("Логин получателя")
                days=st.selectbox("Срок в днях",[1,7,30,90,365],index=2)
                confirm=st.text_input("Твой пароль администратора",type="password")
                if st.form_submit_button("Выдать PRO бесплатно"):
                    end=gift(url,name,confirm,target,days,nonce)
                    ss.gift_message=f"{target.strip().lower()} · PRO до {end:%d.%m.%Y %H:%M %Z}"
                    del ss.gift_nonce
                    st.rerun()
    if not active:
        st.markdown("[Открыть публичную оферту перед оплатой](https://clipper-streams.streamlit.app/?offer=1)")
        offers(url,name,bonus)
    if active or used<limit:
        with st.container(border=True):
            mode=st.radio("Источник",["Файл","Ссылка"],horizontal=True)
            if mode=="Файл":
                source=st.file_uploader("Видео до 80 МБ",type=["mp4","mov","mkv","webm"])
            else:
                source=st.text_input("YouTube или запись Twitch",placeholder="https://www.youtube.com/watch?v=…").strip()
            st.caption("От 30 секунд до 35 минут · Только записи, на которые у тебя есть права")
            count=st.selectbox("Сколько клипов сделать?",list(range(1,1+(6 if active else limit-used))))
            if not active:
                st.caption(f"Если готовы все выбранные клипы, останется: {remaining-count} из {limit}.")
            st.caption("Моменты не пересекаются. Если их меньше, получишь только найденные."+
                       (" PRO: до 6 за раз." if active else " Один готовый клип = одна нарезка."))
            if st.button("Начать нарезку →",type="primary",disabled=not source,use_container_width=True):
                with TemporaryDirectory() as tmp:
                    folder=Path(tmp)
                    bar=st.progress(5,"Подготовка записи")
                    if mode=="Файл":
                        src=folder/"input.mp4"
                        src.write_bytes(source.getbuffer())
                    else:
                        src=download(source,folder)
                    t=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(src)],timeout=25))
                    if not 30<=t<=2100:
                        raise ValueError("Выбери запись от 30 секунд до 35 минут.")
                    bar.progress(12,"Распознаём речь")
                    segs,_=model().transcribe(str(src),word_timestamps=True,vad_filter=True)
                    words=[]
                    for seg in segs:
                        words.extend((w.start,w.end,w.word.strip()) for w in seg.words or [] if w.word.strip())
                        bar.progress(min(74,12+int(62*seg.end/t)),"Распознаём речь")
                    bar.progress(76,"Ищем выразительный фрагмент")
                    clips=select(candidates(words,t,levels(src)),count,"",lambda _:None)
                    if not clips:
                        raise ValueError("Не нашли речь. Попробуй другую запись.")
                    results=[]
                    for i,clip in enumerate(clips,1):
                        bar.progress(80+int(19*(i-1)/len(clips)),f"Монтаж клипа {i} из {len(clips)}")
                        out=folder/f"short_{i}.mp4"
                        try:
                            render(src,out,words,*clip,compact=True)
                            data=out.read_bytes()
                        except (OSError,subprocess.CalledProcessError):
                            continue
                        if not data:
                            continue
                        if not finish(url,name):
                            break
                        results.append((data,clip))
                        st.session_state.batch=(count,results)
                    if not results:
                        raise ValueError("Нет готовых клипов. Проверь видео и остаток нарезок.")
                st.rerun()
    requested,ready=st.session_state.get("batch",(0,[]))
    if ready:
        st.subheader(f"Готово: {len(ready)} из {requested}")
        if len(ready)<requested:
            st.caption("Не все фрагменты удалось найти или собрать. Учтены только готовые клипы.")
    for i,(data,(a,b)) in enumerate(ready,1):
        with st.container(border=True):
            video,info=st.columns([2,3])
            video.video(data)
            info.subheader(f"Клип №{i}")
            info.write(f"{b-a:.0f} секунд · 9:16 · MP4")
            info.caption(f"В оригинале: {int(a)//60}:{int(a)%60:02} — {int(b)//60}:{int(b)%60:02}")
            info.download_button("Скачать MP4",data,f"clipper_{i:02}.mp4","video/mp4",type="primary",key=f"download_{i}")
            info.caption("Скачай до выхода из аккаунта или обновления страницы.")
try:
    studio()
except ValueError as e:
    st.error(str(e))
except psycopg.Error:
    st.error("Нет связи с базой аккаунтов. Проверь DATABASE_URL и доступность базы.")
except Exception:
    st.error("Обработка остановилась. Проверь формат и наличие звука или попробуй более короткий MP4.")
