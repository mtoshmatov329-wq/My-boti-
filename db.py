import aiosqlite
import os
import random
from datetime import datetime

# На Railway база лежит на постоянном диске, иначе рядом с кодом.
DB_PATH = os.path.join(os.getenv("RAILWAY_VOLUME_MOUNT_PATH", ""), "shop.db")

DEFAULT_BUTTONS = [
    ("games", "main", 1, 1, "🎮 Игры", "🎮 Бозиҳо", "primary", "", 1),
    ("tg_services", "main", 1, 2, "⭐ Telegram", "⭐ Телеграм", "primary", "", 1),
    ("profile", "main", 2, 1, "👤 Профиль", "👤 Профил", "", "", 1),
    ("orders", "main", 2, 2, "📦 Мои заказы", "📦 Фармоишҳои ман", "", "", 1),
    ("promo", "main", 3, 1, "🎟 Промокод", "🎟 Промокод", "", "", 1),
    ("create_bot", "main", 3, 2, "🤖 Создать своего бота", "🤖 Сохтани боти худ", "success", "", 1),
    ("ref", "main", 4, 1, "🤝 Рефералы", "🤝 Рефералҳо", "", "", 1),
    ("reviews", "main", 4, 2, "⭐ Отзывы", "⭐ Тафсирҳо", "", "https://t.me", 1),
    ("support", "main", 5, 1, "🆘 Поддержка", "🆘 Дастгирӣ", "", "", 1),
    ("rules", "main", 5, 2, "📜 Правила", "📜 Қоидаҳо", "", "https://t.me", 1),
]

DEFAULT_SETTINGS = {
    "bot_enabled": "1",
    "pay_balance": "1",
    "pay_card": "1",
    "op_enabled": "0",
    "op_channel": "",
    "ref_enabled": "1",
    "ref_bonus": "3.0",
    "min_deposit": "50.0",
    "deposit_bonus_min": "1000.0",
    "deposit_bonus_pct": "5.0",
    "sleep_enabled": "0",
    "sleep_start": "01:00",
    "sleep_end": "08:00",
    "notify_new_user": "1",
    "notify_new_bot": "1",
    "reviews_channel": "",
    "support_link": "https://t.me",
    "rules_link": "https://t.me",
    "currency": "₽",
}

class Database:
    def __init__(self, path: str = DB_PATH):
        self.path = path

    async def init_db(self):
        async with aiosqlite.connect(self.path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    lang TEXT DEFAULT '',
                    balance REAL DEFAULT 0.0,
                    total_spent REAL DEFAULT 0.0,
                    referrer_id INTEGER DEFAULT 0,
                    ref_earned REAL DEFAULT 0.0,
                    ref_paid INTEGER DEFAULT 0,
                    is_banned INTEGER DEFAULT 0,
                    fake_strikes INTEGER DEFAULT 0,
                    role TEXT DEFAULT 'user',
                    created_at TEXT
                )
            """)
            await db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
            await db.execute("""
                CREATE TABLE IF NOT EXISTS buttons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    btn_key TEXT UNIQUE,
                    parent TEXT,
                    row_num INTEGER,
                    pos_num INTEGER,
                    name_ru TEXT,
                    name_tj TEXT,
                    color TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    is_active INTEGER DEFAULT 1
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS sections (
                    sec_key TEXT PRIMARY KEY,
                    photo_id TEXT DEFAULT '',
                    caption_ru TEXT DEFAULT '',
                    caption_tj TEXT DEFAULT ''
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS games (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT UNIQUE,
                    name_ru TEXT,
                    name_tj TEXT,
                    category TEXT DEFAULT 'game',
                    has_regions INTEGER DEFAULT 0,
                    id_type TEXT DEFAULT 'digits',
                    is_active INTEGER DEFAULT 1
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS regions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id INTEGER,
                    name_ru TEXT,
                    name_tj TEXT,
                    is_active INTEGER DEFAULT 1
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    game_id INTEGER,
                    region_id INTEGER DEFAULT 0,
                    name_ru TEXT,
                    name_tj TEXT,
                    price REAL,
                    is_active INTEGER DEFAULT 1
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS banks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT,
                    details TEXT,
                    holder TEXT,
                    is_active INTEGER DEFAULT 1
                )
            """)
            await db.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_num TEXT UNIQUE,
                    user_id INTEGER,
                    username TEXT,
                    child_bot_id INTEGER DEFAULT 0,
                    order_type TEXT DEFAULT 'product',
                    game_name TEXT,
                    region_name TEXT DEFAULT '',
                    product_id INTEGER DEFAULT 0,
                    product_name TEXT,
                    qty INTEGER DEFAULT 1,
                    player_id TEXT DEFAULT '',
                    amount REAL,
                    bank_name TEXT DEFAULT '',
                    pay_method TEXT DEFAULT 'card',
                    receipt_file_id TEXT DEFAULT '',
                    receipt_unique_id TEXT DEFAULT '',
                    is_suspicious INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'draft',
                    reminded INTEGER DEFAULT 0,
                    created_at TEXT
                )
            """)
            await db.execute("CREATE TABLE IF NOT EXISTS used_receipts (unique_id TEXT PRIMARY KEY, user_id INTEGER, created_at TEXT)")
            await db.execute("CREATE TABLE IF NOT EXISTS banned_game_ids (player_id TEXT PRIMARY KEY, reason TEXT DEFAULT '')")
            await db.execute("CREATE TABLE IF NOT EXISTS promocodes (code TEXT PRIMARY KEY, ptype TEXT, value REAL, uses_left INTEGER DEFAULT 1, is_active INTEGER DEFAULT 1)")
            await db.execute("CREATE TABLE IF NOT EXISTS promo_uses (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, code TEXT)")
            await db.execute("CREATE TABLE IF NOT EXISTS faq (id INTEGER PRIMARY KEY AUTOINCREMENT, q_ru TEXT, q_tj TEXT, a_ru TEXT, a_tj TEXT)")
            await db.execute("CREATE TABLE IF NOT EXISTS tickets (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT, msg_type TEXT, content TEXT, file_id TEXT DEFAULT '', reply_text TEXT DEFAULT '', status TEXT DEFAULT 'open', created_at TEXT)")
            await db.execute("CREATE TABLE IF NOT EXISTS child_bots (id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER, token TEXT UNIQUE, bot_username TEXT, is_active INTEGER DEFAULT 1, welcome_text TEXT DEFAULT '', bank_info TEXT DEFAULT 'Реквизиты не указаны', support_contact TEXT DEFAULT '', total_orders INTEGER DEFAULT 0, total_profit REAL DEFAULT 0.0, created_at TEXT)")
            await db.execute("CREATE TABLE IF NOT EXISTS child_products (id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER, product_id INTEGER, custom_name TEXT DEFAULT '', custom_price REAL DEFAULT 0.0, is_active INTEGER DEFAULT 1, UNIQUE(bot_id, product_id))")
            await db.execute("CREATE TABLE IF NOT EXISTS child_users (id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER, user_id INTEGER, username TEXT, balance REAL DEFAULT 0.0, UNIQUE(bot_id, user_id))")
            await db.execute("CREATE TABLE IF NOT EXISTS child_orders (id INTEGER PRIMARY KEY AUTOINCREMENT, order_num TEXT UNIQUE, bot_id INTEGER, user_id INTEGER, username TEXT, product_id INTEGER, product_name TEXT, qty INTEGER DEFAULT 1, player_id TEXT, retail_amount REAL, wholesale_amount REAL, receipt_file_id TEXT DEFAULT '', receipt_unique_id TEXT DEFAULT '', status TEXT DEFAULT 'pending', created_at TEXT)")
            await db.execute("CREATE TABLE IF NOT EXISTS promo_pending (user_id INTEGER PRIMARY KEY, disc REAL)")
            await db.commit()
            await self._seed_defaults(db)
    async def _seed_defaults(self, db):
        for k, v in DEFAULT_SETTINGS.items():
            await db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
        for btn in DEFAULT_BUTTONS:
            await db.execute(
                """INSERT OR IGNORE INTO buttons 
                (btn_key, parent, row_num, pos_num, name_ru, name_tj, color, url, is_active) 
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                btn,
            )
        cur = await db.execute("SELECT COUNT(*) FROM games")
        if (await cur.fetchone())[0] == 0:
            games_data = [
                ("ff", "🔥 Free Fire", "🔥 Free Fire", "game", 1, "digits", 1),
                ("pubg", "🪂 PUBG Mobile", "🪂 PUBG Mobile", "game", 0, "digits", 1),
                ("mlbb", "⚔️ Mobile Legends", "⚔️ Mobile Legends", "game", 0, "mlbb", 1),
                ("so2", "🔫 Standoff 2", "🔫 Standoff 2", "game", 0, "digits", 1),
                ("tg_stars", "⭐ Telegram Stars", "⭐ Ситораҳои Telegram", "tg", 0, "username", 1),
                ("tg_prem", "💎 Telegram Premium", "💎 Telegram Premium", "tg", 0, "username", 1),
            ]
            await db.executemany(
                "INSERT INTO games (code, name_ru, name_tj, category, has_regions, id_type, is_active) VALUES (?, ?, ?, ?, ?, ?, ?)",
                games_data,
            )
            cur_ff = await db.execute("SELECT id FROM games WHERE code='ff'")
            ff_id = (await cur_ff.fetchone())[0]
            await db.executemany(
                "INSERT INTO regions (game_id, name_ru, name_tj, is_active) VALUES (?, ?, ?, ?)",
                [
                    (ff_id, "🇷🇺 СНГ", "🇷🇺 ИДМ (СНГ)", 1),
                    (ff_id, "🇮🇩 Индонезия", "🇮🇩 Индонезия", 1),
                    (ff_id, "🇧🇷 Бразилия", "🇧🇷 Бразилия", 1),
                ],
            )
            cur_r = await db.execute("SELECT id FROM regions WHERE game_id=?", (ff_id,))
            for (rid,) in await cur_r.fetchall():
                await db.execute(
                    "INSERT INTO products (game_id, region_id, name_ru, name_tj, price, is_active) VALUES (?, ?, ?, ?, ?, 1)",
                    (ff_id, rid, "💎 100+10 алмазов", "💎 100+10 алмос", 95.0),
                )
                await db.execute(
                    "INSERT INTO products (game_id, region_id, name_ru, name_tj, price, is_active) VALUES (?, ?, ?, ?, ?, 1)",
                    (ff_id, rid, "💎 310+31 алмаз", "💎 310+31 алмос", 280.0),
                )
            for code, n_ru, n_tj, pr in [
                ("pubg", "💵 60 UC", "💵 60 UC", 90.0),
                ("mlbb", "💎 86 алмазов", "💎 86 алмос", 130.0),
                ("so2", "🪙 100 золота", "🪙 100 тилло", 110.0),
                ("tg_stars", "⭐ 50 Stars", "⭐ 50 Ситора", 95.0),
                ("tg_prem", "💎 Premium 1 мес.", "💎 Premium 1 моҳ", 320.0),
            ]:
                c_g = await db.execute("SELECT id FROM games WHERE code=?", (code,))
                gid = (await c_g.fetchone())[0]
                await db.execute(
                    "INSERT INTO products (game_id, region_id, name_ru, name_tj, price, is_active) VALUES (?, 0, ?, ?, ?, 1)",
                    (gid, n_ru, n_tj, pr),
                )
        cur_b = await db.execute("SELECT COUNT(*) FROM banks")
        if (await cur_b.fetchone())[0] == 0:
            await db.executemany(
                "INSERT INTO banks (name, details, holder, is_active) VALUES (?, ?, ?, 1)",
                [
                    ("Сбербанк", "+7 900 000-00-00 (СБП)", "Имя Фамилия"),
                    ("Альфа-Банк", "+7 900 000-00-00 (СБП)", "Имя Фамилия"),
                ],
            )
        cur_f = await db.execute("SELECT COUNT(*) FROM faq")
        if (await cur_f.fetchone())[0] == 0:
            await db.execute(
                "INSERT INTO faq (q_ru, q_tj, a_ru, a_tj) VALUES (?, ?, ?, ?)",
                (
                    "Сколько ждать пополнение?",
                    "Пур кардани ҳисоб чанд вақт мегирад?",
                    "Обычно заказы в FOTEHX выполняются в течение 2–10 минут после проверки чека.",
                    "Одатан фармоишҳо дар FOTEHX дар давоми 2–10 дақиқа пас аз санҷиши чек иҷро мешаванд.",
                ),
            )
        await db.commit()

    async def get_setting(self, key: str, default: str = "") -> str:
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("SELECT value FROM settings WHERE key=?", (key,))
            row = await cur.fetchone()
            return row[0] if row else default

    async def set_setting(self, key: str, value: str):
        async with aiosqlite.connect(self.path) as db:
            await db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
            await db.commit()

    async def get_user(self, user_id: int):
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM users WHERE user_id=?", (user_id,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def register_user(self, user_id: int, username: str, full_name: str, ref_id: int = 0):
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("SELECT user_id FROM users WHERE user_id=?", (user_id,))
            if await cur.fetchone():
                await db.execute("UPDATE users SET username=?, full_name=? WHERE user_id=?", (username or "", full_name or "", user_id))
                await db.commit()
                return False
            if ref_id == user_id:
                ref_id = 0
            await db.execute(
                "INSERT INTO users (user_id, username, full_name, referrer_id, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, username or "", full_name or "", ref_id, datetime.now().isoformat()),
            )
            await db.commit()
            return True

    async def update_user(self, user_id: int, **kwargs):
        if not kwargs:
            return
        cols = ", ".join(f"{k}=?" for k in kwargs)
        vals = list(kwargs.values()) + [user_id]
        async with aiosqlite.connect(self.path) as db:
            await db.execute(f"UPDATE users SET {cols} WHERE user_id=?", vals)
            await db.commit()

    async def change_balance(self, user_id: int, delta: float):
        async with aiosqlite.connect(self.path) as db:
            if delta < 0:
                cur = await db.execute(
                    "UPDATE users SET balance = balance + ? WHERE user_id=? AND balance >= ?",
                    (delta, user_id, abs(delta)),
                )
                await db.commit()
                return cur.rowcount > 0
            await db.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (delta, user_id))
            await db.commit()
            return True

    async def gen_unique_order_num(self) -> str:
        async with aiosqlite.connect(self.path) as db:
            while True:
                num = f"#{random.randint(1000, 9999)}"
                c1 = await db.execute("SELECT 1 FROM orders WHERE order_num=?", (num,))
                c2 = await db.execute("SELECT 1 FROM child_orders WHERE order_num=?", (num,))
                if not await c1.fetchone() and not await c2.fetchone():
                    return num

    async def is_receipt_used(self, unique_id: str) -> bool:
        if not unique_id:
            return False
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("SELECT 1 FROM used_receipts WHERE unique_id=?", (unique_id,))
            return (await cur.fetchone()) is not None

    async def mark_receipt_used(self, unique_id: str, user_id: int):
        if not unique_id:
            return
        async with aiosqlite.connect(self.path) as db:
            await db.execute(
                "INSERT OR IGNORE INTO used_receipts (unique_id, user_id, created_at) VALUES (?, ?, ?)",
                (unique_id, user_id, datetime.now().isoformat()),
            )
            await db.commit()

    async def get_buttons(self, parent: str = "main", only_active: bool = True):
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            q = "SELECT * FROM buttons WHERE parent=?" + (" AND is_active=1" if only_active else "") + " ORDER BY row_num ASC, pos_num ASC, id ASC"
            cur = await db.execute(q, (parent,))
            return [dict(r) for r in await cur.fetchall()]

    async def get_section(self, sec_key: str):
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute("SELECT * FROM sections WHERE sec_key=?", (sec_key,))
            row = await cur.fetchone()
            return dict(row) if row else {"sec_key": sec_key, "photo_id": "", "caption_ru": "", "caption_tj": ""}

    async def fetchall(self, query: str, params: tuple = ()):
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(query, params)
            return [dict(r) for r in await cur.fetchall()]

    async def fetchone(self, query: str, params: tuple = ()):
        async with aiosqlite.connect(self.path) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(query, params)
            row = await cur.fetchone()
            return dict(row) if row else None

    async def claim_order(self, order_id: int, old: str, new: str) -> bool:
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute("UPDATE orders SET status=? WHERE id=? AND status=?", (new, order_id, old))
            await db.commit()
            return cur.rowcount > 0

    async def execute(self, query: str, params: tuple = ()):
        async with aiosqlite.connect(self.path) as db:
            cur = await db.execute(query, params)
            await db.commit()
            return cur.lastrowid

db = Database()

