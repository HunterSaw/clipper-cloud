import re
import streamlit as st
from yt_dlp import YoutubeDL


@st.cache_data(ttl=300, max_entries=100, show_spinner=False)
def search(nick):
    if not re.fullmatch("[a-z0-9_]{1,25}", nick):
        raise ValueError("Введите ник без ссылки.")
    with YoutubeDL(
        dict(
            quiet=True,
            extract_flat=True,
            playlistend=10,
            socket_timeout=8,
            extractor_retries=1,
        )
    ) as dl:
        data = dl.extract_info(
            f"https://www.twitch.tv/{nick}/videos?filter=archives&sort=time",
            download=False,
        )
        return {
            e["url"]: e.get("title") or e["url"]
            for e in data["entries"]
            if e
            and re.fullmatch(
                r"https://www\.twitch\.tv/videos/[0-9]+", e.get("url") or ""
            )
        }


def finder():
    with st.expander("Найти записи по нику Twitch"):
        with st.form("search_vods"):
            nick = st.text_input("Ник стримера", max_chars=26)
            if st.form_submit_button("Найти записи"):
                st.session_state.pop("vods", None)
                try:
                    with st.spinner("Ищем записи…"):
                        st.session_state.vods = search(nick.strip().lower().lstrip("@"))
                except Exception:
                    st.warning(
                        "Не удалось найти канал. Проверьте ник или вставьте ссылку."
                    )
        vods = st.session_state.get("vods")
        if vods:
            choice = st.selectbox(
                "Последние записи",
                list(vods),
                format_func=lambda k: vods[k] + " · " + k.split("/")[-1],
            )
            if st.button("Подставить ссылку"):
                st.session_state.vod_link = choice
        elif vods == {}:
            st.info("Открытых записей нет.")


def face(path, a, b):
    try:
        import cv2
    except ImportError:
        return None
    cap = cv2.VideoCapture(str(path))
    try:
        cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        hits = []
        for f in (0.15, 0.5, 0.85):
            cap.set(cv2.CAP_PROP_POS_MSEC, 1000 * (a + (b - a) * f))
            ok, img = cap.read()
            if not ok:
                continue
            h, w = img.shape[:2]
            if w < h:
                return None
            factor = min(1, 960 / w)
            gray = cv2.cvtColor(
                cv2.resize(img, None, fx=factor, fy=factor), cv2.COLOR_BGR2GRAY
            )
            frame = []
            for x, y, s, _ in cascade.detectMultiScale(gray, 1.1, 5, minSize=(24, 24)):
                cx, cy = (x + s / 2) / factor, (y + s / 2) / factor
                if 0.35 * w < cx < 0.65 * w:
                    continue
                frame.append((cx, cy, s / factor))
                if any(abs(cx - u) + abs(cy - v) < r * 0.65 for u, v, r in hits):
                    cw = int(min(w, h * 1.5, s / factor * 3.5)) // 2 * 2
                    ch = int(cw / 1.5) // 2 * 2
                    return (
                        cw,
                        ch,
                        int(max(0, min(w - cw, cx - cw / 2))),
                        int(max(0, min(h - ch, cy - ch / 2))),
                    )
            hits.extend(frame)
    except cv2.error:
        return None
    finally:
        cap.release()
    return None
