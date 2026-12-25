from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile
import io
import xml.etree.ElementTree as ET
import subprocess
import secrets
import logging
import streamlit as st
import psycopg
from accounts import login, prepare, restore, issue, renew, revoke, owner
from session_bridge import browser_session
from billing import setup, state, finish, offers
import source as video_source
from source import canonical, download, inspect_video, validate_duration, MAX_BYTES
from tgcheck import prepare_tg, verified, send, confirm
from access import require_access
from engine import render, levels, candidates, select, srt
import jobs
import admin
import ui
import plans
import community
from accounts import db

st.set_page_config(page_title="Clipper · Creator Workspace", page_icon="✂", layout="wide")
ui.style()
ui.brand()


def offer_text(path):
    with zipfile.ZipFile(path) as doc:
        root = ET.fromstring(doc.read("word/document.xml"))
    return "\n\n".join("".join(t.text or "" for t in p.findall(".//{*}t")).strip()
                       for p in root.findall(".//{*}p") if any(t.text for t in p.findall(".//{*}t")))


def legal():
    with st.expander("Публичная оферта · читать и скачать", expanded=st.query_params.get("offer") == "1"):
        offer = Path(__file__).with_name("oferta.docx")
        if not offer.is_file():
            st.warning("Файл оферты отсутствует. Оплата недоступна до его восстановления.")
            return
        with st.container(height=300):
            st.text(offer_text(offer))
        st.download_button("Скачать оферту", offer.read_bytes(), "oferta.docx",
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@st.cache_resource(max_entries=1)
def model(size):
    from faster_whisper import WhisperModel
    return WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=2)


def logout(url):
    ss = st.session_state
    revoke(url, ss.get("session_token"))
    ss.clear()
    ss.session_token = None
    ss.cookie_write = {'token':None,'nonce':secrets.token_hex(12)}
    st.rerun()


def authorize(url, name, remember):
    require_access(url, name)
    ss = st.session_state
    ss.user = name
    ss.pop("pending_user", None)
    ss.pop("pending_remember", None)
    if remember:
        ss.session_token = issue(url, name)
        ss.cookie_write = {'token':ss.session_token,'nonce':secrets.token_hex(12)}
    else:
        ss.session_token=None
        ss.cookie_write={'token':None,'nonce':secrets.token_hex(12)}
    st.rerun()


def tg_form(url, current=None):
    ss = st.session_state
    if not all(st.secrets.get(k) for k in ("BOT_NAME", "BOT_TOKEN")):
        st.error("Вход закрыт: администратор ещё не настроил Telegram-бота.")
        return
    key = "tg:" + (current or "new")
    token = ss.setdefault(key + ":token", secrets.token_urlsafe(24))
    st.caption("Один Telegram — один аккаунт. Номер телефона не нужен.")
    st.link_button("1. Открыть бота и нажать Start", "https://t.me/" +
                   st.secrets["BOT_NAME"].strip().lstrip("@") + "?start=" + token,
                   use_container_width=True)
    st.caption("Вернитесь сюда после Start и запросите код. Бот работает только с этим сайтом.")
    if st.button("2. Получить код в Telegram", key=key + ":send", use_container_width=True):
        try:
            ss[key] = send(url, token, st.secrets)
        except ValueError as exc:
            st.error(str(exc))
    if key not in ss:
        return
    st.info("Код отправлен. Он действует 10 минут; доступно 5 попыток.")
    with st.form("tg_confirm_" + key, clear_on_submit=False):
        code = st.text_input("Код из Telegram", max_chars=6, autocomplete="one-time-code")
        name = current or st.text_input("Логин", autocomplete="username")
        pw = None if current else st.text_input("Пароль · 10–128 символов", type="password", autocomplete="new-password")
        remember = ss.get("pending_remember", False) if current else st.checkbox("Запомнить вход на 30 дней", value=True)
        if st.form_submit_button("Подтвердить и открыть студию", type="primary", use_container_width=True):
            try:
                result = confirm(url, ss[key], code, name, pw)
                del ss[key]
                ss.pop(key + ":token", None)
                authorize(url, result, remember)
            except ValueError as exc:
                st.error(str(exc))


def auth_screen(url):
    ui.hero()
    left, right = st.columns([1.2, 1], gap="large")
    with left:
        st.markdown("### Один аккаунт. Вся ваша студия.")
        st.caption("Доступ только с подтверждённым Telegram. Новые аккаунты получают 2 бесплатных клипа.")
        ui.features()
    with right:
        with st.container(border=True):
            if st.session_state.get("pending_user"):
                st.subheader("Подтвердите Telegram")
                st.caption("Пароль проверен. До привязки кабинет и все функции закрыты.")
                tg_form(url, st.session_state.pending_user)
                if st.button("Вернуться к входу"):
                    st.session_state.pop("pending_user", None)
                    st.rerun()
            else:
                mode = st.radio("Аккаунт", ["Войти", "Регистрация"], horizontal=True)
                if mode == "Регистрация":
                    tg_form(url)
                else:
                    with st.form("auth"):
                        name = st.text_input("Логин", autocomplete="username")
                        pw = st.text_input("Пароль", type="password", autocomplete="current-password")
                        remember = st.checkbox("Запомнить вход на 30 дней", value=True)
                        if st.form_submit_button("Войти в студию →", type="primary", use_container_width=True):
                            try:
                                name = login(url, name, pw, False)
                                if verified(url, name):
                                    authorize(url, name, remember)
                                st.session_state.pending_user = name
                                st.session_state.pending_remember = remember
                                st.rerun()
                            except ValueError as exc:
                                st.error(str(exc))
    legal()


def process(url, name, source, mode, count, ratio, quality, captions, seconds, language, size, window=None, notify=False, camera=False):
    with db(url) as conn:
        free,batch,minutes,mb,_=community.limits(conn)
    used, active, until, bonus, extra = state(url, name)
    entitlement=plans.current(url,name)
    if not isinstance(count,int) or not 1<=count<=(entitlement['max_batch'] if active else batch):
        raise ValueError('Число клипов превышает лимит тарифа.')
    if not active and count > max(0, free + int(bonus) + extra - used):
        raise ValueError("Лимит изменился. Выберите меньше клипов.")
    job_id = secrets.token_hex(16)
    if mode == "Файл":
        label = source.name
    else:
        try:
            label = canonical(source)
        except ValueError:
            raise ValueError("Вставьте ссылку на запись или публичный клип Twitch.") from None
        if not label.startswith(("https://www.twitch.tv/", "https://clips.twitch.tv/")):
            raise ValueError("Ссылки YouTube временно отключены. Выберите Twitch или загрузите файл.")
    jobs.begin(url, name, job_id, label, count)
    results = []
    meta = []
    # Keep the last successful batch available even if this job fails.
    try:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            bar = st.progress(0, "Подготовка записи")
            if mode == "Файл":
                if not 0<source.size <= mb*1024**2:
                    raise ValueError(f"Нужен непустой файл до {mb} МБ.")
                src = folder / ("input" + Path(source.name).suffix.lower())
                src.write_bytes(source.getbuffer())
            else:
                bar.progress(1, "Проверяем доступ к видео на площадке…")
                last = -1
                def report(p):
                    nonlocal last
                    step = 2 + int(8 * (p or 0))
                    if step > last:
                        bar.progress(step, "Скачиваем запись")
                        last = step
                if window and label.startswith("https://www.twitch.tv/videos/"):
                    if window[1]>minutes*60:
                        raise ValueError(f"Выберите участок до {minutes} мин.")
                    bar.progress(2, "Загружаем выбранный участок Twitch…")
                    src = download(source, folder, report, window=window, byte_limit=mb*1024**2)
                else:
                    window = None
                    src = download(source, folder, report, byte_limit=mb*1024**2)
            t = inspect_video(src)
            if window and t <= window[1] + 2:
                t = min(t, window[1])
            validate_duration(t)
            if t>minutes*60 or src.stat().st_size>mb*1024**2:
                raise ValueError(f"Лимит записи: {minutes} мин и {mb} МБ.")
            bar.progress(12, "Распознаём речь")
            segs, _ = model(size).transcribe(str(src), word_timestamps=True, vad_filter=True,
                                        beam_size=3 if size == "small" else 1,
                                        language={"Авто": None, "Русский": "ru", "English": "en"}[language])
            words = []
            from time import monotonic
            started = monotonic()
            last_percent = -1
            for seg in segs:
                words.extend((w.start, w.end, w.word.strip()) for w in seg.words or [] if w.word.strip())
                percent = min(100, int(100 * seg.end / t))
                if percent > last_percent:
                    last_percent = percent
                    elapsed = monotonic() - started
                    eta = ""
                    if 5 <= percent < 100 and elapsed > 3:
                        left = round(elapsed * (t-seg.end) / seg.end)
                        eta = f" · осталось примерно {left//60}:{left%60:02} до конца распознавания"
                    bar.progress(12 + int(.62 * percent), f"Распознаём речь: {percent}%{eta}")
            require_access(url, name)
            bar.progress(76, "Ищем яркие моменты")
            import engine
            pool = candidates(words, t, levels(src), seconds)
            ratings = {(c[0], c[1]): engine.highlight(c) for c in pool} if hasattr(engine, "highlight") else {}
            clips = select(pool, count, "", lambda _: None)
            if not clips:
                raise ValueError("Не нашли речь. Попробуйте другую запись.")
            render_started=monotonic()
            for i, clip in enumerate(clips, 1):
                require_access(url, name)
                eta=""
                if i>1:
                    left=round((monotonic()-render_started)/(i-1)*(len(clips)-i+1))
                    eta=f" · осталось примерно {left//60}:{left%60:02}"
                bar.progress(80 + int(19 * (i - 1) / len(clips)), f"Собираем клип {i} из {len(clips)}{eta}")
                out = folder / f"short_{i}.mp4"
                try:
                    from caption_edit import export
                    from montage import face
                    box=face(src,*clip) if camera and ratio=="9:16" else None
                    render(src, out, words, *clip, compact=quality == "720p", ratio=ratio, captions=False, **({"camera":box} if box else {}))
                    selected = [(a,b,w) for a,b,w in words if b>clip[0] and a<clip[1] and b>a]
                    offset = window[0] if window else 0
                    item = dict(clean=out.read_bytes(), start=clip[0]+offset, end=clip[1]+offset, ratio=ratio, rating=ratings.get(clip),
                                quality=quality, captions=captions, uid=f"{job_id}_{i}", camera=bool(box),
                                timings=[(a-clip[0],b-clip[0]) for a,b,_ in selected])
                    export(item, "\n".join(" ".join(w.split()) for _,_,w in selected), 0.0)
                    data = item["data"]
                except (OSError, subprocess.SubprocessError):
                    logging.warning("Rendering failed for job %s clip %s", job_id, i)
                    continue
                if not data or not finish(url, name):
                    break
                results.append(item)
                meta.append({"start": item["start"], "end": item["end"], "ratio": ratio, "quality": quality})
                st.session_state.batch = (count, results)
            if not results:
                raise ValueError("Нет готовых клипов. Проверьте запись и остаток лимита.")
            bar.progress(100, "Клипы готовы")
        jobs.complete(url, name, job_id, meta, "completed" if len(results) == count else "partial")
    except Exception:
        try:
            jobs.complete(url, name, job_id, meta, "partial" if meta else "failed")
        except (ValueError, psycopg.Error):
            pass
        raise
    st.session_state.flash = f"Готово {len(results)} из {count}. Списаны только готовые клипы."
    if notify:
        try:
            from tgcheck import call
            call(st.secrets,"sendMessage",chat_id=require_access(url,name),text=f"Clipper: готово {len(results)} из {count}. Скачайте клипы в открытой вкладке студии.")
        except (KeyError,ValueError,psycopg.Error):
            st.session_state.flash+=" Уведомление Telegram не доставлено."
    st.rerun()


def results_view():
    requested, ready = st.session_state.get("batch", (0, []))
    if not ready:
        return
    st.markdown(f"### Ваши клипы · {len(ready)} из {requested}")
    st.caption("Видео хранятся в текущей сессии. Скачайте их перед выходом или обновлением страницы.")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as z:
        for i, clip in enumerate(ready, 1):
            z.writestr(f"clipper_{i:02}.mp4", clip["data"])
            z.writestr(f"clipper_{i:02}.srt", clip["srt"])
    st.download_button("Скачать всё ZIP · видео + субтитры", archive.getvalue(), "clipper_batch.zip", "application/zip", key="batch_zip", on_click="ignore")
    for i, clip in enumerate(ready, 1):
        with st.container(border=True):
            video, info = st.columns([1, 2])
            video.video(clip["data"])
            if "timings" in clip:
                with st.expander("Редактор клипа и субтитров"):
                    with st.form("edit_" + clip["uid"]):
                        uid=clip["uid"]
                        total=float(clip["end"]-clip["start"])
                        bounds=st.slider("Границы в исходном клипе, сек",0.,total,clip.get("bounds",(0.,total)),step=.1,key="trim_"+uid) if total>.1 else (0.,total)
                        cut=st.checkbox("Сократить тишину от 0,8 сек",value=clip.get("cut",False),key="cut_"+uid)
                        fonts=["DejaVu Sans","DejaVu Serif","DejaVu Sans Mono"]
                        font=st.selectbox("Шрифт",fonts,index=fonts.index(clip.get("font",fonts[0])),key="font_"+uid) if clip["captions"] else fonts[0]
                        text = st.text_area("Одна строка на метку времени. Не меняйте число строк.",
                                            clip["text"], height=240, key="words_"+clip["uid"])
                        offset = st.slider("Сдвиг, сек. Минус — раньше, плюс — позже", -3.0, 3.0,
                                           clip["offset"], 0.1, key="shift_"+clip["uid"])
                        color, scale = "Жёлтый", "Средний"
                        if clip["captions"] and "color" in clip:
                            colors = ["Жёлтый", "Лайм", "Голубой", "Розовый"]
                            sizes = ["Мелкий", "Средний", "Крупный"]
                            color = st.selectbox("Подсветка слова", colors, index=colors.index(clip["color"]), key="color_"+clip["uid"])
                            scale = st.selectbox("Размер текста", sizes, index=sizes.index(clip["scale"]), key="scale_"+clip["uid"])
                        if st.form_submit_button("Применить без списания клипа"):
                            from caption_edit import export
                            try:
                                with st.spinner("Обновляем субтитры…"):
                                    export(clip,text,offset,color,scale,bounds,cut,font)
                            except ValueError as exc:
                                st.error(str(exc))
                            except (OSError, subprocess.SubprocessError):
                                st.error("Не удалось обновить видео. Прежняя версия сохранена.")
                            else:
                                st.rerun()
            info.subheader(f"Клип {i:02}")
            if clip.get("rating"):
                score, reasons = clip["rating"]
                info.write(f"Оценка момента: {score}/100")
                info.caption("Почему выбран: " + reasons)
            a, b = clip["start"], clip["end"]
            info.write(f"{clip.get('duration',b-a):.1f} сек · {clip['ratio']} · {clip['quality']} · MP4")
            if clip.get("camera"): info.caption("Автокадр · лицо над игрой")
            lo,hi=clip.get("bounds",(0,b-a))
            a,b=a+lo,a+hi
            info.caption(f"В оригинале: {int(a)//60}:{int(a)%60:02} — {int(b)//60}:{int(b)%60:02}")
            info.download_button("Скачать MP4", clip["data"], f"clipper_{i:02}.mp4", "video/mp4", type="primary", key=f"mp4_{i}", on_click="ignore")
            info.download_button("Субтитры SRT", clip["srt"], f"clipper_{i:02}.srt", "text/plain", key=f"srt_{i}", on_click="ignore")


def editor(url, name, used, active, bonus, extra, batch_limit, free, minutes, mb):
    st.markdown("### Новый клип")
    st.caption("01 Источник → 02 Настройки → 03 Готовые моменты")
    remaining = max(0, free + int(bonus) + extra - used)
    if not active and not remaining:
        st.info("Бесплатные клипы закончились. Откройте раздел «Тарифы и оплата».")
        results_view()
        return
    mode = st.radio("Источник", ["Файл", "Ссылка"], horizontal=True)
    if mode=="Ссылка":
        from montage import finder
        finder()
    with st.form("clip_editor"):
        window = None
        if mode == "Файл":
            source = st.file_uploader(f"Перетащите видео · до {mb} МБ", type=["mp4", "mov", "mkv", "webm", "ts", "m4v", "avi"])
        else:
            source = st.text_input("Запись или клип Twitch", placeholder="twitch.tv/videos/… или clips.twitch.tv/…",key="vod_link").strip()
            st.caption("Для длинного стрима выберите участок. Например, 90 минут от начала — это 1:30:00. Публичные клипы загружаются целиком.")
            start = st.number_input("Начало участка, мин от начала стрима", min_value=0, value=0, step=1)
            length = st.slider("Длительность участка, мин", 1, minutes, min(minutes,15)) if minutes>1 else 1
            window = (start * 60, length * 60)
            st.caption("Если запись закончится раньше, обработаем оставшуюся часть.")
        st.caption(f"Файл или участок со звуком · до {minutes} мин и {mb} МБ")
        a, b, c = st.columns(3)
        count = a.selectbox("Клипов за запуск", list(range(1, min(batch_limit, remaining if not active else batch_limit) + 1)))
        ratio = b.selectbox("Формат кадра", ["9:16", "1:1", "16:9"])
        quality = c.selectbox("Качество", ["720p", "1080p"])
        with st.expander("Дополнительные настройки"):
            seconds = st.select_slider("Желаемая длина клипа", [30, 45, 60], value=45)
            language = st.selectbox("Язык речи", ["Русский", "Авто", "English"])
            size = st.selectbox("Распознавание речи", ["small", "tiny"],
                                format_func=lambda x: "Точнее · Small (медленнее)" if x == "small" else "Быстро · Tiny")
            captions = st.checkbox("Встроить субтитры с подсветкой слов", value=True)
            camera=st.checkbox("Автокадрирование 9:16 · лицо над игрой",help="Если постоянное лицо не найдено, сохранится исходная компоновка.")
            notify=st.checkbox("Уведомить в Telegram о готовности")
            st.caption("Оставьте вкладку открытой до завершения обработки.")
        consent = st.checkbox("У меня есть права на обработку этой записи")
        submitted = st.form_submit_button("Создать клипы →", type="primary", use_container_width=True)
    if submitted:
        if not source:
            st.warning("Вставьте ссылку на видео." if mode == "Ссылка" else "Выберите видеофайл.")
        elif not consent:
            st.warning("Подтвердите права на обработку записи.")
        else:
            try:
                with st.spinner("Проверяем запись и лимит клипов…"):
                    process(url, name, source, mode, count, ratio, quality, captions, seconds, language, size, window, notify, camera)
            except ValueError as exc:
                st.error(str(exc))
                if getattr(exc, "code", None):
                    st.caption(f"Код диагностики: {exc.code}")
                    logging.warning("Source download failed; code=%s", exc.code)
    results_view()


def profile(url, name, active, until, bonus):
    require_access(url, name)
    st.markdown("### Профиль и безопасность")
    st.success(f"Telegram подтверждён · аккаунт {name}")
    community.profile(url,name)
    if active:
        ent=plans.current(url,name)
        st.info(f"{ent['name']} действует до {until:%d.%m.%Y %H:%M %Z}. До {ent['max_batch']} клипов за запуск.")
    st.caption('Сохранённый вход действует до 30 дней. При блокировке аккаунта или отзыве сессий доступ закрывается.')
    st.subheader("Безопасность")
    if st.button("Завершить сохранённые сессии на всех устройствах"):
        with __import__("accounts").db(url) as c:
            c.execute("DELETE FROM studio_sessions WHERE uname=%s", (name,))
        logout(url)


def studio():
    ss = st.session_state
    try:
        url = st.secrets["DATABASE_URL"]
    except (FileNotFoundError, KeyError):
        ui.hero()
        st.error("Доступ закрыт. Для запуска администратор должен добавить DATABASE_URL, BOT_NAME и BOT_TOKEN в Secrets.")
        legal()
        return
    if ss.get('schema_version')!=3:
        prepare(url)
        setup(url)
        prepare_tg(url)
        jobs.prepare_jobs(url)
        admin.prepare_admin(url)
        with db(url) as conn:
            community.setup(conn)
        ss.schema_version = 3
    # A browser acknowledgement prevents reruns from discarding a cookie write.
    feedback=browser_session(ss.get('cookie_write')) or {}
    command=ss.get('cookie_write')
    if command and feedback.get('nonce')==command['nonce']:
        if not feedback.get('write_ok'):
            ss.auth_warning='Браузер не сохранил вход. Разрешите cookies для сайта и откройте его напрямую, не во встроенной вкладке.'
        else:
            ss.pop('auth_warning',None)
        ss.pop('cookie_write',None)
        # Remount with a read command so the last write can never be replayed after logout.
        st.rerun()
    if command:
        st.info('Сохраняем вход в браузере…' if command.get('token') else 'Завершаем сохранённый вход…')
        if st.button('Продолжить без сохранения входа'):
            ss.pop('cookie_write',None)
            ss.auth_warning='Сохранение входа пропущено. После обновления страницы потребуется войти заново.'
            st.rerun()
        return
    if ss.get('auth_warning'):
        st.warning(ss.auth_warning)
    if not feedback.get('ready') and not ss.get('user') and not ss.get('cookie_skip_wait'):
        st.info('Восстанавливаем вход из браузера…')
        if st.button('Открыть форму входа'):
            ss.cookie_skip_wait=True
            st.rerun()
        return
    if 'session_token' not in ss:
        ss.session_token=None
    if not ss.get('user') and not ss.get('session_token') and not command:
        candidate=feedback.get('token')
        if isinstance(candidate,str) and candidate!=ss.get('rejected_cookie'):
            ss.session_token=candidate
    if ss.get('session_token'):
        saved = restore(url, ss.session_token)
        if saved:
            ss.user = saved
            if renew(url,ss.session_token) and not command:
                ss.cookie_write={'token':ss.session_token,'nonce':secrets.token_hex(12)}
                st.rerun()
        else:
            ss.rejected_cookie=ss.session_token
            ss.pop("user", None)
            ss.pop("batch", None)
            ss.session_token = None
            ss.cookie_write={'token':None,'nonce':secrets.token_hex(12)}
            ss.flash='Сессия истекла или отозвана. Войдите заново.'
            st.rerun()
    if not ss.get("user"):
        auth_screen(url)
        return
    name = ss.user
    with db(url) as conn:
        free,batch,minutes,mb,_=community.limits(conn)
        row = conn.execute("""SELECT a.used, coalesce(a.until_at>now(),false), a.until_at,
            EXISTS(SELECT FROM studio_bonus WHERE uname=a.username), a.extra_clips,
            EXISTS(SELECT FROM studio_owners WHERE uname=a.username), p.name, a.plan_batch
            FROM clipper_accounts a JOIN tg_verified t ON t.username=a.username
            LEFT JOIN studio_plans p ON p.key=a.plan_key
            WHERE a.username=%s AND NOT a.blocked AND t.uid IS NOT NULL AND t.uid<>0""", (name,)).fetchone()
    if not row:
        raise ValueError("Доступ закрыт: войдите и подтвердите привязку Telegram.")
    used, active, until, bonus, extra, is_admin, plan_name, batch_limit = row
    entitlement = {"name": (plan_name or "PRO") if active else "STARTER"}
    sections = ["Студия", "История", "Тарифы и оплата", "Профиль"] + (["Админ-панель"] if is_admin else [])
    if ss.get("workspace_page") not in sections:
        ss.workspace_page = "Студия"
    if is_admin:
        # The sidebar is collapsed by default on narrow screens.
        in_panel = ss.workspace_page == "Админ-панель"
        st.button("← Вернуться в студию" if in_panel else "Админ-панель",
                  key="admin_shortcut", type="secondary" if in_panel else "primary",
                  use_container_width=True, on_click=ss.update,
                  args=({"workspace_page": "Студия" if in_panel else "Админ-панель"},))
    with st.sidebar:
        st.markdown("## ✂ clipper")
        st.caption("CREATOR WORKSPACE")
        page = st.radio("Навигация", sections, key="workspace_page", label_visibility="collapsed")
        st.divider()
        st.write(name)
        st.caption("● Telegram подтверждён")
        st.caption(entitlement['name'])
        if st.button("Выйти", use_container_width=True):
            logout(url)
        st.divider()
        st.link_button("Поддержка", "https://t.me/clippersupport", use_container_width=True)
    if ss.get("flash"):
        st.success(ss.pop("flash"))
    if page == "Админ-панель":
        admin.panel(url, name)
        return
    ui.welcome(name)
    if page == "Студия":
        remaining = max(0, free + int(bonus) + extra - used)
        a, b, c = st.columns(3)
        a.metric("Доступно клипов", "Безлимит" if active else remaining)
        b.metric("Тариф", entitlement['name'])
        c.metric("Telegram", "Подтверждён")
        st.write("")
        editor(url, name, used, active, bonus, extra, batch_limit if active else batch,free,minutes,mb)
    elif page == "История":
        rows = jobs.history(url, name)
        st.markdown("### История заданий")
        st.caption("Сохраняем метаданные, а не видео. Готовые файлы доступны в студии до завершения сессии. Последние 100 заданий.")
        if not rows:
            st.info("Здесь появятся ваши первые задания.")
        else:
            admin.show_table([{k: v for k, v in r.items() if k not in ("uname", "clips")} for r in rows], "history")
    elif page=='Тарифы и оплата':
        legal()
        if Path(__file__).with_name('oferta.docx').is_file():
            offers(url,name,bonus)
    else:
        profile(url, name, active, until, bonus)


try:
    studio()
except getattr(video_source, "SourceDownloadError", ()) as exc:
    logging.warning("Source download failed; code=%s", exc.code)
    st.error(str(exc))
    st.caption(f"Код диагностики: {exc.code}")
    if st.button("Вернуться к созданию клипов"):
        st.rerun()
except ValueError as exc:
    st.error(str(exc))
    if st.session_state.get("user"):
        if st.button("Вернуться к входу"):
            logout(st.secrets["DATABASE_URL"])
except psycopg.Error:
    st.error("Нет связи с базой аккаунтов. Проверьте DATABASE_URL и доступность базы.")
except Exception as exc:
    error_id = secrets.token_hex(4)
    # Do not log credentials, user inputs, download URLs or database DSNs.
    import traceback
    frames=[(Path(f.filename).name,f.lineno,f.name) for f in traceback.extract_tb(exc.__traceback__)]
    logging.error("Unexpected application failure; reference=%s type=%s frames=%s", error_id,type(exc).__name__,frames)
    st.error(f"Обработка остановилась. Попробуйте короткий MP4 со звуком. Код для поддержки: {error_id}.")

st.html('<div class="footer"><span>clipper · Creator Workspace</span><span>Создано для ваших лучших моментов.</span></div>')
