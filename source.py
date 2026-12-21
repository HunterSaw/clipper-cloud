import re
import json
import subprocess
import math
from urllib.parse import urlsplit, parse_qs
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

def inspect_video(path):
    try:
        result=json.loads(subprocess.check_output(["ffprobe","-v","error","-protocol_whitelist","file,pipe",
            "-show_entries","stream=codec_type,duration:format=duration","-of","json",str(path)],timeout=30))
        streams=result.get("streams",[])
        types={s.get("codec_type") for s in streams}
        if "video" not in types:
            raise ValueError("В файле не найдена видеодорожка.")
        if "audio" not in types:
            raise ValueError("В записи нет звуковой дорожки. Выбери видео со звуком.")
        times=[result.get("format",{})]+streams
        durations=[float(s["duration"]) for s in times if s.get("duration") not in (None,"N/A")]
        if not durations or not math.isfinite(max(durations)):
            raise ValueError("Не удалось определить длительность. Экспортируй запись в MP4.")
        return max(durations)
    except (subprocess.SubprocessError,json.JSONDecodeError):
        raise ValueError("Файл не читается. Загрузи завершённую запись MP4 с видео и звуком.") from None

def canonical(url):
    u = urlsplit(url.strip())
    host = u.hostname
    path = u.path.strip("/")
    if host in ("twitch.tv","www.twitch.tv","m.twitch.tv") and re.fullmatch(r"videos/\d+",path):
        return "https://www.twitch.tv/"+path
    key = ""
    if host == "youtu.be":
        key = path
    elif host in ("youtube.com","www.youtube.com","m.youtube.com"):
        if path == "watch":
            key = parse_qs(u.query).get("v",[""])[0]
        elif path.startswith(("live/","shorts/")):
            key = path.split("/",1)[1]
    if re.fullmatch(r"[\w-]{11}",key,re.ASCII):
        return "https://www.youtube.com/watch?v="+key
    raise ValueError("Нужна ссылка на YouTube или Twitch в формате twitch.tv/videos/123456.")

def download(url, folder):
    link = canonical(url)
    limit = 240*1024**2
    def check(info, *, incomplete=False):
        if info.get("is_live") or info.get("live_status") in ("is_live","is_upcoming"):
            raise ValueError("Дождись окончания эфира.")
        if not incomplete and info.get("duration") and not 30 <= info["duration"] <= 2100:
            raise ValueError("Нужна готовая запись от 30 секунд до 35 минут с известной длительностью.")
    def guard(data):
        if data.get("downloaded_bytes",0)>limit:
            raise ValueError("Запись превышает 240 МБ. Загрузи сжатый файл.")
    options = dict(outtmpl=str(folder/"record.%(ext)s"), noplaylist=True,
        format="b[height<=480]/bv[height<=480]+ba/b[height<=720]/bv[height<=720]+ba/b/bv+ba",
        merge_output_format="mp4/mkv",
        match_filter=check, max_filesize=limit, progress_hooks=[guard],
        socket_timeout=20, retries=2, quiet=True, noprogress=True)
    try:
        with YoutubeDL(options) as dl:
            dl.extract_info(link,download=True)
    except DownloadError as exc:
        reason=str(exc).lower()
        if "403" in reason or "sign in" in reason or "bot" in reason:
            msg="Сервис ограничил доступ с облачного сервера. Загрузи свою запись через «Файл»."
        elif "private" in reason or "subscriber" in reason or "members" in reason:
            msg="Запись закрыта или доступна только подписчикам. Нужна публичная запись или файл."
        elif "format" in reason:
            msg="Не найден доступный формат видео со звуком. Попробуй загрузить MP4."
        else:
            msg="Скачать запись не удалось. Проверь, что она опубликована и обработана площадкой, или выбери «Файл»."
        raise ValueError(msg) from None
    files = [p for p in folder.glob("record.*") if p.suffix in (".mp4",".mkv",".webm",".ts",".mov")]
    if len(files)!=1 or files[0].stat().st_size>limit:
        raise ValueError("Не удалось получить видео до 240 МБ. Попробуй файл.")
    return files[0]
