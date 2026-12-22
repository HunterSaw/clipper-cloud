import subprocess, shutil
import pytest
from test_integration import database as database_fixture
from accounts import db
import community

database = database_fixture


def test_codes(database):
    with db(database) as c:
        c.execute(
            "INSERT INTO studio_codes VALUES('REF','invite',1,10,'member'),('BONUS','Клипы',3,2,NULL),('DAYS','PRO',5,1,NULL)"
        )
    for code in ["REF", "BONUS", "DAYS"]:
        community.redeem(database, "owner", code)
        with pytest.raises(ValueError):
            community.redeem(database, "owner", code)
    with db(database) as c:
        assert c.execute(
            "SELECT extra_clips FROM clipper_accounts WHERE username='member'"
        ).fetchone() == (1,)
        assert c.execute(
            "SELECT extra_clips,until_at>now() FROM clipper_accounts WHERE username='owner'"
        ).fetchone() == (3, True)


def test_cut(tmp_path, monkeypatch):
    from engine import render
    from caption_edit import export

    if not shutil.which("ffmpeg"):
        imageio = pytest.importorskip("imageio_ffmpeg")
        (tmp_path / "ffmpeg").symlink_to(imageio.get_ffmpeg_exe())
        monkeypatch.setenv("PATH", str(tmp_path), prepend=":")
    src = tmp_path / "in.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=s=320x180:d=4",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=4",
            "-af",
            "volume=0:enable='between(t,1,2.5)'",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(src),
        ],
        check=True,
    )
    out = tmp_path / "out.mp4"
    render(src, out, [], 0, 4, compact=True, captions=False, camera=(120, 80, 4, 4))
    clip = dict(
        start=30,
        end=34,
        clean=out.read_bytes(),
        captions=True,
        timings=[(0.3, 0.8), (3, 3.5)],
        ratio="9:16",
    )
    export(clip, "Раз\nДва", 0, bounds=(0.2, 3.8), cut=True, font="DejaVu Serif")
    assert 2.2 < clip["duration"] < 2.6 and "00:00:01," in clip["srt"]
    assert clip["data"] != clip["clean"]
