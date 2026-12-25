from pathlib import Path
import pytest
from yt_dlp.utils import DownloadError
import source


@pytest.mark.parametrize("url, expected", [
    ("youtu.be/dQw4w9WgXcQ?si=123", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=123", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://youtube.com/live/dQw4w9WgXcQ?si=abc", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://youtube-nocookie.com/embed/dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
    ("https://www.twitch.tv/videos/123456?t=1h", "https://www.twitch.tv/videos/123456"),
    ("twitch.tv/channel/clip/HappyClip-123", "https://clips.twitch.tv/HappyClip-123"),
    ("https://clips.twitch.tv/HappyClip-123", "https://clips.twitch.tv/HappyClip-123"),
])
def test_canonical(url, expected):
    assert source.canonical(url) == expected


@pytest.mark.parametrize("url", ["", "file:///etc/passwd", "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ", "https://youtube.com@127.0.0.1/watch?v=dQw4w9WgXcQ", "https://youtube.com:123/watch?v=dQw4w9WgXcQ", "https://youtube.com/watch?v=bad", "https://twitch.tv/channel", "https://youtube.com/playlist?list=1", "https://youtu.be/dQw4w9WgXcQ/other", "http://127.0.0.1", "https://youtube.com/watch?v=dQw4w9WgXcQ&v=abcdefghijk", "https://youtu.be/dQw4w9WgXcQ bad"])
def test_reject(url):
    with pytest.raises(ValueError):
        source.canonical(url)


def fake_downloader(monkeypatch, effect):
    class Fake:
        def __init__(self, opts):
            self.opts = opts
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def extract_info(self, link, download):
            return effect(self.opts)
    monkeypatch.setattr(source, "YoutubeDL", Fake)
    monkeypatch.setattr(source.shutil, "which", lambda name: "/bin/" + name)


def test_download_options_and_output(monkeypatch, tmp_path):
    def effect(opts):
        assert opts["js_runtimes"]["node"]
        assert opts["merge_output_format"] == "mp4"
        assert opts["match_filter"]({"duration": 120}) is None
        assert opts["match_filter"]({"duration": 3000}) is None
        assert opts["match_filter"]({"duration": 3600}) is None
        assert opts["match_filter"]({"duration": 1}) is None
        assert opts["match_filter"]({"duration": 0})
        assert opts["match_filter"]({"duration": 3601})
        assert opts["match_filter"]({"duration": 120, "is_live": True})
        assert opts["match_filter"]({"duration": float("nan")})
        assert opts["match_filter"]({})
        assert opts["match_filter"]({"duration": 120}) is None
        (tmp_path / "record.mp4").write_bytes(b"video")
        return {"id": "123"}
    fake_downloader(monkeypatch, effect)
    assert source.download("youtu.be/dQw4w9WgXcQ", tmp_path).name == "record.mp4"


def test_twitch_window(monkeypatch, tmp_path):
    def effect(opts):
        info = {"duration": 13342, "filesize": 5 * source.MAX_BYTES}
        assert opts["match_filter"](info) is None
        assert opts["match_filter"]({"duration": 13200})
        assert opts["match_filter"](info) is None
        assert list(opts["download_ranges"](info, None)) == [{"start_time": 13200, "end_time": 13342}]
        (tmp_path / "record.mp4").write_bytes(b"clip")
        return info
    fake_downloader(monkeypatch, effect)
    monkeypatch.setattr(source, "inspect_video", lambda p: 142)
    source.download("twitch.tv/videos/2964994500", tmp_path, window=(13200,900))
    with pytest.raises(ValueError):
        source.download("twitch.tv/videos/2964994500", tmp_path, window=(0,3601))


def test_long_twitch_recording(monkeypatch, tmp_path):
    def effect(opts):
        opts["match_filter"]({"duration": 13342})
        return {"id": "2964994500"}
    fake_downloader(monkeypatch, effect)
    with pytest.raises(ValueError, match="3:42:22.*60 минут"):
        source.download("twitch.tv/videos/2964994500", tmp_path)


def test_skipped_download(monkeypatch, tmp_path):
    fake_downloader(monkeypatch, lambda _: None)
    with pytest.raises(ValueError, match="пропущена"):
        source.download("youtu.be/dQw4w9WgXcQ", tmp_path)


def test_admin_download_limit(monkeypatch, tmp_path):
    def effect(opts):
        assert opts["external_downloader_args"]["ffmpeg_o"] == ["-fs", str(8*1024**2)]
        opts["progress_hooks"][0]({"downloaded_bytes": 8*1024**2+1})
    fake_downloader(monkeypatch, effect)
    with pytest.raises(ValueError,match="8 МБ"):
        source.download("twitch.tv/videos/123456",tmp_path,window=(0,60),byte_limit=8*1024**2)


def test_size_guard(monkeypatch, tmp_path):
    def effect(opts):
        guard = opts["progress_hooks"][0]
        assert opts["max_filesize"] == 1024**3
        guard({"filename": "video", "downloaded_bytes": 1024**3})
        guard({"filename": "video", "downloaded_bytes": source.MAX_BYTES // 2 + 1})
        guard({"filename": "audio", "downloaded_bytes": source.MAX_BYTES // 2 + 1})
    fake_downloader(monkeypatch, effect)
    with pytest.raises(ValueError, match="1 ГБ"):
        source.download("youtu.be/dQw4w9WgXcQ", tmp_path)


@pytest.mark.parametrize("error, message", [("HTTP 403 bot", "ограничила"), ("private video", "закрыта"), ("requested format", "формат")])
def test_download_errors(monkeypatch, tmp_path, error, message):
    def effect(opts):
        raise DownloadError(error)
    fake_downloader(monkeypatch, effect)
    with pytest.raises(ValueError, match=message):
        source.download("youtu.be/dQw4w9WgXcQ", tmp_path)


@pytest.mark.parametrize("error, code", [
    ("HTTP Error 403: Forbidden", "SOURCE_HTTP_403"),
    ("HTTP Error 429", "SOURCE_HTTP_429"),
    ("Sign in to confirm you are not a bot", "SOURCE_AUTH_CHALLENGE"),
])
def test_source_error_codes(monkeypatch, tmp_path, error, code):
    def effect(opts):
        raise DownloadError(error)
    fake_downloader(monkeypatch, effect)
    with pytest.raises(source.SourceDownloadError) as caught:
        source.download("youtu.be/dQw4w9WgXcQ", tmp_path)
    assert caught.value.code == code


def test_media_403_combined_fallback(monkeypatch, tmp_path):
    calls = []
    def effect(opts):
        calls.append(opts["format"])
        if len(calls) == 1:
            (tmp_path / "record.f1.mp4").write_bytes(b"partial")
            raise DownloadError("ERROR: unable to download video data: HTTP Error 403: Forbidden")
        assert opts["format"] == "b[height<=720]"
        Path(opts["outtmpl"] % {"ext": "mp4"}).write_bytes(b"combined")
        return {"id": "ok"}
    fake_downloader(monkeypatch, effect)
    assert source.download("youtu.be/dQw4w9WgXcQ", tmp_path).read_bytes() == b"combined"
    assert len(calls) == 2


def test_missing_runtime(monkeypatch, tmp_path):
    monkeypatch.setattr(source.shutil, "which", lambda name: "/bin/" + name if name in ("ffmpeg", "ffprobe") else None)
    with pytest.raises(source.SourceDownloadError) as caught:
        source.download("youtu.be/dQw4w9WgXcQ", tmp_path)
    assert caught.value.code == "JS_RUNTIME_MISSING"
