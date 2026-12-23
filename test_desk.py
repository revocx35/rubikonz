import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import db
import gateway
import billing
import httpx
import main


discover_models = billing.discover_models


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    async def fake_models(p, public):
        return ["deepseek-example"] if billing.deepseek(p) else ["demo", "other"]

    monkeypatch.setattr(billing, "discover_models", fake_models)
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
    post(desk, "admin/invite", dict(name="student"))
    for uid, cap in [(1, 6), (2, 3)]:
        post(
            desk,
            "admin/limit",
            dict(uid=uid, pid=1, models=[1], cap=cap, calls=cap, mode="reported"),
        )


def test_atomic_budgets(desk):
    seed(desk)

    def spend(uid):
        try:
            with db.db() as c:
                m = gateway.allowed(c, uid, 1)
            billing.reserve(uid, 1, gateway.allowed, m)
            billing.settle(uid, 1, 1000000)
            return 1
        except HTTPException as e:
            assert e.status_code in (409, 429)
            return 0

    with ThreadPoolExecutor(8) as pool:
        for uid, cap in [(1, 6), (2, 3)]:
            total = sum(pool.map(spend, [uid] * 12))
            total += sum(spend(uid) for _ in range(cap))
            assert total == cap
    with pytest.raises(HTTPException):
        with db.db() as c:
            gateway.allowed(c, 1, 2)
    post(
        desk,
        "admin/limit",
        dict(uid=1, pid=1, models=[1], cap=6, calls=15, mode="reported"),
    )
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


def deepseek_setup(desk):
    post(
        desk,
        "admin/provider",
        dict(
            name="DS",
            kind="openai",
            url="https://api.deepseek.com/v1",
            secret="shared-fake-key",
        ),
    )
    post(
        desk,
        "admin/limit",
        dict(
            uid=1,
            pid=1,
            models=[1],
            cap="0.003",
            calls=10,
            mode="balance",
            userkey="personal-fake-key",
        ),
    )
    with db.db() as c:
        return gateway.allowed(c, 1, 1)


async def fake_dns(host):
    assert host == "api.deepseek.com"
    return "1.1.1.1"


def test_probe_does_not_expose_keys(desk, monkeypatch):
    deepseek_setup(desk)
    monkeypatch.setattr(billing, "discover_models", discover_models)
    monkeypatch.setattr(main, "public", fake_dns)
    keys = []

    async def get(self, url, **kwargs):
        keys.append(kwargs["headers"]["authorization"])
        if url.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "demo"}]})
        assert url.endswith("/user/balance")
        return httpx.Response(
            200,
            json=dict(
                is_available=True,
                balance_infos=[dict(currency="USD", total_balance="1.2345")],
            ),
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    for data in [dict(pid=1), dict(pid=1, uid=1)]:
        result = post(desk, "admin/test", data)
        assert result["balances"] == {"USD": "1.2345"} and result["models"] == ["demo"]
        assert "fake-key" not in str(result)
    assert keys == ["Bearer shared-fake-key"] * 2 + ["Bearer personal-fake-key"] * 2
    for path in ["/admin", "/state"]:
        assert "fake-key" not in desk.get(path).text

    async def denied(*a, **kw):
        return httpx.Response(401, text="personal-fake-key")

    monkeypatch.setattr(httpx.AsyncClient, "get", denied)
    r = desk.post("/admin/test", json={"pid": 1})
    assert r.status_code == 502 and "401" in r.text and "fake-key" not in r.text
    with client() as stranger:
        assert stranger.post("/admin/test", json={"pid": 1}).status_code == 401


@pytest.mark.parametrize("end", [9997000, 10000000, 11000000])
def test_balance_accounting(desk, monkeypatch, end):
    m = deepseek_setup(desk)

    async def usd(m, public, before=False):
        return 10000000 if before else end

    async def send(self, url, **kw):
        assert kw["headers"]["authorization"] == "Bearer personal-fake-key"
        return httpx.Response(200, json={"usage": {"prompt_tokens": 123456}})

    monkeypatch.setattr(gateway, "public", fake_dns)
    monkeypatch.setattr(billing, "usd", usd)
    monkeypatch.setattr(httpx.AsyncClient, "post", send)

    async def run():
        await gateway.completion(1, 1, m, {"model": m["model"]})

    asyncio.run(run())
    l = desk.get("/admin").json()["limits"][0]
    assert l["spent"] == max(0, 10000000 - end)
    assert l["pending"] == int(end >= 10000000)
    assert l["used"] == 1
    with pytest.raises(HTTPException):
        asyncio.run(run())
    post(
        desk,
        "admin/reconcile",
        dict(uid=1, pid=1, used=1, previous=l["spent"], total="0.001002"),
    )
    l = desk.get("/admin").json()["limits"][0]
    assert l["spent"] == 1002 and not l["pending"]


@pytest.mark.parametrize("configure_first", [False, True])
def test_invite_access_is_explicit(desk, configure_first):
    deepseek_setup(desk)
    invitation = post(desk, "admin/invite", {"name": "new person"})
    uid = invitation["uid"]
    assert not any(x["uid"] == uid for x in desk.get("/admin").json()["limits"])
    if configure_first:
        post(
            desk,
            "admin/limit",
            dict(uid=uid, pid=1, models=[1], mode="credits", userkey="project-key"),
        )
    with client() as student:
        post(student, "auth", credentials("", invitation["link"].split("#")[1]))
        state = student.get("/state").json()
        if configure_first:
            assert [m["id"] for m in state["models"]] == [1]
            assert state["budgets"][0]["mode"] == "credits"
            assert "project-key" not in str(state)
        else:
            assert state["models"] == state["budgets"] == []
            assert student.post("/upload", data=dict(title="A", prompt="B")).is_success
            assert student.post("/do/run", json=dict(id=1, mid=1)).status_code == 403


def test_deepseek_credit_limit(desk, monkeypatch):
    deepseek_setup(desk)
    post(desk, "admin/limit", dict(uid=1, pid=1, models=[1], mode="credits"))
    with db.db() as c:
        model = gateway.allowed(c, 1, 1)
    statuses = iter([200, 402, 429, 403, 200])

    async def send(self, url, **kw):
        assert kw["headers"]["authorization"] == "Bearer personal-fake-key"
        status = next(statuses)
        return httpx.Response(
            status,
            json={"error": {"code": "project_budget_exceeded"}}
            if status == 403
            else {},
        )

    async def unexpected(*args, **kwargs):
        pytest.fail("Credit mode must not measure account balances")

    monkeypatch.setattr(gateway, "public", fake_dns)
    monkeypatch.setattr(httpx.AsyncClient, "post", send)
    monkeypatch.setattr(httpx.AsyncClient, "get", unexpected)

    async def run():
        await gateway.completion(1, 1, model, {"model": model["model"]})

    asyncio.run(run())
    for expected in (402, 429, 402):
        with pytest.raises(HTTPException) as e:
            asyncio.run(run())
        assert e.value.status_code == expected
    asyncio.run(run())
    row = desk.get("/state").json()["budgets"][0]
    assert row["used"] == 5 and row["spent"] == 0 and not row["pending"]


def test_credit_mode_requires_deepseek(desk):
    seed(desk)
    assert (
        desk.post(
            "/admin/limit", json=dict(uid=1, pid=1, models=[1], mode="credits")
        ).status_code
        == 400
    )


def test_model_import_preserves_access(desk, monkeypatch):
    seed(desk)
    initial = desk.get("/admin").json()
    assert [m["model"] for m in initial["models"]] == ["demo", "other"]

    async def changed(p, public):
        return ["demo", "new/model", "new/model"]

    monkeypatch.setattr(billing, "discover_models", changed)
    assert post(desk, "admin/test", {"pid": 1})["added"] == 1
    assert post(desk, "admin/test", {"pid": 1})["added"] == 0
    updated = desk.get("/admin").json()
    assert len(updated["models"]) == 3
    assert updated["access"] == initial["access"]
    assert all(m in updated["models"] for m in initial["models"])
    assert [m["model"] for m in desk.get("/state").json()["models"]] == ["demo"]

    async def fail(p, public):
        raise HTTPException(502, "Unable to load models.")

    monkeypatch.setattr(billing, "discover_models", fail)
    assert asyncio.run(main.sync_models(1))["warning"]
    assert desk.get("/admin").json()["models"] == updated["models"]


def test_paginated_models(monkeypatch):
    async def page(p, path, public):
        if path == "/v1/models":
            return {
                "data": [{"id": "m" + str(i)} for i in range(120)],
                "has_more": True,
                "last_id": "m119",
            }
        assert path == "/v1/models?after_id=m119"
        return {
            "data": [{"id": "m119"}, {"id": "last"}, {"id": None}],
            "has_more": False,
        }

    monkeypatch.setattr(billing, "metadata", page)
    result = asyncio.run(
        discover_models(dict(url="https://example.org/v1", kind="anthropic"), None)
    )
    assert len(result) == 121 and result[-1] == "last"


def test_favicon():
    with client() as visitor:
        assert 'href="/favicon.svg"' in visitor.get("/").text
        icon = visitor.get("/favicon.svg")
        assert icon.status_code == 200
        assert icon.headers["content-type"].startswith("image/svg+xml")
