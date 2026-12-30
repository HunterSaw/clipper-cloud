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
import os

def get_secret(key: str, default: str = "") -> str:
    """Get secret from environment variable first, then st.secrets."""
    env_val = os.getenv(key)
    if env_val:
        return env_val
    try:
        return st.secrets.get(key, default)
    except Exception:
        return default

from accounts import login, prepare, restore, issue, renew, revoke, owner
from session_bridge import browser_session
from billing import setup, state, finish, offers
import source as video_source
from source import canonical, download, inspect_video, validate_duration, MAX_BYTES
from tgcheck import prepare_tg, verified, send, confirm
from access import require_access
from engine import render, levels, candidates, select, srt
from ai_clipper import AIClipper, create_clipper_from_config
import jobs
import admin
import ui
import plans
import community
from accounts import db
import background_queue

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
    if not all(get_secret(k) for k in ("BOT_NAME", "BOT_TOKEN")):
        st.error("Вход закрыт: администратор ещё не настроил Telegram-бота.")
        return
    key = "tg:" + (current or "new")
    # Generate short reference code (10 chars) instead of putting full token in URL
    ref_code = ss.setdefault(key + ":ref", secrets.token_urlsafe(8)[:10])
    # Store token for server-side lookup; token never goes in URL
    token = ss.setdefault(key + ":token", secrets.token_urlsafe(24))
    from accounts import digest
    token_hash = digest(token)
    # Persist ref_code -> token_hash mapping (short TTL handled by send())
    with db(url) as c:
        c.execute("""INSERT INTO tg_ref_codes(ref_code, token_hash) VALUES (%s, %s)
            ON CONFLICT(ref_code) DO UPDATE SET token_hash=EXCLUDED.token_hash, created_at=now()""",
            (ref_code, token_hash))
    st.caption("Один Telegram — один аккаунт. Номер телефона не нужен.")
    st.link_button("1. Открыть бота и нажать Start", "https://t.me/" +
                   get_secret("BOT_NAME").strip().lstrip("@") + "?start=" + ref_code,
                   use_container_width=True)
    st.caption("Вернитесь сюда после Start и запросите код. Бот работает только с этим сайтом.")
    if st.button("2. Получить код в Telegram", key=key + ":send", use_container_width=True):
        try:
            ss[key] = send(url, ref_code, get_secret)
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
                ss.pop(key + ":ref", None)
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
                st.markdown("#### Подтвердите Telegram")
                st.caption("Пароль проверен. До привязки кабинет и все функции закрыты.")
                tg_form(url, st.session_state.pending_user)
                if st.button("← Вернуться к входу", use_container_width=True):
                    st.session_state.pop("pending_user", None)
                    st.rerun()
            else:
                mode = st.radio("Аккаунт", ["Войти", "Регистрация"], horizontal=True)
                if mode == "Регистрация":
                    tg_form(url)
                else:
                    with st.form("auth"):
                        st.markdown("##### Вход в студию")
                        name = st.text_input("Логин", autocomplete="username", placeholder="ваш_логин")
                        pw = st.text_input("Пароль", type="password", autocomplete="current-password", placeholder="••••••••")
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


def process(url, name, source, mode, count, ratio, quality, captions, seconds, language, size, window=None, notify=False, camera=False, live_channel=None, background=None, _progress_callback=None, prompt: str = ""):
    """Video processing function with optional progress callback for background queue.
    
    Args:
        prompt: Optional natural language prompt for AI-based clipping (e.g., "only funny moments", "business discussions")
    """
    def report_progress(progress: int, text: str = ""):
        """Report progress to background queue or Streamlit progress bar."""
        if _progress_callback:
            _progress_callback(progress, text)
        elif background is not None:
            background.progress(progress, text)
        else:
            # Fallback to streamlit progress (for synchronous calls)
            import streamlit as st
            if not hasattr(process, '_st_bar'):
                process._st_bar = st.progress(0, text)
            process._st_bar.progress(progress, text)
    
    with db(url) as conn:
        free,batch,minutes,mb,_=community.limits(conn)
    used, active, until, bonus, extra = state(url, name)
    entitlement=plans.current(url,name)
    if not isinstance(count,int) or not 1<=count<=(entitlement['max_batch'] if active else batch):
        raise ValueError('Число клипов превышает лимит тарифа.')
    if not active and count > max(0, free + int(bonus) + extra - used):
        raise ValueError("Лимит изменился. Выберите меньше клипов.")
    job_id = secrets.token_hex(16)
    if live_channel:
        label = "Twitch LIVE · " + live_channel
    elif mode == "Файл":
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
            report_progress(1, "Подготовка записи")
            if live_channel:
                src = source
            elif mode == "Файл":
                if not 0<source.size <= mb*1024**2:
                    raise ValueError(f"Нужен непустой файл до {mb} МБ.")
                src = folder / ("input" + Path(source.name).suffix.lower())
                src.write_bytes(source.getbuffer())
            else:
                report_progress(1, "Проверяем доступ к видео на площадке…")
                last = -1
                def report(p):
                    nonlocal last
                    step = 2 + int(8 * (p or 0))
                    if step > last:
                        report_progress(step, "Скачиваем запись")
                        last = step
                if window and label.startswith("https://www.twitch.tv/videos/"):
                    if window[1]>minutes*60:
                        raise ValueError(f"Выберите участок до {minutes} мин.")
                    report_progress(2, "Загружаем выбранный участок Twitch…")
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
            report_progress(12, "Распознаём речь")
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
                    report_progress(12 + int(.62 * percent), f"Распознаём речь: {percent}%{eta}")
            require_access(url, name)
            
            # Stage 1: Поиск моментов (AI или эвристика)
            report_progress(76, "Ищем моменты" + (" по вашему промпту…" if prompt else "…"))
            
            clips = []
            ratings = {}
            ai_reasons = {}  # Store AI reasoning for each clip
            
            if prompt and prompt.strip():
                # AI-based clipping
                try:
                    clipper = create_clipper_from_config(get_secret)
                    ai_segments = clipper.find_clips(
                        words=words,
                        prompt=prompt.strip(),
                        max_clips=count,
                        min_duration=15,
                        max_duration=min(60, seconds + 10),
                        language="ru" if language == "Русский" else "en"
                    )
                    if ai_segments:
                        clips = [(s.start, s.end) for s in ai_segments]
                        ratings = {(s.start, s.end): (s.score, s.reason) for s in ai_segments}
                        ai_reasons = {(s.start, s.end): s.reason for s in ai_segments}
                        report_progress(78, f"ИИ нашёл {len(clips)} подходящих моментов")
                    else:
                        report_progress(78, "ИИ не нашёл подходящих моментов, использую обычный поиск…")
                except Exception as e:
                    logging.warning(f"AI clipping failed: {e}, falling back to heuristic")
                    report_progress(78, "Ошибка ИИ, использую обычный поиск…")
            
            # Fallback to original heuristic if no prompt or AI failed
            if not clips:
                import engine
                pool = candidates(words, t, levels(src), seconds)
                ratings = {(c[0], c[1]): engine.highlight(c) for c in pool} if hasattr(engine, "highlight") else {}
                clips = select(pool, count, "", lambda _: None)
            
            if not clips:
                raise ValueError("Не нашли речь. Попробуйте другую запись.")
            
            # Stage 2: Нарезка
            report_progress(80, f"Нарезка: готовим {len(clips)} клипов…")
            render_started = monotonic()
            for i, clip in enumerate(clips, 1):
                require_access(url, name)
                eta = ""
                if i > 1:
                    left = round((monotonic() - render_started) / (i - 1) * (len(clips) - i + 1))
                    eta = f" · осталось примерно {left//60}:{left%60:02}"
                clip_progress = 80 + int(19 * (i - 1) / len(clips))
                report_progress(clip_progress, f"Нарезка: клип {i} из {len(clips)}{eta}")
                out = folder / f"short_{i}.mp4"
                try:
                    from caption_edit import export
                    from montage import face
                    box = face(src, *clip) if camera and ratio == "9:16" else None
                    render(src, out, words, *clip, compact=quality == "720p", ratio=ratio, captions=False, **({"camera": box} if box else {}))
                    selected = [(a, b, w) for a, b, w in words if b > clip[0] and a < clip[1] and b > a]
                    offset = window[0] if window else 0
                    
                    # Get AI reasoning if available
                    clip_rating = ratings.get(clip, (50, "плотность и разнообразие речи"))
                    ai_reason = ai_reasons.get(clip, "")
                    
                    item = dict(clean=out.read_bytes(), start=clip[0]+offset, end=clip[1]+offset, ratio=ratio, rating=clip_rating,
                                quality=quality, captions=captions, uid=f"{job_id}_{i}", camera=bool(box),
                                timings=[(a-clip[0], b-clip[0]) for a, b, _ in selected],
                                ai_reason=ai_reason,
                                user_prompt=prompt if prompt else None)
                    export(item, "\n".join(" ".join(w.split()) for _, _, w in selected), 0.0)
                    data = item["data"]
                except (OSError, subprocess.SubprocessError):
                    logging.warning("Rendering failed for job %s clip %s", job_id, i)
                    continue
                if not data or not (background.save(data) if background is not None else finish(url, name)):
                    break
                results.append(item)
                meta.append({"start": item["start"], "end": item["end"], "ratio": ratio, "quality": quality})
                if not live_channel:
                    st.session_state.batch = (count, results)
            if not results:
                raise ValueError("Нет готовых клипов. Проверьте запись и остаток лимита.")
            
            # Stage 3: Отправка в Telegram (if notify enabled)
            if notify and not live_channel:
                report_progress(95, "Отправка в Telegram…")
                try:
                    from tgcheck import call
                    uid = require_access(url, name)
                    # Send each clip as video
                    for idx, clip in enumerate(results, 1):
                        clip_data = clip.get("data")
                        if clip_data:
                            # Save to temp file for upload
                            import tempfile
                            with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as tf:
                                tf.write(clip_data)
                                temp_path = tf.name
                            try:
                                with open(temp_path, 'rb') as vf:
                                    files = {'video': (f'clipper_{idx:02}.mp4', vf, 'video/mp4')}
                                    caption = (
                                        f"🎬 Клип {idx} из {len(results)}\n"
                                        f"⏱ {clip['start']:.1f}s – {clip['end']:.1f}s\n"
                                        f"📐 {clip['ratio']} · {clip['quality']}"
                                    )
                                    if clip.get("rating"):
                                        score, reasons = clip["rating"]
                                        caption += f"\n⭐ {score}/100 — {reasons}"
                                    if clip.get("ai_reason"):
                                        caption += f"\n🤖 ИИ: {clip['ai_reason']}"
                                    call(get_secret, "sendVideo", chat_id=uid, caption=caption, files=files, timeout=60)
                            finally:
                                import os
                                os.unlink(temp_path)
                    call(get_secret, "sendMessage", chat_id=uid,
                         text=f"✅ Clipper: готово {len(results)} из {count}. Все клипы отправлены выше.")
                except Exception as e:
                    logging.warning("Telegram send failed: %s", e)
                    st.session_state.flash += " Уведомление Telegram не доставлено."
            
            report_progress(100, "Клипы готовы")
        # Persist clips to database (survives page reload/server restart)
        if not live_channel and results:
            jobs.save_clips(url, name, job_id, results)
        jobs.complete(url, name, job_id, meta, "completed" if len(results) == count else "partial")
    except Exception:
        try:
            jobs.complete(url, name, job_id, meta, "partial" if meta else "failed")
        except (ValueError, psycopg.Error):
            pass
        raise
    if live_channel:
        results[0]["channel"] = live_channel
        return results[0]
    st.session_state.flash = f"Готово {len(results)} из {count}. Списаны только готовые клипы."
    # Also store in session_state for immediate display, but DB is source of truth
    st.session_state.batch = (count, results)
    if notify and not live_channel:
        # Already sent during processing
        pass
    st.rerun()


def job_status_view(job_id: str):
    """Display real-time job progress with manual refresh."""
    st.markdown("---")
    status = background_queue.get_job_status(job_id)
    
    st.markdown("### 📊 Прогресс обработки")
    
    # Progress bar
    progress = status.get("progress", 0)
    progress_text = status.get("progress_text", "")
    job_status = status.get("status", "unknown")
    
    st.progress(progress, text=f"{progress_text} ({progress}%)")
    
    # Stage indicator
    if job_status == "queued":
        st.info("⏳ В очереди на обработку...")
    elif job_status == "running":
        st.info(f"🔄 Выполняется: {progress_text}")
    elif job_status == "completed":
        st.success("✅ Обработка завершена!")
        # Clear current job and show results
        del st.session_state.current_job_id
        st.rerun()
        return
    elif job_status == "failed":
        st.error(f"❌ Ошибка: {status.get('error', 'Неизвестная ошибка')}")
        if st.button("Попробовать снова", key="retry_job"):
            del st.session_state.current_job_id
            st.rerun()
        return
    elif job_status == "not_found":
        st.warning("Задача не найдена.")
        return
    
    # Refresh button for manual polling
    col1, col2 = st.columns([1, 4])
    with col1:
        if st.button("🔄 Обновить", key="refresh_job"):
            st.rerun()
    with col2:
        st.caption("Нажмите «Обновить» для проверки статуса. Страница не обновляется автоматически.")


def _load_user_clips(url, name):
    """Load clips from persistent storage for a user."""
    try:
        persistent = jobs.load_clips(url, name)
        if persistent:
            ready = []
            for row in persistent:
                item = dict(
                    data=row["data"],
                    srt=row["srt"],
                    start=row["start_sec"],
                    end=row["end_sec"],
                    ratio=row["ratio"],
                    quality=row["quality"],
                    captions=row["captions"],
                    uid=row["id"],
                    text=row["srt"],
                    offset=0.0,
                    bounds=(0., float(row["end_sec"] - row["start_sec"])),
                    cut=False,
                    font="DejaVu Sans",
                    color="Жёлтый",
                    scale="Средний",
                    timings=[],
                    ai_reason=row.get("ai_reason"),
                    user_prompt=row.get("user_prompt"),
                )
                ready.append(item)
            return ready
    except Exception:
        pass
    return []


def _render_clips(ready, key_prefix=""):
    """Render clips with video players and download buttons."""
    if not ready:
        ui.render_empty_state()
        return
    
    # Header with download all
    col_header, col_download = st.columns([3, 1])
    with col_header:
        st.markdown(f"### Ваши клипы · {len(ready)}")
        st.caption("Клипы сохранены в базе на 7 дней. Скачайте их для постоянного хранения.")
    with col_download:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as z:
            for i, clip in enumerate(ready, 1):
                z.writestr(f"clipper_{i:02}.mp4", clip["data"])
                z.writestr(f"clipper_{i:02}.srt", clip["srt"])
        st.download_button("📦 Скачать всё ZIP", archive.getvalue(), "clipper_batch.zip", "application/zip", 
                          key=f"{key_prefix}batch_zip", use_container_width=True, type="primary", on_click="ignore")
    
    # Render clips in a grid
    for i, clip in enumerate(ready, 1):
        with st.container():
            # Video player
            st.video(clip["data"])
            
            # Metadata card
            with st.container(border=True):
                duration = clip.get('duration', clip["end"] - clip["start"])
                rating = clip.get("rating")
                ai_reason = clip.get("ai_reason")
                user_prompt = clip.get("user_prompt")
                camera = clip.get("camera")
                
                # Build badge row
                badge_cols = st.columns([2, 1, 1, 1, 1])
                with badge_cols[0]:
                    st.markdown(f"**Клип {i:02} из {len(ready)}**" + (f" · @{clip['channel']}" if clip.get("channel") else ""))
                with badge_cols[1]:
                    st.caption(f"⏱ {duration:.1f}s")
                with badge_cols[2]:
                    st.caption(f"📐 {clip['ratio']}")
                with badge_cols[3]:
                    st.caption(f"🎥 {clip['quality']}")
                with badge_cols[4]:
                    if camera:
                        st.caption("🎯 Автокадр")
                
                if rating:
                    score = rating[0]
                    if score >= 70:
                        st.success(f"⭐ {score}/100 — {rating[1]}")
                    elif score >= 40:
                        st.warning(f"⭐ {score}/100 — {rating[1]}")
                    else:
                        st.caption(f"⭐ {score}/100 — {rating[1]}")
                
                if ai_reason:
                    st.info(f"🤖 **ИИ:** {ai_reason}")
                
                if user_prompt:
                    st.caption(f"🎯 **Промпт:** {user_prompt}")
                
                # Original timestamp
                a, b = clip["start"], clip["end"]
                lo, hi = clip.get("bounds", (0, b - a))
                a, b = a + lo, a + hi
                st.caption(f"В оригинале: {int(a)//60}:{int(a)%60:02} – {int(b)//60}:{int(b)%60:02}")
                
                # Actions
                dl_col1, dl_col2, dl_col3 = st.columns([1, 1, 2])
                with dl_col1:
                    st.download_button("⬇ MP4", clip["data"], f"clipper_{i:02}.mp4", "video/mp4", 
                                      key=f"{key_prefix}mp4_{i}", use_container_width=True, type="primary", on_click="ignore")
                with dl_col2:
                    st.download_button("📝 SRT", clip["srt"], f"clipper_{i:02}.srt", "text/plain", 
                                      key=f"{key_prefix}srt_{i}", use_container_width=True, on_click="ignore")
                
                # Editor expander
                if "timings" in clip:
                    with st.expander("✏️ Редактор клипа и субтитров"):
                        with st.form("edit_" + clip["uid"]):
                            uid = clip["uid"]
                            total = float(clip["end"] - clip["start"])
                            bounds = st.slider("Границы в исходном клипе, сек", 0., total, 
                                              clip.get("bounds", (0., total)), step=.1, 
                                              key="trim_" + uid) if total > .1 else (0., total)
                            cut = st.checkbox("Сократить тишину от 0,8 сек", 
                                            value=clip.get("cut", False), key="cut_" + uid)
                            fonts = ["DejaVu Sans", "DejaVu Serif", "DejaVu Sans Mono"]
                            font = st.selectbox("Шрифт", fonts, 
                                              index=fonts.index(clip.get("font", fonts[0])), 
                                              key="font_" + uid) if clip["captions"] else fonts[0]
                            text = st.text_area("Одна строка на метку времени. Не меняйте число строк.",
                                               clip["text"], height=240, key="words_" + clip["uid"])
                            offset = st.slider("Сдвиг, сек. Минус — раньше, плюс — позже", -3.0, 3.0,
                                              clip["offset"], 0.1, key="shift_" + clip["uid"])
                            color, scale = "Жёлтый", "Средний"
                            if clip["captions"] and "color" in clip:
                                colors = ["Жёлтый", "Лайм", "Голубой", "Розовый"]
                                sizes = ["Мелкий", "Средний", "Крупный"]
                                color = st.selectbox("Подсветка слова", colors, 
                                                   index=colors.index(clip["color"]), 
                                                   key="color_" + clip["uid"])
                                scale = st.selectbox("Размер текста", sizes, 
                                                   index=sizes.index(clip["scale"]), 
                                                   key="scale_" + clip["uid"])
                            if st.form_submit_button("Применить без списания клипа", use_container_width=True):
                                from caption_edit import export
                                try:
                                    with st.spinner("Обновляем субтитры…"):
                                        export(clip, text, offset, color, scale, bounds, cut, font)
                                except ValueError as exc:
                                    st.error(str(exc))
                                except (OSError, subprocess.SubprocessError):
                                    st.error("Не удалось обновить видео. Прежняя версия сохранена.")
                                else:
                                    st.rerun()


def results_view():
    # Try to load from persistent storage first, fall back to session_state
    if "batch" not in st.session_state and "clipper_user" in st.session_state:
        url = get_secret("DATABASE_URL")
        name = st.session_state.clipper_user
        ready = _load_user_clips(url, name)
        if ready:
            st.session_state.batch = (len(ready), ready)
    requested, ready = st.session_state.get("batch", (0, []))
    _render_clips(ready, key_prefix="results_")

def editor(url, name, used, active, bonus, extra, batch_limit, free, minutes, mb):
    # Progress indicator
    step_cols = st.columns(3)
    steps = [
        ("1", "Источник", True),
        ("2", "Настройки", True),
        ("3", "Готово", False),
    ]
    for col, (num, label, active_step) in zip(step_cols, steps):
        with col:
            st.markdown(f'''
            <div style="display: flex; align-items: center; justify-content: center; gap: 10px; padding: 12px; 
                        background: {"var(--brand-soft)" if active_step else "var(--bg-input)"}; 
                        border: 1px solid {"var(--brand)" if active_step else "var(--border)"}; 
                        border-radius: var(--radius-md); text-align: center;">
                <span style="width: 28px; height: 28px; border-radius: 50%; 
                           background: {"linear-gradient(135deg, var(--brand), var(--brand-dim))" if active_step else "var(--border)"}; 
                           color: {"#0f140a" if active_step else "var(--fg-muted)"}; 
                           display: flex; align-items: center; justify-content: center; 
                           font: 600 13px 'JetBrains Mono', monospace;">{num}</span>
                <span style="font-weight: {"600" if active_step else "400"}; color: {"var(--brand)" if active_step else "var(--fg-muted)"};">{label}</span>
            </div>
            ''', unsafe_allow_html=True)
    
    st.markdown("### Новый клип")
    remaining = max(0, free + int(bonus) + extra - used)
    if not active and not remaining:
        st.info("Бесплатные клипы закончились. Откройте раздел «Тарифы и оплата».")
        results_view()
        return
    
    mode = st.radio("Источник", ["Файл", "Ссылка"], horizontal=True)
    if mode == "Ссылка":
        from montage import finder
        finder()
    
    # AI Prompt section (OUTSIDE form - st.button not allowed inside st.form)
    st.markdown('<div class="eyebrow">🎯 Умная нарезка (ИИ)</div>', unsafe_allow_html=True)
    st.caption("Опишите, какие моменты найти. ИИ проанализирует речь и выберет релевантные фрагменты.")
    
    prompt_presets = [
        ("😂 Смешное", "только смешные моменты и шутки"),
        ("💼 Бизнес", "диалоги про бизнес и заработок"),
        ("⚡ Экшен", "динамичные сцены с экшеном"),
        ("✨ Эмоции", "эмоциональные истории и вдохновение"),
        ("🧠 Обучение", "обучающие моменты и лайфхаки"),
        ("🎭 Реакции", "реакции и genuinные эмоции"),
    ]
    
    st.caption("Быстрые пресеты — нажмите, чтобы заполнить:")
    preset_cols = st.columns(3)
    for idx, (label, preset_text) in enumerate(prompt_presets):
        with preset_cols[idx % 3]:
            if st.button(label, key=f"preset_{idx}", use_container_width=True, 
                       help=f"Заполнить: «{preset_text}»"):
                st.session_state.ai_prompt = preset_text
                st.rerun()
    
    prompt = st.text_area(
        "Ваш промпт",
        value=st.session_state.get("ai_prompt", ""),
        placeholder="Например: «вырежи только смешные моменты», «оставь только диалоги про бизнес», «динамичные сцены с экшеном»",
        height=100,
        key="ai_prompt",
        help="Промпт на русском или английском. Чем точнее описание, тем лучше результат."
    )
    
    st.markdown("---")
    
    with st.form("clip_editor", border=True):
        window = None
        
        # Source section
        st.markdown('<div class="eyebrow">Источник видео</div>', unsafe_allow_html=True)
        
        if mode == "Файл":
            source = st.file_uploader(
                "Перетащите видеофайл или нажмите для выбора",
                type=["mp4", "mov", "mkv", "webm", "ts", "m4v", "avi"],
                help=f"Максимальный размер: {mb} МБ. Поддерживаемые форматы: MP4, MOV, MKV, WebM, TS, M4V, AVI"
            )
            if source:
                st.caption(f"📁 {source.name} · {source.size / 1024 / 1024:.1f} MB")
        else:
            source = st.text_input(
                "Ссылка на запись или клип Twitch",
                placeholder="twitch.tv/videos/123456789 или clips.twitch.tv/abcdef",
                key="vod_link"
            ).strip()
            if source:
                st.caption("🔗 Ссылка принята. Для длинного стрима можно выбрать участок ниже.")
            
            col_start, col_length = st.columns(2)
            with col_start:
                start = st.number_input("Начало участка (мин от начала)", min_value=0, value=0, step=1)
            with col_length:
                length = st.slider("Длительность участка (мин)", 1, minutes, min(minutes, 15)) if minutes > 1 else 1
            window = (start * 60, length * 60)
            st.caption(f"⏱ Обрабатываем с {start} мин, длительностью {length} мин. Если запись короче — возьмём остаток.")
        
        st.caption(f"Лимиты: до {minutes} мин и {mb} МБ на запуск")
        
        st.markdown("---")
        
        # Main settings
        st.markdown('<div class="eyebrow">Настройки клипа</div>', unsafe_allow_html=True)
        
        col1, col2, col3 = st.columns(3)
        max_clips = min(batch_limit, remaining if not active else batch_limit)
        count = col1.selectbox(
            "Клипов за запуск", 
            list(range(1, max_clips + 1)),
            help=f"Доступно: {remaining if not active else 'безлимит'} · Лимит тарифа: {batch_limit}"
        )
        ratio = col2.selectbox(
            "Формат кадра", 
            ["9:16", "1:1", "16:9"],
            format_func=lambda x: {"9:16": "📱 9:16 (Reels/Shorts)", "1:1": "⬜ 1:1 (Feed)", "16:9": "🖥 16:9 (YouTube)"}[x],
            help="9:16 — для вертикальных видео, 1:1 — для квадратных, 16:9 — для горизонтальных"
        )
        quality = col3.selectbox(
            "Качество", 
            ["720p", "1080p"],
            format_func=lambda x: {"720p": "⚡ 720p (быстрее)", "1080p": "🎬 1080p (качественнее)"}[x]
        )
        
        # Advanced settings
        with st.expander("🔧 Дополнительные настройки", expanded=False):
            sec_col1, sec_col2 = st.columns(2)
            seconds = sec_col1.select_slider(
                "Желаемая длина клипа", 
                [30, 45, 60], 
                value=45,
                help="ИИ будет искать фрагменты примерно этой длины"
            )
            language = sec_col2.selectbox(
                "Язык речи", 
                ["Русский", "Авто", "English"],
                help="«Авто» определит язык автоматически"
            )
            
            size = st.selectbox(
                "Модель распознавания", 
                ["tiny", "small"],
                format_func=lambda x: {"tiny": "⚡ Tiny — быстрее, базовая точность", "small": "🎯 Small — точнее, медленнее (~2x)"}[x],
                help="Tiny — быстрее, меньше нагрузка на CPU. Small — точнее субтитры."
            )
            
            opt_col1, opt_col2 = st.columns(2)
            captions = opt_col1.checkbox("📝 Встроить субтитры с подсветкой слов", value=True)
            camera = opt_col2.checkbox("🎯 Автокадрирование 9:16 (лицо над игрой)", 
                                      help="Автоматически кадрирует лицо в вертикальном формате. Требует OpenCV — увеличивает нагрузку на CPU.",
                                      value=False)
            
            notify = st.checkbox("📱 Уведомить в Telegram о готовности", 
                                help="Клипы придут в бота с таймкодами, оценкой и причиной выбора ИИ")
            st.caption("⚠️ Оставьте вкладку открытой до завершения обработки.")
    
    consent = st.checkbox("✅ У меня есть права на обработку этой записи", value=False)
    submitted = st.form_submit_button("✨ Создать клипы", type="primary", use_container_width=True)
    
    if submitted:
        if not source:
            st.warning("Вставьте ссылку на видео." if mode == "Ссылка" else "Выберите видеофайл.")
        elif not consent:
            st.warning("Подтвердите права на обработку записи.")
        else:
            try:
                # Fast submit without blocking spinner
                job_id = background_queue.submit_video_job(
                    process, url, name, source, mode, count, ratio, quality, captions, seconds, language, size, window, notify, camera, _progress_callback=None, prompt=st.session_state.get("ai_prompt", "")
                )
                st.session_state.current_job_id = job_id
                st.toast(f"✅ Задача #{job_id[:8]} поставлена в очередь", icon="🚀")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
                if getattr(exc, "code", None):
                    st.caption(f"Код диагностики: {exc.code}")
                    logging.warning("Source download failed; code=%s", exc.code)
    
    # Show job progress if there's an active job
    if "current_job_id" in st.session_state:
        job_status_view(st.session_state.current_job_id)
    
    results_view()


def profile(url, name, active, until, bonus):
    require_access(url, name)
    
    # Profile header
    st.markdown(f'''
    <div style="display: flex; align-items: center; gap: 16px; padding: 20px; 
                background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg); margin-bottom: 24px;">
        <div style="width: 56px; height: 56px; border-radius: 16px; 
                    background: linear-gradient(135deg, var(--brand), var(--brand-dim)); 
                    display: flex; align-items: center; justify-content: center; 
                    font-size: 24px; color: #0f140a;">✓</div>
        <div>
            <h2 style="margin: 0; font-weight: 600;">{escape(name)}</h2>
            <p style="margin: 4px 0 0; color: var(--fg-muted); font-size: 14px;">Telegram подтверждён · аккаунт активен</p>
        </div>
    </div>
    ''', unsafe_allow_html=True)
    
    # Stats cards
    col1, col2, col3 = st.columns(3)
    with col1:
        if active:
            ent = plans.current(url, name)
            st.metric("Тариф", ent['name'])
        else:
            st.metric("Тариф", "STARTER")
    with col2:
        if active:
            st.metric("Действует до", until.strftime("%d.%m.%Y"))
        else:
            st.metric("Лимит клипов", f"{free + int(bonus) + extra - used}" if 'free' in dir() else "Базовый")
    with col3:
        st.metric("Статус", "Активен" if active else "Базовый")
    
    st.markdown("---")
    
    community.profile(url, name)
    
    if active:
        ent = plans.current(url, name)
        st.info(f"{ent['name']} действует до {until:%d.%m.%Y %H:%M %Z}. До {ent['max_batch']} клипов за запуск.")
    
    st.caption('Сохранённый вход действует до 30 дней. При блокировке аккаунта или отзыве сессий доступ закрывается.')
    
    st.markdown('<div class="eyebrow">Безопасность</div>', unsafe_allow_html=True)
    
    with st.container(border=True):
        st.markdown("**Завершить все сессии**")
        st.caption("Вы выйдете из аккаунта на всех устройствах. Придётся войти заново.")
        if st.button("🚪 Завершить сессии везде", type="secondary", use_container_width=True):
            with __import__("accounts").db(url) as c:
                c.execute("DELETE FROM studio_sessions WHERE uname=%s", (name,))
            logout(url)
    
    # My Clips section
    st.markdown("---")
    st.markdown('<div class="eyebrow">🎬 Мои клипы</div>', unsafe_allow_html=True)
    ready = _load_user_clips(url, name)
    _render_clips(ready, key_prefix="profile_")


def studio():
    ss = st.session_state
    
    # Check for required secrets first
    missing_secrets = []
    for secret in ["DATABASE_URL", "BOT_NAME", "BOT_TOKEN"]:
        if not get_secret(secret):
            missing_secrets.append(secret)
    
    if missing_secrets:
        ui.hero()
        st.error(f"❌ Отсутствуют обязательные секреты: {', '.join(missing_secrets)}")
        st.markdown(f'''
        <div style="margin-top: 24px; padding: 24px; background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg);">
            <h3 style="margin: 0 0 12px;">Необходимые секреты в настройках Streamlit Cloud:</h3>
            <ul style="margin: 0; padding-left: 20px; color: var(--fg-muted); line-height: 2;">
                <li><code>DATABASE_URL</code> — PostgreSQL connection string (например: <code>postgresql://user:pass@host:5432/db?sslmode=require</code>)</li>
                <li><code>BOT_NAME</code> — Telegram bot username (без @)</li>
                <li><code>BOT_TOKEN</code> — Telegram bot token</li>
                <li><code>APP_URL</code> — публичный URL приложения (например: <code>https://your-app.streamlit.app/</code>)</li>
            </ul>
            <p style="margin: 16px 0 0; font-size: 13px; color: var(--fg-subtle);">
                Дополнительно для ИИ: <code>AI_PROVIDER</code>, <code>AI_API_KEY</code>, <code>AI_MODEL</code>
            </p>
            <p style="margin: 16px 0 0; font-size: 13px; color: var(--brand);">
                💡 В Streamlit Cloud: Settings → Secrets → добавьте в TOML формате
            </p>
        </div>
        ''', unsafe_allow_html=True)
        legal()
        return
    
    url = get_secret("DATABASE_URL")
    
    # Test database connection early with detailed error
    try:
        with db(url) as conn:
            conn.execute("SELECT 1")
    except psycopg.OperationalError as exc:
        ui.hero()
        error_msg = str(exc)
        st.error("❌ Не удалось подключиться к базе данных")
        
        # Provide specific guidance based on error
        if "connection refused" in error_msg.lower() or "could not connect" in error_msg.lower():
            st.markdown('''
            <div style="padding: 20px; background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg); margin-top: 16px;">
                <h4 style="margin: 0 0 12px; color: var(--brand);">🔧 Проблема: База недоступна</h4>
                <ul style="margin: 0; padding-left: 20px; color: var(--fg-muted); line-height: 2;">
                    <li>Проверьте <code>DATABASE_URL</code> — хост и порт должны быть правильными</li>
                    <li>Убедитесь, что PostgreSQL принимает подключения (listen_addresses)</li>
                    <li>Проверьте firewall / security groups — порт 5432 должен быть открыт</li>
                    <li>Для Supabase/Neon/Cloud SQL: используйте пулер соединений (port 6543)</li>
                </ul>
            </div>
            ''', unsafe_allow_html=True)
        elif "authentication failed" in error_msg.lower() or "password authentication failed" in error_msg.lower():
            st.markdown('''
            <div style="padding: 20px; background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg); margin-top: 16px;">
                <h4 style="margin: 0 0 12px; color: var(--brand);">🔧 Проблема: Неверные учётные данные</h4>
                <ul style="margin: 0; padding-left: 20px; color: var(--fg-muted); line-height: 2;">
                    <li>Проверьте логин и пароль в <code>DATABASE_URL</code></li>
                    <li>Убедитесь, что пользователь существует и имеет права на БД</li>
                    <li>Спецсимволы в пароле должны быть URL-encoded (%40 для @, %23 для # и т.д.)</li>
                </ul>
            </div>
            ''', unsafe_allow_html=True)
        elif "ssl" in error_msg.lower() or "certificate" in error_msg.lower():
            st.markdown('''
            <div style="padding: 20px; background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg); margin-top: 16px;">
                <h4 style="margin: 0 0 12px; color: var(--brand);">🔧 Проблема: SSL/TLS</h4>
                <ul style="margin: 0; padding-left: 20px; color: var(--fg-muted); line-height: 2;">
                    <li>Добавьте <code>?sslmode=require</code> в конец DATABASE_URL</li>
                    <li>Для Supabase: <code>?sslmode=require</code> обязательно</li>
                    <li>Для локальной БД без SSL: <code>?sslmode=disable</code></li>
                </ul>
            </div>
            ''', unsafe_allow_html=True)
        elif "database" in error_msg.lower() and "does not exist" in error_msg.lower():
            st.markdown('''
            <div style="padding: 20px; background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg); margin-top: 16px;">
                <h4 style="margin: 0 0 12px; color: var(--brand);">🔧 Проблема: База не существует</h4>
                <ul style="margin: 0; padding-left: 20px; color: var(--fg-muted); line-height: 2;">
                    <li>Проверьте имя базы в <code>DATABASE_URL</code> (после последнего /)</li>
                    <li>Создайте базу данных в PostgreSQL перед запуском</li>
                </ul>
            </div>
            ''', unsafe_allow_html=True)
        else:
            st.markdown(f'''
            <div style="padding: 20px; background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg); margin-top: 16px;">
                <h4 style="margin: 0 0 12px; color: var(--brand);">🔧 Детали ошибки:</h4>
                <pre style="margin: 0; padding: 12px; background: var(--bg-input); border-radius: var(--radius-sm); font-size: 12px; overflow-x: auto;">{escape(error_msg)}</pre>
            </div>
            ''', unsafe_allow_html=True)
        
        st.markdown('''
        <div style="margin-top: 16px; padding: 16px; background: var(--brand-soft); border-radius: var(--radius-md); border-left: 3px solid var(--brand);">
            <strong>Пример правильного DATABASE_URL:</strong><br>
            <code style="font-size: 12px;">postgresql://user:password@host:5432/dbname?sslmode=require</code>
        </div>
        ''', unsafe_allow_html=True)
        legal()
        return
    except Exception as exc:
        ui.hero()
        st.error(f"❌ Ошибка подключения к БД: {exc}")
        legal()
        return
    import live_watch
    if ss.get('schema_version')!=4:
        prepare(url)
        setup(url)
        prepare_tg(url)
        jobs.prepare_jobs(url)
        admin.prepare_admin(url)
        with db(url) as conn:
            community.setup(conn)
        live_watch.setup(url)
        ss.schema_version = 4
    monitor=live_watch.start(url,process,get_secret("BOT_TOKEN",""))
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
    sections = ["Студия", "Автопилот", "История", "Тарифы и оплата", "Профиль"] + (["Админ-панель"] if is_admin else [])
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
        st.button("Автопилот · до 4 эфиров Twitch", on_click=ss.update, args=({"workspace_page":"Автопилот"},))
        remaining = max(0, free + int(bonus) + extra - used)
        a, b, c = st.columns(3)
        a.metric("Доступно клипов", "Безлимит" if active else remaining)
        b.metric("Тариф", entitlement['name'])
        c.metric("Telegram", "Подтверждён")
        st.write("")
        editor(url, name, used, active, bonus, extra, batch_limit if active else batch,free,minutes,mb)
    elif page == "Автопилот":
        from autopilot import panel
        limit=min(4,batch_limit if active else min(batch,max(0,free+int(bonus)+extra-used)))
        live_watch.controls(url,name,limit,monitor)
        panel(url,name,limit,minutes,mb,process)
        results_view()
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
            logout(get_secret("DATABASE_URL"))
except psycopg.OperationalError as exc:
    logging.error("Database operational error: %s", exc)
    error_msg = str(exc)
    if "connection refused" in error_msg.lower() or "could not connect" in error_msg.lower():
        st.error("❌ База данных недоступна. Проверьте хост, порт и firewall.")
    elif "authentication failed" in error_msg.lower():
        st.error("❌ Неверные учётные данные БД. Проверьте логин/пароль в DATABASE_URL.")
    elif "ssl" in error_msg.lower():
        st.error("❌ Ошибка SSL. Добавьте ?sslmode=require в DATABASE_URL.")
    elif "database" in error_msg.lower() and "does not exist" in error_msg.lower():
        st.error("❌ База данных не найдена. Проверьте имя БД в DATABASE_URL.")
    else:
        st.error("❌ Ошибка подключения к базе данных. Проверьте DATABASE_URL и доступность базы.")
    with st.expander("🔍 Детали ошибки"):
        st.code(error_msg)
except psycopg.Error as exc:
    logging.error("Database error: %s", exc)
    st.error("❌ Ошибка базы данных. Попробуйте обновить страницу.")
    with st.expander("🔍 Детали ошибки"):
        st.code(str(exc))
except Exception as exc:
    error_id = secrets.token_hex(4)
    import traceback
    tb = traceback.format_exc()
    frames = [(Path(f.filename).name, f.lineno, f.name) for f in traceback.extract_tb(exc.__traceback__)]
    logging.error("Unexpected application failure; reference=%s type=%s\n%s", error_id, type(exc).__name__, tb)
    
    # Provide more specific error messages based on exception type
    error_msg = "Обработка остановилась."
    if "ffmpeg" in str(exc).lower() or "avcodec" in str(exc).lower():
        error_msg = "Ошибка обработки видео (ffmpeg). Попробуйте другой файл или формат."
    elif "memory" in str(exc).lower() or "MemoryError" in type(exc).__name__:
        error_msg = "Недостаточно памяти. Попробуйте видео короче или ниже качество."
    elif "cuda" in str(exc).lower() or "gpu" in str(exc).lower():
        error_msg = "Ошибка GPU. В настройках выберите CPU (model: tiny/small)."
    elif "whisper" in str(exc).lower() or "transcribe" in str(exc).lower():
        error_msg = "Ошибка распознавания речи. Проверьте, что в видео есть звук."
    elif "yt-dlp" in str(exc).lower() or "download" in str(exc).lower():
        error_msg = "Не удалось скачать видео. Проверьте ссылку и доступность записи."
    elif "database" in str(exc).lower() or "psycopg" in str(exc).lower():
        error_msg = "Ошибка базы данных. Попробуйте обновить страницу."
    elif "telegram" in str(exc).lower() or "bot" in str(exc).lower():
        error_msg = "Ошибка отправки в Telegram. Клипы готовы, но уведомление не ушло."
    
    st.error(f"{error_msg} Код для поддержки: {error_id}.")
    with st.expander("🔍 Технические детали (для поддержки)"):
        st.code(f"Error ID: {error_id}\nType: {type(exc).__name__}\nMessage: {str(exc)[:500]}\nFrames: {frames[:5]}")

st.html('<div class="footer"><span>clipper · Creator Workspace</span><span>Создано для ваших лучших моментов.</span></div>')