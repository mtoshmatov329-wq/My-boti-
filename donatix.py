"""Автовыдача товара через Donatix API (https://donatix.tj/docs)."""
import asyncio
import json
import os
import re
import uuid

import aiohttp

from db import db

API = "https://donatix.tj/api/v1"
KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "donatix_key.txt")
# Ключ, введённый в админ-панели: на Railway лежит на постоянном диске.
SAVED_KEY_FILE = os.path.join(os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or os.path.dirname(KEY_FILE), "donatix_key.txt")
# Ответы, после которых неизвестно, создан ли заказ: повторяем с тем же Idempotency-Key.
NO_FUNDS = "Недостаточно средств"  # на балансе Donatix не хватило денег
UNCERTAIN_CODES = {"rate_limited", "temporarily_unavailable", "supplier_unavailable", "idempotency_key_reused"}
_locks: dict[int, asyncio.Lock] = {}


def get_key() -> str:
    # Ключ из админ-панели важнее переменной и файла рядом с кодом.
    for path in (SAVED_KEY_FILE, None, KEY_FILE):
        if path is None:
            key = os.getenv("DONATIX_KEY", "").strip()
        elif os.path.exists(path):
            with open(path, encoding="utf-8-sig") as f:
                key = f.read().strip()
        else:
            key = ""
        if key:
            return key
    return ""


def save_key(key: str):
    fd = os.open(SAVED_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(key)


async def init_tables():
    await db.execute("CREATE TABLE IF NOT EXISTS dx_map (product_id INTEGER PRIMARY KEY, dx_id TEXT, quantity INTEGER DEFAULT 0)")
    await db.execute(
        """CREATE TABLE IF NOT EXISTS dx_units (order_id INTEGER, unit_no INTEGER, idem_key TEXT, body TEXT,
        dx_order_id TEXT DEFAULT '', status TEXT, error TEXT DEFAULT '', delivery TEXT DEFAULT '',
        PRIMARY KEY (order_id, unit_no))"""
    )
    # Категория Donatix для регионов, добавленных из админки
    await db.execute("CREATE TABLE IF NOT EXISTS dx_region (region_id INTEGER PRIMARY KEY, category_id TEXT)")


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
    specs = product.get("fields") or []
    if len(values) < len(specs):
        label = specs[len(values)].get("label", specs[len(values)]["key"])
        return None, f"Donatix требует поле «{label}», а в заказе его нет"
    fields = {f["key"]: values[i] for i, f in enumerate(specs)}
    if specs and len(values) > len(specs):  # ник из нескольких слов
        fields[specs[-1]["key"]] = " ".join(values[len(specs) - 1:])
    body = {"product_id": mapping["dx_id"], "fields": fields}
    qty = max(1, int(order["qty"]))
    if mapping["quantity"]:  # Stars и т.п.: один заказ на всё количество
        return [{**body, "quantity": mapping["quantity"] * qty}], ""
    return [body] * qty, ""  # пакеты: отдельный заказ на каждую штуку


_check_cache: dict[str, str] = {}
# (код игры, слово в названии региона) -> категория Donatix для проверки ника
CATEGORIES = {
    ("ff", "СНГ"): "free_fire_cis",
    ("ff", "Индонез"): "free_fire_id",
    ("ff", "Бразил"): "free_fire_br",
    ("pubg", ""): "pubg_mobile_auto",
    ("mlbb", ""): "mobile_legends_global",
}


async def _shop_product(product_id: int):
    return await db.fetchone(
        """SELECT p.name_ru, p.game_id, g.code, g.name_ru AS game, COALESCE(r.name_ru, '') AS region,
        COALESCE(d.category_id, '') AS category FROM products p JOIN games g ON g.id = p.game_id
        LEFT JOIN regions r ON r.id = p.region_id LEFT JOIN dx_region d ON d.region_id = r.id WHERE p.id=?""",
        (product_id,),
    )


def _category(shop: dict) -> str:
    if shop.get("category"):
        return shop["category"]
    for (code, word), category in CATEGORIES.items():
        # Пустое слово — это игра без регионов.
        if shop["code"] == code and (word in shop["region"] if word else not shop["region"]):
            return category
    return ""


# Коды региона в ответе проверки для категорий Free Fire
REGION_CODES = {"free_fire_cis": {"CIS", "RU"}, "free_fire_id": {"ID"}, "free_fire_br": {"BR"}}
# Начало category_id у Donatix для игр из стандартного набора
CATEGORY_PREFIXES = {"ff": "free_fire", "pubg": "pubg", "mlbb": "mobile_legends", "so2": "vd_67"}
NOT_FOUND_CODES = {"player_not_found", "account_not_found"}


async def _check_product(category: str) -> str:
    """Любой товар категории: по нему Donatix проверяет ID."""
    if category not in _check_cache:
        _, data = await api("GET", "/products", params={"category_id": category, "limit": 1})
        if not data.get("items"):
            return ""
        _check_cache[category] = data["items"][0]["product_id"]
    return _check_cache[category]


async def _check_account(dx_id: str, values: list[str]) -> tuple[bool | None, str, str]:
    """(есть ли игрок, ник, код региона). None значит «проверить не получилось»."""
    fields = {"player_id": values[0]}
    if len(values) > 1:
        fields["server_id"] = fields["server"] = values[1]
    _, data = await api("POST", "/accounts/check", json={"product_id": dx_id, "fields": fields})
    if data.get("code") in NOT_FOUND_CODES:
        return False, "", ""
    if not data.get("ok") or not data.get("supported"):
        return None, "", ""
    region = str(data.get("region") or "").upper()
    if data.get("valid"):
        return True, str(data.get("player_name") or ""), region
    # valid = None значит «проверка сейчас недоступна».
    return (False if data.get("valid") is False else None), "", region


async def lookup_player(product_id: int, player_id: str) -> tuple[str, bool, str]:
    """Проверка ID. Возвращает (ник или "", точно ли такого игрока нет, его настоящий регион, если выбран чужой).
    Ошибки и отсутствие ключа не мешают продаже."""
    values = player_id.split()
    if not get_key() or not values or values[0].startswith("@"):
        return "", False, ""
    shop = await _shop_product(product_id)
    mapping = await get_mapping(product_id)
    dx_id = mapping["dx_id"] if mapping else ""
    if not dx_id and shop:
        category = _category(shop)
        if not category and not shop["region"]:  # новые игры ищем по названию
            _, data = await api("GET", "/categories")
            category = _game_category(shop, [c for c in data.get("items") or [] if c.get("kind") == "topup"])
        dx_id = await _check_product(category) if category else ""
    if not dx_id:
        return "", False, ""
    found, name, region = await _check_account(dx_id, values)

    own = _category(shop) if shop and shop["region"] else ""
    if own and found is not None:
        for other_name, category in await _region_categories(shop):
            if category == own:
                continue
            if found and region in REGION_CODES.get(category, ()):
                return "", False, other_name
            if found is False:
                other_id = await _check_product(category)
                if other_id and (await _check_account(other_id, values))[0]:
                    return "", False, other_name
    return name, found is False, ""


async def _region_categories(shop: dict) -> list[tuple[str, str]]:
    """(название, категория Donatix) всех регионов игры, для которых категория известна."""
    rows = await db.fetchall(
        """SELECT r.name_ru, COALESCE(d.category_id, '') AS category FROM regions r
        LEFT JOIN dx_region d ON d.region_id = r.id WHERE r.game_id=?""",
        (shop["game_id"],),
    )
    found = [(r["name_ru"], _category({**shop, "region": r["name_ru"], "category": r["category"]})) for r in rows]
    return [(name, category) for name, category in found if category]


async def region_choices(game_id: int) -> list[tuple[str, str]]:
    """(category_id, название) категорий Donatix, подходящих игре, — для нового региона."""
    game = await db.fetchone("SELECT * FROM games WHERE id=?", (game_id,))
    if not game or not get_key():
        return []
    _, data = await api("GET", "/categories")
    wanted, prefix = _norm(game["name_ru"]), CATEGORY_PREFIXES.get(game["code"])
    return [
        (c["category_id"], c["name"])
        for c in data.get("items") or []
        if c.get("kind") == "topup"
        and (_norm(c["name"].partition(" (")[0]) == wanted or (prefix and c["category_id"].startswith(prefix)))
    ]


# Слова из названий товаров, означающие одно и то же
SYNONYMS = {
    "diamond": ("diamonds", "алмаз", "алмаза", "алмазы", "алмазов", "алмос"),
    "gold": ("золото", "золота", "тилло"),
    "coin": ("coins", "монета", "монеты", "монет"),
    "gem": ("gems", "гем", "гемы", "гемов"),
    "uc": ("юс",),
}
_WORDS = {word: unit for unit, words in SYNONYMS.items() for word in words}
# Игры из стандартного набора; остальные ищутся по названию
GAME_CATEGORIES = {"so2": "vd_67"}


def _parse_item(name: str) -> tuple[int, frozenset]:
    """«💎 100+10 алмазов» -> (110, {"diamond"}), чтобы сравнивать с «110 Diamonds»."""
    text = re.sub(r"(?<=\d)[ .,](?=\d{3}(?!\d))", "", name.lower())
    total = sum(int(n) for n in re.findall(r"\d+", text))
    return total, frozenset(_WORDS.get(w, w) for w in re.findall(r"[a-zа-яё]+", text))


def _norm(name: str) -> str:
    return re.sub(r"[^a-zа-яё0-9]", "", name.lower())


def _game_category(shop: dict, categories: list) -> str:
    if shop["code"] == "ff":
        # Бразилию по решению владельца выдаём вручную (ник всё равно проверяется).
        return "" if "Бразил" in shop["region"] else _category(shop)
    known = _category(shop) or GAME_CATEGORIES.get(shop["code"], "")
    if known or shop["region"]:
        return known
    wanted, found = _norm(shop["game"]), {}
    for c in categories:
        base, _, tail = c["name"].partition(" (")
        if _norm(base) == wanted:
            found[tail.rstrip(")")] = c["category_id"]
    return found.get("") or found.get("Global") or found.get("Auto") or ""


async def auto_map(only: int | None = None) -> tuple[list[str], list[str]]:
    """Привязывает товары при точном совпадении игры, количества и валюты. Уже привязанное не трогает."""
    done, skipped = [], []
    catalog: dict[str, list] = {}
    categories = None
    for p in await db.fetchall("SELECT id FROM products ORDER BY id"):
        if (only is not None and p["id"] != only) or await get_mapping(p["id"]):
            continue
        shop = await _shop_product(p["id"])
        if not shop:
            continue
        label = f"{p['id']} — {shop['game']} {shop['region']}: {shop['name_ru']}"
        total, words = _parse_item(shop["name_ru"])
        dx_id, quantity, found, id_type = "", 0, "", ""
        if shop["code"] == "tg_stars":
            if total >= 50:
                dx_id, quantity, found = "tg-stars", total, f"{total} Stars"
        elif shop["code"] == "tg_prem":
            if total in (3, 6, 12) and words & {"мес", "месяц", "месяца", "месяцев", "month", "months"}:
                dx_id, found = f"tg-premium-{total}", f"Premium {total} мес."
        else:
            if categories is None:
                _, data = await api("GET", "/categories")
                categories = [c for c in data.get("items") or [] if c.get("kind") == "topup"]
            category = _game_category(shop, categories)
            if category and category not in catalog:
                _, data = await api("GET", "/products", params={"category_id": category, "limit": 500})
                catalog[category] = data.get("items") or []
            matches = [i for i in catalog.get(category, []) if words and _parse_item(i["name"]) == (total, words)]
            if matches:
                item = min(matches, key=lambda i: float(i["price_usd"]))
                keys = [f["key"] for f in item.get("fields") or []]
                # Что спросить у покупателя, чтобы заказ прошёл у поставщика
                if len(keys) == 1 and keys[0] in ("player_id", "user_id", "uid", "id", "role_id", "character_id", "account_id"):
                    ok = True
                elif keys in (["player_id", "server"], ["player_id", "server_id"]) and category.startswith("mobile_legends"):
                    ok, id_type = True, "mlbb"
                elif keys == ["id", "nickname"]:
                    ok, id_type = True, "id_nick"
                else:
                    ok = False
                if ok:
                    dx_id, found = item["product_id"], f"{item['name']}, {item['price_usd']} USD"
        if not dx_id:
            skipped.append(label)
            continue
        await db.execute("INSERT INTO dx_map (product_id, dx_id, quantity) VALUES (?, ?, ?)", (p["id"], dx_id, quantity))
        if id_type:
            await db.execute("UPDATE games SET id_type=? WHERE id=(SELECT game_id FROM products WHERE id=?)", (id_type, p["id"]))
        done.append(f"{label} → {found}")
    return done, skipped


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
    if (status == 402 or data.get("code") == "insufficient_balance") and NO_FUNDS not in unit["error"]:
        unit["error"] = f"{NO_FUNDS}: {unit['error']}"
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
