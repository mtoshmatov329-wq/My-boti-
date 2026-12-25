import asyncio
import html
import logging
import os
from datetime import datetime, timedelta
from typing import Dict

from aiogram import Bot, Dispatcher, F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import button_styles
import backup
import donatix
from db import db

# Токен лежит в файле bot_token.txt рядом с кодом (не загружайте его в GitHub).
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
_token_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot_token.txt")
if not BOT_TOKEN and os.path.exists(_token_file):
    with open(_token_file, encoding="utf-8-sig") as f:
        BOT_TOKEN = f.read().strip()
if not BOT_TOKEN:
    raise SystemExit("Нет токена: создайте файл bot_token.txt и впишите в него токен из @BotFather")
ADMIN_ID = 9199278915
BOT_TITLE = "FOTEHX"

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)

child_bots_pool: Dict[int, Bot] = {}
child_tasks: Dict[int, asyncio.Task] = {}

def mk_btn(text: str, callback_data: str | None = None, url: str | None = None, style: str = "", switch_inline_query: str | None = None) -> InlineKeyboardButton:
    kwargs = {"text": text}
    if url:
        kwargs["url"] = url
    elif callback_data:
        kwargs["callback_data"] = callback_data
    elif switch_inline_query is not None:
        kwargs["switch_inline_query"] = switch_inline_query
    group = button_styles.group_of(text, callback_data, url, switch_inline_query is not None)
    style = button_styles.overrides.get(group, style)
    style = button_styles.single.get(button_styles.single_key(text, callback_data), style)
    if style in ("primary", "success", "danger"):
        kwargs["style"] = style
    try:
        return InlineKeyboardButton(**kwargs)
    except Exception:
        kwargs.pop("style", None)
        return InlineKeyboardButton(**kwargs)

class UserStates(StatesGroup):
    enter_player_id = State()
    wait_receipt = State()
    enter_promo = State()
    deposit_amount = State()
    deposit_receipt = State()
    support_msg = State()
    create_bot_token = State()

class AdminStates(StatesGroup):
    broadcast_all = State()
    dm_user_target = State()
    dm_user_text = State()
    edit_btn_name_ru = State()
    edit_btn_name_tj = State()
    edit_sec_photo = State()
    edit_sec_text_ru = State()
    edit_sec_text_tj = State()
    add_game_ru = State()
    add_game_tj = State()
    add_region_ru = State()
    add_region_tj = State()
    add_prod_ru = State()
    add_prod_tj = State()
    add_prod_price = State()
    edit_prod_price = State()
    mass_price_pct = State()
    add_bank_name = State()
    add_bank_details = State()
    add_bank_holder = State()
    edit_bank_details = State()
    add_promo_code = State()
    add_promo_val = State()
    add_promo_uses = State()
    user_search = State()
    user_bal_delta = State()
    set_op_channel = State()
    set_ref_bonus = State()
    set_min_dep = State()
    set_dx_low = State()
    set_dx_key = State()
    set_sleep_time = State()
    set_link_val = State()
    ban_game_id = State()
    find_order = State()
    reply_ticket = State()

class ChildAdminStates(StatesGroup):
    edit_price = State()
    edit_name = State()
    edit_bank = State()
    edit_sup = State()
    edit_welcome = State()
    mass_markup = State()
    broadcast = State()

class ChildUserStates(StatesGroup):
    enter_id = State()
    wait_receipt = State()
TEXTS = {
    "ru": {
        "welcome": f"✨ <b>Добро пожаловать в {BOT_TITLE}!</b>\n<blockquote>Быстрое и безопасное пополнение игровых валют и сервисов Telegram.</blockquote>\nВыберите нужный раздел в меню ниже:",
        "back": "⬅️ Назад",
        "choose_game": "🎮 <b>Каталог игр</b>\nВыберите нужную игру:",
        "choose_tg": "⭐ <b>Сервисы Telegram</b>\nВыберите услугу:",
        "choose_region": "🌍 <b>Выбор региона</b>\nУкажите регион вашего аккаунта:",
        "choose_prod": "💎 <b>Выбор набора</b>\nНажмите на подходящий пакет:",
        "ask_digits": "🔢 Введите ваш игровой <b>ID</b> (только цифры):",
        "ask_id_nick": "🆔 Отправьте ID и ник через пробел, например: <code>12345678 MyNick</code>",
        "err_digits": "❌ Ошибка! Игровой ID должен состоять только из цифр. Попробуйте ещё раз:",
        "ask_mlbb": "🔢 Введите <b>User ID</b> и <b>Zone ID</b> через пробел (например: <code>12345678 1234</code>):",
        "err_mlbb": "❌ Введите два числа через пробел (User ID и Zone ID):",
        "ask_user": "👤 Введите ваш <b>@username</b> в Telegram (начинается с @):",
        "err_user": "❌ Неверный формат! Введите корректный @username (например: @durov):",
        "banned_id": "🚫 Этот игровой ID находится в чёрном списке магазина!",
        "check_order": "📋 <b>Проверьте данные заказа</b>\n<blockquote>🎮 Игра: <b>{game}</b>{reg}\n💎 Товар: <b>{prod}</b>\n🆔 Данные: <code>{pid}</code>\n📦 Количество: <b>{qty} шт.</b>\n💰 Итого к оплате: <b>{total} {cur}</b></blockquote>",
        "btn_confirm": "✅ Да, всё верно",
        "btn_edit_id": "✏️ Изменить ID",
        "choose_pay": "💳 <b>Оплата заказа</b>\nСумма к оплате: <b>{total} {cur}</b>\nВыберите удобный способ:",
        "pay_bal_ok": "💰 Оплатить с баланса ({bal} {cur})",
        "pay_bal_low": "💰 Баланс: {bal} {cur} (не хватает {need} {cur})",
        "send_receipt": "🏦 Банк: <b>{bank}</b>\n💳 Реквизиты: <code>{details}</code>\n👤 Получатель: <b>{holder}</b>\n\n\n📸 Переведите точную сумму <b>{total} {cur}</b> и отправьте фото или PDF-чек об оплате:",
        "bad_file": "⚠️ В целях безопасности принимаются только фото или PDF-чеки об оплате!",
        "dup_receipt": "🚫 Этот чек уже использовался! Попытка обмана: {s}/3. При 3 попытках аккаунт будет заблокирован.",
        "auto_banned": "🚫 Ваш аккаунт заблокирован за многократную отправку недействительных чеков.",
        "order_sent": "✅ <b>Чек принят!</b>\nНомер вашего заказа: <b>{num}</b>\n⏳ Ожидайте подтверждения администратором.",
        "order_paid_bal": "✅ <b>Оплачено с баланса!</b>\nНомер заказа: <b>{num}</b>\n⏳ Заказ передан в обработку.",
        "sleep_warn": "🌙 <b>Ночной режим ({s} – {e}):</b> заказ будет выполнен утром.\n\n",
        "op_need": "📢 Для доступа к магазину подпишитесь на наш канал и нажмите «Проверить подписку»:",
        "op_btn": "📢 Подписаться на канал",
        "op_check": "✅ Проверить подписку",
        "op_fail": "❌ Вы ещё не подписались на канал!",
        "maint": f"🔴 В магазине <b>{BOT_TITLE}</b> идут технические работы. Скоро откроемся!",
        "banned": "🚫 Вы заблокированы в боте.",
        "support_ask": "🆘 Опишите вашу проблему (можно отправить текст, фото или голосовое сообщение; файлы запрещены):",
        "support_no_file": "⚠️ Отправка файлов запрещена. Напишите текстом, отправьте фото или голосовое:",
        "support_sent": "✅ Ваше обращение передано в поддержку! Ответ придёт прямо в этот чат.",
        "promo_ask": "🎟 Введите промокод:",
        "create_bot_info": f"🤖 <b>Создание собственного магазина на базе {BOT_TITLE}</b>\n<blockquote>1. Откройте @BotFather и отправьте <code>/newbot</code>\n2. Придумайте имя и юзернейм для бота\n3. Скопируйте API-токен и отправьте его сюда</blockquote>\nВы будете ставить свои цены и принимать оплату на свои карты, а заказы будут выполняться с вашего баланса в {BOT_TITLE}.",
    },
    "tj": {
        "welcome": f"✨ <b>Хуш омадед ба {BOT_TITLE}!</b>\n<blockquote>Пуркунии зуд ва бехатари асъори бозиҳо ва хизматрасониҳои Telegram.</blockquote>\nБахши лозимиро дар менюи поён интихоб кунед:",
        "back": "⬅️ Ба қафо",
        "choose_game": "🎮 <b>Феҳристи бозиҳо</b>\nБозии лозимиро интихоб кунед:",
        "choose_tg": "⭐ <b>Хизматрасониҳои Telegram</b>\nХизматрасониро интихоб кунед:",
        "choose_region": "🌍 <b>Интихоби минтақа</b>\nМинтақаи аккаунти худро интихоб кунед:",
        "choose_prod": "💎 <b>Интихоби маҷмӯа</b>\nБастаи лозимиро пахш кунед:",
        "ask_digits": "🔢 <b>ID</b>-и бозии худро ворид кунед (танҳо рақамҳо):",
        "ask_id_nick": "🆔 ID ва никро бо фосила фиристед, масалан: <code>12345678 MyNick</code>",
        "err_digits": "❌ Хато! ID-и бозӣ бояд танҳо аз рақамҳо иборат бошад. Аз нав кӯшиш кунед:",
        "ask_mlbb": "🔢 <b>User ID</b> ва <b>Zone ID</b>-ро бо фосила ворид кунед (масалан: <code>12345678 1234</code>):",
        "err_mlbb": "❌ Ду рақамро бо фосила ворид кунед (User ID ва Zone ID):",
        "ask_user": "👤 <b>@username</b>-и худро дар Telegram ворид кунед (бо @ оғоз мешавад):",
        "err_user": "❌ Формати нодуруст! @username-и дурустро ворид кунед:",
        "banned_id": "🚫 Ин ID-и бозӣ дар рӯйхати сиёҳи мағоза қарор дорад!",
        "check_order": "📋 <b>Маълумоти фармоишро санҷед</b>\n<blockquote>🎮 Бозӣ: <b>{game}</b>{reg}\n💎 Мол: <b>{prod}</b>\n🆔 Маълумот: <code>{pid}</code>\n📦 Миқдор: <b>{qty} дона</b>\n💰 Ҳамагӣ: <b>{total} {cur}</b></blockquote>",
        "btn_confirm": "✅ Бале, ҳамааш дуруст",
        "btn_edit_id": "✏️ Иваз кардани ID",
        "choose_pay": "💳 <b>Пардохти фармоиш</b>\nМаблағи пардохт: <b>{total} {cur}</b>\nУсули қулайро интихоб кунед:",
        "pay_bal_ok": "💰 Пардохт аз тавозун ({bal} {cur})",
        "pay_bal_low": "💰 Тавозун: {bal} {cur} ({need} {cur} намерасад)",
        "send_receipt": "🏦 Бонк: <b>{bank}</b>\n💳 Реквизитҳо: <code>{details}</code>\n👤 Гиранда: <b>{holder}</b>\n\n\n📸 Маблағи дақиқи <b>{total} {cur}</b>-ро гузаронед ва акс ё PDF-чеки пардохтро фиристед:",
        "bad_file": "⚠️ Бо мақсади амният танҳо акс ё PDF-чеки пардохт қабул карда мешавад!",
        "dup_receipt": "🚫 Ин чек аллакай истифода шудааст! Кӯшиши фиреб: {s}/3. Пас аз 3 кӯшиш аккаунт баста мешавад.",
        "auto_banned": "🚫 Аккаунти шумо барои фиристодани чекҳои қалбакӣ баста шуд.",
        "order_sent": "✅ <b>Чек қабул шуд!</b>\nРақами фармоиши шумо: <b>{num}</b>\n⏳ Тасдиқи администраторро интизор шавед.",
        "order_paid_bal": "✅ <b>Аз тавозун пардохт шуд!</b>\nРақами фармоиш: <b>{num}</b>\n⏳ Фармоиш ба коркард фиристода шуд.",
        "sleep_warn": "🌙 <b>Реҷаи шабона ({s} – {e}):</b> фармоиш субҳ иҷро мешавад.\n\n",
        "op_need": "📢 Барои истифодаи мағоза ба канали мо обуна шавед ва «Санҷиши обуна»-ро пахш кунед:",
        "op_btn": "📢 Обуна шудан ба канал",
        "op_check": "✅ Санҷиши обуна",
        "op_fail": "❌ Шумо ҳанӯз ба канал обуна нашудаед!",
        "maint": f"🔴 Дар мағозаи <b>{BOT_TITLE}</b> корҳои техникӣ рафта истодаанд. Ба наздикӣ кушода мешавем!",
        "banned": "🚫 Шумо дар бот баста шудаед.",
        "support_ask": "🆘 Мушкилии худро нависед (матн, акс ё паёми овозӣ фиристодан мумкин аст; файлҳо манъанд):",
        "support_no_file": "⚠️ Фиристодани файлҳо манъ аст. Матн, акс ё паёми овозӣ фиристед:",
        "support_sent": "✅ Муроҷиати шумо ба дастгирӣ фиристода шуд! Ҷавоб ба ҳамин чат меояд.",
        "promo_ask": "🎟 Промокодро ворид кунед:",
        "create_bot_info": f"🤖 <b>Сохтани мағозаи худ дар заминаи {BOT_TITLE}</b>\n<blockquote>1. Ба @BotFather гузаред ва <code>/newbot</code>-ро фиристед\n2. Ном ва юзернейм барои бот фикр кунед\n3. API-токенро нусхабардорӣ карда ба ин ҷо фиристед</blockquote>\nШумо нархҳои худро мегузоред ва пардохтро ба кортҳои худ қабул мекунед, фармоишҳо бошанд аз тавозуни шумо дар {BOT_TITLE} иҷро мешаванд.",
    },
}
def t(lang: str, key: str, **kwargs) -> str:
    l = lang if lang in ("ru", "tj") else "ru"
    txt = TEXTS[l].get(key, TEXTS["ru"].get(key, key))
    return txt.format(**kwargs) if kwargs else txt

async def is_admin_or_mod(user_id: int) -> str:
    if user_id == ADMIN_ID:
        return "admin"
    u = await db.get_user(user_id)
    if u and u.get("role") == "mod":
        return "mod"
    return ""

MOD_CALLBACKS = ("adm:main", "adm:stats", "adm:tickets", "adm:find_ord", "tck:", "ord_")
ADMIN_CALLBACKS = (
    "adm:", "usr:", "ud_", "lnk:", "mod:", "admcbot:", "cb_tog:", "cb_del:", "admbtn:", "btnedit:",
    "btncol:", "paint:", "admsec:", "secedit:", "admg", "admr:", "admp", "admbnk", "bnk", "prm", "mail:",
)

@router.callback_query.outer_middleware()
async def guard_admin_callbacks(handler, call: CallbackQuery, data: dict):
    cd = call.data or ""
    if cd.startswith(MOD_CALLBACKS):
        allowed = bool(await is_admin_or_mod(call.from_user.id))
    elif cd.startswith(ADMIN_CALLBACKS):
        allowed = call.from_user.id == ADMIN_ID
    else:
        allowed = True
    if not allowed:
        await call.answer("⛔️ Нет доступа", show_alert=True)
        return None
    return await handler(call, data)

painting: dict[int, CallbackQuery | None] = {}  # админ в режиме покраски -> последняя нажатая кнопка

async def set_single_color(key: str, col: str):
    value = "" if col == "none" else col
    if key.startswith("menu:"):  # главное меню хранит цвет в своей таблице
        await db.execute("UPDATE buttons SET color=? WHERE btn_key=?", (value, key.split(":", 1)[1]))
        return
    await db.set_setting(f"btnone:{key}", value)
    button_styles.single[key] = value

@router.callback_query.outer_middleware()
async def paint_mode(handler, call: CallbackQuery, data: dict):
    uid = call.from_user.id
    cd = call.data or ""
    if uid != ADMIN_ID or uid not in painting or cd.startswith("paint:") or data.get("paint_pass"):
        return await handler(call, data)
    painting[uid] = call
    markup = call.message.reply_markup
    text = next((b.text for row in (markup.inline_keyboard if markup else []) for b in row if b.callback_data == cd), cd)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="🟦 Синий", callback_data="paint:set:primary", style="primary"), mk_btn(text="🟩 Зелёный", callback_data="paint:set:success", style="success")],
            [mk_btn(text="🟥 Красный", callback_data="paint:set:danger", style="danger"), mk_btn(text="⬜️ Стандартный", callback_data="paint:set:none")],
            [mk_btn(text="➡️ Открыть эту кнопку", callback_data="paint:open")],
            [mk_btn(text="⏹ Выйти из покраски", callback_data="paint:off")],
        ]
    )
    await call.answer()
    await bot.send_message(uid, f"🎨 Кнопка «{html.escape(text)}». Выберите цвет:", reply_markup=kb)

@router.callback_query(F.data.startswith("paint:"))
async def cb_paint(call: CallbackQuery, state: FSMContext):
    uid = call.from_user.id
    if uid != ADMIN_ID:
        return
    act = call.data.split(":")[1]
    if act == "on":
        painting[uid] = None
        await call.answer("Режим покраски включён. Нажмите любую кнопку бота, и я спрошу цвет. Выход: /start", show_alert=True)
        return
    target = painting.get(uid)
    if act == "off":
        painting.pop(uid, None)
        await call.message.delete()
        await call.answer("Покраска выключена")
        return
    if target is None:
        await call.answer("Сначала нажмите кнопку, которую хотите покрасить", show_alert=True)
        return
    if act == "set":
        text = next((b.text for row in target.message.reply_markup.inline_keyboard for b in row if b.callback_data == target.data), "") if target.message.reply_markup else ""
        await set_single_color(button_styles.single_key(text, target.data), call.data.split(":")[2])
        await call.answer("✅ Сохранено. Цвет виден при следующем открытии раздела.", show_alert=True)
        return
    await call.message.delete()
    await dp.feed_update(bot, Update(update_id=0, callback_query=target), paint_pass=True)

async def check_op(user_id: int) -> bool:
    if user_id == ADMIN_ID:
        return True
    if await db.get_setting("op_enabled", "0") != "1":
        return True
    ch = await db.get_setting("op_channel", "")
    if not ch:
        return True
    try:
        member = await bot.get_chat_member(chat_id=ch, user_id=user_id)
        return member.status in ("member", "administrator", "creator")
    except Exception:
        return True

async def show_screen(
    target: Message | CallbackQuery,
    text: str,
    kb: InlineKeyboardMarkup | None = None,
    sec_key: str = "",
    lang: str = "ru",
):
    msg = target.message if isinstance(target, CallbackQuery) else target
    chat_id = msg.chat.id
    if isinstance(target, CallbackQuery):
        try:
            await target.answer()
        except Exception:
            pass
    try:
        await msg.delete()
    except Exception:
        pass

    photo_id = ""
    if sec_key:
        sec = await db.get_section(sec_key)
        photo_id = sec.get("photo_id", "")
        custom_cap = sec.get(f"caption_{lang}", "")
        if custom_cap:
            text = f"{custom_cap}\n\n{text}" if text else custom_cap

    if photo_id:
        try:
            await bot.send_photo(chat_id=chat_id, photo=photo_id, caption=text, reply_markup=kb, parse_mode=ParseMode.HTML)
            return
        except Exception:
            pass
    await bot.send_message(chat_id=chat_id, text=text, reply_markup=kb, parse_mode=ParseMode.HTML, disable_web_page_preview=True)

async def build_main_kb(user_id: int, lang: str) -> InlineKeyboardMarkup:
    btns = await db.get_buttons("main", only_active=True)
    rows_map: Dict[int, list] = {}
    rev_link = await db.get_setting("reviews_channel", "")
    rules_link = await db.get_setting("rules_link", "")

    for b in btns:
        r = b["row_num"]
        rows_map.setdefault(r, [])
        label = b["name_tj"] if lang == "tj" else b["name_ru"]
        style = b["color"] if b["color"] in ("primary", "success", "danger") else ""
        key = b["btn_key"]
        url = b["url"]
        if key == "reviews" and rev_link.startswith("http"):
            url = rev_link
        elif key == "rules" and rules_link.startswith("http"):
            url = rules_link

        if url and url.startswith("http") and key not in ("support",):
            rows_map[r].append(mk_btn(text=label, url=url, style=style))
        else:
            rows_map[r].append(mk_btn(text=label, callback_data=f"menu:{key}", style=style))

    keyboard = [rows_map[r] for r in sorted(rows_map.keys())]
    if await is_admin_or_mod(user_id):
        keyboard.append([mk_btn(text="⚙️ Админ-панель", callback_data="adm:main", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def back_kb(to: str, lang: str = "ru") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text=t(lang, "back"), callback_data=to)]])

async def is_sleep_mode() -> tuple[bool, str, str]:
    en = await db.get_setting("sleep_enabled", "0")
    s = await db.get_setting("sleep_start", "01:00")
    e = await db.get_setting("sleep_end", "08:00")
    if en != "1":
        return False, s, e
    now = datetime.now().strftime("%H:%M")
    active = (s <= now <= e) if s <= e else (now >= s or now <= e)
    return active, s, e

async def pre_check(event: Message | CallbackQuery) -> tuple[bool, dict | None]:
    uid = event.from_user.id
    user = await db.get_user(uid)
    if not user:
        await db.register_user(uid, event.from_user.username, event.from_user.full_name)
        user = await db.get_user(uid)
    if user["is_banned"] and uid != ADMIN_ID:
        if isinstance(event, CallbackQuery):
            await event.answer(t(user["lang"], "banned"), show_alert=True)
        else:
            await event.answer(t(user["lang"], "banned"))
        return False, user
    if await db.get_setting("bot_enabled", "1") != "1" and not await is_admin_or_mod(uid):
        if isinstance(event, CallbackQuery):
            await event.answer(t(user["lang"], "maint"), show_alert=True)
        else:
            await event.answer(t(user["lang"], "maint"), parse_mode=ParseMode.HTML)
        return False, user
    return True, user
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    uid = message.from_user.id
    painting.pop(uid, None)
    args = message.text.split()
    ref_id = int(args[1]) if (len(args) > 1 and args[1].isdigit()) else 0

    existing = await db.get_user(uid)
    if existing:
        if ref_id and ref_id != uid:
            l = existing["lang"] or "ru"
            msg_txt = (
                "⚠️ Вы уже запускали бота ранее, поэтому реферальный бонус недоступен."
                if l == "ru"
                else "⚠️ Шумо аллакай ботро қаблан оғоз кардаед, бинобар ин бонуси рефералӣ дастнорас аст."
            )
            await message.answer(msg_txt)
        await db.register_user(uid, message.from_user.username, message.from_user.full_name)
        if not existing["lang"]:
            await ask_language(message)
            return
        if not await check_op(uid):
            await send_op_prompt(message, existing["lang"])
            return
        kb = await build_main_kb(uid, existing["lang"])
        await show_screen(message, t(existing["lang"], "welcome"), kb, "main", existing["lang"])
        return

    await db.register_user(uid, message.from_user.username, message.from_user.full_name, ref_id)
    if await db.get_setting("notify_new_user", "1") == "1" and uid != ADMIN_ID:
        try:
            await bot.send_message(
                ADMIN_ID,
                f"👤 Новый пользователь в <b>{BOT_TITLE}</b>:\nИмя: {message.from_user.full_name}\nЮзер: @{message.from_user.username or 'нет'}\nID: <code>{uid}</code>",
                parse_mode=ParseMode.HTML,
            )
        except Exception:
            pass
    await ask_language(message)

async def ask_language(target: Message | CallbackQuery):
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                mk_btn(text="🇷🇺 Русский", callback_data="setlang:ru", style="primary"),
                mk_btn(text="🇹🇯 Тоҷикӣ", callback_data="setlang:tj", style="primary"),
            ]
        ]
    )
    await show_screen(target, "🌐 <b>Выберите язык / Забонро интихоб кунед:</b>", kb)

async def send_op_prompt(target: Message | CallbackQuery, lang: str):
    ch = await db.get_setting("op_channel", "")
    url = ch if ch.startswith("http") else f"https://t.me/{ch.lstrip('@')}"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text=t(lang, "op_btn"), url=url, style="primary")],
            [mk_btn(text=t(lang, "op_check"), callback_data="check_op", style="success")],
        ]
    )
    await show_screen(target, t(lang, "op_need"), kb)

async def process_referral_reward(user: dict):
    if user["referrer_id"] and not user["ref_paid"]:
        ref_on = await db.get_setting("ref_enabled", "1")
        bonus = float(await db.get_setting("ref_bonus", "3.0"))
        cur = await db.get_setting("currency", "₽")
        await db.update_user(user["user_id"], ref_paid=1)
        if ref_on == "1" and bonus > 0:
            await db.change_balance(user["referrer_id"], bonus)
            await db.execute(
                "UPDATE users SET ref_earned = ref_earned + ? WHERE user_id=?",
                (bonus, user["referrer_id"]),
            )
            try:
                await bot.send_message(
                    user["referrer_id"],
                    f"🎉 По вашей ссылке зарегистрировался новый друг!\nВам начислено <b>+{bonus} {cur}</b> на баланс.",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass

@router.callback_query(F.data.startswith("setlang:"))
async def cb_set_lang(call: CallbackQuery):
    lang = call.data.split(":")[1]
    uid = call.from_user.id
    await db.update_user(uid, lang=lang)
    user = await db.get_user(uid)
    if not await check_op(uid):
        await send_op_prompt(call, lang)
        return
    await process_referral_reward(user)
    kb = await build_main_kb(uid, lang)
    await show_screen(call, t(lang, "welcome"), kb, "main", lang)

@router.callback_query(F.data == "check_op")
async def cb_check_op(call: CallbackQuery):
    uid = call.from_user.id
    user = await db.get_user(uid)
    lang = user["lang"] if user and user["lang"] else "ru"
    if not await check_op(uid):
        await call.answer(t(lang, "op_fail"), show_alert=True)
        return
    await process_referral_reward(user)
    kb = await build_main_kb(uid, lang)
    await show_screen(call, t(lang, "welcome"), kb, "main", lang)

@router.callback_query(F.data == "go:main")
async def cb_go_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    if not await check_op(call.from_user.id):
        await send_op_prompt(call, lang)
        return
    kb = await build_main_kb(call.from_user.id, lang)
    await show_screen(call, t(lang, "welcome"), kb, "main", lang)

@router.callback_query(F.data == "menu:games")
async def cb_menu_games(call: CallbackQuery, state: FSMContext):
    await state.clear()
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    games = await db.fetchall("SELECT * FROM games WHERE category='game' AND is_active=1")
    rows = []
    for g in games:
        gname = g["name_tj"] if lang == "tj" else g["name_ru"]
        rows.append([mk_btn(text=gname, callback_data=f"game:{g['id']}", style="primary")])
    rows.append([mk_btn(text=t(lang, "back"), callback_data="go:main")])
    await show_screen(call, t(lang, "choose_game"), InlineKeyboardMarkup(inline_keyboard=rows), "games", lang)

@router.callback_query(F.data == "menu:tg_services")
async def cb_menu_tg(call: CallbackQuery, state: FSMContext):
    await state.clear()
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    games = await db.fetchall("SELECT * FROM games WHERE category='tg' AND is_active=1")
    rows = []
    for g in games:
        gname = g["name_tj"] if lang == "tj" else g["name_ru"]
        rows.append([mk_btn(text=gname, callback_data=f"game:{g['id']}", style="primary")])
    rows.append([mk_btn(text=t(lang, "back"), callback_data="go:main")])
    await show_screen(call, t(lang, "choose_tg"), InlineKeyboardMarkup(inline_keyboard=rows), "tg_services", lang)

@router.callback_query(F.data.startswith("game:"))
async def cb_select_game(call: CallbackQuery):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    gid = int(call.data.split(":")[1])
    game = await db.fetchone("SELECT * FROM games WHERE id=?", (gid,))
    if not game:
        return
    back_target = "menu:tg_services" if game["category"] == "tg" else "menu:games"
    if game["has_regions"]:
        regs = await db.fetchall("SELECT * FROM regions WHERE game_id=? AND is_active=1", (gid,))
        rows = [[mk_btn(text=(r["name_tj"] if lang == "tj" else r["name_ru"]), callback_data=f"reg:{gid}:{r['id']}", style="primary")] for r in regs]
        rows.append([mk_btn(text=t(lang, "back"), callback_data=back_target)])
        await show_screen(call, t(lang, "choose_region"), InlineKeyboardMarkup(inline_keyboard=rows), f"game_{gid}", lang)
    else:
        await show_products_list(call, gid, 0, lang, back_target)

@router.callback_query(F.data.startswith("reg:"))
async def cb_select_reg(call: CallbackQuery):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    _, gid, rid = call.data.split(":")
    await show_products_list(call, int(gid), int(rid), lang, f"game:{gid}")

async def show_products_list(call: CallbackQuery, gid: int, rid: int, lang: str, back_to: str):
    cur = await db.get_setting("currency", "₽")
    prods = await db.fetchall("SELECT * FROM products WHERE game_id=? AND region_id=? AND is_active=1", (gid, rid))
    rows = []
    for p in prods:
        pname = p["name_tj"] if lang == "tj" else p["name_ru"]
        rows.append([mk_btn(text=f"{pname} — {p['price']} {cur}", callback_data=f"prod:{p['id']}", style="primary")])
    rows.append([mk_btn(text=t(lang, "back"), callback_data=back_to)])
    await show_screen(call, t(lang, "choose_prod"), InlineKeyboardMarkup(inline_keyboard=rows), f"game_{gid}", lang)
@router.callback_query(F.data.startswith("prod:"))
async def cb_select_prod(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    pid = int(call.data.split(":")[1])
    prod = await db.fetchone("SELECT * FROM products WHERE id=?", (pid,))
    if not prod:
        return
    game = await db.fetchone("SELECT * FROM games WHERE id=?", (prod["game_id"],))
    reg_name = ""
    if prod["region_id"]:
        reg = await db.fetchone("SELECT * FROM regions WHERE id=?", (prod["region_id"],))
        if reg:
            reg_name = reg["name_tj"] if lang == "tj" else reg["name_ru"]

    await state.update_data(
        prod_id=pid,
        game_id=game["id"],
        game_name=game["name_tj"] if lang == "tj" else game["name_ru"],
        id_type=game["id_type"],
        reg_id=prod["region_id"],
        reg_name=reg_name,
        prod_name=prod["name_tj"] if lang == "tj" else prod["name_ru"],
        unit_price=prod["price"],
        qty=1,
    )
    await state.set_state(UserStates.enter_player_id)
    back_to = f"reg:{game['id']}:{prod['region_id']}" if prod["region_id"] else f"game:{game['id']}"
    prompt_key = {"mlbb": "ask_mlbb", "username": "ask_user", "id_nick": "ask_id_nick"}.get(game["id_type"], "ask_digits")
    await show_screen(call, t(lang, prompt_key), back_kb(back_to, lang))

@router.message(UserStates.enter_player_id)
async def msg_enter_player_id(message: Message, state: FSMContext):
    ok, user = await pre_check(message)
    if not ok:
        return
    lang = user["lang"] or "ru"
    data = await state.get_data()
    val = (message.text or "").strip()
    id_type = data.get("id_type", "digits")

    if id_type == "digits" and not val.isdigit():
        await message.answer(t(lang, "err_digits"))
        return
    elif id_type == "mlbb":
        parts = val.split()
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            await message.answer(t(lang, "err_mlbb"))
            return
    elif id_type == "id_nick":
        parts = val.split()
        if len(parts) < 2 or not parts[0].isdigit() or set(val) & set("<>&"):
            await message.answer(t(lang, "ask_id_nick"))
            return
    elif id_type == "username" and (not val.startswith("@") or len(val) < 4 or " " in val):
        await message.answer(t(lang, "err_user"))
        return

    if await db.fetchone("SELECT 1 FROM banned_game_ids WHERE player_id=?", (val,)):
        await message.answer(t(lang, "banned_id"))
        return

    player_name, not_found, other_region = await donatix.lookup_player(data["prod_id"], val)
    if other_region:
        kb = back_kb(f"game:{data['game_id']}", lang)
        await message.answer(wrong_region_text(data.get("reg_name", ""), other_region, lang), reply_markup=kb)
        return
    if not_found:
        await message.answer("❌ Игрок с таким ID не найден. Проверьте ID и отправьте ещё раз:" if lang == "ru" else "❌ Бозингар бо ин ID ёфт нашуд. ID-ро санҷед ва аз нав фиристед:")
        return

    await state.update_data(player_id=val, qty=1, player_name=player_name)
    await state.set_state(None)
    await render_order_confirm(message, state, user)

def wrong_region_text(selected: str, actual: str, lang: str) -> str:
    if lang == "tj":
        chosen = f" дар минтақаи {selected}" if selected else " дар минтақаи интихобшуда"
        return f"❌ Ин ID{chosen} нест. Ин аккаунти минтақаи {actual} аст. Минтақаи дурустро интихоб кунед ё ID-и дигар фиристед."
    chosen = f" в регионе {selected}" if selected else " в выбранном регионе"
    return f"❌ Этот ID не{chosen}. Это аккаунт региона {actual}. Выберите правильный регион или отправьте другой ID."

async def calc_order_total(user: dict, data: dict) -> float:
    base = float(data["unit_price"]) * int(data["qty"])
    promo = await db.fetchone("SELECT disc FROM promo_pending WHERE user_id=?", (user["user_id"],))
    promo_disc = float(promo["disc"]) if promo else 0.0
    if promo_disc > 0:
        base = base * (1 - promo_disc / 100.0)
    return round(max(1.0, base), 2)

async def render_order_confirm(target: Message | CallbackQuery, state: FSMContext, user: dict):
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    data = await state.get_data()
    qty = int(data.get("qty", 1))
    total = await calc_order_total(user, data)
    reg_str = f" ({data['reg_name']})" if data.get("reg_name") else ""
    txt = t(lang, "check_order", game=data["game_name"], reg=reg_str, prod=data["prod_name"], pid=data["player_id"], qty=qty, total=total, cur=cur)
    back_to = f"reg:{data['game_id']}:{data['reg_id']}" if data.get("reg_id") else f"game:{data['game_id']}"
    if data.get("player_name"):
        label = "Имя в игре" if lang == "ru" else "Ном дар бозӣ"
        txt = f"✅ {label}:\n<blockquote>👤 <b>{html.escape(data['player_name'])}</b></blockquote>\n{txt}"
    if data.get("reg_name"):
        reg = html.escape(data["reg_name"])
        txt += (f"\n\n⚠️ Выбран регион <b>{reg}</b>. Если ваш аккаунт из другого региона, нажмите «Назад» и выберите свой, иначе алмазы не придут." if lang == "ru"
                else f"\n\n⚠️ Минтақаи интихобшуда: <b>{reg}</b>. Агар аккаунти шумо аз минтақаи дигар бошад, «Бозгашт»-ро пахш карда, минтақаи худро интихоб кунед, вагарна алмосҳо намеоянд.")
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                mk_btn(text="➖", callback_data="qty:-1"),
                mk_btn(text=f"{qty} шт." if lang == "ru" else f"{qty} дона", callback_data="noop"),
                mk_btn(text="➕", callback_data="qty:1"),
            ],
            [mk_btn(text=t(lang, "btn_confirm"), callback_data="order:pay_methods", style="success")],
            [mk_btn(text=t(lang, "btn_edit_id"), callback_data=f"prod:{data['prod_id']}")],
            [mk_btn(text=t(lang, "back"), callback_data=back_to)],
        ]
    )
    await show_screen(target, txt, kb)

@router.callback_query(F.data == "noop")
async def cb_noop(call: CallbackQuery):
    await call.answer()

@router.callback_query(F.data.startswith("qty:"))
async def cb_change_qty(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    data = await state.get_data()
    if "prod_id" not in data:
        return
    delta = int(call.data.split(":")[1])
    await state.update_data(qty=max(1, min(99, int(data.get("qty", 1)) + delta)))
    await render_order_confirm(call, state, user)

@router.callback_query(F.data == "order:pay_methods")
async def cb_order_pay_methods(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    data = await state.get_data()
    total = await calc_order_total(user, data)

    rows = []
    if await db.get_setting("pay_balance", "1") == "1":
        bal = round(user["balance"], 2)
        if bal >= total:
            rows.append([mk_btn(text=t(lang, "pay_bal_ok", bal=bal, cur=cur), callback_data="pay:balance", style="success")])
        else:
            need = round(total - bal, 2)
            rows.append([mk_btn(text=t(lang, "pay_bal_low", bal=bal, need=need, cur=cur), callback_data="dep:start")])

    if await db.get_setting("pay_card", "1") == "1":
        banks = await db.fetchall("SELECT * FROM banks WHERE is_active=1")
        for b in banks:
            rows.append([mk_btn(text=f"💳 {b['name']}", callback_data=f"pay:bank:{b['id']}", style="primary")])
    rows.append([mk_btn(text=t(lang, "back"), callback_data="order:back_confirm")])

    sleep_on, s_st, s_en = await is_sleep_mode()
    prefix = t(lang, "sleep_warn", s=s_st, e=s_en) if sleep_on else ""
    await show_screen(call, prefix + t(lang, "choose_pay", total=total, cur=cur), InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data == "order:back_confirm")
async def cb_back_confirm(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if ok:
        await render_order_confirm(call, state, user)
@router.callback_query(F.data == "pay:balance")
async def cb_pay_balance(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    data = await state.get_data()
    total = await calc_order_total(user, data)
    if not await db.change_balance(user["user_id"], -total):
        await call.answer("❌ Недостаточно средств!" if lang == "ru" else "❌ Маблағ кофӣ нест!", show_alert=True)
        return

    num = await db.gen_unique_order_num()
    oid = await db.execute(
        """INSERT INTO orders (order_num, user_id, username, order_type, game_name, region_name,
        product_id, product_name, qty, player_id, amount, pay_method, status, created_at)
        VALUES (?, ?, ?, 'product', ?, ?, ?, ?, ?, ?, ?, 'balance', 'pending', ?)""",
        (num, user["user_id"], user["username"], data["game_name"], data.get("reg_name", ""), data["prod_id"], data["prod_name"], data["qty"], data["player_id"], total, datetime.now().isoformat()),
    )
    await db.execute("DELETE FROM promo_pending WHERE user_id=?", (user["user_id"],))
    await state.clear()
    await show_screen(call, t(lang, "order_paid_bal", num=num), back_kb("go:main", lang))
    await dispatch_balance_order(oid)

async def dispatch_balance_order(oid: int):
    """Оплата с баланса уже получена: привязанный товар уходит поставщику сразу, остальное — на подтверждение админу."""
    o = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not donatix.get_key() or not await donatix.get_mapping(o["product_id"]):
        await notify_admin_new_order(oid)
        return
    if not await db.claim_order(oid, "pending", "processing"):
        return
    cur = await db.get_setting("currency", "₽")
    reg = f" ({o['region_name']})" if o["region_name"] else ""
    uname = f"@{o['username']}" if o["username"] else "без юзернейма"
    try:
        await bot.send_message(
            ADMIN_ID,
            f"🤖 <b>Авто-заказ {o['order_num']}</b> (оплата с баланса)\n🎮 {o['game_name']}{reg}: <b>{o['product_name']}</b> ({o['qty']} шт.)\n"
            f"🆔 <code>{html.escape(o['player_id'])}</code>\n💰 {o['amount']} {cur}\n👤 {uname} (<code>{o['user_id']}</code>)",
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass
    await process_supplier_order(o, notify_wait=False)

@router.callback_query(F.data.startswith("pay:bank:"))
async def cb_pay_bank(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    bid = int(call.data.split(":")[2])
    bank = await db.fetchone("SELECT * FROM banks WHERE id=?", (bid,))
    if not bank:
        return
    data = await state.get_data()
    total = await calc_order_total(user, data)
    num = await db.gen_unique_order_num()
    oid = await db.execute(
        """INSERT INTO orders (order_num, user_id, username, order_type, game_name, region_name,
        product_id, product_name, qty, player_id, amount, bank_name, pay_method, status, created_at)
        VALUES (?, ?, ?, 'product', ?, ?, ?, ?, ?, ?, ?, ?, 'card', 'draft', ?)""",
        (num, user["user_id"], user["username"], data["game_name"], data.get("reg_name", ""), data["prod_id"], data["prod_name"], data["qty"], data["player_id"], total, bank["name"], datetime.now().isoformat()),
    )
    await state.update_data(draft_order_id=oid, order_num=num)
    await state.set_state(UserStates.wait_receipt)
    txt = t(lang, "send_receipt", bank=bank["name"], details=bank["details"], holder=bank["holder"], total=total, cur=cur)
    await show_screen(call, txt, back_kb("go:main", lang))

async def extract_safe_receipt(message: Message) -> tuple[str, str, int]:
    if message.photo:
        ph = message.photo[-1]
        if ph.width < 120 or ph.height < 120:
            return "", "", 0
        susp = 1 if (ph.width < 320 or ph.height < 420) else 0
        return ph.file_id, ph.file_unique_id, susp
    if message.document:
        fname = (message.document.file_name or "").lower()
        if fname.endswith((".pdf", ".jpg", ".jpeg", ".png")):
            return message.document.file_id, message.document.file_unique_id, 0
    return "", "", 0

@router.message(UserStates.wait_receipt)
async def msg_wait_receipt(message: Message, state: FSMContext):
    ok, user = await pre_check(message)
    if not ok:
        return
    lang = user["lang"] or "ru"
    fid, uid_file, is_susp = await extract_safe_receipt(message)
    if not fid:
        await message.answer(t(lang, "bad_file"))
        return

    if await db.is_receipt_used(uid_file):
        strikes = user["fake_strikes"] + 1
        await db.update_user(user["user_id"], fake_strikes=strikes)
        if strikes >= 3:
            await db.update_user(user["user_id"], is_banned=1)
            await state.clear()
            await message.answer(t(lang, "auto_banned"))
            try:
                await bot.send_message(ADMIN_ID, f"🚫 Пользователь @{user['username'] or 'без_юзера'} ({user['user_id']}) заблокирован за 3 повторных чека!", parse_mode=ParseMode.HTML)
            except Exception:
                pass
            return
        await message.answer(t(lang, "dup_receipt", s=strikes))
        return

    await db.mark_receipt_used(uid_file, user["user_id"])
    data = await state.get_data()
    oid = data["draft_order_id"]
    num = data["order_num"]
    await db.execute(
        "UPDATE orders SET receipt_file_id=?, receipt_unique_id=?, is_suspicious=?, status='pending' WHERE id=?",
        (fid, uid_file, is_susp, oid),
    )
    await db.execute(
        "DELETE FROM promo_pending WHERE user_id=? AND EXISTS (SELECT 1 FROM orders WHERE id=? AND order_type='product')",
        (user["user_id"], oid),
    )
    await state.clear()
    await message.answer(t(lang, "order_sent", num=num), reply_markup=back_kb("go:main", lang), parse_mode=ParseMode.HTML)
    await notify_admin_new_order(oid)

async def notify_admin_new_order(oid: int):
    o = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not o:
        return
    cur = await db.get_setting("currency", "₽")
    uname = f"@{o['username']}" if o["username"] else "без юзернейма"
    susp_tag = "\n⚠️ <b>ВНИМАНИЕ: Чек низкого качества / подозрительный!</b>" if o.get("is_suspicious") else ""
    if o["order_type"] == "deposit":
        cap = f"💰 <b>Пополнение баланса {o['order_num']}</b>\n💵 Сумма: <b>{o['amount']} {cur}</b>\n🏦 Банк: <b>{o['bank_name']}</b>\n👤 Пользователь: {uname} (<code>{o['user_id']}</code>){susp_tag}"
    else:
        reg = f" ({o['region_name']})" if o["region_name"] else ""
        pay_lbl = "💰 С баланса" if o["pay_method"] == "balance" else f"🏦 {o['bank_name']}"
        cap = f"🧾 <b>Новый заказ {o['order_num']}</b>\n🎮 Игра: <b>{o['game_name']}</b>{reg}\n💎 Товар: <b>{o['product_name']}</b> ({o['qty']} шт.)\n🆔 Данные: <code>{o['player_id']}</code>\n💰 Сумма: <b>{o['amount']} {cur}</b>\n💳 Оплата: <b>{pay_lbl}</b>\n👤 Покупатель: {uname} (<code>{o['user_id']}</code>){susp_tag}"

    conf_cb = f"ord_ask:{oid}" if o.get("is_suspicious") else f"ord_ok:{oid}"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="✅ Подтвердить", callback_data=conf_cb, style="success"), mk_btn(text="❌ Отменить", callback_data=f"ord_rej:{oid}", style="danger")],
            [mk_btn(text="🔄 Передать заказ", callback_data=f"ord_fwd:{oid}"), mk_btn(text="🚫 Фейк-чек (Бан)", callback_data=f"ord_fake:{oid}")],
        ]
    )
    try:
        if o["receipt_file_id"]:
            try:
                await bot.send_photo(ADMIN_ID, o["receipt_file_id"], caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)
            except Exception:
                await bot.send_document(ADMIN_ID, o["receipt_file_id"], caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)
        else:
            await bot.send_message(ADMIN_ID, cap, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass
@router.callback_query(F.data == "menu:profile")
async def cb_menu_profile(call: CallbackQuery, state: FSMContext):
    await state.clear()
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")

    if lang == "tj":
        txt = (
            f"👤 <b>Профили {BOT_TITLE}</b>\n"
            f"<blockquote>🆔 ID-и шумо: <code>{user['user_id']}</code>\n"
            f"💰 Тавозун: <b>{round(user['balance'], 2)} {cur}</b>\n"
            f"🛒 Ҳамагӣ харид: <b>{round(user['total_spent'], 2)} {cur}</b></blockquote>"
        )
        btn_dep = "💰 Пур кардани тавозун"
        btn_lng = "🌐 Иваз кардани забон"
    else:
        txt = (
            f"👤 <b>Профиль {BOT_TITLE}</b>\n"
            f"<blockquote>🆔 Ваш ID: <code>{user['user_id']}</code>\n"
            f"💰 Баланс: <b>{round(user['balance'], 2)} {cur}</b>\n"
            f"🛒 Куплено на сумму: <b>{round(user['total_spent'], 2)} {cur}</b></blockquote>"
        )
        btn_dep = "💰 Пополнить баланс"
        btn_lng = "🌐 Сменить язык"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text=btn_dep, callback_data="dep:start", style="success")],
            [mk_btn(text=btn_lng, callback_data="dep:lang")],
            [mk_btn(text=t(lang, "back"), callback_data="go:main")],
        ]
    )
    await show_screen(call, txt, kb, "profile", lang)

@router.callback_query(F.data == "dep:lang")
async def cb_dep_lang(call: CallbackQuery):
    await ask_language(call)

@router.callback_query(F.data == "dep:start")
async def cb_dep_start(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    min_d = await db.get_setting("min_deposit", "50.0")
    await state.set_state(UserStates.deposit_amount)
    msg = (
        f"💵 Введите сумму пополнения (минимум <b>{min_d} {cur}</b>):"
        if lang == "ru"
        else f"💵 Маблағи пур карданро ворид кунед (ҳадди ақал <b>{min_d} {cur}</b>):"
    )
    await show_screen(call, msg, back_kb("menu:profile", lang))

@router.message(UserStates.deposit_amount)
async def msg_dep_amount(message: Message, state: FSMContext):
    ok, user = await pre_check(message)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    min_d = float(await db.get_setting("min_deposit", "50.0"))
    try:
        amt = round(float((message.text or "").replace(",", ".")), 2)
    except ValueError:
        await message.answer("❌ Введите корректное число!" if lang == "ru" else "❌ Рақами дурустро ворид кунед!")
        return
    if amt < min_d:
        await message.answer(
            f"❌ Минимальная сумма: {min_d} {cur}" if lang == "ru" else f"❌ Маблағи ҳадди ақал: {min_d} {cur}"
        )
        return

    banks = await db.fetchall("SELECT * FROM banks WHERE is_active=1")
    if not banks:
        await message.answer("⚠️ Реквизиты временно недоступны." if lang == "ru" else "⚠️ Реквизитҳо муваққатан дастнорасанд.")
        await state.clear()
        return
    await state.update_data(dep_amount=amt)
    await state.set_state(None)
    rows = [[mk_btn(text=f"💳 {b['name']}", callback_data=f"depbank:{b['id']}", style="primary")] for b in banks]
    rows.append([mk_btn(text=t(lang, "back"), callback_data="menu:profile")])
    ask_b = (
        f"🏦 Выберите банк для пополнения на <b>{amt} {cur}</b>:"
        if lang == "ru"
        else f"🏦 Бонкро барои пур кардани <b>{amt} {cur}</b> интихоб кунед:"
    )
    await message.answer(ask_b, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode=ParseMode.HTML)

@router.callback_query(F.data.startswith("depbank:"))
async def cb_dep_bank(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    bid = int(call.data.split(":")[1])
    bank = await db.fetchone("SELECT * FROM banks WHERE id=?", (bid,))
    data = await state.get_data()
    amt = data.get("dep_amount", 0)
    if not bank or not amt:
        return
    num = await db.gen_unique_order_num()
    oid = await db.execute(
        """INSERT INTO orders (order_num, user_id, username, order_type, game_name, product_name,
        qty, amount, bank_name, pay_method, status, created_at)
        VALUES (?, ?, ?, 'deposit', 'Баланс', 'Пополнение баланса', 1, ?, ?, 'card', 'draft', ?)""",
        (num, user["user_id"], user["username"], amt, bank["name"], datetime.now().isoformat()),
    )
    await state.update_data(draft_order_id=oid, order_num=num)
    await state.set_state(UserStates.deposit_receipt)
    txt = t(lang, "send_receipt", bank=bank["name"], details=bank["details"], holder=bank["holder"], total=amt, cur=cur)
    await show_screen(call, txt, back_kb("menu:profile", lang))

@router.message(UserStates.deposit_receipt)
async def msg_dep_receipt(message: Message, state: FSMContext):
    await msg_wait_receipt(message, state)
@router.callback_query(F.data == "menu:orders")
async def cb_menu_orders(call: CallbackQuery, state: FSMContext):
    await state.clear()
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    orders = await db.fetchall(
        "SELECT * FROM orders WHERE user_id=? AND status!='draft' ORDER BY id DESC LIMIT 10",
        (user["user_id"],),
    )
    if not orders:
        txt = "📦 У вас пока нет заказов." if lang == "ru" else "📦 Шумо ҳанӯз фармоиш надоред."
    else:
        st_ru = {"pending": "⏳ Проверяется", "done": "✅ Выполнен", "rejected": "❌ Отменён"}
        st_tj = {"pending": "⏳ Санҷида мешавад", "done": "✅ Иҷро шуд", "rejected": "❌ Бекор шуд"}
        st_map = st_tj if lang == "tj" else st_ru
        lines = ["📦 <b>Ваши последние заказы:</b>\n" if lang == "ru" else "📦 <b>Фармоишҳои охирини шумо:</b>\n"]
        for o in orders:
            st = st_map.get(o["status"], o["status"])
            lines.append(f"• <b>{o['order_num']}</b> | {o['game_name']} — {o['product_name']} | <b>{o['amount']} {cur}</b> | {st}")
        txt = "\n".join(lines)
    await show_screen(call, txt, back_kb("go:main", lang), "orders", lang)

@router.callback_query(F.data == "menu:promo")
async def cb_menu_promo(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    await state.set_state(UserStates.enter_promo)
    await show_screen(call, t(lang, "promo_ask"), back_kb("go:main", lang), "promo", lang)

@router.message(UserStates.enter_promo)
async def msg_enter_promo(message: Message, state: FSMContext):
    ok, user = await pre_check(message)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    code = (message.text or "").strip().upper()
    promo = await db.fetchone("SELECT * FROM promocodes WHERE code=? AND is_active=1", (code,))
    if not promo or promo["uses_left"] <= 0:
        err = "❌ Промокод не найден или закончились активации!" if lang == "ru" else "❌ Промокод ёфт нашуд ё фаъолсозиҳо тамом шуданд!"
        await message.answer(err, reply_markup=back_kb("go:main", lang))
        await state.clear()
        return
    if await db.fetchone("SELECT 1 FROM promo_uses WHERE user_id=? AND code=?", (user["user_id"], code)):
        err2 = "⚠️ Вы уже активировали этот промокод!" if lang == "ru" else "⚠️ Шумо ин промокодро аллакай фаъол кардаед!"
        await message.answer(err2, reply_markup=back_kb("go:main", lang))
        await state.clear()
        return

    await db.execute("INSERT INTO promo_uses (user_id, code) VALUES (?, ?)", (user["user_id"], code))
    new_uses = promo["uses_left"] - 1
    await db.execute("UPDATE promocodes SET uses_left=?, is_active=? WHERE code=?", (new_uses, 1 if new_uses > 0 else 0, code))
    if promo["ptype"] == "balance":
        await db.change_balance(user["user_id"], promo["value"])
        await state.clear()
        ok_msg = (
            f"🎉 Промокод <b>{code}</b> активирован! На баланс начислено <b>+{promo['value']} {cur}</b>."
            if lang == "ru"
            else f"🎉 Промокоди <b>{code}</b> фаъол шуд! Ба тавозун <b>+{promo['value']} {cur}</b> гузаронида шуд."
        )
        await message.answer(ok_msg, reply_markup=back_kb("go:main", lang), parse_mode=ParseMode.HTML)
    else:
        await state.clear()
        await db.execute("INSERT OR REPLACE INTO promo_pending (user_id, disc) VALUES (?, ?)", (user["user_id"], promo["value"]))
        ok_msg2 = (
            f"🎉 Промокод <b>{code}</b> активирован! Скидка <b>{promo['value']}%</b> применится к следующему заказу."
            if lang == "ru"
            else f"🎉 Промокоди <b>{code}</b> фаъол шуд! Тахфифи <b>{promo['value']}%</b> ба фармоиши навбатӣ татбиқ мешавад."
        )
        await message.answer(ok_msg2, reply_markup=back_kb("go:main", lang), parse_mode=ParseMode.HTML)

@router.callback_query(F.data == "menu:ref")
async def cb_menu_ref(call: CallbackQuery, state: FSMContext):
    await state.clear()
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    cur = await db.get_setting("currency", "₽")
    bonus = await db.get_setting("ref_bonus", "3.0")
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={user['user_id']}"
    cnt_row = await db.fetchone("SELECT COUNT(*) as c FROM users WHERE referrer_id=? AND ref_paid=1", (user["user_id"],))
    cnt = cnt_row["c"] if cnt_row else 0

    if lang == "tj":
        txt = (
            f"🤝 <b>Барномаи рефералии {BOT_TITLE}</b>\n"
            f"<blockquote>💵 Барои ҳар як дӯсти нав: <b>{bonus} {cur}</b>\n"
            f"👥 Дӯстони даъватшуда: <b>{cnt}</b>\n"
            f"💰 Ҳамагӣ кор карда шуд: <b>{round(user['ref_earned'], 2)} {cur}</b></blockquote>\n\n"
            f"🔗 Пайванди шумо:\n<code>{link}</code>"
        )
        share_lbl = "📤 Мубодилаи пайванд"
    else:
        txt = (
            f"🤝 <b>Реферальная программа {BOT_TITLE}</b>\n"
            f"<blockquote>💵 За каждого нового друга: <b>{bonus} {cur}</b>\n"
            f"👥 Приглашено друзей: <b>{cnt}</b>\n"
            f"💰 Всего заработано: <b>{round(user['ref_earned'], 2)} {cur}</b></blockquote>\n\n"
            f"🔗 Ваша ссылка:\n<code>{link}</code>"
        )
        share_lbl = "📤 Поделиться ссылкой"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text=share_lbl, switch_inline_query=f"{BOT_TITLE}: {link}", style="primary")],
            [mk_btn(text=t(lang, "back"), callback_data="go:main")],
        ]
    )
    await show_screen(call, txt, kb, "ref", lang)

@router.callback_query(F.data == "menu:support")
async def cb_menu_support(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    faqs = await db.fetchall("SELECT * FROM faq")
    rows = []
    for f in faqs:
        q = f["q_tj"] if lang == "tj" else f["q_ru"]
        rows.append([mk_btn(text=f"❓ {q}", callback_data=f"faq:{f['id']}")])
    btn_w = "✍️ Написать в поддержку" if lang == "ru" else "✍️ Навиштан ба дастгирӣ"
    rows.append([mk_btn(text=btn_w, callback_data="sup:write", style="primary")])
    rows.append([mk_btn(text=t(lang, "back"), callback_data="go:main")])
    head = (
        f"🆘 <b>Поддержка {BOT_TITLE}</b>\nВыберите частый вопрос или напишите нам:"
        if lang == "ru"
        else f"🆘 <b>Дастгирии {BOT_TITLE}</b>\nСаволи маъмулро интихоб кунед ё ба мо нависед:"
    )
    await show_screen(call, head, InlineKeyboardMarkup(inline_keyboard=rows), "support", lang)

@router.callback_query(F.data.startswith("faq:"))
async def cb_faq_item(call: CallbackQuery):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    fid = int(call.data.split(":")[1])
    item = await db.fetchone("SELECT * FROM faq WHERE id=?", (fid,))
    if not item:
        return
    q = item["q_tj"] if lang == "tj" else item["q_ru"]
    a = item["a_tj"] if lang == "tj" else item["a_ru"]
    await show_screen(call, f"❓ <b>{q}</b>\n<blockquote>{a}</blockquote>", back_kb("menu:support", lang))

@router.callback_query(F.data == "sup:write")
async def cb_sup_write(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    await state.set_state(UserStates.support_msg)
    await show_screen(call, t(lang, "support_ask"), back_kb("menu:support", lang))

@router.message(UserStates.support_msg)
async def msg_sup_receive(message: Message, state: FSMContext):
    ok, user = await pre_check(message)
    if not ok:
        return
    lang = user["lang"] or "ru"
    if message.document:
        await message.answer(t(lang, "support_no_file"))
        return

    mtype, content, fid = "text", "", ""
    if message.text:
        mtype, content = "text", message.text
    elif message.photo:
        mtype, fid, content = "photo", message.photo[-1].file_id, message.caption or "[Фото]"
    elif message.voice:
        mtype, fid, content = "voice", message.voice.file_id, "[Голосовое сообщение]"
    elif message.video_note:
        mtype, fid, content = "vnote", message.video_note.file_id, "[Видеосообщение]"
    else:
        await message.answer(t(lang, "support_no_file"))
        return

    tid = await db.execute(
        """INSERT INTO tickets (user_id, username, msg_type, content, file_id, status, created_at)
        VALUES (?, ?, ?, ?, ?, 'open', ?)""",
        (user["user_id"], user["username"], mtype, content, fid, datetime.now().isoformat()),
    )
    await state.clear()
    await message.answer(t(lang, "support_sent"), reply_markup=back_kb("go:main", lang))

    try:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [mk_btn(text=f"💬 Открыть диалог #{tid}", callback_data=f"tck:open:{tid}", style="primary")],
            ]
        )
        await bot.send_message(
            ADMIN_ID,
            f"🔔 <b>Новое обращение в поддержку #{tid}</b>\nОт: @{user['username'] or 'без_юзера'} (<code>{user['user_id']}</code>)\nСообщение сохранено в разделе <b>«💬 Диалоги»</b> админ-панели.",
            reply_markup=kb,
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass


@router.callback_query(F.data == "menu:create_bot")
async def cb_menu_create_bot(call: CallbackQuery, state: FSMContext):
    ok, user = await pre_check(call)
    if not ok:
        return
    lang = user["lang"] or "ru"
    my_bots = await db.fetchall("SELECT * FROM child_bots WHERE owner_id=?", (user["user_id"],))
    rows = []
    for cb_item in my_bots:
        st = "🟢" if cb_item["is_active"] else "🔴"
        rows.append([mk_btn(text=f"{st} @{cb_item['bot_username']}", callback_data="noop")])
    rows.append([mk_btn(text=t(lang, "back"), callback_data="go:main")])
    await state.set_state(UserStates.create_bot_token)
    await show_screen(call, t(lang, "create_bot_info"), InlineKeyboardMarkup(inline_keyboard=rows), "create_bot", lang)

@router.message(UserStates.create_bot_token)
async def msg_create_bot_token(message: Message, state: FSMContext):
    ok, user = await pre_check(message)
    if not ok:
        return
    lang = user["lang"] or "ru"
    token = (message.text or "").strip()
    if ":" not in token or len(token) < 30:
        await message.answer("❌ Неверный формат токена! Скопируйте токен из @BotFather целиком." if lang == "ru" else "❌ Формати нодурусти токен!")
        return
    if await db.fetchone("SELECT 1 FROM child_bots WHERE token=?", (token,)):
        await message.answer("⚠️ Этот бот уже подключён в системе!" if lang == "ru" else "⚠️ Ин бот аллакай пайваст аст!")
        return

    try:
        test_bot = Bot(token=token)
        me = await test_bot.get_me()
    except Exception:
        await message.answer("❌ Токен недействителен! Проверьте его в @BotFather." if lang == "ru" else "❌ Токен корношоям аст!")
        return

    bid = await db.execute(
        "INSERT INTO child_bots (owner_id, token, bot_username, is_active, created_at) VALUES (?, ?, ?, 1, ?)",
        (user["user_id"], token, me.username, datetime.now().isoformat()),
    )
    await state.clear()
    await start_child_bot_instance(bid, token)
    ok_txt = (
        f"✅ <b>Ваш бот @{me.username} успешно запущен!</b>\n\nПерейдите в @{me.username} и нажмите /start — у вас откроется кнопка <b>⚙️ Админ-панель</b>."
        if lang == "ru"
        else f"✅ <b>Боти шумо @{me.username} бомуваффақият оғоз шуд!</b>\n\nБа @{me.username} гузаред ва /start-ро пахш кунед."
    )
    await message.answer(ok_txt, reply_markup=back_kb("go:main", lang), parse_mode=ParseMode.HTML)
    if await db.get_setting("notify_new_bot", "1") == "1" and user["user_id"] != ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, f"🤖 Создан новый бот: @{me.username} (владелец: <code>{user['user_id']}</code>)", parse_mode=ParseMode.HTML)
        except Exception:
            pass


@router.callback_query(F.data.startswith("ord_ask:"))
async def cb_ord_ask(call: CallbackQuery):
    if not await is_admin_or_mod(call.from_user.id):
        return
    oid = int(call.data.split(":")[1])
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="⚠️ Да, точно подтвердить", callback_data=f"ord_ok:{oid}", style="danger"), mk_btn(text="↩️ Назад", callback_data=f"ord_back:{oid}")],
        ]
    )
    await call.message.edit_reply_markup(reply_markup=kb)
    await call.answer("⚠️ Чек выглядит подозрительно! Подтвердите повторно.")

@router.callback_query(F.data.startswith("ord_back:"))
async def cb_ord_back(call: CallbackQuery):
    oid = int(call.data.split(":")[1])
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="✅ Подтвердить", callback_data=f"ord_ask:{oid}", style="success"), mk_btn(text="❌ Отменить", callback_data=f"ord_rej:{oid}", style="danger")],
            [mk_btn(text="🔄 Передать заказ", callback_data=f"ord_fwd:{oid}"), mk_btn(text="🚫 Фейк-чек (Бан)", callback_data=f"ord_fake:{oid}")],
        ]
    )
    await call.message.edit_reply_markup(reply_markup=kb)

async def finish_product_order(o: dict, delivery: str = ""):
    await db.execute("UPDATE users SET total_spent = total_spent + ? WHERE user_id=?", (o["amount"], o["user_id"]))
    text = f"✅ Ваш заказ <b>{o['order_num']}</b> ({o['game_name']} — {o['product_name']}) успешно выполнен!"
    if delivery and not o["child_bot_id"]:
        text += f"\n\n<code>{html.escape(delivery)}</code>"
    try:
        await bot.send_message(o["user_id"], text, parse_mode=ParseMode.HTML)
    except Exception:
        pass
    if o["child_bot_id"]:
        await notify_child_order_done(o)

async def refund_order(o: dict):
    """Возвращает деньги на баланс, когда поставщик не смог выдать заказ из-за нехватки средств."""
    amount = float(o["amount"])
    cur = await db.get_setting("currency", "₽")
    await db.change_balance(o["user_id"], amount)
    try:
        await bot.send_message(
            o["user_id"],
            f"↩️ Заказ <b>{o['order_num']}</b> сейчас выполнить не получилось. <b>{amount} {cur}</b> возвращено на ваш баланс.",
            parse_mode=ParseMode.HTML,
        )
    except Exception:
        pass
    if not o["child_bot_id"]:
        return
    co = await db.fetchone("SELECT * FROM child_orders WHERE order_num=?", (o["order_num"],))
    if not co:
        return
    await db.execute("UPDATE child_orders SET status='rejected' WHERE id=?", (co["id"],))
    await db.execute(
        "UPDATE child_bots SET total_orders = total_orders - 1, total_profit = total_profit - ? WHERE id=?",
        (max(0.0, float(co["retail_amount"]) - float(co["wholesale_amount"])), o["child_bot_id"]),
    )
    child = child_bots_pool.get(o["child_bot_id"])
    if child:
        try:
            await child.send_message(co["user_id"], f"❌ Заказ <b>{co['order_num']}</b> не выполнен. Напишите продавцу для возврата оплаты.", parse_mode=ParseMode.HTML)
        except Exception:
            pass

async def process_supplier_order(o: dict, notify_wait: bool = True):
    mapping = await donatix.get_mapping(o["product_id"])
    if not mapping:
        await db.claim_order(o["id"], "processing", "pending")
        return
    result, error, delivery = await donatix.deliver(o, mapping)
    num = o["order_num"]
    kb = None
    if result == "done":
        if not await db.claim_order(o["id"], "processing", "done"):
            return
        await finish_product_order(o, delivery)
        text = f"✅ Заказ {num}: товар выдан через Donatix."
        kb = InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="📸 Опубликовать в канал отзывов", callback_data=f"ord_pub:{o['id']}", style="primary")]])
    elif result == "failed" and donatix.NO_FUNDS in error and not await donatix.has_supplier_units(o["id"]):
        if not await db.claim_order(o["id"], "processing", "rejected"):
            return
        await refund_order(o)
        text = (f"💸 Заказ {num} отменён: на балансе Donatix не хватает денег.\n"
                f"{o['amount']} возвращено клиенту на баланс в боте. Пополните Donatix.\n{html.escape(error)}")
    elif result == "failed":
        if not await db.claim_order(o["id"], "processing", "pending"):
            return
        text = f"❌ Заказ {num} не выдан: {html.escape(error)}\nИсправьте причину и нажмите «Повторить»."
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            mk_btn(text="🔁 Повторить", callback_data=f"ord_ok:{o['id']}", style="success"),
            mk_btn(text="❌ Отменить", callback_data=f"ord_rej:{o['id']}", style="danger"),
        ]])
    elif notify_wait:
        text = f"⏳ Заказ {num} в работе у поставщика. Напишу, когда будет готово."
    else:
        return
    try:
        await bot.send_message(ADMIN_ID, text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except Exception:
        pass

async def job_check_supplier():
    if not donatix.get_key():
        return
    for o in await db.fetchall("SELECT * FROM orders WHERE status='processing'"):
        try:
            await process_supplier_order(o, notify_wait=False)
        except Exception as e:
            logging.error(f"Donatix order {o['id']}: {e}")

@router.callback_query(F.data == "adm:dxkey")
async def cb_adm_dxkey(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.set_dx_key)
    status = "подключён" if donatix.get_key() else "не введён"
    await show_screen(call, f"🔑 Ключ Donatix сейчас: <b>{status}</b>.\nОтправьте ключ с donatix.tj одним сообщением. Я проверю его и сразу удалю сообщение из чата.", back_kb("adm:main"))

@router.message(AdminStates.set_dx_key, F.from_user.id == ADMIN_ID)
async def msg_dx_key(message: Message, state: FSMContext):
    key = (message.text or "").strip()
    try:
        await message.delete()
    except Exception:
        pass
    if not key or not key.isascii() or " " in key or key.startswith("/"):
        await message.answer("❌ Это не похоже на ключ. Отправьте ключ одним сообщением.", reply_markup=back_kb("adm:main"))
        return
    _, data = await donatix.api("GET", "/balance", headers={"X-API-Key": key})
    if not data.get("ok"):
        await message.answer(f"❌ Donatix не принял ключ: {html.escape(str(data.get('error')))}", reply_markup=back_kb("adm:main"))
        return
    donatix.save_key(key)
    await state.clear()
    done, skipped = await donatix.auto_map()
    text = f"✅ Ключ принят. Баланс Donatix: {data.get('balance')} USD."
    if done:
        text += "\n\nАвтовыдача включена:\n" + "\n".join(done)
    if skipped:
        text += "\n\nВыдаются вручную (привязать: /dxset):\n" + "\n".join(skipped)
    await message.answer(html.escape(text)[:4000], reply_markup=back_kb("adm:main"))

async def job_check_dx_balance():
    """Одно сообщение админу, когда баланс Donatix опустился до порога; снова — после пополнения и нового падения."""
    if not donatix.get_key():
        return
    _, data = await donatix.api("GET", "/balance")
    try:
        balance = float(data["balance"]) if data.get("ok") else None
    except (KeyError, TypeError, ValueError):
        balance = None
    if balance is None:
        return
    limit = float(await db.get_setting("dx_low_balance", "5.0"))
    if balance > limit:
        await db.set_setting("dx_low_sent", "0")
        return
    if await db.get_setting("dx_low_sent", "0") == "1":
        return
    try:
        await bot.send_message(
            ADMIN_ID,
            f"🔔 <b>Баланс Donatix заканчивается!</b>\nОсталось: <b>{balance} USD</b> (порог {limit} USD). Пополните на donatix.tj.",
            parse_mode=ParseMode.HTML,
        )
    except Exception as e:
        logging.error(f"Low balance notice: {e}")
        return
    await db.set_setting("dx_low_sent", "1")

@router.message(Command("dx"), F.from_user.id == ADMIN_ID)
async def cmd_dx(message: Message):
    rows = await db.fetchall(
        """SELECT p.id, p.name_ru, g.name_ru AS game, r.name_ru AS region, m.dx_id, m.quantity
        FROM products p JOIN games g ON g.id = p.game_id
        LEFT JOIN regions r ON r.id = p.region_id
        LEFT JOIN dx_map m ON m.product_id = p.id ORDER BY g.id, p.region_id, p.id"""
    )
    lines = ["Ваши товары (номер — название — ID в Donatix):"]
    for r in rows:
        region = f" {r['region']}" if r["region"] else ""
        qty = f" x{r['quantity']}" if r["quantity"] else ""
        lines.append(f"{r['id']} — {r['game']}{region}, {r['name_ru']} — {(r['dx_id'] + qty) if r['dx_id'] else 'вручную'}")
    if donatix.get_key():
        _, data = await donatix.api("GET", "/balance")
        lines.append(f"\nБаланс Donatix: {data.get('balance')} USD" if data.get("ok") else f"\nDonatix: {data.get('error')}")
    else:
        lines.append("\nКлюч Donatix не найден (файл donatix_key.txt).")
    lines.append("\n/dxauto — привязать автоматически\n/dxfind алмазы — найти ID\n/dxset 1 topup-xxxx — привязать\n/dxset 9 tg-stars 50 — для Stars\n/dxset 1 off — вернуть ручную выдачу")
    text = "\n".join(lines)
    for i in range(0, len(text), 4000):
        await message.answer(text[i:i + 4000])

@router.message(Command("dxauto"), F.from_user.id == ADMIN_ID)
async def cmd_dxauto(message: Message):
    if not donatix.get_key():
        await message.answer("Ключ Donatix не найден (файл donatix_key.txt).")
        return
    done, skipped = await donatix.auto_map()
    text = "✅ Привязано:\n" + ("\n".join(done) or "ничего нового")
    if skipped:
        text += "\n\nОстались ручными (привяжите через /dxset):\n" + "\n".join(skipped)
    for i in range(0, len(text), 4000):
        await message.answer(text[i:i + 4000])

@router.message(Command("dxfind"), F.from_user.id == ADMIN_ID)
async def cmd_dxfind(message: Message, command: CommandObject):
    if not command.args or not donatix.get_key():
        await message.answer("Напишите так: /dxfind ff (нужен ключ в donatix_key.txt)")
        return
    status, data = await donatix.api("GET", "/products", params={"q": command.args, "limit": 40})
    if not data.get("ok"):
        await message.answer(f"Donatix: {data.get('error', status)}")
        return
    lines = [
        f"{p['product_id']} — {p.get('category_name', '')} {p.get('region_title') or ''} {p.get('name', '')} — {p.get('price_usd')} USD"
        for p in data.get("items", [])
    ]
    await message.answer("\n".join(lines)[:4000] or "Ничего не найдено")

@router.message(Command("dxset"), F.from_user.id == ADMIN_ID)
async def cmd_dxset(message: Message, command: CommandObject):
    args = (command.args or "").split()
    if len(args) not in (2, 3) or not args[0].isdigit() or (len(args) == 3 and not args[2].isdigit()):
        await message.answer("Напишите так: /dxset НОМЕР_ТОВАРА ID_DONATIX\nНомера товаров: /dx")
        return
    pid, dx_id = int(args[0]), args[1]
    if not await db.fetchone("SELECT 1 FROM products WHERE id=?", (pid,)):
        await message.answer("Товара с таким номером нет. Смотрите /dx")
        return
    if dx_id == "off":
        await db.execute("DELETE FROM dx_map WHERE product_id=?", (pid,))
        await message.answer("✅ Этот товар снова выдаётся вручную.")
        return
    if dx_id == "tg-stars" and len(args) != 3:
        await message.answer("Для Stars добавьте количество: /dxset 9 tg-stars 50")
        return
    await db.execute(
        "INSERT OR REPLACE INTO dx_map (product_id, dx_id, quantity) VALUES (?, ?, ?)",
        (pid, dx_id, int(args[2]) if len(args) == 3 else 0),
    )
    await message.answer("✅ Привязано.")

@router.callback_query(F.data.startswith("ord_ok:"))
async def cb_ord_ok(call: CallbackQuery):
    if not await is_admin_or_mod(call.from_user.id):
        return
    oid = int(call.data.split(":")[1])
    o = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not o or o["status"] != "pending":
        await call.answer("Заказ уже обработан!", show_alert=True)
        return

    mapping = await donatix.get_mapping(o["product_id"]) if o["order_type"] == "product" else None
    if mapping and not donatix.get_key():
        await call.answer("❌ Нет ключа Donatix. Добавьте файл donatix_key.txt", show_alert=True)
        return
    # Забираем заказ атомарно, чтобы двойное нажатие не выдало товар дважды.
    if not await db.claim_order(oid, "pending", "processing" if mapping else "done"):
        await call.answer("Заказ уже обработан!", show_alert=True)
        return

    cur = await db.get_setting("currency", "₽")
    if mapping:
        await call.answer("⏳ Отправляю поставщику...")
        await process_supplier_order(o)
        return

    if o["order_type"] == "deposit":
        amt = float(o["amount"])
        b_min = float(await db.get_setting("deposit_bonus_min", "1000.0"))
        b_pct = float(await db.get_setting("deposit_bonus_pct", "5.0"))
        bonus = round(amt * b_pct / 100.0, 2) if (b_min > 0 and amt >= b_min and b_pct > 0) else 0.0
        await db.change_balance(o["user_id"], amt + bonus)
        try:
            await bot.send_message(o["user_id"], f"✅ Ваш баланс пополнен на <b>{amt + bonus} {cur}</b> (Заказ {o['order_num']})!", parse_mode=ParseMode.HTML)
        except Exception:
            pass
    else:
        await finish_product_order(o)

    old_text = call.message.caption or call.message.text or ""
    new_text = old_text + "\n\n✅ <b>СТАТУС: ПОДТВЕРЖДЁН</b>"
    pub_kb = InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="📸 Опубликовать в канал отзывов", callback_data=f"ord_pub:{oid}", style="primary")]]) if o["order_type"] == "product" else None
    if call.message.caption is not None:
        await call.message.edit_caption(caption=new_text, reply_markup=pub_kb, parse_mode=ParseMode.HTML)
    else:
        await call.message.edit_text(text=new_text, reply_markup=pub_kb, parse_mode=ParseMode.HTML)
    if o["order_type"] == "product":
        reason = "ключ Donatix не введён" if not donatix.get_key() else "товар не привязан к Donatix"
        await call.answer(f"⚠️ Поставщику НЕ отправлено: {reason}. Выдайте товар вручную.", show_alert=True)
    else:
        await call.answer("Заказ подтверждён!")

@router.callback_query(F.data.startswith("ord_pub:"))
async def cb_ord_pub(call: CallbackQuery):
    oid = int(call.data.split(":")[1])
    o = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    ch = await db.get_setting("reviews_channel", "")
    cur = await db.get_setting("currency", "₽")
    if not o or not ch:
        await call.answer("⚠️ Укажите @username канала отзывов в админке!", show_alert=True)
        return
    uname = f"@{o['username']}" if o["username"] else f"ID {o['user_id']}"
    post = f"✅ <b>Заказ {o['order_num']} выполнен в {BOT_TITLE}!</b>\n<blockquote>👤 Покупатель: {uname}\n🎮 Игра: <b>{o['game_name']}</b>\n💎 Товар: <b>{o['product_name']}</b> ({o['qty']} шт.)\n💰 Сумма: <b>{o['amount']} {cur}</b></blockquote>"
    try:
        await bot.send_message(chat_id=ch, text=post, parse_mode=ParseMode.HTML)
        await call.message.edit_reply_markup(reply_markup=None)
        await call.answer("✅ Опубликовано!", show_alert=True)
    except Exception as e:
        await call.answer(f"Ошибка: {e}", show_alert=True)

@router.callback_query(F.data.startswith("ord_rej:"))
async def cb_ord_rej(call: CallbackQuery):
    if not await is_admin_or_mod(call.from_user.id):
        return
    oid = int(call.data.split(":")[1])
    o = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not o or o["status"] != "pending":
        await call.answer("Уже обработано!", show_alert=True)
        return
    if await donatix.has_supplier_units(oid):
        await call.answer("⚠️ Часть заказа уже у поставщика, отменить нельзя.", show_alert=True)
        return
    if not await db.claim_order(oid, "pending", "rejected"):
        await call.answer("Уже обработано!", show_alert=True)
        return
    if o["pay_method"] == "balance" and o["order_type"] == "product":
        await db.change_balance(o["user_id"], float(o["amount"]))
    try:
        await bot.send_message(o["user_id"], f"❌ Ваш заказ <b>{o['order_num']}</b> отменён администратором.", parse_mode=ParseMode.HTML)
    except Exception:
        pass
    old_text = call.message.caption or call.message.text or ""
    new_text = old_text + "\n\n❌ <b>СТАТУС: ОТМЕНЁН</b>"
    if call.message.caption is not None:
        await call.message.edit_caption(caption=new_text, reply_markup=None, parse_mode=ParseMode.HTML)
    else:
        await call.message.edit_text(text=new_text, reply_markup=None, parse_mode=ParseMode.HTML)
    await call.answer("Отменено!")

@router.callback_query(F.data.startswith("ord_fake:"))
async def cb_ord_fake(call: CallbackQuery):
    if not await is_admin_or_mod(call.from_user.id):
        return
    oid = int(call.data.split(":")[1])
    o = await db.fetchone("SELECT * FROM orders WHERE id=?", (oid,))
    if not o:
        return
    if await donatix.has_supplier_units(oid) or o["status"] == "processing":
        await call.answer("⚠️ Заказ уже отправлен поставщику.", show_alert=True)
        return
    await db.execute("UPDATE orders SET status='rejected' WHERE id=?", (oid,))
    await db.update_user(o["user_id"], is_banned=1)
    old_text = call.message.caption or call.message.text or ""
    new_text = old_text + "\n\n🚫 <b>СТАТУС: ФЕЙК-ЧЕК (БАН)</b>"
    if call.message.caption is not None:
        await call.message.edit_caption(caption=new_text, reply_markup=None, parse_mode=ParseMode.HTML)
    else:
        await call.message.edit_text(text=new_text, reply_markup=None, parse_mode=ParseMode.HTML)
    await call.answer("Пользователь заблокирован!")

@router.callback_query(F.data.startswith("ord_fwd:"))
async def cb_ord_fwd(call: CallbackQuery):
    mods = await db.fetchall("SELECT user_id FROM users WHERE role='mod'")
    if not mods:
        await call.answer("⚠️ Модераторы не назначены!", show_alert=True)
        return
    for m in mods:
        try:
            await call.message.copy_to(chat_id=m["user_id"], reply_markup=call.message.reply_markup)
        except Exception:
            pass
    await call.answer("✅ Передано модераторам!", show_alert=True)


@router.callback_query(F.data == "adm:main")
async def cb_adm_main(call: CallbackQuery, state: FSMContext):
    await state.clear()
    if not await is_admin_or_mod(call.from_user.id):
        return
    bot_on = await db.get_setting("bot_enabled", "1")
    open_t = (await db.fetchone("SELECT COUNT(*) as c FROM tickets WHERE status='open'"))["c"]
    st_lbl = "🟢 Бот: ВКЛ" if bot_on == "1" else "🔴 Бот: ВЫКЛ"
    rows = [
        [mk_btn(text="📊 Статистика", callback_data="adm:stats", style="primary"), mk_btn(text=st_lbl, callback_data="adm:toggle_bot", style="success" if bot_on == "1" else "danger")],
        [mk_btn(text=f"💬 Диалоги ({open_t})", callback_data="adm:tickets", style="primary"), mk_btn(text="🔍 Найти заказ", callback_data="adm:find_ord", style="primary")],
        [mk_btn(text="🎮 Товары и цены", callback_data="adm:games"), mk_btn(text="💳 Реквизиты", callback_data="adm:banks")],
        [mk_btn(text="🎛 Кнопки и цвета", callback_data="adm:buttons"), mk_btn(text="🖼 Фото разделов", callback_data="adm:sections")],
        [mk_btn(text="🎟 Промокоды", callback_data="adm:promos"), mk_btn(text="📢 Рассылка / ЛС", callback_data="adm:mail")],
        [mk_btn(text="👥 Пользователи / Баланс", callback_data="adm:users"), mk_btn(text="🤖 Боты пользователей", callback_data="adm:cbots")],
        [mk_btn(text="🔗 Ссылки и ОП", callback_data="adm:links"), mk_btn(text="⚙️ Режимы и лимиты", callback_data="adm:modes")],
        [mk_btn(text="🎨 Покрасить любую кнопку", callback_data="paint:on", style="success")],
        [mk_btn(text="🔑 Ключ Donatix", callback_data="adm:dxkey", style="primary")],
        [mk_btn(text="💾 Скачать базу", callback_data="adm:backup")],
        [mk_btn(text="⬅️ В главное меню", callback_data="go:main")],
    ]
    await show_screen(call, f"⚙️ <b>Панель управления {BOT_TITLE}</b>\n<blockquote>Выберите нужный раздел администрирования:</blockquote>", InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data == "adm:toggle_bot")
async def cb_adm_toggle_bot(call: CallbackQuery, state: FSMContext):
    if call.from_user.id != ADMIN_ID:
        return
    cur_v = await db.get_setting("bot_enabled", "1")
    await db.set_setting("bot_enabled", "0" if cur_v == "1" else "1")
    await cb_adm_main(call, state)

@router.callback_query(F.data == "adm:stats")
async def cb_adm_stats(call: CallbackQuery):
    if not await is_admin_or_mod(call.from_user.id):
        return
    cur = await db.get_setting("currency", "₽")
    today = datetime.now().strftime("%Y-%m-%d")
    u_all = (await db.fetchone("SELECT COUNT(*) as c FROM users"))["c"]
    u_day = (await db.fetchone("SELECT COUNT(*) as c FROM users WHERE created_at LIKE ?", (f"{today}%",)))["c"]
    o_all = await db.fetchone("SELECT COUNT(*) as c, COALESCE(SUM(amount),0) as s FROM orders WHERE status='done' AND order_type='product'")
    o_day = await db.fetchone("SELECT COUNT(*) as c, COALESCE(SUM(amount),0) as s FROM orders WHERE status='done' AND order_type='product' AND created_at LIKE ?", (f"{today}%",))
    cb_cnt = (await db.fetchone("SELECT COUNT(*) as c FROM child_bots"))["c"]
    txt = f"📊 <b>Статистика {BOT_TITLE}</b>\n<blockquote>👥 Пользователей: <b>{u_all}</b> (+{u_day} сегодня)\n✅ Заказов выполнено: <b>{o_all['c']}</b> ({o_day['c']} сегодня)\n💰 Общая выручка: <b>{round(o_all['s'], 2)} {cur}</b>\n💵 Выручка за сегодня: <b>{round(o_day['s'], 2)} {cur}</b>\n🤖 Создано ботов: <b>{cb_cnt}</b></blockquote>"
    await show_screen(call, txt, back_kb("adm:main"))

@router.callback_query(F.data == "adm:tickets")
async def cb_adm_tickets(call: CallbackQuery):
    if not await is_admin_or_mod(call.from_user.id):
        return
    tcks = await db.fetchall("SELECT * FROM tickets WHERE status='open' ORDER BY id DESC LIMIT 15")
    rows = []
    for tk in tcks:
        uname = f"@{tk['username']}" if tk["username"] else f"ID {tk['user_id']}"
        rows.append([mk_btn(text=f"💬 #{tk['id']} от {uname}", callback_data=f"tck:open:{tk['id']}", style="primary")])
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:main")])
    txt = f"💬 <b>Открытые диалоги ({len(tcks)})</b>\nВыберите обращение, чтобы прочитать и ответить:" if tcks else "💬 <b>Открытых обращений сейчас нет.</b>"
    await show_screen(call, txt, InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("tck:"))
async def cb_ticket_action(call: CallbackQuery, state: FSMContext):
    if not await is_admin_or_mod(call.from_user.id):
        return
    _, act, tid = call.data.split(":")
    tid = int(tid)
    tck = await db.fetchone("SELECT * FROM tickets WHERE id=?", (tid,))
    if not tck:
        return
    if act == "open":
        uname = f"@{tck['username']}" if tck["username"] else "без юзернейма"
        cap = f"💬 <b>Диалог #{tid}</b>\n👤 От: {uname} (<code>{tck['user_id']}</code>)\n<blockquote>{tck['content']}</blockquote>"
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [mk_btn(text="✍️ Ответить", callback_data=f"tck:rep:{tid}", style="success"), mk_btn(text="❌ Закрыть", callback_data=f"tck:rej:{tid}", style="danger")],
                [mk_btn(text="🚫 Заблокировать", callback_data=f"tck:ban:{tid}")],
                [mk_btn(text="⬅️ К списку диалогов", callback_data="adm:tickets")],
            ]
        )
        try:
            await call.message.delete()
        except Exception:
            pass
        if tck["msg_type"] == "photo" and tck["file_id"]:
            await bot.send_photo(call.from_user.id, tck["file_id"], caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)
        elif tck["msg_type"] == "voice" and tck["file_id"]:
            await bot.send_voice(call.from_user.id, tck["file_id"], caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)
        elif tck["msg_type"] == "vnote" and tck["file_id"]:
            await bot.send_video_note(call.from_user.id, tck["file_id"])
            await bot.send_message(call.from_user.id, cap, reply_markup=kb, parse_mode=ParseMode.HTML)
        else:
            await bot.send_message(call.from_user.id, cap, reply_markup=kb, parse_mode=ParseMode.HTML)
        await call.answer()
    elif act == "rej":
        await db.execute("UPDATE tickets SET status='closed' WHERE id=?", (tid,))
        await cb_adm_tickets(call)
    elif act == "ban":
        await db.execute("UPDATE tickets SET status='closed' WHERE id=?", (tid,))
        await db.update_user(tck["user_id"], is_banned=1)
        await call.answer("Пользователь заблокирован!", show_alert=True)
        await cb_adm_tickets(call)
    elif act == "rep":
        await state.update_data(rep_tid=tid, rep_uid=tck["user_id"])
        await state.set_state(AdminStates.reply_ticket)
        await call.message.answer(f"✍️ Напишите ответ на диалог #{tid}:")
        await call.answer()

@router.message(AdminStates.reply_ticket)
async def msg_reply_ticket(message: Message, state: FSMContext):
    data = await state.get_data()
    tid = data["rep_tid"]
    uid = data["rep_uid"]
    await db.execute("UPDATE tickets SET status='answered', reply_text=? WHERE id=?", (message.text or "", tid))
    await state.clear()
    try:
        await bot.send_message(uid, f"🆘 <b>Ответ от поддержки {BOT_TITLE}:</b>\n<blockquote>{message.text or ''}</blockquote>", parse_mode=ParseMode.HTML)
        await message.answer("✅ Ответ отправлен пользователю!", reply_markup=back_kb("adm:tickets"))
    except Exception as e:
        await message.answer(f"❌ Не удалось отправить: {e}", reply_markup=back_kb("adm:tickets"))


@router.callback_query(F.data == "adm:find_ord")
async def cb_adm_find_ord(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.find_order)
    await show_screen(call, "🔍 Введите номер заказа (например: <code>#4821</code> или <code>4821</code>):", back_kb("adm:main"))

@router.message(AdminStates.find_order)
async def msg_adm_find_ord(message: Message, state: FSMContext):
    q = (message.text or "").strip()
    if not q.startswith("#"):
        q = f"#{q}"
    o = await db.fetchone("SELECT * FROM orders WHERE order_num=?", (q,))
    if not o:
        await message.answer("❌ Заказ с таким номером не найден!", reply_markup=back_kb("adm:main"))
        return
    await state.clear()
    cur = await db.get_setting("currency", "₽")
    st_map = {"draft": "Не оплачен", "pending": "⏳ Ожидает", "processing": "🔄 У поставщика", "done": "✅ Выполнен", "rejected": "❌ Отменён"}
    cap = (
        f"🔍 <b>Заказ {o['order_num']}</b>\n"
        f"<blockquote>🎮 Игра: <b>{o['game_name']}</b>\n"
        f"💎 Товар: <b>{o['product_name']}</b> ({o['qty']} шт.)\n"
        f"🆔 Данные: <code>{o['player_id']}</code>\n"
        f"💰 Сумма: <b>{o['amount']} {cur}</b>\n"
        f"🏦 Банк: <b>{o['bank_name'] or 'Баланс'}</b>\n"
        f"👤 Покупатель: @{o['username'] or 'нет'} (<code>{o['user_id']}</code>)\n"
        f"📌 Статус: <b>{st_map.get(o['status'], o['status'])}</b></blockquote>"
    )
    rows = []
    if o["status"] == "pending":
        rows.append([mk_btn(text="✅ Подтвердить", callback_data=f"ord_ok:{o['id']}", style="success"), mk_btn(text="❌ Отменить", callback_data=f"ord_rej:{o['id']}", style="danger")])
    elif o["status"] == "done" and o["order_type"] == "product":
        rows.append([mk_btn(text="📸 Опубликовать в отзывы", callback_data=f"ord_pub:{o['id']}", style="primary")])
    rows.append([mk_btn(text="⬅️ В админ-панель", callback_data="adm:main")])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)

    if o["receipt_file_id"]:
        try:
            await message.answer_photo(o["receipt_file_id"], caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)
            return
        except Exception:
            try:
                await message.answer_document(o["receipt_file_id"], caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)
                return
            except Exception:
                pass
    await message.answer(cap, reply_markup=kb, parse_mode=ParseMode.HTML)

@router.callback_query(F.data == "adm:buttons")
async def cb_adm_buttons(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    btns = await db.get_buttons("main", only_active=False)
    rows = []
    col_names = {"primary": "🟦", "success": "🟩", "danger": "🟥", "": "⬜️"}
    for b in btns:
        st = "🟢" if b["is_active"] else "🔴"
        c_ic = col_names.get(b["color"], "⬜️")
        rows.append([mk_btn(text=f"{st} {c_ic} {b['name_ru']}", callback_data=f"admbtn:{b['id']}", style=b["color"])])
    rows.append([mk_btn(text="🎨 Цвета всех остальных кнопок", callback_data="adm:sty:0", style="primary")])
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:main")])
    await show_screen(call, "🎛 <b>Кнопки и цвета меню</b>\nВыберите кнопку:", InlineKeyboardMarkup(inline_keyboard=rows))

COLOR_NAMES = {"primary": "🟦 Синий", "success": "🟩 Зелёный", "danger": "🟥 Красный", "": "⬜️ Стандартный"}

async def load_button_styles():
    button_styles.overrides.clear()
    button_styles.single.clear()
    for r in await db.fetchall("SELECT key, value FROM settings WHERE key LIKE 'btnone:%'"):
        button_styles.single[r["key"].split(":", 1)[1]] = r["value"]
    for r in await db.fetchall("SELECT key, value FROM settings WHERE key LIKE 'btnstyle:%'"):
        button_styles.overrides[r["key"].split(":", 1)[1]] = r["value"]

@router.callback_query(F.data.startswith("adm:sty:"))
async def cb_adm_styles(call: CallbackQuery):
    page = int(call.data.split(":")[2])
    size = 10
    groups = button_styles.GROUPS
    rows = []
    for key, title, _ in groups[page * size:(page + 1) * size]:
        col = button_styles.overrides.get(key)
        mark = "▫️" if col is None else COLOR_NAMES[col].split()[0]
        rows.append([mk_btn(text=f"{mark} {title}", callback_data=f"adm:styk:{key}")])
    nav = []
    if page > 0:
        nav.append(mk_btn(text="◀️", callback_data=f"adm:sty:{page - 1}"))
    if (page + 1) * size < len(groups):
        nav.append(mk_btn(text="▶️", callback_data=f"adm:sty:{page + 1}"))
    rows.append(nav)
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:buttons")])
    await show_screen(call, "🎨 <b>Цвета кнопок</b>\nВыберите, какие кнопки перекрасить:", InlineKeyboardMarkup(inline_keyboard=rows))

async def show_style_item(call: CallbackQuery, key: str):
    index = next((i for i, g in enumerate(button_styles.GROUPS) if g[0] == key), None)
    if index is None:
        return
    col = button_styles.overrides.get(key)
    current = "как было изначально" if col is None else COLOR_NAMES[col]
    cb = f"adm:stys:{key}:"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="🟦 Синий", callback_data=cb + "primary"), mk_btn(text="🟩 Зелёный", callback_data=cb + "success")],
            [mk_btn(text="🟥 Красный", callback_data=cb + "danger"), mk_btn(text="⬜️ Стандартный", callback_data=cb + "none")],
            [mk_btn(text="↩️ Как было", callback_data=cb + "reset")],
            [mk_btn(text="⬅️ Назад", callback_data=f"adm:sty:{index // 10}")],
        ]
    )
    await show_screen(call, f"🎨 <b>{button_styles.GROUPS[index][1]}</b>\nСейчас: <b>{current}</b>", kb)

@router.callback_query(F.data.startswith("adm:styk:"))
async def cb_adm_style_item(call: CallbackQuery):
    await show_style_item(call, call.data.split(":")[2])

@router.callback_query(F.data.startswith("adm:stys:"))
async def cb_adm_style_set(call: CallbackQuery):
    _, _, key, col = call.data.split(":")
    if col == "reset":
        await db.execute("DELETE FROM settings WHERE key=?", (f"btnstyle:{key}",))
    else:
        await db.set_setting(f"btnstyle:{key}", "" if col == "none" else col)
    await load_button_styles()
    await show_style_item(call, key)

@router.callback_query(F.data.startswith("admbtn:"))
async def cb_adm_btn_detail(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    bid = int(call.data.split(":")[1])
    b = await db.fetchone("SELECT * FROM buttons WHERE id=?", (bid,))
    if not b:
        return
    col_map = {"primary": "🟦 Синий", "success": "🟩 Зелёный", "danger": "🟥 Красный", "": "⬜️ Стандартный"}
    st_txt = "🔴 Выключить" if b["is_active"] else "🟢 Включить"
    txt = f"🎛 <b>Настройка кнопки</b>\n<blockquote>🇷🇺 RU: <b>{b['name_ru']}</b>\n🇹🇯 TJ: <b>{b['name_tj']}</b>\n🎨 Цвет заливки: <b>{col_map.get(b['color'], 'Стандартный')}</b></blockquote>"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="✏️ Изменить название", callback_data=f"btnedit:name:{bid}")],
            [mk_btn(text="🎨 Изменить цвет кнопки", callback_data=f"btnedit:color:{bid}", style="primary")],
            [mk_btn(text=st_txt, callback_data=f"btnedit:tog:{bid}")],
            [mk_btn(text="⬅️ Назад", callback_data="adm:buttons")],
        ]
    )
    await show_screen(call, txt, kb)

@router.callback_query(F.data.startswith("btnedit:"))
async def cb_btn_edit_act(call: CallbackQuery, state: FSMContext):
    _, act, bid = call.data.split(":")
    bid = int(bid)
    b = await db.fetchone("SELECT * FROM buttons WHERE id=?", (bid,))
    if not b:
        return
    if act == "tog":
        await db.execute("UPDATE buttons SET is_active=? WHERE id=?", (0 if b["is_active"] else 1, bid))
        await cb_adm_btn_detail(call.model_copy(update={"data": f"admbtn:{bid}"}))
    elif act == "name":
        await state.update_data(edit_bid=bid)
        await state.set_state(AdminStates.edit_btn_name_ru)
        await show_screen(call, "✏️ Введите новое название кнопки на <b>русском</b>:", back_kb(f"admbtn:{bid}"))
    elif act == "color":
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [mk_btn(text="🟦 Синий", callback_data=f"btncol:{bid}:primary", style="primary"), mk_btn(text="🟩 Зелёный", callback_data=f"btncol:{bid}:success", style="success")],
                [mk_btn(text="🟥 Красный", callback_data=f"btncol:{bid}:danger", style="danger"), mk_btn(text="⬜️ Стандартный", callback_data=f"btncol:{bid}:none")],
                [mk_btn(text="⬅️ Назад", callback_data=f"admbtn:{bid}")],
            ]
        )
        await show_screen(call, "🎨 Выберите цвет заливки кнопки:", kb)

@router.callback_query(F.data.startswith("btncol:"))
async def cb_btn_set_color(call: CallbackQuery):
    _, bid, col = call.data.split(":")
    bid = int(bid)
    await db.execute("UPDATE buttons SET color=? WHERE id=?", ("" if col == "none" else col, bid))
    await cb_adm_btn_detail(call.model_copy(update={"data": f"admbtn:{bid}"}))

@router.message(AdminStates.edit_btn_name_ru)
async def msg_btn_name_ru(message: Message, state: FSMContext):
    await state.update_data(new_ru=message.text.strip())
    await state.set_state(AdminStates.edit_btn_name_tj)
    await message.answer("✏️ Теперь введите название кнопки на <b>таджикском</b>:", parse_mode=ParseMode.HTML)

@router.message(AdminStates.edit_btn_name_tj)
async def msg_btn_name_tj(message: Message, state: FSMContext):
    data = await state.get_data()
    bid = data["edit_bid"]
    await db.execute("UPDATE buttons SET name_ru=?, name_tj=? WHERE id=?", (data["new_ru"], message.text.strip(), bid))
    await state.clear()
    await message.answer("✅ Название кнопки обновлено!", reply_markup=back_kb(f"admbtn:{bid}"))


@router.callback_query(F.data == "adm:sections")
async def cb_adm_sections(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    secs = [
        ("main", "🏠 Главное меню"),
        ("games", "🎮 Раздел Игры"),
        ("tg_services", "⭐ Раздел Telegram"),
        ("profile", "👤 Профиль"),
        ("orders", "📦 Мои заказы"),
        ("promo", "🎟 Промокод"),
        ("ref", "🤝 Рефералы"),
        ("support", "🆘 Поддержка"),
        ("create_bot", "🤖 Создать бота"),
    ]
    rows = [[mk_btn(text=title, callback_data=f"admsec:{key}")] for key, title in secs]
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:main")])
    await show_screen(call, "🖼 <b>Оформление разделов (фото + текст)</b>\nВыберите раздел:", InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("admsec:"))
async def cb_adm_sec_item(call: CallbackQuery, state: FSMContext):
    key = call.data.split(":")[1]
    await state.update_data(sec_key=key)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="🖼 Загрузить фото", callback_data=f"secedit:photo:{key}", style="primary")],
            [mk_btn(text="📝 Изменить текст", callback_data=f"secedit:text:{key}")],
            [mk_btn(text="🗑 Удалить фото и текст", callback_data=f"secedit:clear:{key}", style="danger")],
            [mk_btn(text="⬅️ Назад", callback_data="adm:sections")],
        ]
    )
    await show_screen(call, f"⚙️ Оформление раздела <b>{key}</b>:", kb)

@router.callback_query(F.data.startswith("secedit:"))
async def cb_sec_edit(call: CallbackQuery, state: FSMContext):
    _, act, key = call.data.split(":")
    await state.update_data(sec_key=key)
    if act == "clear":
        await db.execute("DELETE FROM sections WHERE sec_key=?", (key,))
        await call.answer("✅ Оформление очищено!", show_alert=True)
        await cb_adm_sec_item(call.model_copy(update={"data": f"admsec:{key}"}), state)
    elif act == "photo":
        await state.set_state(AdminStates.edit_sec_photo)
        await show_screen(call, "📸 Отправьте фото для этого раздела:", back_kb(f"admsec:{key}"))
    elif act == "text":
        await state.set_state(AdminStates.edit_sec_text_ru)
        await show_screen(call, "📝 Введите описание раздела на <b>русском</b>:", back_kb(f"admsec:{key}"))

@router.message(AdminStates.edit_sec_photo)
async def msg_sec_photo(message: Message, state: FSMContext):
    if not message.photo:
        await message.answer("❌ Отправьте именно фотографию!")
        return
    data = await state.get_data()
    key = data["sec_key"]
    await db.execute(
        "INSERT INTO sections (sec_key, photo_id) VALUES (?, ?) ON CONFLICT(sec_key) DO UPDATE SET photo_id=excluded.photo_id",
        (key, message.photo[-1].file_id),
    )
    await state.clear()
    await message.answer("✅ Фото раздела сохранено!", reply_markup=back_kb(f"admsec:{key}"))

@router.message(AdminStates.edit_sec_text_ru)
async def msg_sec_text_ru(message: Message, state: FSMContext):
    await state.update_data(cap_ru=message.text)
    await state.set_state(AdminStates.edit_sec_text_tj)
    await message.answer("📝 Теперь введите описание раздела на <b>таджикском</b>:", parse_mode=ParseMode.HTML)

@router.message(AdminStates.edit_sec_text_tj)
async def msg_sec_text_tj(message: Message, state: FSMContext):
    data = await state.get_data()
    key = data["sec_key"]
    await db.execute(
        "INSERT INTO sections (sec_key, caption_ru, caption_tj) VALUES (?, ?, ?) ON CONFLICT(sec_key) DO UPDATE SET caption_ru=excluded.caption_ru, caption_tj=excluded.caption_tj",
        (key, data["cap_ru"], message.text),
    )
    await state.clear()
    await message.answer("✅ Текст раздела сохранён!", reply_markup=back_kb(f"admsec:{key}"))

@router.callback_query(F.data == "adm:games")
async def cb_adm_games(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    games = await db.fetchall("SELECT * FROM games")
    rows = []
    for g in games:
        st = "🟢" if g["is_active"] else "🔴"
        rows.append([mk_btn(text=f"{st} {g['name_ru']}", callback_data=f"admg:{g['id']}")])
    rows.append([mk_btn(text="➕ Добавить игру", callback_data="admg_add", style="success")])
    rows.append([mk_btn(text="📈 Массовая наценка / скидка (%)", callback_data="admg_mass", style="primary")])
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:main")])
    await show_screen(call, "🎮 <b>Управление играми и товарами</b>\nВыберите игру:", InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data == "admg_mass")
async def cb_admg_mass(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.mass_price_pct)
    await show_screen(call, "📈 Введите процент изменения цен для <b>всех товаров</b> (например: <code>10</code> или <code>-5</code>):", back_kb("adm:games"))

@router.message(AdminStates.mass_price_pct)
async def msg_admg_mass(message: Message, state: FSMContext):
    try:
        pct = float((message.text or "").replace("%", "").replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число (например: 10 или -5):")
        return
    factor = 1.0 + pct / 100.0
    if factor <= 0:
        await message.answer("❌ Слишком большая скидка!")
        return
    await db.execute("UPDATE products SET price = ROUND(price * ?, 2)", (factor,))
    await state.clear()
    await message.answer(f"✅ Все цены пересчитаны на <b>{pct}%</b>!", reply_markup=back_kb("adm:games"), parse_mode=ParseMode.HTML)

@router.callback_query(F.data == "admg_add")
async def cb_admg_add(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.add_game_ru)
    await show_screen(call, "🎮 Введите название новой игры на <b>русском</b>:", back_kb("adm:games"))

@router.message(AdminStates.add_game_ru)
async def msg_admg_ru(message: Message, state: FSMContext):
    await state.update_data(g_ru=message.text.strip())
    await state.set_state(AdminStates.add_game_tj)
    await message.answer("🎮 Теперь введите название игры на <b>таджикском</b>:", parse_mode=ParseMode.HTML)

@router.message(AdminStates.add_game_tj)
async def msg_admg_tj(message: Message, state: FSMContext):
    data = await state.get_data()
    code = f"g_{int(datetime.now().timestamp())}"
    await db.execute(
        "INSERT INTO games (code, name_ru, name_tj, category, has_regions, id_type, is_active) VALUES (?, ?, ?, 'game', 0, 'digits', 1)",
        (code, data["g_ru"], message.text.strip()),
    )
    await state.clear()
    await message.answer("✅ Новая игра добавлена!", reply_markup=back_kb("adm:games"))

@router.callback_query(F.data.startswith("admg:"))
async def cb_adm_game_detail(call: CallbackQuery):
    gid = int(call.data.split(":")[1])
    g = await db.fetchone("SELECT * FROM games WHERE id=?", (gid,))
    if not g:
        return
    st_txt = "🔴 Выключить игру" if g["is_active"] else "🟢 Включить игру"
    rows = []
    if g["has_regions"]:
        regs = await db.fetchall("SELECT * FROM regions WHERE game_id=?", (gid,))
        for r in regs:
            rows.append([mk_btn(text=f"🌍 Регион: {r['name_ru']}", callback_data=f"admr:{gid}:{r['id']}", style="primary")])
    else:
        prods = await db.fetchall("SELECT * FROM products WHERE game_id=? AND region_id=0", (gid,))
        for p in prods:
            rows.append([mk_btn(text=f"💎 {p['name_ru']} — {p['price']}", callback_data=f"admp:{p['id']}")])
        rows.append([mk_btn(text="➕ Добавить товар", callback_data=f"admp_add:{gid}:0", style="success")])
    if g["category"] != "tg":
        rows.append([mk_btn(text="🌍 Добавить регион", callback_data=f"admg_reg:{gid}", style="success")])
    rows.append([mk_btn(text=st_txt, callback_data=f"admg_tog:{gid}")])
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:games")])
    await show_screen(call, f"🎮 <b>Управление: {g['name_ru']}</b>", InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("admr:"))
async def cb_adm_reg_prods(call: CallbackQuery):
    _, gid, rid = call.data.split(":")
    gid, rid = int(gid), int(rid)
    prods = await db.fetchall("SELECT * FROM products WHERE game_id=? AND region_id=?", (gid, rid))
    rows = [[mk_btn(text=f"💎 {p['name_ru']} — {p['price']}", callback_data=f"admp:{p['id']}")] for p in prods]
    rows.append([mk_btn(text="➕ Добавить товар в регион", callback_data=f"admp_add:{gid}:{rid}", style="success")])
    reg = await db.fetchone("SELECT * FROM regions WHERE id=?", (rid,))
    if reg:
        toggle = "🔴 Выключить регион" if reg["is_active"] else "🟢 Включить регион"
        rows.append([mk_btn(text=toggle, callback_data=f"admg_rtog:{gid}:{rid}")])
    rows.append([mk_btn(text="⬅️ Назад", callback_data=f"admg:{gid}")])
    await show_screen(call, "🌍 <b>Товары региона:</b>", InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("admg_reg:"))
async def cb_adm_region_add(call: CallbackQuery, state: FSMContext):
    gid = int(call.data.split(":")[1])
    await state.update_data(add_gid=gid)
    await state.set_state(AdminStates.add_region_ru)
    await show_screen(call, "🌍 Введите название региона на <b>русском</b> (можно с флагом):", back_kb(f"admg:{gid}"))

@router.message(AdminStates.add_region_ru)
async def msg_adm_region_ru(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if not name or set(name) & set("<>&"):
        await message.answer("❌ Введите название без символов < > &")
        return
    await state.update_data(r_ru=name)
    await state.set_state(AdminStates.add_region_tj)
    await message.answer("🌍 Теперь название региона на <b>таджикском</b>:", parse_mode=ParseMode.HTML)

@router.message(AdminStates.add_region_tj)
async def msg_adm_region_tj(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if not name or set(name) & set("<>&"):
        await message.answer("❌ Введите название без символов < > &")
        return
    data = await state.get_data()
    gid = data["add_gid"]
    await state.clear()
    rid = await db.execute(
        "INSERT INTO regions (game_id, name_ru, name_tj, is_active) VALUES (?, ?, ?, 1)", (gid, data["r_ru"], name)
    )
    text = "✅ Регион добавлен!"
    game = await db.fetchone("SELECT * FROM games WHERE id=?", (gid,))
    if not game["has_regions"]:
        # Без этого старые товары игры пропали бы из списка.
        await db.execute("UPDATE products SET region_id=? WHERE game_id=? AND region_id=0", (rid, gid))
        await db.execute("UPDATE games SET has_regions=1 WHERE id=?", (gid,))
        text += " Прежние товары игры перенесены в него."
    choices = await donatix.region_choices(gid)
    rows = [[mk_btn(text=title, callback_data=f"admg_rcat:{rid}:{cat}", style="primary")] for cat, title in choices]
    if choices:
        text += "\n\nКакой это регион в Donatix? От этого зависят авто-выдача и проверка ID. Если нужного нет, нажмите «Назад»: регион будет ручным."
    else:
        text += "\n\n✋ Подходящих категорий Donatix не найдено (или не введён ключ): товары этого региона выдаются вручную."
    rows.append([mk_btn(text="⬅️ Назад", callback_data=f"admg:{gid}")])
    await message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("admg_rcat:"))
async def cb_adm_region_category(call: CallbackQuery):
    _, rid, category = call.data.split(":", 2)
    reg = await db.fetchone("SELECT * FROM regions WHERE id=?", (int(rid),))
    if not reg:
        return
    await db.execute("INSERT OR REPLACE INTO dx_region (region_id, category_id) VALUES (?, ?)", (reg["id"], category))
    await call.answer("⏳ Привязываю...")
    for p in await db.fetchall("SELECT id FROM products WHERE region_id=?", (reg["id"],)):
        await donatix.auto_map(only=p["id"])
    await show_screen(call, "✅ Регион связан с Donatix. Новые товары в нём будут авто, если совпадут количество и валюта.", back_kb(f"admg:{reg['game_id']}"))

@router.callback_query(F.data.startswith("admg_rtog:"))
async def cb_adm_region_toggle(call: CallbackQuery):
    _, gid, rid = call.data.split(":")
    await db.execute("UPDATE regions SET is_active = 1 - is_active WHERE id=?", (int(rid),))
    await cb_adm_reg_prods(call.model_copy(update={"data": f"admr:{gid}:{rid}"}))

@router.callback_query(F.data.startswith("admg_tog:"))
async def cb_admg_tog(call: CallbackQuery):
    gid = int(call.data.split(":")[1])
    g = await db.fetchone("SELECT * FROM games WHERE id=?", (gid,))
    await db.execute("UPDATE games SET is_active=? WHERE id=?", (0 if g["is_active"] else 1, gid))
    await cb_adm_game_detail(call.model_copy(update={"data": f"admg:{gid}"}))

@router.callback_query(F.data.startswith("admp_add:"))
async def cb_admp_add(call: CallbackQuery, state: FSMContext):
    _, gid, rid = call.data.split(":")
    await state.update_data(add_gid=int(gid), add_rid=int(rid))
    await state.set_state(AdminStates.add_prod_ru)
    await show_screen(call, "💎 Введите название товара на <b>русском</b>:", back_kb(f"admg:{gid}"))

@router.message(AdminStates.add_prod_ru)
async def msg_admp_ru(message: Message, state: FSMContext):
    await state.update_data(p_ru=message.text.strip())
    await state.set_state(AdminStates.add_prod_tj)
    await message.answer("💎 Теперь введите название товара на <b>таджикском</b>:", parse_mode=ParseMode.HTML)

@router.message(AdminStates.add_prod_tj)
async def msg_admp_tj(message: Message, state: FSMContext):
    await state.update_data(p_tj=message.text.strip())
    await state.set_state(AdminStates.add_prod_price)
    await message.answer("💵 Введите цену товара (число):")

@router.message(AdminStates.add_prod_price)
async def msg_admp_price(message: Message, state: FSMContext):
    try:
        pr = round(float((message.text or "").replace(",", ".")), 2)
    except ValueError:
        await message.answer("❌ Введите число!")
        return
    data = await state.get_data()
    pid = await db.execute(
        "INSERT INTO products (game_id, region_id, name_ru, name_tj, price, is_active) VALUES (?, ?, ?, ?, ?, 1)",
        (data["add_gid"], data["add_rid"], data["p_ru"], data["p_tj"], pr),
    )
    await state.clear()
    text = "✅ Товар добавлен!"
    if donatix.get_key():
        done, _ = await donatix.auto_map(only=pid)
        text += f"\n🤖 Автовыдача включена: {done[0]}" if done else "\n✋ Выдаётся вручную: такого товара у поставщика не нашлось."
    await message.answer(html.escape(text), reply_markup=back_kb(f"admg:{data['add_gid']}"))

@router.callback_query(F.data.startswith("admp:"))
async def cb_admp_detail(call: CallbackQuery):
    pid = int(call.data.split(":")[1])
    p = await db.fetchone("SELECT * FROM products WHERE id=?", (pid,))
    if not p:
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="💵 Изменить цену", callback_data=f"admp_pr:{pid}", style="primary")],
            [mk_btn(text="🗑 Удалить товар", callback_data=f"admp_del:{pid}", style="danger")],
            [mk_btn(text="⬅️ Назад", callback_data=f"admg:{p['game_id']}")],
        ]
    )
    await show_screen(call, f"💎 <b>{p['name_ru']}</b>\n💵 Текущая цена: <b>{p['price']}</b>", kb)

@router.callback_query(F.data.startswith("admp_pr:"))
async def cb_admp_pr(call: CallbackQuery, state: FSMContext):
    pid = int(call.data.split(":")[1])
    await state.update_data(edit_pid=pid)
    await state.set_state(AdminStates.edit_prod_price)
    await show_screen(call, "💵 Введите новую цену товара:", back_kb(f"admp:{pid}"))

@router.message(AdminStates.edit_prod_price)
async def msg_admp_pr(message: Message, state: FSMContext):
    try:
        pr = round(float((message.text or "").replace(",", ".")), 2)
    except ValueError:
        await message.answer("❌ Введите число!")
        return
    data = await state.get_data()
    pid = data["edit_pid"]
    await db.execute("UPDATE products SET price=? WHERE id=?", (pr, pid))
    await state.clear()
    await message.answer("✅ Цена обновлена!", reply_markup=back_kb(f"admp:{pid}"))

@router.callback_query(F.data.startswith("admp_del:"))
async def cb_admp_del(call: CallbackQuery):
    pid = int(call.data.split(":")[1])
    p = await db.fetchone("SELECT * FROM products WHERE id=?", (pid,))
    if not p:
        return
    await db.execute("DELETE FROM products WHERE id=?", (pid,))
    await cb_adm_game_detail(call.model_copy(update={"data": f"admg:{p['game_id']}"}))

@router.callback_query(F.data == "adm:banks")
async def cb_adm_banks(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    banks = await db.fetchall("SELECT * FROM banks")
    rows = []
    for b in banks:
        st = "🟢" if b["is_active"] else "🔴"
        rows.append([mk_btn(text=f"{st} {b['name']}", callback_data=f"admbnk:{b['id']}")])
    rows.append([mk_btn(text="➕ Добавить реквизит", callback_data="admbnk_add", style="success")])
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:main")])
    await show_screen(call, "💳 <b>Управление реквизитами</b>\nВыберите банк:", InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data == "admbnk_add")
async def cb_admbnk_add(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.add_bank_name)
    await show_screen(call, "🏦 Введите название банка (например: Т-Банк):", back_kb("adm:banks"))

@router.message(AdminStates.add_bank_name)
async def msg_admbnk_name(message: Message, state: FSMContext):
    await state.update_data(b_name=message.text.strip())
    await state.set_state(AdminStates.add_bank_details)
    await message.answer("💳 Введите номер карты или телефона (СБП):")

@router.message(AdminStates.add_bank_details)
async def msg_admbnk_det(message: Message, state: FSMContext):
    await state.update_data(b_det=message.text.strip())
    await state.set_state(AdminStates.add_bank_holder)
    await message.answer("👤 Введите имя получателя:")

@router.message(AdminStates.add_bank_holder)
async def msg_admbnk_hol(message: Message, state: FSMContext):
    data = await state.get_data()
    await db.execute("INSERT INTO banks (name, details, holder, is_active) VALUES (?, ?, ?, 1)", (data["b_name"], data["b_det"], message.text.strip()))
    await state.clear()
    await message.answer("✅ Реквизит добавлен!", reply_markup=back_kb("adm:banks"))

@router.callback_query(F.data.startswith("admbnk:"))
async def cb_admbnk_detail(call: CallbackQuery):
    bid = int(call.data.split(":")[1])
    b = await db.fetchone("SELECT * FROM banks WHERE id=?", (bid,))
    if not b:
        return
    st_txt = "🔴 Выключить" if b["is_active"] else "🟢 Включить"
    txt = f"🏦 <b>{b['name']}</b>\n<blockquote>💳 Реквизиты: <code>{b['details']}</code>\n👤 Получатель: <b>{b['holder']}</b></blockquote>"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="✏️ Изменить номер / получателя", callback_data=f"bnked:{bid}", style="primary")],
            [mk_btn(text=st_txt, callback_data=f"bnktog:{bid}")],
            [mk_btn(text="🎨 Цвет кнопки банка", callback_data=f"bnkcol:{bid}:show")],
            [mk_btn(text="🗑 Удалить", callback_data=f"bnkdel:{bid}", style="danger")],
            [mk_btn(text="⬅️ Назад", callback_data="adm:banks")],
        ]
    )
    await show_screen(call, txt, kb)

@router.callback_query(F.data.startswith("bnkcol:"))
async def cb_bnk_color(call: CallbackQuery):
    _, bid, col = call.data.split(":")
    if col != "show":
        await set_single_color(f"pay:bank:{bid}", col)
        await call.answer("✅ Цвет сохранён")
        await cb_admbnk_detail(call.model_copy(update={"data": f"admbnk:{bid}"}))
        return
    cb = f"bnkcol:{bid}:"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="🟦 Синий", callback_data=cb + "primary", style="primary"), mk_btn(text="🟩 Зелёный", callback_data=cb + "success", style="success")],
            [mk_btn(text="🟥 Красный", callback_data=cb + "danger", style="danger"), mk_btn(text="⬜️ Стандартный", callback_data=cb + "none")],
            [mk_btn(text="⬅️ Назад", callback_data=f"admbnk:{bid}")],
        ]
    )
    await show_screen(call, "🎨 Выберите цвет кнопки этого банка:", kb)

@router.callback_query(F.data.startswith("bnktog:"))
async def cb_bnk_tog(call: CallbackQuery):
    bid = int(call.data.split(":")[1])
    b = await db.fetchone("SELECT * FROM banks WHERE id=?", (bid,))
    await db.execute("UPDATE banks SET is_active=? WHERE id=?", (0 if b["is_active"] else 1, bid))
    await cb_admbnk_detail(call.model_copy(update={"data": f"admbnk:{bid}"}))

@router.callback_query(F.data.startswith("bnkdel:"))
async def cb_bnk_del(call: CallbackQuery):
    bid = int(call.data.split(":")[1])
    await db.execute("DELETE FROM banks WHERE id=?", (bid,))
    await cb_adm_banks(call)

@router.callback_query(F.data.startswith("bnked:"))
async def cb_bnk_ed(call: CallbackQuery, state: FSMContext):
    bid = int(call.data.split(":")[1])
    await state.update_data(edit_bid=bid)
    await state.set_state(AdminStates.edit_bank_details)
    await show_screen(call, "💳 Отправьте новые реквизиты в формате:\n<code>Номер | Получатель</code>", back_kb(f"admbnk:{bid}"))

@router.message(AdminStates.edit_bank_details)
async def msg_bnk_ed(message: Message, state: FSMContext):
    parts = (message.text or "").split("|")
    det = parts[0].strip()
    hol = parts[1].strip() if len(parts) > 1 else "Получатель"
    data = await state.get_data()
    bid = data["edit_bid"]
    await db.execute("UPDATE banks SET details=?, holder=? WHERE id=?", (det, hol, bid))
    await state.clear()
    await message.answer("✅ Реквизиты обновлены!", reply_markup=back_kb(f"admbnk:{bid}"))

@router.callback_query(F.data == "adm:promos")
async def cb_adm_promos(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    promos = await db.fetchall("SELECT * FROM promocodes")
    rows = []
    for p in promos:
        t_lbl = f"+{p['value']}" if p["ptype"] == "balance" else f"-{p['value']}%"
        rows.append([mk_btn(text=f"🎟 {p['code']} ({t_lbl}, ост: {p['uses_left']})", callback_data=f"prmdel:{p['code']}")])
    rows.append([mk_btn(text="➕ Промокод на баланс", callback_data="prmadd:balance", style="success")])
    rows.append([mk_btn(text="➕ Промокод на скидку (%)", callback_data="prmadd:discount", style="primary")])
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:main")])
    await show_screen(call, "🎟 <b>Промокоды</b>\nНажмите на промокод для удаления:", InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("prmdel:"))
async def cb_prm_del(call: CallbackQuery):
    code = call.data.split(":")[1]
    await db.execute("DELETE FROM promocodes WHERE code=?", (code,))
    await cb_adm_promos(call)

@router.callback_query(F.data.startswith("prmadd:"))
async def cb_prm_add(call: CallbackQuery, state: FSMContext):
    ptype = call.data.split(":")[1]
    await state.update_data(ptype=ptype)
    await state.set_state(AdminStates.add_promo_code)
    await show_screen(call, "🎟 Введите название промокода:", back_kb("adm:promos"))

@router.message(AdminStates.add_promo_code)
async def msg_prm_code(message: Message, state: FSMContext):
    await state.update_data(pcode=message.text.strip().upper())
    await state.set_state(AdminStates.add_promo_val)
    await message.answer("💵 Введите сумму бонуса или процент скидки (число):")

@router.message(AdminStates.add_promo_val)
async def msg_prm_val(message: Message, state: FSMContext):
    try:
        val = float((message.text or "").replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число!")
        return
    await state.update_data(pval=val)
    await state.set_state(AdminStates.add_promo_uses)
    await message.answer("🔢 На сколько активаций создать промокод (например: <code>20</code>)?", parse_mode=ParseMode.HTML)

@router.message(AdminStates.add_promo_uses)
async def msg_prm_uses(message: Message, state: FSMContext):
    if not (message.text or "").isdigit():
        await message.answer("❌ Введите целое число активаций!")
        return
    uses = int(message.text)
    data = await state.get_data()
    await db.execute("INSERT OR REPLACE INTO promocodes (code, ptype, value, uses_left, is_active) VALUES (?, ?, ?, ?, 1)", (data["pcode"], data["ptype"], data["pval"], uses))
    await state.clear()
    await message.answer(f"✅ Промокод <b>{data['pcode']}</b> на {uses} активаций создан!", reply_markup=back_kb("adm:promos"), parse_mode=ParseMode.HTML)

@router.callback_query(F.data == "adm:mail")
async def cb_adm_mail(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="📣 Рассылка всем пользователям", callback_data="mail:all", style="primary")],
            [mk_btn(text="✉️ Написать одному (ID / @username)", callback_data="mail:one")],
            [mk_btn(text="⬅️ Назад", callback_data="adm:main")],
        ]
    )
    await show_screen(call, "📢 <b>Рассылка и личные сообщения</b>", kb)

@router.callback_query(F.data == "mail:all")
async def cb_mail_all(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.broadcast_all)
    await show_screen(call, "📣 Отправьте сообщение для рассылки всем пользователям:", back_kb("adm:mail"))

@router.message(AdminStates.broadcast_all)
async def msg_mail_all(message: Message, state: FSMContext):
    await state.clear()
    users = await db.fetchall("SELECT user_id FROM users WHERE is_banned=0")
    ok_cnt = 0
    for u in users:
        try:
            await message.copy_to(chat_id=u["user_id"])
            ok_cnt += 1
            await asyncio.sleep(0.04)
        except Exception:
            pass
    await message.answer(f"✅ Рассылка завершена! Доставлено: <b>{ok_cnt}</b> из {len(users)}.", reply_markup=back_kb("adm:main"), parse_mode=ParseMode.HTML)

@router.callback_query(F.data == "mail:one")
async def cb_mail_one(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.dm_user_target)
    await show_screen(call, "👤 Введите <code>ID</code> или <code>@username</code> пользователя:", back_kb("adm:mail"))

@router.message(AdminStates.dm_user_target)
async def msg_mail_one_t(message: Message, state: FSMContext):
    q = (message.text or "").strip().lstrip("@")
    u = await db.fetchone("SELECT * FROM users WHERE user_id=? OR LOWER(username)=LOWER(?)", (q if q.isdigit() else -1, q))
    if not u:
        await message.answer("❌ Пользователь не найден!")
        return
    await state.update_data(dm_uid=u["user_id"])
    await state.set_state(AdminStates.dm_user_text)
    await message.answer(f"✉️ Отправьте сообщение для <code>{u['user_id']}</code>:", parse_mode=ParseMode.HTML)

@router.message(AdminStates.dm_user_text)
async def msg_mail_one_send(message: Message, state: FSMContext):
    data = await state.get_data()
    uid = data["dm_uid"]
    await state.clear()
    try:
        await message.copy_to(chat_id=uid)
        await message.answer("✅ Сообщение отправлено!", reply_markup=back_kb("adm:mail"))
    except Exception as e:
        await message.answer(f"❌ Не удалось отправить: {e}", reply_markup=back_kb("adm:mail"))


@router.callback_query(F.data == "adm:users")
async def cb_adm_users(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="💰 Управление балансом / Досье", callback_data="usr:search", style="primary")],
            [mk_btn(text="🕵️‍♂️ ЧС игровых ID", callback_data="usr:ban_gid")],
            [mk_btn(text="⬅️ Назад", callback_data="adm:main")],
        ]
    )
    await show_screen(call, "👥 <b>Пользователи и управление балансом</b>", kb)

@router.callback_query(F.data == "usr:ban_gid")
async def cb_usr_ban_gid(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.ban_game_id)
    await show_screen(call, "🕵️‍♂️ Введите игровой ID для добавления или удаления из чёрного списка:", back_kb("adm:users"))

@router.message(AdminStates.ban_game_id)
async def msg_usr_ban_gid(message: Message, state: FSMContext):
    gid = (message.text or "").strip()
    ex = await db.fetchone("SELECT 1 FROM banned_game_ids WHERE player_id=?", (gid,))
    if ex:
        await db.execute("DELETE FROM banned_game_ids WHERE player_id=?", (gid,))
        res = f"✅ Игровой ID <code>{gid}</code> убран из ЧС."
    else:
        await db.execute("INSERT INTO banned_game_ids (player_id) VALUES (?)", (gid,))
        res = f"🚫 Игровой ID <code>{gid}</code> добавлен в ЧС."
    await state.clear()
    await message.answer(res, reply_markup=back_kb("adm:users"), parse_mode=ParseMode.HTML)

@router.callback_query(F.data == "usr:search")
async def cb_usr_search(call: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.user_search)
    await show_screen(call, "🔎 Введите <code>ID</code> или <code>@username</code> пользователя:", back_kb("adm:users"))

@router.message(AdminStates.user_search)
async def msg_usr_search(message: Message, state: FSMContext):
    q = (message.text or "").strip().lstrip("@")
    u = await db.fetchone("SELECT * FROM users WHERE user_id=? OR LOWER(username)=LOWER(?)", (q if q.isdigit() else -1, q))
    if not u:
        await message.answer("❌ Пользователь не найден!")
        return
    await state.clear()
    await send_user_dossier(message, u["user_id"])

async def send_user_dossier(target: Message | CallbackQuery, uid: int):
    u = await db.get_user(uid)
    cur = await db.get_setting("currency", "₽")
    pids = await db.fetchall("SELECT DISTINCT player_id FROM orders WHERE user_id=? AND player_id!=''", (uid,))
    pid_list = ", ".join(p["player_id"] for p in pids) or "нет"
    txt = (
        f"👤 <b>Карточка пользователя</b>\n"
        f"<blockquote>Имя: <b>{u['full_name']}</b> (@{u['username'] or 'нет'})\n"
        f"🆔 ID: <code>{u['user_id']}</code>\n"
        f"💰 Баланс: <b>{round(u['balance'], 2)} {cur}</b>\n"
        f"🛒 Потрачено: <b>{round(u['total_spent'], 2)} {cur}</b>\n"
        f"🎮 Игровые ID: <code>{pid_list}</code>\n"
        f"👮‍♂️ Роль: <b>{u['role']}</b> | 🚫 Бан: <b>{'ДА' if u['is_banned'] else 'Нет'}</b></blockquote>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                mk_btn(text="➕ Пополнить баланс", callback_data=f"ud_bal:add:{uid}", style="success"),
                mk_btn(text="➖ Списать баланс", callback_data=f"ud_bal:sub:{uid}", style="danger"),
            ],
            [
                mk_btn(text="🚫 Бан / Разбан", callback_data=f"ud_ban:{uid}"),
                mk_btn(text="👮‍♂️ Модератор Вкл/Выкл", callback_data=f"ud_mod:{uid}"),
            ],
            [mk_btn(text="⬅️ Назад", callback_data="adm:users")],
        ]
    )
    await show_screen(target, txt, kb)

@router.callback_query(F.data.startswith("ud_ban:"))
async def cb_ud_ban(call: CallbackQuery):
    uid = int(call.data.split(":")[1])
    u = await db.get_user(uid)
    await db.update_user(uid, is_banned=0 if u["is_banned"] else 1, fake_strikes=0)
    await send_user_dossier(call, uid)

@router.callback_query(F.data.startswith("ud_mod:"))
async def cb_ud_mod(call: CallbackQuery):
    uid = int(call.data.split(":")[1])
    u = await db.get_user(uid)
    await db.update_user(uid, role="user" if u["role"] == "mod" else "mod")
    await send_user_dossier(call, uid)

@router.callback_query(F.data.startswith("ud_bal:"))
async def cb_ud_bal(call: CallbackQuery, state: FSMContext):
    _, mode, uid = call.data.split(":")
    uid = int(uid)
    await state.update_data(bal_uid=uid, bal_mode=mode)
    await state.set_state(AdminStates.user_bal_delta)
    lbl = "пополнения" if mode == "add" else "списания"
    await show_screen(call, f"💰 Введите сумму {lbl} баланса (число):", back_kb("adm:users"))

@router.message(AdminStates.user_bal_delta)
async def msg_ud_bal(message: Message, state: FSMContext):
    try:
        amt = abs(round(float((message.text or "").replace(",", ".")), 2))
    except ValueError:
        await message.answer("❌ Введите число!")
        return
    data = await state.get_data()
    uid = data["bal_uid"]
    delta = amt if data["bal_mode"] == "add" else -amt
    await db.change_balance(uid, delta)
    await state.clear()
    cur = await db.get_setting("currency", "₽")
    try:
        if delta > 0:
            await bot.send_message(uid, f"💰 Администратор пополнил ваш баланс на <b>+{amt} {cur}</b>!", parse_mode=ParseMode.HTML)
        else:
            await bot.send_message(uid, f"💸 С вашего баланса списано <b>{amt} {cur}</b> администратором.", parse_mode=ParseMode.HTML)
    except Exception:
        pass
    await send_user_dossier(message, uid)

@router.callback_query(F.data == "adm:cbots")
async def cb_adm_cbots(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    bots = await db.fetchall("SELECT * FROM child_bots")
    rows = []
    for b in bots:
        st = "🟢" if b["is_active"] else "🔴"
        rows.append([mk_btn(text=f"{st} @{b['bot_username']} (ID: {b['owner_id']})", callback_data=f"admcbot:{b['id']}")])
    rows.append([mk_btn(text="⬅️ Назад", callback_data="adm:main")])
    await show_screen(call, f"🤖 <b>Дочерние боты пользователей ({len(bots)})</b>", InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith("admcbot:"))
async def cb_adm_cbot_item(call: CallbackQuery):
    bid = int(call.data.split(":")[1])
    b = await db.fetchone("SELECT * FROM child_bots WHERE id=?", (bid,))
    if not b:
        return
    owner = await db.get_user(b["owner_id"])
    bal = round(owner["balance"], 2) if owner else 0
    st_btn = "🔴 Остановить бота" if b["is_active"] else "🟢 Запустить бота"
    txt = f"🤖 <b>Бот @{b['bot_username']}</b>\n<blockquote>👤 Владелец: <code>{b['owner_id']}</code>\n💰 Баланс в {BOT_TITLE}: <b>{bal}</b>\n📦 Заказов: <b>{b['total_orders']}</b></blockquote>"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text=st_btn, callback_data=f"cb_tog:{bid}", style="primary")],
            [mk_btn(text="🗑 Удалить бота", callback_data=f"cb_del:{bid}", style="danger")],
            [mk_btn(text="⬅️ Назад", callback_data="adm:cbots")],
        ]
    )
    await show_screen(call, txt, kb)

@router.callback_query(F.data.startswith("cb_tog:"))
async def cb_cbot_tog(call: CallbackQuery):
    bid = int(call.data.split(":")[1])
    b = await db.fetchone("SELECT * FROM child_bots WHERE id=?", (bid,))
    if not b:
        return
    new_st = 0 if b["is_active"] else 1
    await db.execute("UPDATE child_bots SET is_active=? WHERE id=?", (new_st, bid))
    if new_st == 1:
        await start_child_bot_instance(bid, b["token"])
    else:
        await stop_child_bot_instance(bid)
    await cb_adm_cbot_item(call.model_copy(update={"data": f"admcbot:{bid}"}))

@router.callback_query(F.data.startswith("cb_del:"))
async def cb_cbot_del(call: CallbackQuery):
    bid = int(call.data.split(":")[1])
    await stop_child_bot_instance(bid)
    await db.execute("DELETE FROM child_bots WHERE id=?", (bid,))
    await cb_adm_cbots(call)

@router.callback_query(F.data == "adm:links")
async def cb_adm_links(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    op_on = await db.get_setting("op_enabled", "0")
    op_ch = await db.get_setting("op_channel", "не задан")
    rev = await db.get_setting("reviews_channel", "не задан")
    rules = await db.get_setting("rules_link", "не задан")
    txt = f"🔗 <b>Ссылки и обязательная подписка</b>\n<blockquote>📢 ОП: <b>{'ВКЛ' if op_on == '1' else 'ВЫКЛ'}</b> ({op_ch})\n⭐️ Отзывы: <code>{rev}</code>\n📜 Правила: <code>{rules}</code></blockquote>"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="📢 ОП Вкл/Выкл", callback_data="lnk:op_tog"), mk_btn(text="✏️ Канал ОП", callback_data="lnk:set:op_channel")],
            [mk_btn(text="⭐️ Канал отзывов", callback_data="lnk:set:reviews_channel"), mk_btn(text="📜 Правила", callback_data="lnk:set:rules_link")],
            [mk_btn(text="⬅️ Назад", callback_data="adm:main")],
        ]
    )
    await show_screen(call, txt, kb)

@router.callback_query(F.data == "lnk:op_tog")
async def cb_lnk_op_tog(call: CallbackQuery):
    cur_v = await db.get_setting("op_enabled", "0")
    await db.set_setting("op_enabled", "0" if cur_v == "1" else "1")
    await cb_adm_links(call)

@router.callback_query(F.data.startswith("lnk:set:"))
async def cb_lnk_set(call: CallbackQuery, state: FSMContext):
    key = call.data.split(":")[2]
    await state.update_data(link_key=key)
    await state.set_state(AdminStates.set_link_val)
    await show_screen(call, "🔗 Отправьте ссылку (<code>https://t.me...</code>) или <code>@username</code>:", back_kb("adm:links"))

@router.message(AdminStates.set_link_val)
async def msg_lnk_set(message: Message, state: FSMContext):
    data = await state.get_data()
    await db.set_setting(data["link_key"], (message.text or "").strip())
    await state.clear()
    await message.answer("✅ Сохранено!", reply_markup=back_kb("adm:links"))

@router.callback_query(F.data == "adm:modes")
async def cb_adm_modes(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    p_bal = await db.get_setting("pay_balance", "1")
    p_crd = await db.get_setting("pay_card", "1")
    slp = await db.get_setting("sleep_enabled", "0")
    s_st = await db.get_setting("sleep_start", "01:00")
    s_en = await db.get_setting("sleep_end", "08:00")
    ref_b = await db.get_setting("ref_bonus", "3.0")
    min_d = await db.get_setting("min_deposit", "50.0")
    txt = f"⚙️ <b>Режимы и лимиты</b>\n<blockquote>💰 Баланс: <b>{'ВКЛ' if p_bal == '1' else 'ВЫКЛ'}</b> | 💳 Карты: <b>{'ВКЛ' if p_crd == '1' else 'ВЫКЛ'}</b>\n🌙 Ночь: <b>{'ВКЛ' if slp == '1' else 'ВЫКЛ'}</b> ({s_st}–{s_en})\n🤝 Реф. бонус: <b>{ref_b}</b> | Мин. пополнение: <b>{min_d}</b></blockquote>"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [mk_btn(text="💰 Баланс Вкл/Выкл", callback_data="mod:tog:pay_balance"), mk_btn(text="💳 Карты Вкл/Выкл", callback_data="mod:tog:pay_card")],
            [mk_btn(text="🌙 Ночь Вкл/Выкл", callback_data="mod:tog:sleep_enabled"), mk_btn(text="⏰ Время сна", callback_data="mod:set:sleep_time")],
            [mk_btn(text="🤝 Бонус друга", callback_data="mod:set:ref_bonus"), mk_btn(text="💵 Мин. пополнение", callback_data="mod:set:min_deposit")],
            [mk_btn(text="🔔 Порог баланса Donatix", callback_data="mod:set:dx_low_balance")],
            [mk_btn(text="⬅️ Назад", callback_data="adm:main")],
        ]
    )
    await show_screen(call, txt, kb)

@router.callback_query(F.data.startswith("mod:tog:"))
async def cb_mod_tog(call: CallbackQuery):
    key = call.data.split(":")[2]
    cur_v = await db.get_setting(key, "1")
    await db.set_setting(key, "0" if cur_v == "1" else "1")
    await cb_adm_modes(call)

@router.callback_query(F.data.startswith("mod:set:"))
async def cb_mod_set(call: CallbackQuery, state: FSMContext):
    key = call.data.split(":")[2]
    await state.update_data(mod_key=key)
    if key == "sleep_time":
        await state.set_state(AdminStates.set_sleep_time)
        await show_screen(call, "⏰ Введите время (например: <code>01:00-08:00</code>):", back_kb("adm:modes"))
    elif key == "ref_bonus":
        await state.set_state(AdminStates.set_ref_bonus)
        await show_screen(call, "🤝 Введите бонус за друга (число):", back_kb("adm:modes"))
    elif key == "min_deposit":
        await state.set_state(AdminStates.set_min_dep)
        await show_screen(call, "💵 Введите минимальную сумму пополнения:", back_kb("adm:modes"))
    elif key == "dx_low_balance":
        limit = await db.get_setting("dx_low_balance", "5.0")
        await state.set_state(AdminStates.set_dx_low)
        await show_screen(call, f"🔔 Сейчас предупреждаю при балансе <b>{limit} USD</b> и ниже. Введите новый порог (число):", back_kb("adm:modes"))

@router.message(AdminStates.set_sleep_time)
async def msg_mod_sleep(message: Message, state: FSMContext):
    parts = (message.text or "").split("-")
    if len(parts) != 2:
        await message.answer("❌ Формат: <code>01:00-08:00</code>", parse_mode=ParseMode.HTML)
        return
    await db.set_setting("sleep_start", parts[0].strip())
    await db.set_setting("sleep_end", parts[1].strip())
    await state.clear()
    await message.answer("✅ Сохранено!", reply_markup=back_kb("adm:modes"))

@router.message(AdminStates.set_ref_bonus)
async def msg_mod_ref(message: Message, state: FSMContext):
    try:
        val = float((message.text or "").replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число!")
        return
    await db.set_setting("ref_bonus", str(val))
    await state.clear()
    await message.answer("✅ Сохранено!", reply_markup=back_kb("adm:modes"))

@router.message(AdminStates.set_dx_low)
async def msg_mod_dx_low(message: Message, state: FSMContext):
    try:
        val = float((message.text or "").replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число!")
        return
    await db.set_setting("dx_low_balance", str(val))
    await db.set_setting("dx_low_sent", "0")
    await state.clear()
    await message.answer("✅ Сохранено!", reply_markup=back_kb("adm:modes"))

@router.message(AdminStates.set_min_dep)
async def msg_mod_mindep(message: Message, state: FSMContext):
    try:
        val = float((message.text or "").replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число!")
        return
    await db.set_setting("min_deposit", str(val))
    await state.clear()
    await message.answer("✅ Сохранено!", reply_markup=back_kb("adm:modes"))

@router.callback_query(F.data == "adm:backup")
async def cb_adm_backup(call: CallbackQuery):
    if call.from_user.id != ADMIN_ID:
        return
    await call.answer("Готовлю резервную копию...")
    if os.path.exists(db.path):
        await bot.send_document(ADMIN_ID, FSInputFile(db.path), caption=f"💾 Резервная копия базы {BOT_TITLE}")
def build_child_router(bot_id: int) -> Router:
    cr = Router()

    async def get_cbot():
        return await db.fetchone("SELECT * FROM child_bots WHERE id=?", (bot_id,))

    @cr.message(CommandStart())
    async def c_start(message: Message, state: FSMContext):
        await state.clear()
        cb = await get_cbot()
        if not cb:
            return
        uid = message.from_user.id
        if not cb["is_active"] and uid != cb["owner_id"]:
            await message.answer("🔴 Магазин временно закрыт на техническое обслуживание.")
            return
        await db.execute(
            "INSERT OR IGNORE INTO child_users (bot_id, user_id, username) VALUES (?, ?, ?)",
            (bot_id, uid, message.from_user.username or ""),
        )
        rows = [
            [mk_btn(text="🛒 Каталог товаров", callback_data="c:cat", style="primary")],
            [
                mk_btn(text="📦 Мои заказы", callback_data="c:ords"),
                mk_btn(text="🆘 Помощь", callback_data="c:help"),
            ],
        ]
        if uid == cb["owner_id"]:
            rows.append([mk_btn(text="⚙️ Админ-панель", callback_data="ca:main", style="danger")])
        wel = cb["welcome_text"] if cb.get("welcome_text") else f"👋 Добро пожаловать в магазин <b>@{cb['bot_username']}</b>!\n<blockquote>Быстрое пополнение игровых валют и сервисов Telegram.</blockquote>"
        await message.answer(wel, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode=ParseMode.HTML)

    @cr.callback_query(F.data == "c:home")
    async def c_home(call: CallbackQuery, state: FSMContext):
        try:
            await call.message.delete()
        except Exception:
            pass
        await c_start(call.message.model_copy(update={"from_user": call.from_user}), state)

    @cr.callback_query(F.data == "c:ords")
    async def c_ords(call: CallbackQuery):
        cur = await db.get_setting("currency", "₽")
        ords = await db.fetchall("SELECT * FROM child_orders WHERE bot_id=? AND user_id=? ORDER BY id DESC LIMIT 10", (bot_id, call.from_user.id))
        if not ords:
            txt = "📦 У вас пока нет заказов."
        else:
            st_m = {"pending": "⏳ Проверяется", "sent": "⚙️ Выполняется", "done": "✅ Выполнен", "rejected": "❌ Отменён"}
            lines = ["📦 <b>Ваши последние заказы:</b>\n"]
            for o in ords:
                lines.append(f"• <b>{o['order_num']}</b> | {o['product_name']} | <b>{o['retail_amount']} {cur}</b> | {st_m.get(o['status'], o['status'])}")
            txt = "\n".join(lines)
        await call.message.edit_text(txt, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ Назад", callback_data="c:home")]]), parse_mode=ParseMode.HTML)

    @cr.callback_query(F.data == "c:help")
    async def c_help(call: CallbackQuery):
        cb = await get_cbot()
        sup = cb.get("support_contact") or "не указан владельцем"
        await call.message.edit_text(
            f"🆘 <b>Поддержка магазина @{cb['bot_username']}</b>\n<blockquote>По всем вопросам обращайтесь к администратору магазина: <b>{sup}</b></blockquote>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ Назад", callback_data="c:home")]]),
            parse_mode=ParseMode.HTML,
        )

    @cr.callback_query(F.data == "c:cat")
    async def c_cat(call: CallbackQuery):
        games = await db.fetchall("SELECT * FROM games WHERE is_active=1")
        rows = [[mk_btn(text=g["name_ru"], callback_data=f"c:game:{g['id']}", style="primary")] for g in games]
        rows.append([mk_btn(text="⬅️ Назад", callback_data="c:home")])
        await call.message.edit_text("🎮 <b>Выберите игру или сервис:</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode=ParseMode.HTML)

    @cr.callback_query(F.data.startswith("c:game:"))
    async def c_game(call: CallbackQuery):
        gid = int(call.data.split(":")[2])
        g = await db.fetchone("SELECT * FROM games WHERE id=?", (gid,))
        if not g:
            return
        if g["has_regions"]:
            regs = await db.fetchall("SELECT * FROM regions WHERE game_id=? AND is_active=1", (gid,))
            rows = [[mk_btn(text=r["name_ru"], callback_data=f"c:reg:{gid}:{r['id']}", style="primary")] for r in regs]
            rows.append([mk_btn(text="⬅️ Назад", callback_data="c:cat")])
            await call.message.edit_text("🌍 <b>Выберите регион:</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode=ParseMode.HTML)
        else:
            await c_show_prods(call, gid, 0, "c:cat")
    @cr.callback_query(F.data.startswith("c:reg:"))
    async def c_reg(call: CallbackQuery):
        _, _, gid, rid = call.data.split(":")
        await c_show_prods(call, int(gid), int(rid), f"c:game:{gid}")

    async def c_show_prods(call: CallbackQuery, gid: int, rid: int, back_to: str):
        cur = await db.get_setting("currency", "₽")
        prods = await db.fetchall("SELECT * FROM products WHERE game_id=? AND region_id=? AND is_active=1", (gid, rid))
        rows = []
        for p in prods:
            cp = await db.fetchone("SELECT * FROM child_products WHERE bot_id=? AND product_id=?", (bot_id, p["id"]))
            if cp and cp["is_active"] == 0:
                continue
            nm = cp["custom_name"] if (cp and cp["custom_name"]) else p["name_ru"]
            pr = cp["custom_price"] if (cp and cp["custom_price"] > 0) else p["price"]
            rows.append([mk_btn(text=f"{nm} — {pr} {cur}", callback_data=f"c:buy:{p['id']}", style="primary")])
        rows.append([mk_btn(text="⬅️ Назад", callback_data=back_to)])
        await call.message.edit_text("💎 <b>Выберите набор:</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode=ParseMode.HTML)

    @cr.callback_query(F.data.startswith("c:buy:"))
    async def c_buy(call: CallbackQuery, state: FSMContext):
        pid = int(call.data.split(":")[2])
        p = await db.fetchone("SELECT * FROM products WHERE id=?", (pid,))
        if not p:
            return
        g = await db.fetchone("SELECT * FROM games WHERE id=?", (p["game_id"],))
        cp = await db.fetchone("SELECT * FROM child_products WHERE bot_id=? AND product_id=?", (bot_id, pid))
        nm = cp["custom_name"] if (cp and cp["custom_name"]) else f"{g['name_ru']} — {p['name_ru']}"
        pr = cp["custom_price"] if (cp and cp["custom_price"] > 0) else p["price"]

        cb = await get_cbot()
        owner = await db.get_user(cb["owner_id"])
        if not owner or owner["balance"] < p["price"]:
            await call.answer("⚠️ Товар временно недоступен, попробуйте оформить заказ чуть позже.", show_alert=True)
            try:
                await bot.send_message(
                    cb["owner_id"],
                    f"⚠️ <b>Не хватает средств!</b> Покупатель в @{cb['bot_username']} хотел заказать <b>{nm}</b>, но на вашем балансе в <b>{BOT_TITLE}</b> недостаточно средств ({p['price']})!",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass
            return

        await state.update_data(c_prod_id=pid, c_name=nm, c_retail=pr, c_whole=p["price"], c_id_type=g["id_type"])
        await state.set_state(ChildUserStates.enter_id)
        await call.message.edit_text(
            f"💎 Товар: <b>{nm}</b>\n🔢 Введите ваш игровой ID (или @username для Telegram):",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ Назад", callback_data="c:cat")]]),
            parse_mode=ParseMode.HTML,
        )

    @cr.message(ChildUserStates.enter_id)
    async def c_enter_id(message: Message, state: FSMContext):
        val = (message.text or "").strip()
        data = await state.get_data()
        if data["c_id_type"] == "digits" and not val.isdigit():
            await message.answer("❌ Игровой ID должен состоять только из цифр. Попробуйте ещё раз:")
            return
        if data["c_id_type"] == "id_nick" and (len(val.split()) < 2 or not val.split()[0].isdigit() or set(val) & set("<>&")):
            await message.answer("🆔 Отправьте ID и ник через пробел, например: 12345678 MyNick")
            return
        player_name, not_found, other_region = await donatix.lookup_player(data["c_prod_id"], val)
        if other_region:
            await message.answer(wrong_region_text("", other_region, "ru"))
            return
        if not_found:
            await message.answer("❌ Игрок с таким ID не найден. Проверьте ID и отправьте ещё раз:")
            return
        if player_name:
            await message.answer(f"👤 Имя в игре: <b>{html.escape(player_name)}</b>\nЕсли это не вы, не переводите деньги и начните заново: /start", parse_mode=ParseMode.HTML)
        cb = await get_cbot()
        cur = await db.get_setting("currency", "₽")
        await state.update_data(c_pid=val)
        await state.set_state(ChildUserStates.wait_receipt)
        await message.answer(
            f"💳 <b>Оплата заказа</b>\n<blockquote>💎 Товар: <b>{data['c_name']}</b>\n🆔 Данные: <code>{val}</code>\n💰 Сумма: <b>{data['c_retail']} {cur}</b></blockquote>\n"
            f"🏦 Реквизиты для оплаты:\n<code>{cb['bank_info']}</code>\n\n\n"
            f"📸 Переведите сумму и отправьте фото или PDF-чек:",
            parse_mode=ParseMode.HTML,
        )

    @cr.message(ChildUserStates.wait_receipt)
    async def c_wait_receipt(message: Message, state: FSMContext):
        fid, uid_f, _ = await extract_safe_receipt(message)
        if not fid:
            await message.answer("⚠️ Принимаются только фото или PDF-чеки об оплате!")
            return
        if await db.is_receipt_used(uid_f):
            await message.answer("🚫 Этот чек уже использовался ранее!")
            return
        await db.mark_receipt_used(uid_f, message.from_user.id)

        data = await state.get_data()
        cb = await get_cbot()
        num = await db.gen_unique_order_num()
        coid = await db.execute(
            """INSERT INTO child_orders (order_num, bot_id, user_id, username, product_id, product_name,
            player_id, retail_amount, wholesale_amount, receipt_file_id, receipt_unique_id, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
            (num, bot_id, message.from_user.id, message.from_user.username or "", data["c_prod_id"], data["c_name"], data["c_pid"], data["c_retail"], data["c_whole"], fid, uid_f, datetime.now().isoformat()),
        )
        await state.clear()
        await message.answer(f"✅ Чек принят! Номер вашего заказа: <b>{num}</b>\nОжидайте подтверждения.", parse_mode=ParseMode.HTML)

        cbot_inst = child_bots_pool.get(bot_id)
        if cbot_inst:
            cap = (
                f"🧾 <b>Новый заказ {num} в @{cb['bot_username']}</b>\n"
                f"<blockquote>💎 Товар: <b>{data['c_name']}</b>\n"
                f"🆔 Данные: <code>{data['c_pid']}</code>\n"
                f"💰 Оплата клиента: <b>{data['c_retail']}</b>\n"
                f"📦 Спишется с баланса {BOT_TITLE}: <b>{data['c_whole']}</b></blockquote>"
            )
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [mk_btn(text="✅ Подтвердить и отправить поставщику", callback_data=f"ca:ok:{coid}", style="success")],
                    [mk_btn(text="❌ Отклонить", callback_data=f"ca:rej:{coid}", style="danger")],
                ]
            )
            try:
                await cbot_inst.send_photo(cb["owner_id"], fid, caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)
            except Exception:
                await cbot_inst.send_document(cb["owner_id"], fid, caption=cap, reply_markup=kb, parse_mode=ParseMode.HTML)

    return cr
def attach_child_admin_handlers(cr: Router, bot_id: int):
    async def get_cbot():
        return await db.fetchone("SELECT * FROM child_bots WHERE id=?", (bot_id,))

    @cr.callback_query.outer_middleware()
    async def guard_owner_callbacks(handler, call: CallbackQuery, data: dict):
        if (call.data or "").startswith(("ca:", "cag:", "car:", "cap:", "cap_")):
            cb = await get_cbot()
            if not cb or call.from_user.id != cb["owner_id"]:
                await call.answer("⛔️ Нет доступа", show_alert=True)
                return None
        return await handler(call, data)

    @cr.callback_query(F.data == "ca:main")
    async def ca_main(call: CallbackQuery, state: FSMContext):
        await state.clear()
        cb = await get_cbot()
        if not cb or call.from_user.id != cb["owner_id"]:
            return
        st_lbl = "🟢 Магазин: ВКЛ" if cb["is_active"] else "🔴 Магазин: ВЫКЛ"
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [mk_btn(text="💰 Цены, названия и вкл/выкл", callback_data="ca:games", style="primary")],
                [
                    mk_btn(text="💳 Мои реквизиты", callback_data="ca:bank"),
                    mk_btn(text="🆘 Контакт помощи", callback_data="ca:sup"),
                ],
                [
                    mk_btn(text="👋 Приветствие", callback_data="ca:wel"),
                    mk_btn(text="📢 Рассылка", callback_data="ca:mail"),
                ],
                [
                    mk_btn(text="📊 Статистика", callback_data="ca:stats"),
                    mk_btn(text=st_lbl, callback_data="ca:tog", style="success" if cb["is_active"] else "danger"),
                ],
                [mk_btn(text="⬅️ В главное меню", callback_data="c:home")],
            ]
        )
        await call.message.edit_text(
            f"⚙️ <b>Управление магазином @{cb['bot_username']}</b>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML,
        )

    @cr.callback_query(F.data == "ca:tog")
    async def ca_tog(call: CallbackQuery, state: FSMContext):
        cb = await get_cbot()
        if not cb or call.from_user.id != cb["owner_id"]:
            return
        await db.execute("UPDATE child_bots SET is_active=? WHERE id=?", (0 if cb["is_active"] else 1, bot_id))
        await ca_main(call, state)

    @cr.callback_query(F.data == "ca:stats")
    async def ca_stats(call: CallbackQuery):
        cb = await get_cbot()
        if not cb or call.from_user.id != cb["owner_id"]:
            return
        owner = await db.get_user(cb["owner_id"])
        bal = round(owner["balance"], 2) if owner else 0
        u_cnt = (await db.fetchone("SELECT COUNT(*) as c FROM child_users WHERE bot_id=?", (bot_id,)))["c"]
        txt = (
            f"📊 <b>Статистика @{cb['bot_username']}</b>\n"
            f"<blockquote>👥 Покупателей: <b>{u_cnt}</b>\n"
            f"📦 Выполнено заказов: <b>{cb['total_orders']}</b>\n"
            f"💵 Чистая прибыль: <b>{round(cb['total_profit'], 2)}</b>\n"
            f"💰 Баланс поставщика в {BOT_TITLE}: <b>{bal}</b></blockquote>"
        )
        await call.message.edit_text(
            txt,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ Назад", callback_data="ca:main")]]),
            parse_mode=ParseMode.HTML,
        )

    @cr.callback_query(F.data == "ca:bank")
    async def ca_bank(call: CallbackQuery, state: FSMContext):
        cb = await get_cbot()
        await state.set_state(ChildAdminStates.edit_bank)
        await call.message.edit_text(
            f"💳 Текущие реквизиты:\n<code>{cb['bank_info']}</code>\n\nОтправьте новые реквизиты (банк, номер карты/телефона и получателя):",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ Назад", callback_data="ca:main")]]),
            parse_mode=ParseMode.HTML,
        )

    @cr.message(ChildAdminStates.edit_bank)
    async def ca_bank_save(message: Message, state: FSMContext):
        await db.execute("UPDATE child_bots SET bank_info=? WHERE id=?", (message.text.strip(), bot_id))
        await state.clear()
        await message.answer("✅ Реквизиты сохранены!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ В админку", callback_data="ca:main")]]))

    @cr.callback_query(F.data == "ca:sup")
    async def ca_sup(call: CallbackQuery, state: FSMContext):
        await state.set_state(ChildAdminStates.edit_sup)
        await call.message.edit_text("🆘 Отправьте ваш @username или ссылку для раздела «Помощь»:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ Назад", callback_data="ca:main")]]))

    @cr.message(ChildAdminStates.edit_sup)
    async def ca_sup_save(message: Message, state: FSMContext):
        await db.execute("UPDATE child_bots SET support_contact=? WHERE id=?", (message.text.strip(), bot_id))
        await state.clear()
        await message.answer("✅ Контакт поддержки сохранён!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ В админку", callback_data="ca:main")]]))

    @cr.callback_query(F.data == "ca:wel")
    async def ca_wel(call: CallbackQuery, state: FSMContext):
        await state.set_state(ChildAdminStates.edit_welcome)
        await call.message.edit_text("👋 Отправьте новый текст приветствия при /start:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ Назад", callback_data="ca:main")]]))

    @cr.message(ChildAdminStates.edit_welcome)
    async def ca_wel_save(message: Message, state: FSMContext):
        await db.execute("UPDATE child_bots SET welcome_text=? WHERE id=?", (message.text, bot_id))
        await state.clear()
        await message.answer("✅ Приветствие обновлено!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ В админку", callback_data="ca:main")]]))

    @cr.callback_query(F.data == "ca:mail")
    async def ca_mail(call: CallbackQuery, state: FSMContext):
        await state.set_state(ChildAdminStates.broadcast)
        await call.message.edit_text("📢 Отправьте сообщение для рассылки всем покупателям вашего бота:", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ Назад", callback_data="ca:main")]]))

    @cr.message(ChildAdminStates.broadcast)
    async def ca_mail_send(message: Message, state: FSMContext):
        await state.clear()
        users = await db.fetchall("SELECT user_id FROM child_users WHERE bot_id=?", (bot_id,))
        cnt = 0
        for u in users:
            try:
                await message.copy_to(chat_id=u["user_id"])
                cnt += 1
            except Exception:
                pass
        await message.answer(f"✅ Рассылка отправлена ({cnt} чел.)!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ В админку", callback_data="ca:main")]]))

    @cr.callback_query(F.data == "ca:games")
    async def ca_games(call: CallbackQuery):
        games = await db.fetchall("SELECT * FROM games WHERE is_active=1")
        rows = [[mk_btn(text=g["name_ru"], callback_data=f"cag:{g['id']}", style="primary")] for g in games]
        rows.append([mk_btn(text="📈 Наценка на все товары (%)", callback_data="ca:mass", style="success")])
        rows.append([mk_btn(text="⬅️ Назад", callback_data="ca:main")])
        await call.message.edit_text("🎮 <b>Выберите игру для настройки цен:</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode=ParseMode.HTML)

    @cr.callback_query(F.data == "ca:mass")
    async def ca_mass(call: CallbackQuery, state: FSMContext):
        await state.set_state(ChildAdminStates.mass_markup)
        await call.message.edit_text("📈 Введите процент наценки от цены поставщика (например: <code>20</code> чтобы поставить цены на 20% выше):", parse_mode=ParseMode.HTML)

    @cr.message(ChildAdminStates.mass_markup)
    async def ca_mass_save(message: Message, state: FSMContext):
        try:
            pct = float((message.text or "").replace("%", "").replace(",", "."))
        except ValueError:
            await message.answer("❌ Введите число!")
            return
        prods = await db.fetchall("SELECT id, price FROM products WHERE is_active=1")
        for p in prods:
            new_pr = round(p["price"] * (1 + pct / 100.0), 2)
            await db.execute(
                """INSERT INTO child_products (bot_id, product_id, custom_price) VALUES (?, ?, ?)
                ON CONFLICT(bot_id, product_id) DO UPDATE SET custom_price=excluded.custom_price""",
                (bot_id, p["id"], new_pr),
            )
        await state.clear()
        await message.answer(f"✅ Наценка <b>+{pct}%</b> применена ко всем товарам!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ К играм", callback_data="ca:games")]]), parse_mode=ParseMode.HTML)

    @cr.callback_query(F.data.startswith("cag:"))
    async def ca_game_item(call: CallbackQuery):
        gid = int(call.data.split(":")[1])
        g = await db.fetchone("SELECT * FROM games WHERE id=?", (gid,))
        if g["has_regions"]:
            regs = await db.fetchall("SELECT * FROM regions WHERE game_id=? AND is_active=1", (gid,))
            rows = [[mk_btn(text=r["name_ru"], callback_data=f"car:{gid}:{r['id']}", style="primary")] for r in regs]
            rows.append([mk_btn(text="⬅️ Назад", callback_data="ca:games")])
            await call.message.edit_text("🌍 <b>Выберите регион:</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode=ParseMode.HTML)
        else:
            await ca_show_prods(call, gid, 0, "ca:games")

    @cr.callback_query(F.data.startswith("car:"))
    async def ca_reg_item(call: CallbackQuery):
        _, gid, rid = call.data.split(":")
        await ca_show_prods(call, int(gid), int(rid), f"cag:{gid}")

    async def ca_show_prods(call: CallbackQuery, gid: int, rid: int, back_to: str):
        prods = await db.fetchall("SELECT * FROM products WHERE game_id=? AND region_id=? AND is_active=1", (gid, rid))
        rows = []
        for p in prods:
            cp = await db.fetchone("SELECT * FROM child_products WHERE bot_id=? AND product_id=?", (bot_id, p["id"]))
            st = "🔴" if (cp and cp["is_active"] == 0) else "🟢"
            nm = cp["custom_name"] if (cp and cp["custom_name"]) else p["name_ru"]
            pr = cp["custom_price"] if (cp and cp["custom_price"] > 0) else p["price"]
            rows.append([mk_btn(text=f"{st} {nm} ({pr})", callback_data=f"cap:{p['id']}")])
        rows.append([mk_btn(text="⬅️ Назад", callback_data=back_to)])
        await call.message.edit_text("💎 <b>Нажмите на товар для настройки:</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode=ParseMode.HTML)
    @cr.callback_query(F.data.startswith("cap:"))
    async def ca_prod_item(call: CallbackQuery):
        pid = int(call.data.split(":")[1])
        p = await db.fetchone("SELECT * FROM products WHERE id=?", (pid,))
        cp = await db.fetchone("SELECT * FROM child_products WHERE bot_id=? AND product_id=?", (bot_id, pid))
        cur_pr = cp["custom_price"] if (cp and cp["custom_price"] > 0) else p["price"]
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [mk_btn(text="💵 Изменить мою цену", callback_data=f"cap_pr:{pid}", style="primary")],
                [mk_btn(text="✏️ Изменить название", callback_data=f"cap_nm:{pid}")],
                [mk_btn(text="👁 Вкл / Выкл товар", callback_data=f"cap_tg:{pid}")],
                [mk_btn(text="⬅️ Назад", callback_data=f"cag:{p['game_id']}")],
            ]
        )
        await call.message.edit_text(
            f"💎 <b>{p['name_ru']}</b>\n📦 Цена поставщика {BOT_TITLE}: <b>{p['price']}</b>\n💰 Ваша цена продажи: <b>{cur_pr}</b>",
            reply_markup=kb,
            parse_mode=ParseMode.HTML,
        )

    @cr.callback_query(F.data.startswith("cap_tg:"))
    async def ca_prod_tog(call: CallbackQuery):
        pid = int(call.data.split(":")[1])
        cp = await db.fetchone("SELECT * FROM child_products WHERE bot_id=? AND product_id=?", (bot_id, pid))
        new_st = 0 if (not cp or cp["is_active"] == 1) else 1
        await db.execute(
            """INSERT INTO child_products (bot_id, product_id, is_active) VALUES (?, ?, ?)
            ON CONFLICT(bot_id, product_id) DO UPDATE SET is_active=excluded.is_active""",
            (bot_id, pid, new_st),
        )
        await ca_prod_item(call.model_copy(update={"data": f"cap:{pid}"}))

    @cr.callback_query(F.data.startswith("cap_pr:"))
    async def ca_prod_pr(call: CallbackQuery, state: FSMContext):
        pid = int(call.data.split(":")[1])
        await state.update_data(cp_pid=pid)
        await state.set_state(ChildAdminStates.edit_price)
        await call.message.edit_text("💵 Введите вашу цену продажи (число):")

    @cr.message(ChildAdminStates.edit_price)
    async def ca_prod_pr_save(message: Message, state: FSMContext):
        try:
            pr = round(float((message.text or "").replace(",", ".")), 2)
        except ValueError:
            await message.answer("❌ Введите число!")
            return
        data = await state.get_data()
        pid = data["cp_pid"]
        await db.execute(
            """INSERT INTO child_products (bot_id, product_id, custom_price) VALUES (?, ?, ?)
            ON CONFLICT(bot_id, product_id) DO UPDATE SET custom_price=excluded.custom_price""",
            (bot_id, pid, pr),
        )
        await state.clear()
        await message.answer("✅ Ваша цена сохранена!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ К играм", callback_data="ca:games")]]))

    @cr.callback_query(F.data.startswith("cap_nm:"))
    async def ca_prod_nm(call: CallbackQuery, state: FSMContext):
        pid = int(call.data.split(":")[1])
        await state.update_data(cp_pid=pid)
        await state.set_state(ChildAdminStates.edit_name)
        await call.message.edit_text("✏️ Введите новое название товара для ваших покупателей:")

    @cr.message(ChildAdminStates.edit_name)
    async def ca_prod_nm_save(message: Message, state: FSMContext):
        data = await state.get_data()
        pid = data["cp_pid"]
        await db.execute(
            """INSERT INTO child_products (bot_id, product_id, custom_name) VALUES (?, ?, ?)
            ON CONFLICT(bot_id, product_id) DO UPDATE SET custom_name=excluded.custom_name""",
            (bot_id, pid, message.text.strip()),
        )
        await state.clear()
        await message.answer("✅ Название обновлено!", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[mk_btn(text="⬅️ К играм", callback_data="ca:games")]]))

    @cr.callback_query(F.data.startswith("ca:ok:"))
    async def ca_order_ok(call: CallbackQuery):
        coid = int(call.data.split(":")[2])
        co = await db.fetchone("SELECT * FROM child_orders WHERE id=?", (coid,))
        cb = await get_cbot()
        if not co or co["status"] != "pending":
            await call.answer("Уже обработано!", show_alert=True)
            return
        if not await db.change_balance(cb["owner_id"], -float(co["wholesale_amount"])):
            await call.answer(f"❌ Недостаточно средств на балансе {BOT_TITLE}!", show_alert=True)
            return

        await db.execute("UPDATE child_orders SET status='sent' WHERE id=?", (coid,))
        profit = max(0.0, float(co["retail_amount"]) - float(co["wholesale_amount"]))
        await db.execute(
            "UPDATE child_bots SET total_orders = total_orders + 1, total_profit = total_profit + ? WHERE id=?",
            (profit, bot_id),
        )
        main_oid = await db.execute(
            """INSERT INTO orders (order_num, user_id, username, child_bot_id, order_type, game_name,
            product_id, product_name, qty, player_id, amount, pay_method, status, created_at)
            VALUES (?, ?, ?, ?, 'product', ?, ?, ?, 1, ?, ?, 'balance', 'pending', ?)""",
            (co["order_num"], cb["owner_id"], cb["bot_username"], bot_id, f"Партнёр @{cb['bot_username']}", co["product_id"], co["product_name"], co["player_id"], co["wholesale_amount"], datetime.now().isoformat()),
        )
        await notify_admin_new_order(main_oid)
        old_cap = call.message.caption or call.message.text or ""
        new_cap = old_cap + f"\n\n✅ <b>ОТПРАВЛЕНО ПОСТАВЩИКУ {BOT_TITLE}</b>"
        if call.message.caption is not None:
            await call.message.edit_caption(caption=new_cap, reply_markup=None, parse_mode=ParseMode.HTML)
        else:
            await call.message.edit_text(text=new_cap, reply_markup=None, parse_mode=ParseMode.HTML)
        await call.answer("✅ Передано поставщику!")

    @cr.callback_query(F.data.startswith("ca:rej:"))
    async def ca_order_rej(call: CallbackQuery):
        coid = int(call.data.split(":")[2])
        co = await db.fetchone("SELECT * FROM child_orders WHERE id=?", (coid,))
        if not co or co["status"] != "pending":
            return
        await db.execute("UPDATE child_orders SET status='rejected' WHERE id=?", (coid,))
        cbot_inst = child_bots_pool.get(bot_id)
        if cbot_inst:
            try:
                await cbot_inst.send_message(co["user_id"], f"❌ Ваш заказ <b>{co['order_num']}</b> отменён.", parse_mode=ParseMode.HTML)
            except Exception:
                pass
        old_cap = call.message.caption or call.message.text or ""
        new_cap = old_cap + "\n\n❌ <b>ОТМЕНЁН</b>"
        if call.message.caption is not None:
            await call.message.edit_caption(caption=new_cap, reply_markup=None, parse_mode=ParseMode.HTML)
        else:
            await call.message.edit_text(text=new_cap, reply_markup=None, parse_mode=ParseMode.HTML)

async def notify_child_order_done(main_order: dict):
    bid = main_order["child_bot_id"]
    co = await db.fetchone("SELECT * FROM child_orders WHERE order_num=?", (main_order["order_num"],))
    if not co:
        return
    await db.execute("UPDATE child_orders SET status='done' WHERE id=?", (co["id"],))
    cbot_inst = child_bots_pool.get(bid)
    if cbot_inst:
        try:
            await cbot_inst.send_message(co["user_id"], f"✅ Ваш заказ <b>{co['order_num']}</b> ({co['product_name']}) успешно выполнен!", parse_mode=ParseMode.HTML)
        except Exception:
            pass

async def start_child_bot_instance(bot_id: int, token: str):
    if bot_id in child_tasks and not child_tasks[bot_id].done():
        return
    try:
        c_bot = Bot(token=token)
        c_dp = Dispatcher(storage=MemoryStorage())
        cr = build_child_router(bot_id)
        attach_child_admin_handlers(cr, bot_id)
        c_dp.include_router(cr)
        child_bots_pool[bot_id] = c_bot

        async def _runner():
            try:
                await c_dp.start_polling(c_bot, handle_signals=False)
            except TelegramUnauthorizedError:
                await db.execute("UPDATE child_bots SET is_active=0 WHERE id=?", (bot_id,))
            except Exception as e:
                logging.error(f"Child bot {bot_id} error: {e}")

        child_tasks[bot_id] = asyncio.create_task(_runner())
    except Exception as e:
        logging.error(f"Failed to start child bot {bot_id}: {e}")

async def stop_child_bot_instance(bot_id: int):
    task = child_tasks.pop(bot_id, None)
    if task:
        task.cancel()
    c_bot = child_bots_pool.pop(bot_id, None)
    if c_bot:
        await c_bot.session.close()

async def job_remind_abandoned():
    limit_time = (datetime.now() - timedelta(minutes=15)).isoformat()
    drafts = await db.fetchall("SELECT * FROM orders WHERE status='draft' AND reminded=0 AND created_at <= ?", (limit_time,))
    for d in drafts:
        await db.execute("UPDATE orders SET reminded=1 WHERE id=?", (d["id"],))
        try:
            await bot.send_message(d["user_id"], f"⏰ Вы начали оформлять заказ <b>{d['order_num']}</b> ({d['product_name']}), но не завершили оплату.", parse_mode=ParseMode.HTML)
        except Exception:
            pass

async def job_daily_report():
    today = datetime.now().strftime("%Y-%m-%d")
    cur = await db.get_setting("currency", "₽")
    u_day = (await db.fetchone("SELECT COUNT(*) as c FROM users WHERE created_at LIKE ?", (f"{today}%",)))["c"]
    o_day = await db.fetchone("SELECT COUNT(*) as c, COALESCE(SUM(amount),0) as s FROM orders WHERE status='done' AND order_type='product' AND created_at LIKE ?", (f"{today}%",))
    txt = f"📑 <b>Итоги дня {BOT_TITLE} ({today})</b>\n<blockquote>👤 Новых пользователей: <b>+{u_day}</b>\n✅ Выполнено заказов: <b>{o_day['c']}</b>\n💰 Выручка за сутки: <b>{round(o_day['s'], 2)} {cur}</b></blockquote>"
    try:
        await bot.send_message(ADMIN_ID, txt, parse_mode=ParseMode.HTML)
        if os.path.exists(db.path):
            await bot.send_document(ADMIN_ID, FSInputFile(db.path), caption="💾 Авто-бэкап базы данных")
    except Exception:
        pass

async def main():
    await backup.restore()
    await db.init_db()
    await donatix.init_tables()
    await load_button_styles()
    active_cbots = await db.fetchall("SELECT id, token FROM child_bots WHERE is_active=1")
    for cb in active_cbots:
        await start_child_bot_instance(cb["id"], cb["token"])

    scheduler = AsyncIOScheduler()
    scheduler.add_job(job_remind_abandoned, "interval", minutes=5)
    scheduler.add_job(job_daily_report, "cron", hour=23, minute=59)
    scheduler.add_job(job_check_supplier, "interval", seconds=20)
    scheduler.add_job(job_check_dx_balance, "interval", minutes=5)
    scheduler.add_job(backup.save, "interval", seconds=10)
    scheduler.start()

    await bot.delete_webhook(drop_pending_updates=False)
    try:
        await dp.start_polling(bot)
    finally:
        await backup.save()

if __name__ == "__main__":
    asyncio.run(main())

