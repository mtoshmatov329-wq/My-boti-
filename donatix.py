"""Автовыдача товара через Donatix API (https://donatix.tj/docs)."""
import asyncio
import json
import os
import uuid

import aiohttp

from db import db

API = "https://donatix.tj/api/v1"
KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "donatix_key.txt")
# Ответы, после которых неизвестно, создан ли заказ: повторяем с тем же Idempotency-Key.
UNCERTAIN_CODES = {"rate_limited", "temporarily_unavailable", "supplier_unavailable", "idempotency_key_reused"}
_locks: dict[int, asyncio.Lock] = {}


def get_key() -> str:
    key = os.getenv("DONATIX_KEY", "").strip()
    if not key and os.path.exists(KEY_FILE):
        with open(KEY_FILE, encoding="utf-8-sig") as f:
            key = f.read().strip()
    return key


async def init_tables():
    await db.execute("CREATE TABLE IF NOT EXISTS dx_map (product_id INTEGER PRIMARY KEY, dx_id TEXT, quantity INTEGER DEFAULT 0)")
    await db.execute(
        """CREATE TABLE IF NOT EXISTS dx_units (order_id INTEGER, unit_no INTEGER, idem_key TEXT, body TEXT,
        dx_order_id TEXT DEFAULT '', status TEXT, error TEXT DEFAULT '', delivery TEXT DEFAULT '',
        PRIMARY KEY (order_id, unit_no))"""
    )


async def get_mapping(product_id: int):
    return await db.fetchone("SELECT * FROM dx_map WHERE product_id=?", (product_id,))


async def has_supplier_units(order_id: int) -> bool:
    """True, если у поставщика уже есть выполненная или незавершённая часть заказа."""
    row = await db.fetchone("SELECT 1 FROM dx_units WHERE order_id=? AND status != 'failed'", (order_id,))
    return row is not None


async def api(method: str, path: str, **kwargs) -> tuple[int, dict]:
    headers = {"X-API-Key": get_key(), **kwargs.pop("headers", {})}
    timeout = aiohttp.ClientTimeout(total=30)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.request(method, API + path, headers=headers, **kwargs) as r:
                data = await r.json(content_type=None)
                if not isinstance(data, dict):
                    return r.status, {"ok": False, "error": "непонятный ответ Donatix"}
                return r.status, data
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
        return 0, {"ok": False, "error": f"нет связи с Donatix ({type(e).__name__})"}


async def build_body(order: dict, mapping: dict):
    """Возвращает (список тел запросов, ошибка)."""
    status, data = await api("GET", f"/products/{mapping['dx_id']}")
    if not data.get("ok"):
        return None, data.get("error", f"HTTP {status}")
    product = data.get("item") or data.get("product") or data
    values = order["player_id"].split()
    fields = {}
    for field in product.get("fields") or []:
        key = field["key"]
        if key in ("player_id", "telegram_username"):
            fields[key] = values[0] if values else ""
        elif len(values) > 1:
            fields[key] = values[1]
        else:
            return None, f"Donatix требует поле «{field.get('label', key)}», а в заказе его нет"
    body = {"product_id": mapping["dx_id"], "fields": fields}
    qty = max(1, int(order["qty"]))
    if mapping["quantity"]:  # Stars и т.п.: один заказ на всё количество
        return [{**body, "quantity": mapping["quantity"] * qty}], ""
    return [body] * qty, ""  # пакеты: отдельный заказ на каждую штуку


def _apply(unit: dict, status: int, data: dict):
    order = data.get("order") or {}
    if data.get("ok") and order:
        unit["dx_order_id"] = order.get("order_id") or unit["dx_order_id"]
        state = order.get("status")
        unit["status"] = state if state in ("completed", "failed") else "processing"
        unit["error"] = str(order.get("error") or "")
        if order.get("delivery"):
            d = order["delivery"]
            unit["delivery"] = d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)
        return
    unit["error"] = str(data.get("error") or f"HTTP {status}")
    # Статус уже созданного заказа не меняем из-за ошибки проверки.
    if not unit["dx_order_id"] and 400 <= status < 500 and data.get("code") not in UNCERTAIN_CODES and status != 429:
        unit["status"] = "failed"  # Donatix точно отказал, деньги не списаны


async def _save(unit: dict):
    await db.execute(
        "UPDATE dx_units SET idem_key=?, body=?, dx_order_id=?, status=?, error=?, delivery=? WHERE order_id=? AND unit_no=?",
        (unit["idem_key"], unit["body"], unit["dx_order_id"], unit["status"], unit["error"], unit["delivery"],
         unit["order_id"], unit["unit_no"]),
    )


async def deliver(order: dict, mapping: dict) -> tuple[str, str, str]:
    """Один проход выдачи. Возвращает (done | processing | failed, текст ошибки, выдача)."""
    async with _locks.setdefault(order["id"], asyncio.Lock()):
        rows = await db.fetchall("SELECT * FROM dx_units WHERE order_id=? ORDER BY unit_no", (order["id"],))
        if not rows or any(u["status"] == "failed" for u in rows):
            bodies, error = await build_body(order, mapping)
            if error:
                return "failed", error, ""
            known = {u["unit_no"]: u for u in rows}
            for no, body in enumerate(bodies):
                raw = json.dumps(body, ensure_ascii=False)
                if no not in known:
                    await db.execute(
                        "INSERT INTO dx_units (order_id, unit_no, idem_key, body, status) VALUES (?, ?, ?, ?, 'new')",
                        (order["id"], no, str(uuid.uuid4()), raw),
                    )
                elif known[no]["status"] == "failed":  # новая попытка после отказа
                    await db.execute(
                        "UPDATE dx_units SET idem_key=?, body=?, dx_order_id='', status='new', error='' WHERE order_id=? AND unit_no=?",
                        (str(uuid.uuid4()), raw, order["id"], no),
                    )
            rows = await db.fetchall("SELECT * FROM dx_units WHERE order_id=? ORDER BY unit_no", (order["id"],))

        for unit in rows:
            if unit["status"] == "new":
                status, data = await api(
                    "POST", "/orders", json=json.loads(unit["body"]), headers={"Idempotency-Key": unit["idem_key"]}
                )
            elif unit["status"] == "processing":
                status, data = await api("GET", f"/orders/{unit['dx_order_id']}")
            else:
                continue
            _apply(unit, status, data)
            await _save(unit)

        done = sum(u["status"] == "completed" for u in rows)
        delivery = "\n".join(u["delivery"] for u in rows if u["delivery"])
        errors = "; ".join(sorted({u["error"] for u in rows if u["error"]}))
        if done == len(rows):
            return "done", "", delivery
        if any(u["status"] in ("new", "processing") for u in rows):
            return "processing", errors, delivery
        return "failed", f"выдано {done} из {len(rows)}. {errors}", delivery
