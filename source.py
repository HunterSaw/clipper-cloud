"""Strict source parsing and bounded downloads; no arbitrary URL fetching."""
import re
import json
import subprocess
import math
import shutil
from urllib.parse import urlsplit, parse_qs
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

MAX_BYTES = 1024**3
MIN_DURATION = 0
MAX_DURATION = 3600


class SourceDownloadError(ValueError):
    """A source failure, not an account/session failure."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def validate_duration(duration):
    if not isinstance(duration,(int,float)) or not math.isfinite(duration) or not 0 < duration <= MAX_DURATION:
        raise ValueError("Нужна запись длиннее 0 секунд и не более 60 минут.")
    return duration


def inspect_video(path):
    try:
        result = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
            "-show_entries", "stream=codec_type,duration:format=duration", "-of", "json", str(path)], timeout=30))
        streams = result.get("streams", [])
        types = {s.get("codec_type") for s in streams}
        if "video" not in types:
            raise ValueError("В файле не найдена видеодорожка.")
        if "audio" not in types:
            raise ValueError("В записи нет звука. Выберите видео со звуковой дорожкой.")
        durations = [float(s["duration"]) for s in [result.get("format", {}), *streams]
                     if s.get("duration") not in (None, "N/A")]
        if not durations or not all(math.isfinite(d) and d > 0 for d in durations):
            raise ValueError("Не удалось определить длительность. Экспортируйте запись в MP4.")
        return max(durations)
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError):
        raise ValueError("Файл не читается. Нужна завершённая запись с видео и звуком; проверьте FFmpeg.") from None


def canonical(url):
    raw = url.strip()
    if not raw or len(raw) > 2048 or any(ch.isspace() for ch in raw):
        raise ValueError("Введите одну корректную ссылку на YouTube или Twitch.")
    if "://" not in raw:
        raw = "https://" + raw
    try:
        u = urlsplit(raw)
        host = (u.hostname or "").lower()
        if u.scheme not in ("http", "https") or u.username or u.password or u.port not in (None, 80, 443):
            raise ValueError()
    except ValueError:
        raise ValueError("Разрешены только обычные HTTP/HTTPS-ссылки YouTube и Twitch.") from None
    path = u.path.strip("/")
    if host in ("twitch.tv", "www.twitch.tv", "m.twitch.tv"):
        if re.fullmatch(r"videos/\d+", path):
            return "https://www.twitch.tv/" + path
        if re.fullmatch(r"[A-Za-z0-9_]+/clip/[A-Za-z0-9_-]+", path):
            return "https://clips.twitch.tv/" + path.rsplit("/", 1)[1]
    if host == "clips.twitch.tv" and re.fullmatch(r"[A-Za-z0-9_-]+", path):
        return "https://clips.twitch.tv/" + path
    key = ""
    if host in ("youtu.be", "www.youtu.be"):
        key = path
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"):
        if path == "watch":
            keys = parse_qs(u.query).get("v", [])
            key = keys[0] if len(keys) == 1 else ""
        elif path.startswith(("live/", "shorts/", "embed/", "v/")):
            key = path.split("/", 1)[1]
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", key):
        return "https://www.youtube.com/watch?v=" + key
    raise ValueError("Нужна ссылка на видео YouTube, запись twitch.tv/videos/123456 или публичный Twitch-клип. Ссылки на каналы и плейлисты не подходят.")


def runtime_options():
    return {name: {"path": path} for name in ("deno", "node", "quickjs", "bun")
            if (path := shutil.which(name))}


def download(url, folder, progress=None, *, window=None, byte_limit=MAX_BYTES):
    byte_limit = min(MAX_BYTES, byte_limit)
    size_error = f"Запись превышает {byte_limit//1024**2} МБ. Выберите более короткий участок." if byte_limit < MAX_BYTES else "Запись превышает 1 ГБ. Загрузите сжатый файл."
    link = canonical(url)
    if window is not None:
        start, length = window
        if not link.startswith("https://www.twitch.tv/videos/") or start < 0 or not 0 < length <= MAX_DURATION:
            raise ValueError("Выберите участок записи Twitch длительностью до 60 минут.")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise ValueError("На сервере не установлен FFmpeg. Обратитесь к администратору.")

    rejected = None
    def check(info, *, incomplete=False):
        nonlocal rejected
        rejected = validate(info, incomplete=incomplete)
        return rejected

    def validate(info, *, incomplete=False):
        if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
            return "Дождитесь окончания эфира и обработки записи площадкой."
        duration = info.get("duration")
        if window is not None:
            if incomplete and duration is None:
                return None
            if not isinstance(duration, (int, float)) or not math.isfinite(duration) or start >= duration:
                return "Начало участка должно быть раньше конца записи Twitch."
            return None
        if isinstance(duration, (int, float)) and math.isfinite(duration) and duration > MAX_DURATION:
            t = int(duration)
            return f"Длительность записи — {t//3600}:{t//60%60:02}:{t%60:02}. Лимит — 60 минут. Выберите более короткую запись."
        if not incomplete and (not isinstance(duration, (int, float)) or not math.isfinite(duration)
                               or not MIN_DURATION < duration <= MAX_DURATION):
            return "Нужна готовая запись длиннее 0 секунд и не более 60 минут."
        size = info.get("filesize")
        if size and size > byte_limit:
            return size_error

    downloaded = {}
    def guard(data):
        filename = data.get("filename", "stream")
        downloaded[filename] = data.get("downloaded_bytes", 0)
        if sum(downloaded.values()) > byte_limit or sum(p.stat().st_size for p in folder.iterdir() if p.is_file()) > byte_limit:
            raise ValueError(size_error)
        if progress and data.get("status") == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            progress(min(.99, downloaded[filename] / total) if total else None)

    runtimes = runtime_options()
    if "youtube.com" in link and not runtimes:
        raise SourceDownloadError(
            "На сервере нет JS-runtime для YouTube. Установите Deno и перезапустите приложение.",
            "JS_RUNTIME_MISSING")
    options = dict(outtmpl=str(folder / "record.%(ext)s"), noplaylist=True,
                   format="bv*[height<=720]+ba/b[height<=720]",
                   merge_output_format="mp4", match_filter=check, max_filesize=byte_limit,
                   progress_hooks=[guard], socket_timeout=20, retries=3, fragment_retries=3,
                   extractor_retries=3, concurrent_fragment_downloads=1,
                   js_runtimes=runtimes, quiet=True, noprogress=True)
    if window is not None:
        def ranges(info, ydl):
            yield {"start_time": start, "end_time": min(start + length, info["duration"])}
        options.update(download_ranges=ranges, format="b[height<=720][protocol^=m3u8]",
                       external_downloader_args={"ffmpeg_o": ["-fs", str(byte_limit)]})
        options.pop("max_filesize")
        if length > 1800:
            options["format"] = "b[height<=480][protocol^=m3u8]/b[height<=720][protocol^=m3u8]"
    def fetch(opts):
        with YoutubeDL(opts) as dl:
            result = dl.extract_info(link, download=True)
            if rejected:
                raise ValueError(rejected)
            if window is not None and result:
                expected = min(length, result["duration"] - start)
                output = folder / "record.mp4"
                if output.exists() and inspect_video(output) + 2 < expected:
                    raise ValueError("Участок получен не полностью. Выберите меньшую длительность.")
            if result is None:
                raise ValueError("Запись пропущена: нужна публичная обработанная запись до 60 минут и до 1 ГБ.")
    try:
        try:
            fetch(options)
        except DownloadError as first:
            if window is not None or "unable to download video data: http error 403" not in str(first).lower():
                raise
            # Isolate the alternative from incomplete streams; keep the shared size budget.
            alternate = folder / "combined"
            alternate.mkdir()
            try:
                fetch(dict(options, format="b[height<=720]",
                           outtmpl=str(alternate / "record.%(ext)s")))
            except DownloadError as retry:
                if "requested format is not available" in str(retry).lower():
                    raise first
                raise
            folder = alternate
    except DownloadError as exc:
        reason = str(exc).lower()
        code = "SOURCE_DOWNLOAD_FAILED"
        if any(s in reason for s in ("private", "subscriber", "members", "not available", "404")):
            msg = "Запись закрыта, удалена или доступна только подписчикам. Выберите публичную запись либо файл."
        elif any(s in reason for s in ("403", "429", "sign in", "bot", "po token", "challenge")):
            code = ("SOURCE_HTTP_403" if "403" in reason else
                    "SOURCE_HTTP_429" if "429" in reason else "SOURCE_AUTH_CHALLENGE")
            msg = ("Площадка ограничила загрузку с сервера. Это не ошибка ссылки или входа в Clipper. "
                   "Администратору: проверьте версии yt-dlp, EJS и Deno и журналы Streamlit. "
                   "Если блокируется IP облака, обновление кода не гарантирует доступ: "
                   "загрузите видео файлом или используйте сервер с разрешённым доступом к площадке.")
        elif "format" in reason:
            msg = "Не найден доступный формат до 720p со звуком. Проверьте yt-dlp и JS-runtime либо загрузите MP4."
        else:
            msg = "Не удалось скачать запись. Проверьте публикацию и доступность видео, затем повторите или загрузите файл."
        raise SourceDownloadError(msg, code) from None
    files = [p for p in folder.glob("record.*") if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".ts", ".mov")]
    if len(files) != 1 or not files[0].stat().st_size:
        raise ValueError("Не удалось получить видео. Проверьте доступность записи или загрузите файл.")
    if files[0].stat().st_size > byte_limit:
        raise ValueError(size_error)
    return files[0]
