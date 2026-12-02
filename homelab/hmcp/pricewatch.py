"""Price watches: the list the n8n workflow "Hlídač cen" checks at 9:00 and 18:00 (message to Discord #hlidac-cen).

Jarvis adds a watch (product page URL + limit in CZK); the page must publish its price as schema.org data and must
not refuse automated reading (Alza and CZC answer 403 to bots – we do not get around that). Removing a watch
needs Jan's approval (admin server). n8n reads the list over HTTP: GET /watch (Bearer PRICE_WATCH_TOKEN).
"""
import json
import re
import secrets
import time
import uuid
from pathlib import Path

import httpx
from mcp.server.mcpserver.exceptions import ToolError
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import config
from .levels import tool

FILE = Path("/data/price_watch.json")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) homelab-price-watch (2 checks a day)"}
TOKEN = __import__("os").environ.get("PRICE_WATCH_TOKEN", "")


def load() -> list[dict]:
    try:
        return json.loads(FILE.read_text())
    except (FileNotFoundError, ValueError):
        return []


def save(items: list[dict]) -> None:
    FILE.write_text(json.dumps(items, ensure_ascii=False, indent=1))


def _product(node):
    if isinstance(node, list):
        for x in node:
            if (r := _product(x)) is not None:
                return r
        return None
    if not isinstance(node, dict):
        return None
    types = node.get("@type")
    if "Product" in (types if isinstance(types, list) else [types]):
        return node
    return _product(node.get("@graph"))


async def read_price(url: str) -> dict:
    async with httpx.AsyncClient(timeout=25, follow_redirects=True) as c:
        r = await c.get(url, headers=UA)
    if r.status_code in (401, 403, 429):
        raise ToolError(f"Obchod zakazuje automatické čtení (HTTP {r.status_code}) – hlídač by tu nefungoval. "
                        "Zkus stejný produkt v jiném obchodě (např. Datart), nebo přes srovnávač Zboží.cz.")
    if r.status_code >= 400:
        raise ToolError(f"Stránka nejde načíst (HTTP {r.status_code}).")
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>", r.text):
        try:
            p = _product(json.loads(block))
        except ValueError:
            continue
        if p:
            offer = p.get("offers")
            offer = offer[0] if isinstance(offer, list) and offer else offer
            if isinstance(offer, dict):
                raw = offer.get("price") or offer.get("lowPrice")
                try:
                    price = float(str(raw).replace(",", "."))
                except (TypeError, ValueError):
                    continue
                return {"name": (p.get("name") or "").strip(), "price": price,
                        "in_stock": not offer.get("availability") or bool(re.search(
                            r"InStock|LimitedAvailability|PreOrder", str(offer.get("availability"))))}
    raise ToolError("Na stránce není cena ve strojově čitelné podobě (schema.org). Je to stránka konkrétního "
                    "produktu (ne vyhledávání)? Jinak hlídač na tomhle obchodě nefunguje.")


def register(main, admin):
    @tool(main, "read", "Hlídače cen", "All price watches: product, shop page, limit in CZK, price when added.")
    def price_watch_list() -> list[dict]:
        return load()

    @tool(main, "action", "Přidat hlídač ceny",
          "Watch the price of a product: url = the PRODUCT page in a shop (not a search page), limit_czk = notify when "
          "the price drops under it. Checked by n8n at 9:00 and 18:00, message to Discord #hlidac-cen. The page is "
          "read right away: you get the current price, or the reason why this shop cannot be watched.")
    async def price_watch_add(url: str, limit_czk: float, label: str = "") -> dict:
        if not re.match(r"^https://[^\s/]+\.[a-z]{2,}/\S+$", url):
            raise ToolError("url musí být https odkaz na stránku produktu")
        if not 1 <= limit_czk <= 10_000_000:
            raise ToolError("limit_czk musí být mezi 1 a 10 000 000")
        now = await read_price(url)
        items = load()
        if any(w["url"] == url for w in items):
            for w in items:
                if w["url"] == url:
                    w["limit_czk"] = limit_czk
            save(items)
            return {"updated": True, "url": url, "limit_czk": limit_czk, "price_now": now["price"]}
        w = {"id": uuid.uuid4().hex[:8], "url": url, "label": label or now["name"], "limit_czk": limit_czk,
             "price_when_added": now["price"], "in_stock": now["in_stock"], "added": time.strftime("%Y-%m-%d %H:%M")}
        items.append(w)
        save(items)
        return {**w, "under_limit_now": now["price"] < limit_czk,
                "note": "Kontrola v 9:00 a 18:00, zpráva na Discord #hlidac-cen, když cena klesne pod limit."}

    @tool(admin, "risky", "Zrušit hlídač ceny", "Remove a price watch by its id (from price_watch_list).")
    def price_watch_remove(id: str) -> dict:
        items = load()
        left = [w for w in items if w["id"] != id]
        if len(left) == len(items):
            raise ToolError("Hlídač s tímto id neexistuje")
        save(left)
        return {"removed": id, "left": len(left)}


async def http_list(request: Request):
    """GET /watch for the n8n workflow (Bearer PRICE_WATCH_TOKEN)."""
    a = request.headers.get("authorization", "")
    if not (TOKEN and a.startswith("Bearer ") and secrets.compare_digest(a[7:], TOKEN)):
        return JSONResponse({"error": "invalid token"}, status_code=401)
    return JSONResponse(load())
