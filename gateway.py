import asyncio
import ipaddress
import json
import os
import re
import socket
import tempfile
from contextlib import suppress
from urllib.parse import urlsplit

import httpx
from aiohttp import web
from fastapi import HTTPException

from db import check, db, reveal, token


async def public(host):
    answers = await asyncio.get_running_loop().getaddrinfo(
        host, 443, family=socket.AF_INET, type=socket.SOCK_STREAM
    )
    ips = [ipaddress.ip_address(x[4][0]) for x in answers]
    check(
        ips
        and all(i.is_global and not i.is_multicast and not i.is_reserved for i in ips)
    )
    return str(ips[0])


async def pipe(reader, writer):
    for _ in range(1024):
        data = await reader.read(32768)
        if not data:
            break
        writer.write(data)
        await writer.drain()


async def tunnel(reader, writer):
    remote = None
    tasks = []
    try:
        async with asyncio.timeout(90):
            head = await reader.readuntil(b"\r\n\r\n")
            match = re.fullmatch(
                rb"CONNECT ([a-zA-Z0-9.-]+):443 HTTP/1\.[01]", head.splitlines()[0]
            )
            check(match)
            ip = await public(match[1].decode())
            source, remote = await asyncio.open_connection(
                ip, 443, family=socket.AF_INET
            )
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            tasks = [
                asyncio.create_task(pipe(reader, remote)),
                asyncio.create_task(pipe(source, writer)),
            ]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except Exception:
        writer.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        writer.close()
        if remote:
            remote.close()


def allowed(c, uid, mid):
    row = c.execute(
        """SELECT m.*,p.kind,p.url,p.secret,l.cap,l.spent,l.used,l.calls
        FROM models m JOIN providers p ON p.id=m.pid JOIN access a ON a.mid=m.id
        JOIN limits_by_user l ON l.pid=p.id AND l.uid=a.uid WHERE a.uid=? AND m.id=?""",
        (uid, mid),
    ).fetchone()
    check(row, "Model access denied")
    return row


def cost(m, inputs, outputs):
    return (m["input"] * inputs + m["output"] * outputs + 999999) // 1000000


def reserve(uid, mid, inputs, outputs):
    with db() as c:
        m = allowed(c, uid, mid)
        hold = cost(m, inputs, outputs)
        check(
            m["used"] < m["calls"] and m["spent"] + hold <= m["cap"],
            "Provider budget or request limit reached",
            429,
        )
        c.execute(
            "UPDATE limits_by_user SET spent=spent+?,used=used+1 WHERE uid=? AND pid=?",
            (hold, uid, m["pid"]),
        )
        return m, hold


def settle(uid, m, hold, usage):
    if m["kind"] == "anthropic":
        inputs = usage["input_tokens"] + usage.get("cache_read_input_tokens", 0)
        inputs += 2 * usage.get("cache_creation_input_tokens", 0)
        outputs = usage["output_tokens"]
    else:
        inputs, outputs = usage["prompt_tokens"], usage["completion_tokens"]
    check(type(inputs) is int and type(outputs) is int and min(inputs, outputs) >= 0)
    with db() as c:
        c.execute(
            "UPDATE limits_by_user SET spent=spent+? WHERE uid=? AND pid=?",
            (cost(m, inputs, outputs) - hold, uid, m["pid"]),
        )


def validate(payload):
    if isinstance(payload, list):
        for x in payload:
            validate(x)
    if isinstance(payload, dict):
        payload.pop("cache_control", None)
        payload.pop("eager_input_streaming", None)
        check(
            not {"image_url", "audio", "file_id", "cache_control", "web_search_options"}
            & payload.keys()
        )
        check(
            payload.get("type")
            not in ("image", "document", "input_audio", "file", "input_image")
        )
        for x in payload.values():
            validate(x)


async def completion(uid, mid, model, payload):
    check(isinstance(payload, dict) and payload.get("model") == model["model"])
    anthropic = model["kind"] == "anthropic"
    fields = {
        "messages",
        "tools",
        "tool_choice",
        "temperature",
        "top_p",
        "stop",
        "frequency_penalty",
        "presence_penalty",
        "parallel_tool_calls",
        "response_format",
        "model",
    }
    if anthropic:
        fields |= {"system", "stop_sequences", "top_k"}
    body = {k: v for k, v in payload.items() if k in fields}
    for tool in body.get("tools") or []:
        check(
            tool.get("type") in (None, "function")
            and (anthropic or tool.get("type") == "function")
        )
    validate(body)
    maximum = min(
        4096,
        int(payload.get("max_completion_tokens") or payload.get("max_tokens") or 4096),
    )
    check(maximum > 0)
    key = (
        "max_completion_tokens"
        if not anthropic and "max_completion_tokens" in payload
        else "max_tokens"
    )
    body.update({key: maximum, "stream": False})
    raw = json.dumps(body, ensure_ascii=False).encode()
    url = urlsplit(model["url"])
    ip = await public(url.hostname)
    path = url.path.rstrip("/") + ("/messages" if anthropic else "/chat/completions")
    m, hold = reserve(uid, mid, len(raw) * 2 + 2048, maximum)
    secret = reveal(m["secret"])
    headers = {"host": url.hostname, "content-type": "application/json"}
    if anthropic:
        headers.update({"x-api-key": secret, "anthropic-version": "2023-06-01"})
    else:
        headers["authorization"] = "Bearer " + secret
    async with httpx.AsyncClient(timeout=110, trust_env=False) as client:
        response = await client.post(
            f"https://{ip}{path}",
            headers=headers,
            content=raw,
            extensions={"sni_hostname": url.hostname},
        )
    if 400 <= response.status_code < 500:
        settle(
            uid,
            m,
            hold,
            dict(prompt_tokens=0, completion_tokens=0, input_tokens=0, output_tokens=0),
        )
    check(
        response.status_code == 200,
        f"Provider returned HTTP {response.status_code}",
        502,
    )
    result = response.json()
    settle(uid, m, hold, result["usage"])
    check(secret not in response.text)
    return result


async def run_box(uid, mid, job):
    with db() as c:
        model = allowed(c, uid, mid)
    capability = token()
    error = []
    lock = asyncio.Lock()

    async def handle(req):
        try:
            check(
                req.headers.get("Authorization") == "Bearer " + capability
                or req.headers.get("x-api-key") == capability
            )
            async with lock:
                result = await completion(uid, mid, model, await req.json())
            return web.json_response(result)
        except Exception as exc:
            msg = (
                exc.detail
                if isinstance(exc, HTTPException)
                else "Provider request failed. Check connection and pricing."
            )
            error[:] = [msg]
            return web.json_response(
                {"error": {"message": msg, "type": "invalid_request_error"}}, status=400
            )

    app = web.Application(client_max_size=1024 * 1024)
    app.router.add_post(
        "/v1/messages" if model["kind"] == "anthropic" else "/v1/chat/completions",
        handle,
    )
    server = web.AppRunner(app, access_log=None, shutdown_timeout=3)
    name = f"rz-hermes-{uid}"
    with tempfile.TemporaryDirectory() as d:
        os.chmod(d, 0o711)
        await server.setup()
        await web.UnixSite(server, d + "/8900").start()
        web_proxy = await asyncio.start_unix_server(tunnel, d + "/8899", limit=8192)
        for port in ("8899", "8900"):
            os.chmod(d + "/" + port, 0o666)
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker",
                "run",
                "--rm",
                "-i",
                "--name",
                name,
                "--network",
                "none",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--read-only",
                "--tmpfs",
                "/tmp:rw,size=256m,mode=1777",
                "--memory",
                "1536m",
                "--cpus",
                "1.5",
                "--pids-limit",
                "128",
                "--log-driver",
                "none",
                "-v",
                d + ":/run/rz:ro",
                "rz-worker",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            data = json.dumps(
                dict(job, model=model["model"], kind=model["kind"], token=capability)
            ).encode()
            out, _ = await asyncio.wait_for(proc.communicate(data), timeout=600)
            for line in reversed(out.splitlines()):
                if line.startswith(b"RZ_RESULT=") and proc.returncode == 0:
                    answer = json.loads(line[10:])
                    check(
                        isinstance(answer, str)
                        and answer.strip()
                        and capability not in answer
                    )
                    return answer[:60000]
            raise ValueError(
                error[-1]
                if error
                else "Hermes stopped without a draft. Check the worker and connection."
            )
        finally:
            web_proxy.close()
            await server.cleanup()
            with suppress(Exception):
                stop = await asyncio.create_subprocess_exec(
                    "docker",
                    "rm",
                    "-f",
                    name,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await asyncio.wait_for(stop.wait(), 15)
