import json
import shutil
import subprocess
import pytest
from engine import render, srt, subtitles, candidates, select
from source import inspect_video


def test_srt_and_ass_safety():
    words=[(0,1,"Hello"),(1,2,"{test}\\bad"),(3,4,"world!")]
    text=srt(words, .5, 3.5)
    assert "00:00:00,000 --> 00:00:00,500" in text
    assert "{test}" not in subtitles(words,0,4)
    assert text.count("-->")==3


def test_highlight_priority():
    from engine import highlight
    plain = (0, 40, "слово " * 40, 0)
    vivid = (5, 45, "Как это получилось? Вот это да!", .9)
    assert highlight(plain)[0] < highlight(vivid)[0] <= 100
    assert "громкости" in highlight(vivid)[1]
    assert select([plain, vivid], 1, "", lambda _: None) == [(5,45)]


def test_nonoverlapping_selection():
    words=[(i,i+.8,"test!") for i in range(120)]
    clips=select(candidates(words,120,[-40]*120,30),3,"",lambda _:None)
    assert clips
    assert all(a>=y or b<=x for i,(a,b) in enumerate(clips) for x,y in clips[:i])


@pytest.mark.parametrize("ratio, size, captions", [("9:16", (720,1280),True),("1:1",(720,720),False),("16:9",(1280,720),True)])
def test_real_render(tmp_path, ratio, size, captions):
    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg not installed")
    src=tmp_path/"input.mp4"
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=blue:s=320x180:r=24:d=2", "-f","lavfi","-i","sine=frequency=440:duration=2","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-shortest",str(src)],check=True)
    assert 1.9<inspect_video(src)<2.2
    out=tmp_path/"clip.mp4"
    render(src,out,[(0,1,"Проверка"),(1,2,"субтитров")],0,2,compact=True,ratio=ratio,captions=captions)
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-of","json",str(out)]))
    v=next(s for s in info["streams"] if s["codec_type"]=="video")
    assert (v["width"],v["height"])==size
    assert any(s["codec_type"]=="audio" for s in info["streams"])
