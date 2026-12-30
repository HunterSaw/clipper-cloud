import subprocess
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from engine import subtitles, srt


def intervals(path, lo, hi, cut):
    if not cut:
        return [(lo, hi)]
    p = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-i",
            str(path),
            "-vn",
            "-af",
            "silencedetect=noise=-38dB:d=0.8",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=90,
    )
    parts = []
    for x, y in re.findall(
        r"silence_start: ([\d.]+).*?silence_end: ([\d.]+)", p.stderr, re.S
    ):
        x, y = max(lo, float(x) + 0.14), min(hi, float(y) - 0.14)
        if y <= x:
            continue
        if x - lo > 0.05:
            parts.append((lo, x))
        lo = y
    if hi - lo > 0.05:
        parts.append((lo, hi))
    if not parts:
        raise ValueError("В этом участке только тишина.")
    return parts


def export(
    clip,
    text,
    offset,
    color="Жёлтый",
    scale="Средний",
    bounds=None,
    cut=False,
    font="DejaVu Sans",
):
    tokens = text.splitlines()
    if len(tokens) != len(clip["timings"]):
        raise ValueError(
            "Сохраните число строк: одна строка на каждую исходную метку времени."
        )
    duration = clip["end"] - clip["start"]
    words = []
    for (a, b), token in zip(clip["timings"], tokens):
        token = token.strip()
        if len(token) > 60 or not token.isprintable():
            raise ValueError("В строке допустимо до 60 печатных символов.")
        a, b = max(0, a + offset), min(duration, b + offset)
        if token and b > a:
            words.append((a, b, token))
    bounds = bounds or (0.0, duration)
    if not 0 <= bounds[0] < bounds[1] <= duration + 0.001:
        raise ValueError("Проверьте границы клипа.")
    data = clip["clean"]
    edited = cut or bounds != (0.0, duration)
    if clip["captions"] or edited:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "clean.mp4").write_bytes(data)
            parts = intervals(folder / "clean.mp4", *bounds, cut)
            shifted = []
            pos = 0
            filters = []
            for i, (a, b) in enumerate(parts):
                shifted.extend(
                    (max(a, s) - a + pos, min(b, e) - a + pos, t)
                    for s, e, t in words
                    if s < b and e > a
                )
                pos += b - a
                filters.extend(
                    [
                        f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{i}]",
                        f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{i}]",
                    ]
                )
            words, duration = shifted, pos
            if font not in ("DejaVu Sans", "DejaVu Serif", "DejaVu Sans Mono"):
                raise ValueError("Неизвестный шрифт.")
            w, h = map(int, clip["ratio"].split(":"))
            height = 1920 if w < h else 1080
            width = height * w // h
            ass = (
                subtitles(words, 0, duration)
                .replace("PlayResX: 1080", f"PlayResX: {width}")
                .replace("PlayResY: 1920", f"PlayResY: {height}")
            )
            ass = ass.replace("Arial,84", f"Arial,{round(width * 0.06)}").replace(
                "65,65,320,1", f"{width // 20},{width // 20},{height // 7},1"
            )
            accent = {
                "Жёлтый": "00E8FF",
                "Лайм": "6BF5B6",
                "Голубой": "FFD45C",
                "Розовый": "AB72FF",
            }[color]
            factor = {"Мелкий": 0.8, "Средний": 1, "Крупный": 1.2}[scale]
            ass = ass.replace("&H00E8FF&", f"&H{accent}&").replace(
                f"Main,Arial,{round(width * 0.06)},",
                f"Main,Arial,{round(width * 0.06 * factor)},",
                1,
            )
            (folder / "words.ass").write_text(
                ass.replace("Style: Main,Arial,", f"Style: Main,{font},", 1),
                encoding="utf-8-sig",
            )
            args = ["-vf", "ass=words.ass", "-c:a", "copy"]
            if edited:
                filters.append(
                    "".join(f"[v{i}][a{i}]" for i in range(len(parts)))
                    + f"concat=n={len(parts)}:v=1:a=1[base][audio]"
                )
                filters.append(
                    "[base]"
                    + ("ass=words.ass" if clip["captions"] and words else "null")
                    + "[video]"
                )
                args = [
                    "-filter_complex_threads",
                    "1",
                    "-filter_complex",
                    ";".join(filters),
                    "-map",
                    "[video]",
                    "-map",
                    "[audio]",
                    "-c:a",
                    "aac",
                ]
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    "clean.mp4",
                    *args,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "19",
                    "-movflags",
                    "+faststart",
                    "out.mp4",
                ],
                cwd=tmp,
                check=True,
                timeout=600,
            )
            data = (folder / "out.mp4").read_bytes()
    clip.update(
        data=data,
        srt=srt(words, 0, duration),
        text=text,
        offset=offset,
        color=color,
        scale=scale,
        bounds=bounds,
        cut=cut,
        font=font,
        duration=duration,
    )
