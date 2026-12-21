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


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        asyncio.run(smoke())
