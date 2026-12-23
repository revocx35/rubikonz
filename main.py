import asyncio
import base64
import hashlib
import hmac
import io
import os
import sqlite3
import time
from collections import deque
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate

import billing
import classroom
import paper
from db import check, db, digest, seal, token
from gateway import allowed, run_box, public

syncing = set()


async def sync(uid):
    if uid in syncing:
        return 0
    syncing.add(uid)
    try:
        async with asyncio.timeout(90):
            return await classroom.discover(uid)
    finally:
        syncing.discard(uid)


def connection(c, pid, uid=None):
    p = c.execute(
        """SELECT p.id,p.url,p.kind,coalesce(b.secret,p.secret) AS secret
            FROM providers p LEFT JOIN billing b ON b.pid=p.id AND b.uid=? WHERE p.id=?""",
        (uid, pid),
    ).fetchone()
    check(p, "Connection not found.", 404)
    return p


def import_models(p, models, uid=None):
    with db() as c:
        check(
            connection(c, p["id"], uid)["secret"] == p["secret"],
            "Connection changed. Try again.",
            409,
        )
        # Never change access or the IDs of models already assigned to users.
        result = c.executemany(
            "INSERT OR IGNORE INTO models(pid,model) VALUES(?,?)",
            [(p["id"], name) for name in models],
        )
        return result.rowcount


async def sync_models(pid, uid=None):
    with db() as c:
        p = connection(c, pid, uid)
    try:
        async with asyncio.timeout(25):
            names = await billing.discover_models(p, public)
        return dict(ok=True, added=import_models(p, names, uid), found=len(names))
    except (HTTPException, TimeoutError) as exc:
        return dict(
            ok=True,
            warning=exc.detail
            if isinstance(exc, HTTPException)
            else "Model discovery timed out.",
        )


async def refresh_catalog():
    while True:
        with db() as c:
            providers = c.execute("SELECT id FROM providers").fetchall()
        for provider in providers:
            with suppress(Exception):
                await sync_models(provider["id"])
        await asyncio.sleep(3600)


async def scheduled():
    while True:
        await asyncio.sleep(3600)
        with db() as c:
            accounts = c.execute(
                "SELECT id FROM users WHERE google IS NOT NULL"
            ).fetchall()
        for account in accounts:
            with suppress(Exception):
                await sync(account["id"])


@asynccontextmanager
async def lifespan(app):
    with db() as c:
        for row in c.execute(
            "SELECT id,uid,status FROM jobs WHERE status IN ('Running','Uploading')"
        ).fetchall():
            event(
                c,
                row["uid"],
                row["id"],
                "Failed" if row["status"] == "Running" else "Review",
                "Interrupted. Check Classroom before retrying an upload.",
            )
    clock = asyncio.create_task(scheduled())
    catalog = asyncio.create_task(refresh_catalog())
    try:
        yield
    finally:
        pending = [clock, catalog, *tasks.values()]
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
origin = os.environ.get("ORIGIN", "http://localhost:8000").rstrip("/")
callback = origin + "/google/callback"
tasks = {}
attempts = deque(maxlen=60)
pdfmetrics.registerFont(
    TTFont("Desk", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
)


def pdf(job):
    buf = io.BytesIO()
    style = ParagraphStyle(
        "text", fontName="Desk", fontSize=11, leading=17, spaceAfter=8
    )
    SimpleDocTemplate(buf).build(
        [
            Paragraph(escape(s), style)
            for s in [job["title"], *job["answer"].splitlines()]
            if s.strip()
        ]
    )
    return buf.getvalue()


def output(c, uid, job):
    """The PDF to download or attach. A handwritten draft never falls back to typed."""
    row = paper.stored(c, uid, job["id"])
    if row is None:
        return pdf(job)
    check(
        row["pdf"],
        "This draft needs handwriting. Add a font in Account, then choose Use handwriting.",
        409,
    )
    return row["pdf"]


def password(p, salt):
    check(isinstance(p, str) and 12 <= len(p) <= 256, "Use 12 to 256 characters.", 400)
    return hashlib.scrypt(
        p.encode(), salt=salt.encode(), n=2**15, r=8, p=1, maxmem=64000000
    ).hex()


def identity(c, request, admin=False):
    u = c.execute(
        """SELECT u.* FROM users u JOIN sessions s ON s.uid=u.id
      WHERE s.hash=? AND s.expires>?""",
        (digest(request.cookies.get("rz", "")), time.time()),
    ).fetchone()
    check(u, "Sign in first.", 401)
    check(not admin or u["admin"])
    return u


def rows(c, sql, *args):
    return [dict(r) for r in c.execute(sql, args)]


@app.middleware("http")
async def security(request, call_next):
    if request.method == "POST" and int(request.headers.get("content-length", "0")) > (
        8500000 if request.url.path in ("/upload", "/fonts") else 64000
    ):
        return JSONResponse({"error": "Request too large."}, 413)
    if request.method == "POST" and (
        request.headers.get("origin") != origin or request.headers.get("x-rz") != "1"
    ):
        return JSONResponse({"error": "Invalid origin"}, 403)
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'",
        }
    )
    return response


@app.exception_handler(HTTPException)
async def failure(request, exc):
    return JSONResponse({"ok": False, "error": exc.detail}, exc.status_code)


@app.exception_handler(sqlite3.IntegrityError)
async def conflict(request, exc):
    return JSONResponse({"ok": False, "error": "That name is already taken."}, 409)


@app.exception_handler(ValueError)
@app.exception_handler(KeyError)
@app.exception_handler(TypeError)
async def invalid(request, exc):
    return JSONResponse({"ok": False, "error": "Check the submitted fields."}, 400)


@app.exception_handler(TimeoutError)
@app.exception_handler(httpx.HTTPError)
async def unavailable(request, exc):
    return JSONResponse(
        {"ok": False, "error": "External service unavailable. Try again."}, 502
    )


@app.get("/")
@app.get("/desk.js")
@app.get("/desk.css")
@app.get("/favicon.svg")
def ui(request: Request):
    return FileResponse(request.url.path[1:] or "index.html")


@app.post("/auth")
def auth(request: Request, data: dict):
    now = time.time()
    check(
        len(attempts) < 60 or now - attempts[0] > 60,
        "Too many attempts. Wait a minute.",
        429,
    )
    attempts.append(now)
    name = str(data.get("name", "")).strip()
    key = data.get("key", "")
    p = data.get("password", "")
    with db() as c:
        setup = data.get("setup") is True
        if setup or key:
            check(isinstance(key, str) and key.isascii(), "Invalid link.", 400)
            salt = token()
            stored = salt + ":" + password(p, salt)
            if setup:
                check(
                    not key and not c.execute("SELECT 1 FROM users LIMIT 1").fetchone(),
                    "Setup is complete. Reload to sign in.",
                    409,
                )
                check(1 <= len(name) <= 48, "Enter a name.", 400)
                uid = c.execute(
                    "INSERT INTO users(name,admin,password) VALUES(?,1,?)",
                    (name, stored),
                ).lastrowid
            else:
                row = c.execute(
                    "SELECT id FROM users WHERE invite=? AND expires>?",
                    (digest(key), now),
                ).fetchone()
                check(row, "Link expired or already used.")
                uid = row[0]
                c.execute(
                    "UPDATE users SET password=?,invite=NULL WHERE id=?", (stored, uid)
                )
                c.execute("DELETE FROM sessions WHERE uid=?", (uid,))
        else:
            u = c.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
            salt, value = (
                u["password"] if u and u["password"] else "missing:invalid"
            ).split(":")
            check(
                hmac.compare_digest(password(p, salt), value),
                "Incorrect name or password.",
            )
            uid = u["id"]
        session = token()
        c.execute("DELETE FROM sessions WHERE expires<?", (now,))
        c.execute(
            "INSERT INTO sessions VALUES(?,?,?)", (digest(session), uid, now + 604800)
        )
    response = JSONResponse({"ok": True})
    response.set_cookie(
        "rz",
        session,
        httponly=True,
        secure=origin.startswith("https:"),
        samesite="lax",
        max_age=604800,
    )
    return response


@app.get("/state")
def state(request: Request):
    with db() as c:
        if not c.execute("SELECT 1 FROM users").fetchone():
            return dict(setup=True)
        u = identity(c, request)
        uid = u["id"]
        return dict(
            name=u["name"],
            admin=u["admin"],
            welcome=u["welcome"],
            connected=bool(u["google"]),
            google=bool(c.execute("SELECT 1 FROM settings").fetchone()),
            busy=uid in tasks,
            fonts=paper.fonts(c, uid),
            models=rows(
                c,
                """SELECT m.id,m.model,p.name FROM models m JOIN providers p ON p.id=m.pid
          JOIN access a ON a.mid=m.id WHERE a.uid=?""",
                uid,
            ),
            budgets=rows(
                c,
                "SELECT l.*,p.name,b.mode,b.pending FROM limits_by_user l JOIN providers p ON p.id=l.pid LEFT JOIN billing b USING(uid,pid) WHERE l.uid=?",
                uid,
            ),
            jobs=rows(
                c,
                """SELECT id,title,status,classroom IS NOT NULL AS linked,created,
            (SELECT message FROM events WHERE job=jobs.id AND uid=jobs.uid ORDER BY rowid DESC LIMIT 1) AS latest
            FROM jobs WHERE uid=? ORDER BY id DESC LIMIT 250""",
                uid,
            ),
        )


@app.get("/admin")
def dashboard(request: Request):
    with db() as c:
        identity(c, request, True)
        return dict(
            users=rows(
                c, "SELECT id,name,admin,password IS NOT NULL AS active FROM users"
            ),
            providers=[
                dict(p, deepseek=billing.deepseek(p))
                for p in rows(c, "SELECT id,name,kind,url FROM providers")
            ],
            models=rows(
                c, "SELECT id,pid,model FROM models ORDER BY model COLLATE NOCASE"
            ),
            access=rows(c, "SELECT * FROM access"),
            limits=rows(
                c,
                "SELECT l.*,b.mode,b.pending,b.secret IS NOT NULL AS dedicated FROM limits_by_user l LEFT JOIN billing b USING(uid,pid)",
            ),
            callback=callback,
        )


@app.post("/admin/test")
async def test_connection(request: Request, data: dict):
    with db() as c:
        identity(c, request, True)
        uid = data.get("uid")
        p = connection(c, data["pid"], uid)
    result = await billing.probe(p, public)
    result["added"] = import_models(p, result["models"], uid)
    return result


@app.post("/admin/{action}")
async def configure(request: Request, action: str, data: dict):
    result = save_configuration(request, action, data)
    if action == "provider":
        return await sync_models(result["pid"])
    if action == "limit" and data.get("userkey", "").strip() and not data.get("shared"):
        return await sync_models(int(data["pid"]), int(data["uid"]))
    return result


def save_configuration(request, action, data):
    with db() as c:
        identity(c, request, True)
        name = str(data.get("name", "")).strip()
        if action == "invite":
            check(1 <= len(name) <= 48, "Choose a name.", 400)
            row = c.execute(
                "SELECT id,admin FROM users WHERE name=?", (name,)
            ).fetchone()
            if row:
                check(
                    not row["admin"] and data.get("renew"), "Name already in use.", 409
                )
                uid = row["id"]
            else:
                uid = c.execute(
                    "INSERT INTO users(name,admin) VALUES(?,0)", (name,)
                ).lastrowid
            key = token()
            c.execute(
                "UPDATE users SET invite=?,expires=? WHERE id=?",
                (digest(key), time.time() + 86400, uid),
            )
            return dict(uid=uid, link=origin + "/#" + key)
        elif action == "google":
            check(
                data["client"].endswith(".apps.googleusercontent.com")
                and data["secret"],
                "Check Google client.",
                400,
            )
            c.execute(
                "INSERT OR REPLACE INTO settings VALUES(1,?,?)",
                (data["client"], seal(data["secret"])),
            )
            c.execute("UPDATE users SET google=NULL,state=NULL")
        elif action == "provider":
            url = urlsplit(data["url"])
            check(
                url.scheme == "https"
                and url.hostname
                and url.netloc == url.hostname
                and not url.query
                and not url.fragment
                and data["kind"] in ("openai", "anthropic")
                and name
                and data["secret"].strip(),
                "Enter a provider name, HTTPS base URL and key.",
                400,
            )
            c.execute(
                "INSERT INTO providers(name,kind,url,secret) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET secret=excluded.secret WHERE providers.url=excluded.url AND providers.kind=excluded.kind",
                (name, data["kind"], data["url"], seal(data["secret"].strip())),
            )
            check(
                c.execute("SELECT changes()").fetchone()[0],
                "Use a new name for a different endpoint.",
                409,
            )
            return dict(
                pid=c.execute(
                    "SELECT id FROM providers WHERE name=?", (name,)
                ).fetchone()[0]
            )
        elif action == "reconcile":
            uid, pid = int(data["uid"]), int(data["pid"])
            check(uid not in tasks, "Wait for the run to finish.", 409)
            changed = c.execute(
                "UPDATE limits_by_user SET spent=? WHERE uid=? AND pid=? AND used=? AND spent=?",
                (
                    billing.micros(data["total"]),
                    uid,
                    pid,
                    int(data["used"]),
                    int(data["previous"]),
                ),
            )
            check(changed.rowcount == 1, "Usage changed. Reload the page.", 409)
            c.execute("UPDATE billing SET pending=0 WHERE uid=? AND pid=?", (uid, pid))
        elif action == "limit":
            uid, pid = int(data["uid"]), int(data["pid"])
            mids = {int(x) for x in data["models"]}
            check(
                c.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone()
                and mids
                <= {
                    r[0] for r in c.execute("SELECT id FROM models WHERE pid=?", (pid,))
                }
            )
            p = c.execute("SELECT * FROM providers WHERE id=?", (pid,)).fetchone()
            check(p, "Provider not found.", 404)
            mode = data.get("mode")
            check(
                mode in ("requests", "reported")
                or (mode in ("balance", "credits") and billing.deepseek(p)),
                "Select a billing mode.",
                400,
            )
            check(uid not in tasks, "Wait for the current run to finish.", 409)
            previous = c.execute(
                "SELECT * FROM billing WHERE uid=? AND pid=?", (uid, pid)
            ).fetchone()
            secret = previous["secret"] if previous else None
            if data.get("shared"):
                secret = None
            elif data.get("userkey", "").strip():
                secret = seal(data["userkey"].strip())
            c.execute(
                """INSERT INTO billing(uid,pid,mode,secret) VALUES(?,?,?,?)
                ON CONFLICT(uid,pid) DO UPDATE SET mode=excluded.mode,secret=excluded.secret""",
                (uid, pid, mode, secret),
            )
            calls = 0 if mode == "credits" else int(data["calls"])
            check(0 <= calls <= 10000000, "Check request limit.", 400)
            c.execute(
                """INSERT INTO limits_by_user(uid,pid,cap,calls) VALUES(?,?,?,?)
            ON CONFLICT(uid,pid) DO UPDATE SET cap=excluded.cap,calls=excluded.calls""",
                (
                    uid,
                    pid,
                    0 if mode == "credits" else billing.micros(data.get("cap", 0)),
                    calls,
                ),
            )
            c.execute(
                "DELETE FROM access WHERE uid=? AND mid IN (SELECT id FROM models WHERE pid=?)",
                (uid, pid),
            )
            c.executemany("INSERT INTO access VALUES(?,?)", [(uid, x) for x in mids])
        else:
            check(False)
    return {"ok": True}


@app.get("/google/callback")
async def google(request: Request, state: str = "", code: str = ""):
    with db() as c:
        uid = identity(c, request)["id"]
    if code:
        await classroom.connect(uid, state, code, callback)
        with suppress(Exception):
            await sync(uid)
    return RedirectResponse("/")


def owned(c, uid, jid):
    j = c.execute("SELECT * FROM jobs WHERE uid=? AND id=?", (uid, jid)).fetchone()
    check(j, "Assignment not found.", 404)
    return j


@app.get("/job/{jid}")
def detail(request: Request, jid: int):
    with db() as c:
        uid = identity(c, request)["id"]
        j = owned(c, uid, jid)
        sheet = paper.stored(c, uid, jid)
        return dict(
            paper=sheet is not None,
            rendered=bool(sheet and sheet["pdf"]),
            prompt=j["prompt"],
            answer=j["answer"],
            ext=j["ext"],
            events=rows(
                c,
                "SELECT message,created FROM events WHERE uid=? AND job=? ORDER BY rowid",
                uid,
                jid,
            ),
        )


@app.get("/pdf/{jid}")
def download(request: Request, jid: int):
    with db() as c:
        uid = identity(c, request)["id"]
        j = owned(c, uid, jid)
        check(j["answer"], "No draft yet.", 404)
        data = output(c, uid, j)
    return Response(
        data,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=draft-{jid}.pdf"},
    )


def event(c, uid, jid, status, message=None):
    c.execute("UPDATE jobs SET status=? WHERE uid=? AND id=?", (status, uid, jid))
    c.execute(
        "INSERT INTO events VALUES(?,?,?,?)", (uid, jid, message or status, time.time())
    )


@app.post("/upload")
async def upload(request: Request):
    with db() as c:
        uid = identity(c, request)["id"]
    async with request.form(max_files=1, max_fields=4) as form:
        title = form.get("title", "").strip()[:160]
        prompt = form.get("prompt", "").strip()[:20000]
        f = form.get("file")
        blob = ext = None
        if f and f.filename:
            ext = Path(f.filename).suffix[1:].lower()
            blob = await f.read(8000001)
            check(
                ext in ("pdf", "txt", "md", "csv") and 0 < len(blob) <= 8000000,
                "Use PDF, TXT, MD or CSV up to 8 MB.",
                400,
            )
        check(title and (prompt or blob), "Add instructions or a file.", 400)
        with db() as c:
            check(
                paper.used(c, uid) + len(blob or b"") <= paper.QUOTA,
                "File quota reached.",
                409,
            )
            if form.get("id"):
                jid = int(form["id"])
                check(
                    owned(c, uid, jid)["status"] in ("Discovered", "Queued", "Failed")
                )
                c.execute(
                    "UPDATE jobs SET title=?,prompt=?,file=coalesce(?,file),ext=coalesce(?,ext) WHERE id=?",
                    (title, prompt, blob, ext, jid),
                )
            else:
                jid = c.execute(
                    "INSERT INTO jobs(uid,title,prompt,file,ext,created) VALUES(?,?,?,?,?,?)",
                    (uid, title, prompt, blob, ext, time.time()),
                ).lastrowid
            event(c, uid, jid, "Queued")
    return {"ok": True}


@app.post("/fonts")
async def upload_font(request: Request):
    with db() as c:
        uid = identity(c, request)["id"]
    check("content-length" in request.headers, "Upload size required.", 411)
    async with one_at_a_time(uid), request.form(max_files=1, max_fields=0) as form:
        f = form.get("file")
        check(f, "Choose at least one font first.", 400)
        await paper.add_font(
            uid, f.filename or "font.ttf", await f.read(paper.MAX_BYTES + 1)
        )
    with db() as c:
        return dict(fonts=paper.fonts(c, uid))


@asynccontextmanager
async def one_at_a_time(uid):
    check(uid not in paper.busy, "Handwriting is busy. Try again shortly.", 409)
    paper.busy.add(uid)
    try:
        yield
    finally:
        paper.busy.discard(uid)


async def handwrite(uid, j):
    async with one_at_a_time(uid):
        data, message = await paper.render(uid, j["id"], j["answer"])
    with db() as c:
        now = owned(c, uid, j["id"])
        check(
            now["status"] == "Review" and now["answer"] == j["answer"],
            "The draft changed. Try again.",
            409,
        )
        paper.save(c, uid, j["id"], data)
        event(c, uid, j["id"], "Review", message)


async def execute(uid, jid, mid, note):
    try:
        with db() as c:
            j = owned(c, uid, jid)
            handwritten = paper.stored(c, uid, jid) is not None
        prompt = j["title"] + "\n" + j["prompt"]
        if j["answer"]:
            prompt += (
                "\nPrevious draft:\n"
                + (paper.MARKER + "\n" if handwritten else "")
                + j["answer"]
                + "\nRequested changes: "
                + note
            )
        answer = await run_box(
            uid,
            mid,
            dict(
                prompt=prompt,
                ext=j["ext"],
                file=base64.b64encode(j["file"] or b"").decode(),
            ),
        )
        handwritten, answer = paper.split(answer)
        sheet = None
        if handwritten:
            # Keep the finished draft even if it cannot be rendered yet.
            try:
                sheet, message = await paper.render(uid, jid, answer)
            except Exception as e:
                message = "Handwriting requested but not rendered. " + (
                    e.detail if isinstance(e, HTTPException) else "Try again."
                )
        with db() as c:
            c.execute(
                "UPDATE jobs SET answer=? WHERE uid=? AND id=?", (answer, uid, jid)
            )
            if handwritten:
                try:
                    paper.save(c, uid, jid, sheet)
                except HTTPException as e:
                    paper.save(c, uid, jid, None)
                    message = "Handwriting requested but not saved. " + e.detail
                event(c, uid, jid, "Review", message)
            else:
                paper.clear(c, uid, jid)
            event(c, uid, jid, "Review")
    except Exception as e:
        msg = (
            str(e)
            if type(e) is ValueError
            else "Run interrupted. Check the connection and try again."
        )
        with db() as c:
            event(c, uid, jid, "Failed", msg)
    finally:
        tasks.pop(uid, None)


@app.post("/do/{action}")
async def action(request: Request, action: str, data: dict):
    with db() as c:
        u = identity(c, request)
        uid = u["id"]
        if action == "logout":
            c.execute(
                "DELETE FROM sessions WHERE hash=?", (digest(request.cookies["rz"]),)
            )
            return {"ok": True}
        if action == "welcome":
            c.execute("UPDATE users SET welcome=0 WHERE id=?", (uid,))
            return {"ok": True}
        if action == "disconnect":
            c.execute("UPDATE users SET google=NULL,state=NULL WHERE id=?", (uid,))
            return {"ok": True}
        if action == "unfont":
            paper.remove_font(c, uid, str(data["font"]))
            return {"ok": True}
        if action in ("run", "attach", "finish", "handwrite", "typed"):
            jid = int(data["id"])
            j = owned(c, uid, jid)
            check(
                j["status"] not in ("Running", "Uploading", "Finished"),
                "Assignment unavailable.",
                409,
            )
            if action == "run":
                check(
                    uid not in tasks and len(tasks) < 4,
                    "Agent busy. Try again shortly.",
                    409,
                )
                check(
                    j["status"] in ("Queued", "Failed", "Review"),
                    "Review the assignment first.",
                    409,
                )
                mid = int(data["mid"])
                m = allowed(c, uid, mid)
                billing.ready(m)
                event(c, uid, jid, "Running")
                tasks[uid] = asyncio.create_task(
                    execute(uid, jid, mid, str(data.get("note", ""))[:4000])
                )
                return {"ok": True}
            check(j["answer"], "Generate a draft first.", 400)
            if action in ("handwrite", "typed"):
                check(j["status"] == "Review", "Only drafts in review can change.", 409)
            if action == "typed":
                paper.clear(c, uid, jid)
                return {"ok": True}
            if action != "handwrite":
                data = output(c, uid, j)
            if action == "finish":
                event(c, uid, jid, "Finished")
                return {"ok": True}
            if action == "attach":
                check(j["classroom"] and u["google"] and j["status"] == "Review")
                event(c, uid, jid, "Uploading")
    if action == "handwrite":
        await handwrite(uid, j)
        return {"ok": True}
    if action == "connect":
        return dict(url=classroom.authorize(uid, callback))
    if action == "discover":
        return dict(count=await sync(uid))
    if action == "attach":
        try:
            await classroom.draft(uid, j, data)
        except Exception:
            with db() as c:
                event(c, uid, jid, "Review", "Upload not confirmed. Check Classroom.")
            raise
        with db() as c:
            event(c, uid, jid, "Attached")
        return {"ok": True}
    check(False)
