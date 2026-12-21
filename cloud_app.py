from pathlib import Path
import math
import subprocess
from tempfile import TemporaryDirectory

import streamlit as st
from faster_whisper import WhisperModel
from engine import candidates, levels, render, select

st.set_page_config(page_title="Clipper")
st.title("Clipper — видео в Shorts")
MAX_MINUTES = 35
st.caption(f"Один клип из файла с речью: 30 секунд — {MAX_MINUTES} минут, до 80 МБ.")


@st.cache_resource
def whisper():
    return WhisperModel("tiny", device="cpu", compute_type="int8", cpu_threads=2)


upload = st.file_uploader("Видео", type=["mp4", "mkv", "mov", "webm"])
if st.button("Нарезать", disabled=upload is None):
    st.session_state.pop("clip", None)
    try:
        with st.spinner("Распознаю речь и монтирую…"), TemporaryDirectory() as tmp:
            src = Path(tmp) / ("source" + Path(upload.name).suffix)
            src.write_bytes(upload.getbuffer())
            duration = float(subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", str(src)], timeout=20))
            if not math.isfinite(duration) or not 30 <= duration <= MAX_MINUTES * 60:
                raise ValueError(f"Нужно видео длительностью от 30 секунд до {MAX_MINUTES} минут.")
            segments, _ = whisper().transcribe(str(src), word_timestamps=True, vad_filter=True)
            words = [(w.start, w.end, w.word.strip()) for seg in segments
                     for w in (seg.words or []) if w.word.strip()]
            clips = select(candidates(words, duration, levels(src)), 1, "", lambda _: None)
            if not clips:
                raise ValueError("Не удалось найти фрагмент с речью.")
            dest = Path(tmp) / "short.mp4"
            render(src, dest, words, *clips[0], compact=True)
            st.session_state.clip = dest.read_bytes()
    except Exception as err:
        st.error(f"Не удалось обработать видео: {err}")

if "clip" in st.session_state:
    st.video(st.session_state.clip)
    st.download_button("Скачать MP4", st.session_state.clip, "short.mp4", "video/mp4")
