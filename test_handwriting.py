import asyncio
import io
import json
import random
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

import db
import handwriting as hw
import main
import paper
from test_desk import client, credentials, desk, post, seed  # noqa: F401

FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").read_bytes()


def variant(scale=1.0, lift=0.0, without=""):
    """The sample font redrawn at another size and height, like a handmade font."""
    with TTFont(io.BytesIO(FONT)) as face:
        upem, glyf, glyphs = face["head"].unitsPerEm, face["glyf"], face.getGlyphSet()
        for name in {face.getBestCmap()[ord(c)] for c in hw.X_CHARS}:
            rec = DecomposingRecordingPen(glyphs)
            glyphs[name].draw(rec)
            pen = TTGlyphPen(None)
            rec.replay(TransformPen(pen, (scale, 0, 0, scale, 0, lift * upem)))
            glyf[name] = pen.glyph()
        for table in face["cmap"].tables:
            for char in without:
                table.cmap.pop(ord(char), None)
        buf = io.BytesIO()
        face.save(buf)
        return buf.getvalue()


@pytest.fixture()
def box(monkeypatch):
    """Run the real renderer in a subprocess. smoke.py covers the container."""

    async def run(job):
        out = subprocess.run(
            [sys.executable, hw.__file__],
            input=json.dumps(job).encode(),
            capture_output=True,
            check=True,
        ).stdout
        head, _, pdf = out.partition(b"\n")
        meta = json.loads(head)
        if "error" in meta:
            raise HTTPException(400, meta["error"])
        return meta, pdf

    monkeypatch.setattr(paper, "run", run)


def send(c, name, data):
    return c.post("/fonts", files={"file": (name, data)})


def test_fonts_are_private_and_deduplicated(desk, box):  # noqa: F811
    second = variant(0.5, 0.3)
    assert send(desk, "../my <hand>.ttf", FONT).is_success
    assert send(desk, "copy.ttf", FONT).is_success
    fonts = send(desk, "second.ttf", second).json()["fonts"]
    assert [f["name"] for f in fonts] == ["my _hand_.ttf", "second.ttf"]
    assert desk.get("/state").json()["fonts"] == fonts
    bad = send(desk, "bad.ttf", b"bad")
    assert bad.status_code == 400 and "usable" in bad.json()["error"]
    assert send(desk, "big.ttf", bytes(paper.MAX_BYTES + 1)).status_code == 400
    assert send(desk, "huge.ttf", bytes(8500001)).status_code == 413
    assert send(desk, "empty.ttf", b"").status_code == 400

    link = post(desk, "admin/invite", dict(name="student"))["link"].split("#")[1]
    with client() as student:
        assert send(student, "a.ttf", FONT).status_code == 401
        post(student, "auth", credentials("", link))
        assert student.get("/state").json()["fonts"] == []
        target = dict(font=fonts[0]["id"])
        assert student.post("/do/unfont", json=target).status_code == 404
        assert send(student, "mine.ttf", FONT).is_success
        assert (
            student.post(
                "/fonts",
                files={"file": ("a.ttf", FONT)},
                headers={"origin": "https://example.org"},
            ).status_code
            == 403
        )
        post(desk, "do/unfont", target)
        assert desk.get("/state").json()["fonts"] == fonts[1:]
        assert len(student.get("/state").json()["fonts"]) == 1


def test_font_limit(desk, box):  # noqa: F811
    with db.db() as c:
        c.executemany(
            "INSERT INTO fonts VALUES(1,?,'x',?)", [(str(i), b"x") for i in range(8)]
        )
    assert send(desk, "ninth.ttf", FONT).status_code == 409


def run_draft(desk, monkeypatch, answer, **extra):  # noqa: F811
    seen = []

    async def fake(uid, mid, data):
        seen.append(data["prompt"])
        return answer

    monkeypatch.setattr(main, "run_box", fake)
    post(desk, "do/run", dict(id=1, mid=1, **extra))
    for _ in range(200):
        if desk.get("/state").json()["jobs"][0]["status"] != "Running":
            break
        desk.portal.call(asyncio.sleep, 0.05)
    assert desk.get("/state").json()["jobs"][0]["status"] == "Review"
    return seen[0]


@pytest.fixture()
def job(desk):  # noqa: F811
    seed(desk)
    assert desk.post("/upload", data=dict(title="Essay", prompt="Write")).is_success


def test_agent_requests_handwriting(desk, box, job, monkeypatch):  # noqa: F811
    assert send(desk, "a.ttf", FONT).is_success
    run_draft(desk, monkeypatch, "[HANDWRITTEN]\nBir ödev.")
    d = desk.get("/job/1").json()
    assert d["answer"] == "Bir ödev." and d["paper"] and d["rendered"]
    assert any("handwriting (1 page)" in e["message"] for e in d["events"])
    first = desk.get("/pdf/1").content
    assert b"/Font" not in first and first.startswith(b"%PDF")

    # The choice is repeated to the agent, whose revision can go back to typed.
    prompt = run_draft(desk, monkeypatch, "Typed.", note="Type it")
    assert "Previous draft:\n[HANDWRITTEN]\nBir ödev." in prompt
    assert not desk.get("/job/1").json()["paper"]
    assert b"/Font" in desk.get("/pdf/1").content

    post(desk, "do/handwrite", dict(id=1))
    kept = desk.get("/pdf/1").content
    assert b"/Font" not in kept
    font = desk.get("/state").json()["fonts"][0]["id"]
    post(desk, "do/unfont", dict(font=font))
    post(desk, "do/finish", dict(id=1))
    assert desk.get("/pdf/1").content == kept
    for action in ("typed", "handwrite"):
        assert desk.post("/do/" + action, json=dict(id=1)).status_code == 409


def test_missing_font_is_never_silently_typed(desk, box, job, monkeypatch):  # noqa: F811
    run_draft(desk, monkeypatch, "**[handwritten]**\n\nAnswer")
    d = desk.get("/job/1").json()
    assert d["answer"] == "Answer" and d["paper"] and not d["rendered"]
    assert desk.get("/pdf/1").status_code == 409
    for action in ("finish", "handwrite"):
        assert desk.post("/do/" + action, json=dict(id=1)).status_code == 409
    post(desk, "do/typed", dict(id=1))
    assert b"/Font" in desk.get("/pdf/1").content
    post(desk, "do/finish", dict(id=1))


def test_other_users_cannot_render(desk, box, job, monkeypatch):  # noqa: F811
    run_draft(desk, monkeypatch, "Answer")
    link = post(desk, "admin/invite", dict(name="other"))["link"].split("#")[1]
    with client() as other:
        post(other, "auth", credentials("", link))
        for action in ("typed", "handwrite"):
            assert other.post("/do/" + action, json=dict(id=1)).status_code == 404


def test_handwritten_pdfs_count_towards_quota(desk, box, job, monkeypatch):  # noqa: F811
    assert send(desk, "a.ttf", FONT).is_success
    monkeypatch.setattr(paper, "QUOTA", 1000)
    run_draft(desk, monkeypatch, "[HANDWRITTEN]\nAnswer")
    d = desk.get("/job/1").json()
    assert d["answer"] == "Answer" and d["paper"] and not d["rendered"]
    assert any("quota" in e["message"] for e in d["events"])


@pytest.mark.parametrize(
    "answer,expected",
    [
        ("[HANDWRITTEN]\nText", (True, "Text")),
        ("`[Handwritten]`\r\n\r\nText", (True, "Text")),
        ("Text\n[HANDWRITTEN]", (False, "Text\n[HANDWRITTEN]")),
        ("[HANDWRITTEN] notes", (False, "[HANDWRITTEN] notes")),
        ("[HANDWRITTEN]", (False, "[HANDWRITTEN]")),
    ],
)
def test_marker(answer, expected):
    assert paper.split(answer) == expected


def test_mixed_letters_are_seeded_and_respect_coverage():
    fonts = hw.faces([variant(without="Ş"), FONT])
    text = "a" * 80 + " " + "Ş" * 16
    lines = hw.wrap(fonts, text, 400, 10, random.Random("same"))
    glyphs = [g for line in lines for word in line for g in word.runs]
    assert {id(g.font) for g in glyphs if g.text == "a"} == {id(f[0]) for f in fonts}
    assert {id(g.font) for g in glyphs if g.text == "Ş"} == {id(fonts[1][0])}
    assert len({g.advance for g in glyphs if g.font is fonts[0][0]}) > 1
    assert all(sum(w.width + 10 for w in line) - 10 <= 400 for line in lines)
    assert lines == hw.wrap(fonts, text, 400, 10, random.Random("same"))


def test_faces_share_one_size_and_baseline():
    odd = variant(0.5, 0.3)
    height, bottom = hw.ink_box(hw.load(odd)[0])
    assert height < hw.X_HEIGHT and bottom < -5
    fonts = hw.faces([FONT, odd])
    for font, _, dy, stroke in fonts:
        height, bottom = hw.ink_box(font)
        assert abs(height - hw.X_HEIGHT) <= 2 and abs(bottom + dy + stroke) <= 1
    assert fonts[1][2] > 5


def test_lighter_faces_are_thickened():
    bold = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf").read_bytes()
    light, heavy = hw.faces([FONT, bold])
    assert 0 < light[3] <= hw.MAX_STROKE and heavy[3] == 0
    assert hw.faces([FONT])[0][3] == 0


def test_render_is_repeatable_and_reports_truncation():
    def images(seed):
        pdf, pages, cut = hw.render("Kısa ödev.\n" * 25, [FONT], seed)
        assert pages == 2 and not cut
        # Skip the metadata, which holds the creation time.
        return pdf[: pdf.rindex(b"endstream")].split(b"stream")[1]

    assert images("1") == images("1") != images("2")
    _, pages, cut = hw.render("x\n" * 400, [FONT], "1")
    assert pages == hw.MAX_PAGES and cut
