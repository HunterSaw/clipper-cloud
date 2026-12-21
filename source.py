import re
from urllib.parse import urlsplit, parse_qs
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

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
        if not incomplete and not 30 <= (info.get("duration") or 0) <= 2100:
            raise ValueError("Нужна готовая запись от 30 секунд до 35 минут с известной длительностью.")
    def guard(data):
        if data.get("downloaded_bytes",0)>limit:
            raise ValueError("Запись превышает 240 МБ. Загрузи сжатый файл.")
    options = dict(outtmpl=str(folder/"record.%(ext)s"), noplaylist=True,
        format="b[height<=480]/bv[height<=480]+ba/b[height<=720]",
        match_filter=check, max_filesize=limit, progress_hooks=[guard],
        socket_timeout=20, retries=2, quiet=True, noprogress=True)
    try:
        with YoutubeDL(options) as dl:
            dl.extract_info(link,download=True)
    except DownloadError:
        raise ValueError("Площадка не отдала запись. Проверь доступность или загрузи файл вместо ссылки.") from None
    files = [p for p in folder.glob("record.*") if p.suffix in (".mp4",".mkv",".webm",".ts",".mov")]
    if len(files)!=1 or files[0].stat().st_size>limit:
        raise ValueError("Не удалось получить видео до 240 МБ. Попробуй файл.")
    return files[0]
