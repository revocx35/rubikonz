"""Run the real isolated worker against simulated upstream Chat and Messages."""

import asyncio
import os
import tempfile

import httpx


async def smoke():
    import gateway
    from db import db, seal

    async def fake(self, url, **options):
        import json

        body = json.loads(options["content"])
        print("request", url, body["model"], flush=True)
        if url.endswith("messages"):
            response = dict(
                id="msg_local",
                type="message",
                role="assistant",
                model=body["model"],
                content=[dict(type="text", text="Demo draft")],
                stop_reason="end_turn",
                stop_sequence=None,
                usage=dict(input_tokens=100, output_tokens=10),
            )
        else:
            response = dict(
                id="chatcmpl-local",
                object="chat.completion",
                created=1,
                model=body["model"],
                choices=[
                    dict(
                        index=0,
                        message=dict(role="assistant", content="Demo draft"),
                        finish_reason="stop",
                    )
                ],
                usage=dict(prompt_tokens=100, completion_tokens=10, total_tokens=110),
            )
        return httpx.Response(200, json=response)

    httpx.AsyncClient.post = fake
    for i, (kind, model) in enumerate(
        [("openai", "deepseek-chat"), ("anthropic", "claude-sonnet-4-5")], 1
    ):
        with db() as c:
            c.execute(
                "INSERT INTO providers VALUES(?,?,?,?,?)",
                (i, kind, kind, "https://example.org/v1", seal("dummy-secret")),
            )
            c.execute(
                "INSERT INTO models VALUES(?,?,?,?,?)", (i, i, model, 1000000, 3000000)
            )
            c.execute(
                "INSERT INTO limits_by_user VALUES(?,?,6000000,15,0,0)", (9000 + i, i)
            )
            c.execute(
                "INSERT INTO billing(uid,pid,mode) VALUES(?,?,'requests')",
                (9000 + i, i),
            )
            c.execute("INSERT INTO access VALUES(?,?)", (9000 + i, i))
        answer = await asyncio.wait_for(
            gateway.run_box(9000 + i, i, dict(prompt="Say Demo draft", file="")), 70
        )
        assert "Demo draft" in answer, answer[:100]
        print(kind, "passed")

    import paper

    with open("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "rb") as f:
        font = f.read()
    await paper.add_font(9001, "demo.ttf", font)
    pdf, message = await paper.render(9001, 1, "Demo draft")
    assert pdf.startswith(b"%PDF") and "1 page" in message
    try:
        await paper.add_font(9001, "bad.ttf", b"not a font")
    except Exception as e:
        assert getattr(e, "status_code", None) == 400, e
    else:
        raise AssertionError("Expected a rejected font")
    print("Handwriting container passed")

    attempts = 0

    async def denied(self, url, **options):
        nonlocal attempts
        attempts += 1
        return httpx.Response(402, json={"error": {"message": "Insufficient balance"}})

    httpx.AsyncClient.post = denied
    with db() as c:
        c.execute("UPDATE billing SET mode='credits' WHERE uid=9001")
        c.execute("UPDATE providers SET url='https://api.deepseek.com/v1' WHERE id=1")
    try:
        await asyncio.wait_for(
            gateway.run_box(9001, 1, dict(prompt="Test credit refusal", file="")), 45
        )
    except ValueError as e:
        assert "budget exhausted" in str(e) and attempts == 1
    else:
        raise AssertionError("Expected credit exhaustion")
    print("Credit exhaustion stopped the run after one simulated request")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        asyncio.run(smoke())
