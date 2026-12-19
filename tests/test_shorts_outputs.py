from pathlib import Path
from types import SimpleNamespace

from adagent.finish import write_captions


def test_srt_captions_are_timed_and_subrip_formatted(tmp_path: Path):
    timeline = SimpleNamespace(rows=[
        SimpleNamespace(seg={"text": "A useful product solves this everyday problem."}, start=1.25, dur=2.5),
        SimpleNamespace(seg={"text": "Check the size before you choose."}, start=3.75, dur=1.5),
    ])
    target = tmp_path / "captions.srt"
    write_captions(timeline, target)
    text = target.read_text(encoding="utf-8")
    assert "1\n00:00:01,250 --> 00:00:03,750" in text
    assert "2\n00:00:03,750 --> 00:00:05,250" in text
    assert "A useful product solves this everyday problem." in text
