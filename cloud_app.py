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
from source import download, inspect_video
from tgcheck import prepare_tg, verified, send, confirm
from engine import render, levels, candidates, select

st.set_page_config(page_title="Clipper • Студия",page_icon="✂",layout="centered")
st.markdown("""<style>
header[data-testid="stHeader"],[data-testid="stToolbar"],[data-testid="stToolbarActions"],
[data-testid="stMainMenu"],#MainMenu,.stDeployButton,[data-testid="stDecoration"]{display:none!important}
.stApp{background:radial-gradient(ellipse at 85% 0%,#172f39,transparent 48%),#0b1017;color:#f3f7fc}
.block-container{padding-top:1.4rem!important;max-width:960px;padding-bottom:4rem}
.mast{display:flex;align-items:center;gap:10px;font:800 23px Arial;letter-spacing:-1px}
.mast b{display:grid;place-items:center;background:#63f3cb;color:#0b171b;border-radius:10px;width:35px;height:35px;font-size:17px}
.mast small{margin-left:auto;font:12px monospace;color:#a8c1cb;letter-spacing:1px}
.poster{isolation:isolate;position:relative;overflow:hidden;border-radius:26px;padding:38px 34px;margin-top:22px;background:linear-gradient(115deg,#152331 36%,#194453 77%,#137c78);border:1px solid #ffffff19}
.poster h1{font:800 clamp(32px,5vw,54px)/1.05 Arial!important;letter-spacing:-.05em;padding:0;color:white}
.poster em{font-style:normal;color:#71f5d1}
.poster p{color:#c2d6df;font-size:15px;margin:17px 0 0;max-width:52%}
.film{position:absolute;right:10%;top:12%;width:16%;height:76%;transform:rotate(10deg);background:linear-gradient(145deg,#a3ffe4,#40cdb4);border-radius:20px;box-shadow:13px 9px 0 #0b414f,26px 18px 0 #ffffff25;display:grid;place-items:center;color:#103b43;font:bold 40px Arial}
.film:after{content:"9 : 16";position:absolute;bottom:12px;font:700 12px monospace}
[data-testid=stForm],[data-testid=stVerticalBlockBorderWrapper]>div:first-child:has(>div[data-testid=stVerticalBlock]){border-radius:20px}
[data-testid=stForm]{background:#121c28;border:1px solid #29394b;padding:24px}
[data-testid=stMetricValue]{color:#71f5d1;font-weight:750}
[data-testid=stProgress] [role=progressbar]>div>div{background:#63f3cb}
.stApp button[kind=primary],.stApp button[kind=primaryFormSubmit]{background:#63f3cb!important;color:#09251e!important;border:0;min-height:48px}
.stApp button[kind=primary]:hover,.stApp button[kind=primaryFormSubmit]:hover{background:#a3ffe4!important}
.stApp button{border-radius:12px}
.stApp a:not([data-testid=stLinkButton] a){color:#71f5d1}
[data-testid=stFormSubmitButton] button{width:100%}
@media(max-width:620px){.poster{padding:24px 18px}.film{display:none}.poster p{max-width:100%}.mast small{font-size:10px}.block-container{padding-inline:16px}}
</style>
<div class="mast"><b>▶</b>Clipper<small style="color:#71f5d1;border:1px solid #39746c;padding:6px 10px;border-radius:24px">БЕТА-ВЕРСИЯ</small></div>
<div class="poster"><div class="film">▶</div><h1>Из стрима —<br><em>в короткий клип</em></h1>
<p>Найдём яркие моменты, сохраним весь кадр и добавим субтитры с подсветкой слов.</p></div>
""",unsafe_allow_html=True)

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

def tg_form(url,current=None):
    ss=st.session_state
    if not all(st.secrets.get(k) for k in ("BOT_NAME","BOT_TOKEN")):
        st.warning("Владелец ещё не подключил Telegram-бота.")
        return
    key="tg:"+("bind:"+current if current else "new")
    token=ss.setdefault(key+":token",secrets.token_urlsafe(24))
    st.caption("Один Telegram — один аккаунт. Сохраняем числовой ID Telegram, не номер телефона.")
    st.link_button("1 · Открыть бота и нажать Start","https://t.me/"+st.secrets["BOT_NAME"].strip().lstrip("@")+"?start="+token)
    st.caption("После Start вернись в эту вкладку. Бот пришлёт код только после шага 2.")
    if st.button("2 · Получить код в Telegram",key=key+":send"):
        ss[key]=send(url,token,st.secrets)
    if key not in ss:
        return
    pending=ss[key]
    st.info("Код отправлен в Telegram. Введи его в этой вкладке в течение 10 минут.")
    with st.form("tg_confirm_"+key,clear_on_submit=True):
        code=st.text_input("Код из Telegram",max_chars=6,autocomplete="one-time-code")
        name=current or st.text_input("Логин",autocomplete="username")
        pw=None if current else st.text_input("Пароль · минимум 10 символов",type="password",autocomplete="new-password")
        remember=not current and st.checkbox("Запомнить вход на 30 дней",value=True)
        if st.form_submit_button("Привязать Telegram" if current else "Завершить регистрацию",type="primary"):
            ss.user=confirm(url,pending,code,name,pw)
            del ss[key]
            if remember:
                ss.session_token=issue(url,ss.user)
                ss.write_cookie=True
            st.rerun()

def studio():
    try:
        url=st.secrets["DATABASE_URL"]
    except (FileNotFoundError,KeyError):
        st.warning("Для запуска студии владелец должен добавить DATABASE_URL в Secrets.")
        return
    ss=st.session_state
    if not ss.get("tg_prepared"):
        prepare(url)
        setup(url)
        prepare_tg(url)
        ss.tg_prepared=True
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
        if mode=="Создать аккаунт":
            tg_form(url)
            return
        with st.form("auth",clear_on_submit=True):
            name=st.text_input("Логин",help="Латиница, цифры и _",autocomplete="username")
            pw=st.text_input("Пароль · минимум 10 символов",type="password",autocomplete="current-password" if mode=="Войти" else "new-password")
            remember=st.checkbox("Запомнить вход на 30 дней на этом устройстве",value=True)
            if st.form_submit_button(mode,type="primary"):
                st.session_state.user=login(url,name,pw,False)
                if remember:
                    ss.session_token=issue(url,ss.user)
                    ss.write_cookie=True
                st.rerun()
        return
    name=st.session_state.user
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
    if not verified(url,name):
        st.subheader("Привяжи Telegram к аккаунту")
        tg_form(url,name)
        return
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
                source=st.file_uploader("Видео до 80 МБ",type=["mp4","mov","mkv","webm","ts","m4v","avi"])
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
                        src=folder/("input"+Path(source.name).suffix.lower())
                        src.write_bytes(source.getbuffer())
                    else:
                        src=download(source,folder)
                    t=inspect_video(src)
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

st.divider()
st.markdown("Поддержка в Telegram · [@clippersupport](https://t.me/clippersupport)")
st.caption("Это бета-версия Clipper. Если заметишь ошибку или захочешь предложить улучшение, напиши нам.")
