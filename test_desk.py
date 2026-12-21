import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import db
import gateway
import main


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    previous = db.root
    monkeypatch.setattr(db, "root", tmp_path)
    with (
        db.sqlite3.connect(previous / "desk.db") as source,
        db.sqlite3.connect(tmp_path / "desk.db") as dest,
    ):
        for (sql,) in source.execute(
            "SELECT sql FROM sqlite_master WHERE type='table'"
        ):
            dest.execute(sql)
    with client() as owner:
        assert (
            owner.post("/auth", json=credentials("owner", "invalid")).status_code == 403
        )
        assert owner.get("/state").json() == {"setup": True}
        post(owner, "auth", dict(credentials("owner", ""), setup=True))
        assert owner.get("/state").json()["admin"] == 1
        yield owner


def client():
    return TestClient(
        main.app, base_url=main.origin, headers={"Origin": main.origin, "x-rz": "1"}
    )


def credentials(name, key):
    return dict(name=name, key=key, password="test-login-password")


def post(c, path, data):
    r = c.post("/" + path, json=data)
    assert r.status_code == 200, r.text
    return r.json()


def test_invites_and_isolation(desk):
    link = post(desk, "admin/invite", dict(name="student"))["link"].split("#")[1]
    with client() as student:
        post(student, "auth", credentials("", link))
        assert not student.get("/state").json()["admin"]
        assert student.post("/auth", json=credentials("", link)).status_code == 403
        assert student.get("/admin").status_code == 403
        assert student.post("/admin/invite", json=dict(name="new")).status_code == 403
        assert desk.post(
            "/upload", data=dict(title="title", prompt="problem")
        ).is_success
        assert student.get("/state").json()["jobs"] == []
        assert student.get("/job/1").status_code == 404
        assert student.get("/pdf/1").status_code == 404
        assert student.post("/do/finish", json=dict(id=1)).status_code == 404
        assert student.post("/do/connect", json={}).status_code == 400
        assert student.post("/do/discover", json={}).status_code == 400
        assert (
            student.post(
                "/do/logout", json={}, headers={"origin": "https://example.org"}
            ).status_code
            == 403
        )


def seed(desk):
    post(
        desk,
        "admin/provider",
        dict(
            name="Example",
            kind="openai",
            url="https://example.org/v1",
            secret="test-provider-key",
        ),
    )
    assert "test-provider-key" not in desk.get("/admin").text
    post(desk, "admin/model", dict(pid=1, name="demo", input=1, output=1))
    post(desk, "admin/model", dict(pid=1, name="other", input=1, output=1))
    post(desk, "admin/invite", dict(name="student"))
    for uid, cap in [(1, 6), (2, 3)]:
        post(desk, "admin/limit", dict(uid=uid, pid=1, models=[1], cap=cap, calls=10))


def test_atomic_budgets(desk):
    seed(desk)

    def spend(uid):
        try:
            gateway.reserve(uid, 1, 999999, 1)
            return 1
        except HTTPException as e:
            assert e.status_code == 429
            return 0

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(spend, [1] * 12)) == 6
        assert sum(pool.map(spend, [2] * 12)) == 3
    with pytest.raises(HTTPException):
        gateway.reserve(1, 2, 1, 1)
    post(desk, "admin/limit", dict(uid=1, pid=1, models=[1], cap=6, calls=15))
    assert spend(1) == 0


def test_run_and_review(desk, monkeypatch):
    seed(desk)

    async def fake(uid, mid, data):
        assert data["file"] and data["ext"] == "txt"
        return "A draft."

    monkeypatch.setattr(main, "run_box", fake)
    assert desk.post(
        "/upload", data=dict(title="Title"), files={"file": ("test.txt", b"question")}
    ).is_success
    post(desk, "do/run", dict(id=1, mid=1))
    assert desk.get("/job/1").json()["answer"] == "A draft."
    assert desk.get("/pdf/1").content.startswith(b"%PDF")
    assert desk.post("/do/attach", json=dict(id=1)).status_code == 403
    post(desk, "do/finish", dict(id=1))
    assert desk.get("/state").json()["jobs"][0]["status"] == "Finished"


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "172.17.0.1",
        "100.64.0.1",
        "224.1.2.3",
    ],
)
def test_forbidden_ips(ip):
    with pytest.raises(HTTPException):
        asyncio.run(gateway.public(ip))


def test_classroom_gating_and_drafts(desk, monkeypatch):
    import httpx
    import classroom
    from datetime import datetime, timezone, timedelta

    due = datetime.now(timezone.utc) + timedelta(days=3)
    assignment = dict(
        id="2",
        workType="ASSIGNMENT",
        title="Worksheet",
        dueDate=dict(year=due.year, month=due.month, day=due.day),
    )
    uploaded = []

    async def provider(req):
        url = str(req.url).split("?")[0]
        if req.method == "GET":
            if url.endswith("/courses"):
                data = dict(courses=[dict(id="1", name="Math")])
            elif url.endswith("/courseWork"):
                data = dict(
                    courseWork=[
                        assignment,
                        dict(assignment, id="3", dueDate=None),
                        dict(
                            assignment, id="4", dueDate=dict(year=2000, month=1, day=1)
                        ),
                    ]
                )
            else:
                data = dict(studentSubmissions=[dict(id="5", state="CREATED")])
        elif url.endswith("/files"):
            uploaded.append("pdf")
            data = dict(id="doc")
        elif url.endswith(":modifyAttachments"):
            uploaded.append("draft")
            data = dict(
                state="CREATED",
                assignmentSubmission=dict(attachments=[dict(driveFile=dict(id="doc"))]),
            )
        else:
            raise AssertionError("Unexpected write")
        return httpx.Response(200, json=data)

    async def fake_client(uid):
        return httpx.AsyncClient(transport=httpx.MockTransport(provider))

    monkeypatch.setattr(classroom, "client_for", fake_client)
    assert post(desk, "do/discover", {})["count"] == 1
    assert post(desk, "do/discover", {})["count"] == 0
    with db.db() as c:
        c.execute("UPDATE users SET google=? WHERE id=1", (db.seal("example"),))
        c.execute("UPDATE jobs SET answer='example',status='Review'")
    post(desk, "do/attach", dict(id=1))
    assert uploaded == ["pdf", "draft"]
    assert desk.get("/state").json()["jobs"][0]["status"] == "Attached"


def test_registration_closes_after_first_account(desk):
    with client() as visitor:
        assert visitor.get("/state").status_code == 401
        stranger = credentials("stranger", "")
        assert visitor.post("/auth", json=dict(stranger, setup=True)).status_code == 409
        assert visitor.post("/auth", json=stranger).status_code == 403
        post(visitor, "auth", credentials("owner", ""))
        assert visitor.get("/state").json()["admin"] == 1
        assert len(desk.get("/admin").json()["users"]) == 1
