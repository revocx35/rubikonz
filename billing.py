"""Read provider metadata without sending prompts. No token price tables."""

import asyncio
from decimal import Decimal, InvalidOperation, ROUND_UP
from urllib.parse import urlencode, urlsplit

import httpx

from db import check, db, reveal

deepseek_lock = asyncio.Lock()


def deepseek(p):
    return urlsplit(p["url"]).hostname == "api.deepseek.com"


def micros(value):
    try:
        n = Decimal(str(value))
        check(n.is_finite() and 0 <= n <= 100000000, "Invalid currency amount.", 400)
        return int((n * 1000000).to_integral_value(rounding=ROUND_UP))
    except InvalidOperation:
        check(False, "Invalid currency amount.", 400)


async def metadata(p, path, public):
    url = urlsplit(p["url"])
    host = url.hostname
    key = reveal(p["secret"])
    headers = {"host": host, "authorization": "Bearer " + key}
    if p["kind"] == "anthropic" and not deepseek(p):
        headers = {"host": host, "x-api-key": key, "anthropic-version": "2023-06-01"}
    try:
        async with (
            asyncio.timeout(12),
            httpx.AsyncClient(timeout=10, trust_env=False) as client,
        ):
            ip = await public(host)
            response = await client.get(
                f"https://{ip}{path}",
                headers=headers,
                extensions={"sni_hostname": host},
            )
        messages = {
            401: "Credentials rejected.",
            403: "Access denied. Check key permissions.",
            402: "Insufficient credits.",
            404: "Endpoint unavailable. Check the base URL and API version.",
            429: "Provider rate limit reached.",
        }
        check(
            response.status_code == 200,
            f"HTTP {response.status_code}. "
            + messages.get(response.status_code, "Provider check failed."),
            502,
        )
        check(key not in response.text, "Unexpected provider response.", 502)
        data = response.json()
        check(isinstance(data, dict), "Invalid provider response.", 502)
        return data
    except (TimeoutError, httpx.TimeoutException):
        check(False, "Provider timed out.", 504)
    except (OSError, httpx.HTTPError):
        check(False, "Check the hostname, TLS certificate and network.", 502)
    except (ValueError, UnicodeError):
        check(False, "Expected JSON. Check your API base URL.", 502)


async def balance(p, public):
    check(deepseek(p))
    info = await metadata(p, "/user/balance", public)
    check(
        isinstance(info.get("balance_infos"), list), "No account balance returned.", 502
    )
    balances = {
        b["currency"]: str(b["total_balance"])
        for b in info["balance_infos"]
        if isinstance(b, dict)
        and b.get("currency") in ("USD", "CNY")
        and "total_balance" in b
    }
    check(balances, "No account balance returned.", 502)
    return balances, info.get("is_available") is True


async def discover_models(p, public):
    path = "/models" if deepseek(p) else urlsplit(p["url"]).path.rstrip("/") + "/models"
    models = {}
    cursors = set()
    query = ""
    for _ in range(20):
        data = await metadata(p, path + query, public)
        check(
            isinstance(data.get("data"), list),
            "This endpoint did not return a model list.",
            502,
        )
        for item in data["data"]:
            name = item.get("id") if isinstance(item, dict) else None
            if (
                isinstance(name, str)
                and name.strip() == name
                and 0 < len(name) <= 512
                and name.isprintable()
            ):
                models[name] = None
        check(len(models) <= 10000, "Model list too large.", 502)
        if not data.get("has_more"):
            return list(models)
        cursor = data.get("last_id")
        check(
            isinstance(cursor, str) and cursor and cursor not in cursors,
            "Invalid model list cursor.",
            502,
        )
        cursors.add(cursor)
        query = "?" + urlencode(
            {"after_id" if p["kind"] == "anthropic" else "after": cursor}
        )
    check(False, "Model list pagination limit reached.", 502)


async def probe(p, public):
    async with asyncio.timeout(25):
        models = await discover_models(p, public)
    result = {"ok": True, "models": models}
    if deepseek(p):
        result["balances"], result["available"] = await balance(p, public)
        path = urlsplit(p["url"]).path.rstrip("/")
        if path not in (("", "/v1") if p["kind"] == "openai" else ("/anthropic/v1",)):
            result["warning"] = (
                "Check the base URL. Use /v1 for Chat or /anthropic/v1 for Messages."
            )
    return result


def ready(m):
    check(
        m["mode"] in ("balance", "reported", "requests", "credits"),
        "Choose a billing mode in Admin first.",
        409,
    )
    check(
        not m["pending"],
        "Unconfirmed charge. Ask the administrator to reconcile usage.",
        409,
    )
    check(
        m["mode"] == "credits"
        or m["used"] < m["calls"]
        and (m["mode"] == "requests" or m["spent"] < m["cap"]),
        "Provider budget or request limit reached.",
        429,
    )


def reserve(uid, mid, allowed, expected):
    with db() as c:
        m = allowed(c, uid, mid)
        ready(m)
        check(
            m["secret"] == expected["secret"] and m["mode"] == expected["mode"],
            "Connection changed. Retry.",
            409,
        )
        c.execute(
            "UPDATE limits_by_user SET used=used+1 WHERE uid=? AND pid=?",
            (uid, m["pid"]),
        )
        if m["mode"] in ("balance", "reported"):
            c.execute(
                "UPDATE billing SET pending=1 WHERE uid=? AND pid=?", (uid, m["pid"])
            )


def settle(uid, pid, charge):
    with db() as c:
        check(
            c.execute(
                "UPDATE billing SET pending=0 WHERE uid=? AND pid=? AND pending=1",
                (uid, pid),
            ).rowcount
            == 1
        )
        c.execute(
            "UPDATE limits_by_user SET spent=spent+? WHERE uid=? AND pid=?",
            (charge, uid, pid),
        )


async def usd(m, public, before=False):
    balances, available = await balance(m, public)
    check(
        "USD" in balances
        and all(Decimal(n) == 0 for k, n in balances.items() if k != "USD"),
        "Balance tracking requires a USD-only DeepSeek balance.",
        409,
    )
    if before:
        check(
            available and micros(balances["USD"]) > 0,
            "DeepSeek credits unavailable.",
            402,
        )
    return micros(balances["USD"])
