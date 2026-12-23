"""Per-user handwriting fonts and handwritten PDFs. Fonts are only parsed inside a container."""

import asyncio
import base64
import hashlib
import json
import re
import secrets
from contextlib import suppress
from pathlib import Path

from fastapi import HTTPException

from db import check, db
from gateway import docker_run, remove_box

MAX_FONTS = 8
MAX_BYTES = 8000000
MAX_OUTPUT = 60000000
QUOTA = 250000000
# The worker prompt asks Hermes to start a draft with this line when paper is expected.
MARKER = "[HANDWRITTEN]"
slots = asyncio.Semaphore(2)
busy = set()


async def run(job):
    """Run handwriting.py without network, bounding its time, memory and output."""
    name = "rz-paper-" + secrets.token_hex(8)
    async with slots:
        try:
            proc = await asyncio.create_subprocess_exec(
                *docker_run(name, memory="1024m"),
                "rz-worker",
                "python",
                "/handwriting.py",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )

            async def send():
                with suppress(ConnectionError):
                    proc.stdin.write(json.dumps(job).encode())
                    await proc.stdin.drain()
                proc.stdin.close()

            async def receive():
                out = bytearray()
                while part := await proc.stdout.read(1 << 20):
                    out += part
                    check(len(out) <= MAX_OUTPUT, "Handwritten PDF is too large.", 409)
                return bytes(out)

            async with asyncio.timeout(120):
                sending = asyncio.create_task(send())
                try:
                    out = await receive()
                    code = await proc.wait()
                finally:
                    sending.cancel()
                    await asyncio.gather(sending, return_exceptions=True)
        except TimeoutError:
            raise HTTPException(502, "Handwriting took too long. Try again.")
        finally:
            await remove_box(name)
    head, _, pdf = out.partition(b"\n")
    check(code == 0 and head, "Handwriting is unavailable. Try again.", 502)
    meta = json.loads(head)
    check("error" not in meta, str(meta.get("error"))[:200], 400)
    return meta, pdf


def encode(blobs):
    return [base64.b64encode(b).decode() for b in blobs]


def fonts(c, uid):
    return [
        dict(r)
        for r in c.execute(
            "SELECT hash AS id,name FROM fonts WHERE uid=? ORDER BY rowid", (uid,)
        )
    ]


def room(c, uid, key):
    """False for an exact duplicate, which is ignored."""
    ids = {f["id"] for f in fonts(c, uid)}
    if key in ids:
        return False
    check(len(ids) < MAX_FONTS, f"Keep at most {MAX_FONTS} handwriting fonts.", 409)
    return True


async def add_font(uid, name, blob):
    check(0 < len(blob) <= MAX_BYTES, "Use a TTF or OTF font up to 8 MB.", 400)
    key = hashlib.sha256(blob).hexdigest()
    with db() as c:
        if not room(c, uid, key):
            return
    await run(dict(fonts=encode([blob])))
    label = re.sub(r"[^\w. -]", "_", Path(name).name)[-60:] or "font.ttf"
    with db() as c:
        if room(c, uid, key):
            c.execute(
                "INSERT INTO fonts(uid,hash,name,data) VALUES(?,?,?,?)",
                (uid, key, label, blob),
            )


def remove_font(c, uid, key):
    gone = c.execute("DELETE FROM fonts WHERE uid=? AND hash=?", (uid, key)).rowcount
    check(gone, "Font not found.", 404)


def split(answer):
    """Separate the marker line from a draft: (wants handwriting, text)."""
    match = re.match(r"\s*[*_`]*\[handwritten\][*_`]*[ \t]*(?:\r?\n|$)", answer, re.I)
    text = answer[match.end() :].strip() if match else answer
    return bool(match and text), text or answer


def stored(c, uid, jid):
    """None for a typed draft, otherwise a row whose pdf is NULL until it is rendered."""
    return c.execute(
        "SELECT pdf FROM papers WHERE uid=? AND job=?", (uid, jid)
    ).fetchone()


def used(c, uid):
    return c.execute(
        """SELECT (SELECT coalesce(sum(length(file)),0) FROM jobs WHERE uid=?1)
        + (SELECT coalesce(sum(length(pdf)),0) FROM papers WHERE uid=?1)""",
        (uid,),
    ).fetchone()[0]


async def render(uid, jid, answer):
    """Return (pdf, activity message). The job ID seeds the letter choices."""
    with db() as c:
        blobs = [
            r[0]
            for r in c.execute(
                "SELECT data FROM fonts WHERE uid=? ORDER BY rowid", (uid,)
            )
        ]
    check(blobs, "Add a handwriting font in Account first.", 409)
    meta, pdf = await run(dict(fonts=encode(blobs), text=answer, seed=str(jid)))
    check(pdf.startswith(b"%PDF"), "Handwriting is unavailable. Try again.", 502)
    pages = int(meta["pages"])
    message = f"Rendered as handwriting ({pages} page{'' if pages == 1 else 's'})."
    if meta.get("cut"):
        message += " The draft is too long. The end is missing from the PDF."
    return pdf, message


def save(c, uid, jid, pdf):
    c.execute("DELETE FROM papers WHERE uid=? AND job=?", (uid, jid))
    if pdf:
        check(used(c, uid) + len(pdf) <= QUOTA, "File quota reached.", 409)
    c.execute("INSERT INTO papers(job,uid,pdf) VALUES(?,?,?)", (jid, uid, pdf))


def clear(c, uid, jid):
    c.execute("DELETE FROM papers WHERE uid=? AND job=?", (uid, jid))
