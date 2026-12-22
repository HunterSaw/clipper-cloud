import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from engine import subtitles, srt


def export(clip, text, offset, color="Жёлтый", scale="Средний"):
    tokens = text.splitlines()
    if len(tokens) != len(clip["timings"]):
        raise ValueError("Сохраните число строк: одна строка на каждую исходную метку времени.")
    duration = clip["end"] - clip["start"]
    words = []
    for (a, b), token in zip(clip["timings"], tokens):
        token = token.strip()
        if len(token) > 60 or not token.isprintable():
            raise ValueError("В строке допустимо до 60 печатных символов.")
        a, b = max(0, a + offset), min(duration, b + offset)
        if token and b > a:
            words.append((a, b, token))
    if not words:
        raise ValueError("Нет текста в пределах клипа. Проверьте сдвиг.")
    data = clip["clean"]
    if clip["captions"]:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "clean.mp4").write_bytes(data)
            w, h = map(int, clip["ratio"].split(":"))
            height = 1920 if w < h else 1080
            width = height * w // h
            ass = subtitles(words, 0, duration).replace("PlayResX: 1080", f"PlayResX: {width}").replace("PlayResY: 1920", f"PlayResY: {height}")
            ass = ass.replace("Arial,84", f"Arial,{round(width*.06)}").replace("65,65,320,1", f"{width//20},{width//20},{height//7},1")
            accent = {"Жёлтый":"00E8FF", "Лайм":"6BF5B6", "Голубой":"FFD45C", "Розовый":"AB72FF"}[color]
            factor = {"Мелкий": .8, "Средний": 1, "Крупный": 1.2}[scale]
            ass = ass.replace("&H00E8FF&", f"&H{accent}&").replace(
                f"Main,Arial,{round(width*.06)},", f"Main,Arial,{round(width*.06*factor)},", 1)
            (folder / "words.ass").write_text(ass, encoding="utf-8-sig")
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", "clean.mp4",
                            "-vf", "ass=words.ass", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "19", "-c:a", "copy", "-movflags", "+faststart", "out.mp4"],
                           cwd=tmp, check=True, timeout=600)
            data = (folder / "out.mp4").read_bytes()
    clip.update(data=data, srt=srt(words, 0, duration), text=text, offset=offset, color=color, scale=scale)
