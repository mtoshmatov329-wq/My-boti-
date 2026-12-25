"""Цвета всех кнопок бота, которые админ меняет в панели (кроме главного меню: оно в таблице buttons)."""

# (ключ, название в админке, начала callback_data). Префикс с ":" или "_" на конце означает «начинается с».
GROUPS = [
    ("back", "⬅️ Все кнопки «Назад»", ()),
    ("lang", "🌐 Выбор языка", ("setlang:",)),
    ("op_sub", "📢 Подписаться на канал", ()),
    ("op_check", "✅ Проверить подписку", ("check_op",)),
    ("games_list", "🎮 Список игр и услуг", ("game:",)),
    ("regions", "🌍 Регионы", ("reg:",)),
    ("edit_id", "✏️ Изменить ID", ()),
    ("products", "💎 Наборы (товары)", ("prod:",)),
    ("qty", "➖➕ Количество", ("qty:", "noop")),
    ("confirm", "✅ Да, всё верно", ("order:pay_methods",)),
    ("pay_balance", "💰 Оплата с баланса", ("pay:balance",)),
    ("pay_bank", "💳 Банки для оплаты", ("pay:bank:", "depbank:")),
    ("deposit", "💰 Пополнить баланс", ("dep:start",)),
    ("change_lang", "🌐 Сменить язык", ("dep:lang",)),
    ("faq", "❓ Частые вопросы", ("faq:",)),
    ("support_write", "✍️ Написать в поддержку", ("sup:write",)),
    ("share", "📤 Поделиться ссылкой", ()),
    ("order_ok", "✅ Подтвердить заказ", ("ord_ok:", "ord_ask:")),
    ("order_rej", "❌ Отменить заказ", ("ord_rej:",)),
    ("order_fwd", "🔄 Передать заказ", ("ord_fwd:",)),
    ("order_fake", "🚫 Фейк-чек", ("ord_fake:",)),
    ("order_pub", "📸 Опубликовать в отзывы", ("ord_pub:",)),
    ("tickets", "💬 Диалоги поддержки", ("tck:",)),
    ("admin_open", "⚙️ Кнопка «Админ-панель»", ("adm:main", "ca:main")),
    ("admin_menu", "🛠 Разделы админ-панели", ("adm:", "usr:", "mail:", "lnk:", "mod:")),
    ("admin_items", "🛠 Списки и настройки в админке", (
        "admg", "admr:", "admp", "admbnk", "bnk", "prm", "admcbot:", "cb_tog:", "cb_del:",
        "admbtn:", "btnedit:", "admsec:", "secedit:", "ud_",
    )),
    ("child_shop", "🤖 Дочерний бот: покупателю", ("c:",)),
    ("child_admin", "🤖 Дочерний бот: админка владельца", ("ca:", "cag:", "car:", "cap:", "cap_")),
]

# ключ -> цвет ("" = стандартный). Нет ключа — остаётся цвет, заданный в коде.
overrides: dict[str, str] = {}


# цвет одной конкретной кнопки: ключ из single_key -> цвет; важнее цвета группы
single: dict[str, str] = {}


def single_key(text: str, callback_data: str | None) -> str:
    data = callback_data or ""
    if data.startswith("depbank:"):  # банк один и тот же при оплате заказа и пополнении
        data = "pay:bank:" + data.split(":")[1]
    if data and text.startswith("⬅️"):
        data = "back|" + data
    return data


def group_of(text: str, callback_data: str | None, url: str | None, share: bool) -> str:
    if text.startswith("⬅️"):
        return "back"
    if share:
        return "share"
    if url:
        return "op_sub"
    data = callback_data or ""
    if data.startswith("prod:") and text.startswith("✏️"):
        return "edit_id"
    # admin_open стоит раньше общих префиксов "adm:" и "ca:"
    for key, _, prefixes in GROUPS:
        for p in prefixes:
            if data == p or (p.endswith((":", "_")) or p in ("admg", "admp", "admbnk", "bnk", "prm")) and data.startswith(p):
                return key
    return ""
