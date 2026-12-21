import json
import secrets
import time
from datetime import UTC, datetime
from urllib.parse import urlencode

import httpx

from db import check, db, digest, reveal, seal, token

SCOPES = " ".join(
    "https://www.googleapis.com/auth/" + x
    for x in ("classroom.courses.readonly", "classroom.coursework.me", "drive.file")
)
BASE = "https://classroom.googleapis.com/v1/courses"


def config(c):
    settings = c.execute("SELECT * FROM settings").fetchone()
    check(settings, "An administrator needs to configure Google Classroom first.", 400)
    return dict(client_id=settings["client"], client_secret=reveal(settings["secret"]))


def authorize(uid, callback):
    state = token()
    with db() as c:
        client = config(c)["client_id"]
        c.execute(
            "UPDATE users SET state=?,until=? WHERE id=?",
            (digest(state), time.time() + 600, uid),
        )
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(
        dict(
            client_id=client,
            redirect_uri=callback,
            scope=SCOPES,
            state=state,
            response_type="code",
            access_type="offline",
            prompt="consent select_account",
        )
    )


async def exchange(data):
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post("https://oauth2.googleapis.com/token", data=data)
        check(r.is_success, "Google authorization failed. Reconnect Classroom.", 400)
        return r.json()


async def connect(uid, state, code, callback):
    with db() as c:
        row = c.execute(
            "SELECT * FROM users WHERE id=? AND state=? AND until>?",
            (uid, digest(state), time.time()),
        ).fetchone()
        check(row)
        c.execute("UPDATE users SET state=NULL WHERE id=?", (uid,))
        data = config(c)
    result = await exchange(
        dict(data, code=code, redirect_uri=callback, grant_type="authorization_code")
    )
    check(
        result.get("refresh_token")
        and set(SCOPES.split()) <= set(result.get("scope", "").split()),
        "Grant all requested permissions to connect.",
        400,
    )
    with db() as c:
        c.execute(
            "UPDATE users SET google=?,welcome=0 WHERE id=?",
            (seal(result["refresh_token"]), uid),
        )


async def client_for(uid):
    with db() as c:
        value = c.execute("SELECT google FROM users WHERE id=?", (uid,)).fetchone()[0]
        check(value, "Connect Classroom first.", 400)
        data = config(c)
    result = await exchange(
        dict(data, refresh_token=reveal(value), grant_type="refresh_token")
    )
    return httpx.AsyncClient(
        timeout=20, headers={"Authorization": "Bearer " + result["access_token"]}
    )


async def pages(client, url, key, **params):
    for _ in range(5):
        r = await client.get(url, params=params)
        check(r.is_success, "Could not read Classroom. Check Google permissions.", 400)
        obj = r.json()
        for item in obj.get(key, []):
            yield item
        if not obj.get("nextPageToken"):
            return
        params["pageToken"] = obj["nextPageToken"]


async def discover(uid):
    count = 0
    async with await client_for(uid) as client:
        async for course in pages(
            client, BASE, "courses", studentId="me", courseStates="ACTIVE"
        ):
            path = BASE + "/" + course["id"] + "/courseWork"
            async for w in pages(client, path, "courseWork", orderBy="dueDate desc"):
                if w.get("workType") != "ASSIGNMENT" or not w.get("dueDate"):
                    continue
                d = w["dueDate"]
                t = w.get("dueTime", {})
                due = datetime(
                    d["year"],
                    d["month"],
                    d["day"],
                    t.get("hours", 23),
                    t.get("minutes", 59),
                    tzinfo=UTC,
                )
                if due < datetime.now(UTC):
                    continue
                key = course["id"] + "/" + w["id"]
                with db() as c:
                    if c.execute(
                        "SELECT 1 FROM jobs WHERE uid=? AND classroom=?", (uid, key)
                    ).fetchone():
                        continue
                async for sub in pages(
                    client,
                    path + "/" + w["id"] + "/studentSubmissions",
                    "studentSubmissions",
                    userId="me",
                ):
                    if sub["state"] not in ("NEW", "CREATED", "RECLAIMED_BY_STUDENT"):
                        continue
                    title = course["name"] + " · " + w["title"]
                    prompt = (
                        title
                        + "\nDue "
                        + due.isoformat()
                        + "\n"
                        + w.get("description", "")
                    )
                    if w.get("materials"):
                        prompt += "\nCheck the original materials in Classroom and add necessary files before running."
                    with db() as c:
                        cur = c.execute(
                            """INSERT OR IGNORE INTO jobs(uid,title,prompt,classroom,status,created)
                            VALUES(?,?,?,?,'Discovered',?)""",
                            (uid, title, prompt, key, time.time()),
                        )
                        if cur.rowcount:
                            count += 1
                            c.execute(
                                "INSERT INTO events VALUES(?,?,?,?)",
                                (uid, cur.lastrowid, "Discovered", time.time()),
                            )
                if count >= 50:
                    return count
    return count


async def draft(uid, job, pdf):
    course, work = job["classroom"].split("/")
    path = f"{BASE}/{course}/courseWork/{work}/studentSubmissions"
    async with await client_for(uid) as client:
        async for sub in pages(client, path, "studentSubmissions", userId="me"):
            check(
                sub["state"] in ("NEW", "CREATED", "RECLAIMED_BY_STUDENT"),
                "Work is already submitted.",
                409,
            )
            boundary = secrets.token_hex(20)
            metadata = json.dumps({"name": job["title"] + ".pdf"})
            body = (
                (
                    f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{metadata}\r\n"
                    f"--{boundary}\r\nContent-Type: application/pdf\r\n\r\n"
                ).encode()
                + pdf
                + f"\r\n--{boundary}--\r\n".encode()
            )
            file = await client.post(
                "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart",
                headers={"Content-Type": f"multipart/related; boundary={boundary}"},
                content=body,
            )
            check(file.is_success, "Drive upload failed.", 400)
            fid = file.json()["id"]
            r = await client.post(
                path + "/" + sub["id"] + ":modifyAttachments",
                json={"addAttachments": [{"driveFile": {"id": fid}}]},
            )
            check(
                r.is_success,
                "PDF saved in Drive. Classroom denied attachment. Attach it manually.",
                409,
            )
            obj = r.json()
            check(
                obj.get("state") in ("NEW", "CREATED", "RECLAIMED_BY_STUDENT")
                and any(
                    a.get("driveFile", {}).get("id") == fid
                    for a in obj.get("assignmentSubmission", {}).get("attachments", [])
                ),
                "Could not confirm draft. Check Classroom before retrying.",
                409,
            )
            return
    check(False, "No student submission found.", 404)
