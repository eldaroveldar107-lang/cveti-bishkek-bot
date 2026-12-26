
import asyncio
import logging
import os
import sqlite3
import io
import html
import json
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup,
    InlineKeyboardButton, BufferedInputFile, InputMediaPhoto
)
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from PIL import Image, ImageDraw, ImageFont

from telethon import TelegramClient, events
from telethon.sessions import StringSession


# ==================================================
# НАСТРОЙКИ
# ==================================================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "8952815492"))

CHANNEL_ID = os.getenv("CHANNEL_ID", "@SveTi_BisHkeK").strip()
CHANNEL_LINK = os.getenv(
    "CHANNEL_LINK", "https://t.me/SveTi_BisHkeK"
).strip()

BOT_USERNAME = "@CvetiBishkekKG_bot"
SUPPORT = "@eldarov_312"

POST_PRICE = 50
MAX_PHOTOS = 5

PAYMENT_URL = os.getenv(
    "PAYMENT_URL",
    "https://payqr.kg/#00020101021132680012p2p.dengi.kg"
    "010485801112794251167863101299650216752112021213"
    "02123409%D0%AD%D0%9B%D0%AC%D0%94%D0%90%D0%A0%20"
    "%D0%9E.520473995303417540450005906O!Bank63049941"
).strip()

PARTNER_CHANNELS = [
    "cvety_bish",
    "Second_Flower_Bish"
]

API_ID = os.getenv("TG_API_ID", "").strip()
API_HASH = os.getenv("TG_API_HASH", "").strip()
TG_SESSION = os.getenv("TG_SESSION", "").strip()

DB_PATH = os.getenv("DB_PATH", "bot.db")

if not BOT_TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в Railway Variables.")

if not ADMIN_ID:
    raise RuntimeError("Не задан ADMIN_ID.")

folder = os.path.dirname(DB_PATH)
if folder:
    os.makedirs(folder, exist_ok=True)

os.makedirs("partner_photos", exist_ok=True)


# ==================================================
# ЛОГИ И ЗАПУСК БОТА
# ==================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

logger = logging.getLogger("flower_bot")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# ==================================================
# БАЗА ДАННЫХ
# ==================================================

db = sqlite3.connect(
    DB_PATH,
    check_same_thread=False,
    timeout=30
)
db.row_factory = sqlite3.Row


def init_db():
    db.execute("""
    CREATE TABLE IF NOT EXISTS partner_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT,
        source_id INTEGER,
        text TEXT,
        photo_path TEXT,
        status TEXT DEFAULT 'pending',
        created_at TEXT
    )
    """)

    db.execute("""
    CREATE TABLE IF NOT EXISTS users_posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        username TEXT,
        title TEXT,
        price TEXT,
        date_bought TEXT,
        condition TEXT,
        district TEXT,
        address TEXT,
        phone TEXT,
        description TEXT,
        photos TEXT,
        status TEXT DEFAULT 'pending'
    )
    """)

    db.execute("""
    CREATE TABLE IF NOT EXISTS bot_settings (
        key TEXT PRIMARY KEY,
        value TEXT
    )
    """)

    db.commit()


def get_user_post(post_id):
    return db.execute(
        "SELECT * FROM users_posts WHERE id=?",
        (post_id,)
    ).fetchone()


def get_partner_post(post_id):
    return db.execute(
        "SELECT * FROM partner_posts WHERE id=?",
        (post_id,)
    ).fetchone()


# ==================================================
# СОСТОЯНИЯ АНКЕТЫ
# ==================================================

class AdForm(StatesGroup):
    photos = State()
    title = State()
    price = State()
    condition = State()
    date_bought = State()
    district = State()
    address = State()
    phone = State()
    description = State()
    receipt = State()


STEPS = [
    AdForm.photos,
    AdForm.title,
    AdForm.price,
    AdForm.condition,
    AdForm.date_bought,
    AdForm.district,
    AdForm.address,
    AdForm.phone,
    AdForm.description
]

STEP_NAMES = [
    "Фотографии",
    "Название товара",
    "Цена",
    "Состояние товара",
    "Дата покупки",
    "Район",
    "Место и адрес",
    "Номер телефона",
    "Описание для покупателей"
]


# ==================================================
# КЛАВИАТУРЫ
# ==================================================

def main_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🌸 Разместить объявление",
                callback_data="new_ad"
            )
        ],
        [
            InlineKeyboardButton(
                text="📢 Смотреть объявления",
                url=CHANNEL_LINK
            )
        ],
        [
            InlineKeyboardButton(
                text="ℹ️ Как это работает",
                callback_data="how"
            )
        ],
        [
            InlineKeyboardButton(
                text="☎️ Поддержка",
                url="https://t.me/" + SUPPORT.lstrip("@")
            )
        ]
    ])


def navigation_keyboard(index):
    buttons = []

    if index > 0:
        buttons.append(
            InlineKeyboardButton(
                text="⬅️ Назад",
                callback_data="nav_back"
            )
        )

    buttons.append(
        InlineKeyboardButton(
            text="Далее ➡️",
            callback_data="nav_next"
        )
    )

    return InlineKeyboardMarkup(inline_keyboard=[buttons])


def subscription_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="📢 Подписаться на канал",
                url=CHANNEL_LINK
            )
        ],
        [
            InlineKeyboardButton(
                text="✅ Я подписался — проверить",
                callback_data="check_sub"
            )
        ]
    ])


def payment_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text=f"💳 Оплатить {POST_PRICE} сом",
                url=PAYMENT_URL
            )
        ]
    ])


def admin_keyboard(post_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="✅ Опубликовать",
                callback_data=f"approve_{post_id}"
            ),
            InlineKeyboardButton(
                text="❌ Отклонить",
                callback_data=f"reject_{post_id}"
            )
        ]
    ])


def partner_keyboard(post_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="✅ Разрешение получено — опубликовать",
                callback_data=f"partner_publish_{post_id}"
            )
        ],
        [
            InlineKeyboardButton(
                text="⏳ Ожидаю разрешения",
                callback_data=f"partner_wait_{post_id}"
            )
        ],
        [
            InlineKeyboardButton(
                text="❌ Отклонить",
                callback_data=f"partner_reject_{post_id}"
            )
        ]
    ])


# ==================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==================================================

def esc(value):
    return html.escape(str(value or ""), quote=False)


async def is_subscribed(user_id):
    try:
        member = await bot.get_chat_member(
            CHANNEL_ID,
            user_id
        )
        return member.status not in ("left", "kicked")
    except Exception:
        logger.exception("Ошибка проверки подписки")
        return False


def current_step_index(state_name):
    for index, step in enumerate(STEPS):
        if state_name == step.state:
            return index
    return None


def get_step_value(data, index):
    if index == 0:
        return data.get("photos", [])

    keys = [
        None, "title", "price", "condition",
        "date_bought", "district", "address",
        "phone", "description"
    ]
    return data.get(keys[index])


def step_prompt(index, data):
    number = index + 1
    total = len(STEPS)

    if index == 0:
        photos = data.get("photos", [])
        return (
            f"📸 <b>Шаг {number} из {total} — Фотографии</b>\n\n"
            f"Отправьте от 1 до {MAX_PHOTOS} фотографий.\n"
            f"Добавлено: {len(photos)}/{MAX_PHOTOS}.\n\n"
            "После загрузки нажмите «Далее».\n\n"
            "Каждая фотография получит водяной знак нашего канала."
        )

    prompts = {
        1: (
            "🌸 <b>Название товара</b>\n\n"
            "Напишите название букета или товара:"
        ),
        2: (
            "💰 <b>Цена</b>\n\n"
            "Укажите цену в сомах:"
        ),
        3: (
            "🌷 <b>Состояние товара</b>\n\n"
            "Опишите состояние и свежесть товара:"
        ),
        4: (
            "📅 <b>Дата покупки</b>\n\n"
            "Когда был приобретён товар? "
            "Если неизвестно, напишите «Не указано»:"
        ),
        5: (
            "📍 <b>Район</b>\n\n"
            "Укажите район или жилмассив, где находится товар:"
        ),
        6: (
            "🏠 <b>Место и адрес</b>\n\n"
            "Укажите место встречи, улицу, здание или ориентир:"
        ),
        7: (
            "📞 <b>Номер телефона</b>\n\n"
            "Укажите контактный номер продавца:"
        ),
        8: (
            "📝 <b>Описание для покупателей</b>\n\n"
            "Что хочет сообщить или предложить продавец?\n"
            "Например: причина продажи, условия, торг, доставка:"
        )
    }

    return f"📝 <b>Шаг {number} из {total}</b>\n\n{prompts[index]}"


async def show_step(message, state, index):
    await state.set_state(STEPS[index])
    data = await state.get_data()

    await message.answer(
        step_prompt(index, data),
        reply_markup=navigation_keyboard(index),
        parse_mode="HTML"
    )


async def show_step_callback(callback, state, index):
    await state.set_state(STEPS[index])
    data = await state.get_data()

    await callback.message.answer(
        step_prompt(index, data),
        reply_markup=navigation_keyboard(index),
        parse_mode="HTML"
    )


def format_ad(data):
    return (
        f"🌸 <b>{esc(data['title'])}</b>\n\n"
        f"💰 Цена: {esc(data['price'])}\n"
        f"🌷 Состояние: {esc(data['condition'])}\n"
        f"📅 Дата покупки: {esc(data['date_bought'])}\n"
        f"📍 Район: {esc(data['district'])}\n"
        f"🏠 Место: {esc(data['address'])}\n"
        f"📞 Телефон: {esc(data['phone'])}\n\n"
        f"📝 <b>Для покупателей:</b>\n"
        f"{esc(data['description'])}\n\n"
        "📢 Перепродажа цветов Бишкек 🇰🇬\n"
        f"🤖 {BOT_USERNAME}"
    )


def format_partner_text(text):
    original = (text or "").strip()

    if not original:
        original = "Подробности уточняйте у продавца."

    original = original[:3400]

    return (
        "🌸 <b>ПЕРЕПРОДАЖА ЦВЕТОВ | БИШКЕК</b>\n\n"
        f"{esc(original)}\n\n"
        "📸 Перед покупкой уточните у продавца "
        "актуальность объявления.\n\n"
        "🌷 Перепродажа цветов Бишкек 🇰🇬\n"
        f"🤖 {BOT_USERNAME}"
    )


# ==================================================
# ВОДЯНОЙ ЗНАК ДЛЯ ВСЕХ ФОТО
# ==================================================

def watermark_image(image_bytes):
    image = Image.open(
        io.BytesIO(image_bytes)
    ).convert("RGBA")

    width, height = image.size

    font_size = max(
        22,
        int(min(width, height) * 0.045)
    )

    try:
        font = ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            font_size
        )
    except Exception:
        font = ImageFont.load_default()

    layer = Image.new(
        "RGBA",
        image.size,
        (0, 0, 0, 0)
    )

    draw = ImageDraw.Draw(layer)

    draw.text(
        (width // 2, height // 2),
        BOT_USERNAME,
        font=font,
        fill=(255, 255, 255, 175),
        anchor="mm",
        stroke_width=max(2, font_size // 18),
        stroke_fill=(0, 0, 0, 150)
    )

    layer = layer.rotate(
        25,
        resample=Image.Resampling.BICUBIC
    )

    result = Image.alpha_composite(image, layer)

    output = io.BytesIO()

    result.convert("RGB").save(
        output,
        format="JPEG",
        quality=94,
        optimize=True
    )

    return output.getvalue()


async def get_watermarked_photo(file_id):
    tg_file = await bot.get_file(file_id)

    buffer = io.BytesIO()

    await bot.download_file(
        tg_file.file_path,
        destination=buffer
    )

    marked = watermark_image(buffer.getvalue())

    return BufferedInputFile(
        marked,
        filename="flower.jpg"
    )


# ==================================================
# СТАРТ И МЕНЮ
# ==================================================

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "🌸 <b>Добро пожаловать!</b>\n\n"
        "🇰🇬 Перепродажа цветов Бишкек.\n\n"
        "Здесь можно купить или продать цветы, "
        "букеты, подарки и другие товары.\n\n"
        f"💳 Стоимость размещения — {POST_PRICE} сом.\n\n"
        "Выберите нужный раздел:",
        reply_markup=main_keyboard(),
        parse_mode="HTML"
    )


@dp.callback_query(F.data == "how")
async def how(callback: CallbackQuery):
    await callback.message.answer(
        "🌸 <b>Как разместить объявление?</b>\n\n"
        "1. Добавьте фотографии.\n"
        "2. Заполните информацию о товаре.\n"
        "3. Подпишитесь на наш канал.\n"
        f"4. Оплатите {POST_PRICE} сом.\n"
        "5. Отправьте чек.\n"
        "6. Дождитесь проверки администратора.\n\n"
        "После подтверждения оплаты объявление "
        "появится в нашем канале.",
        parse_mode="HTML"
    )
    await callback.answer()


# ==================================================
# НАЧАЛО АНКЕТЫ
# ==================================================

@dp.callback_query(F.data == "new_ad")
async def new_ad(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.update_data(photos=[])
    await show_step_callback(callback, state, 0)
    await callback.answer()


# ==================================================
# ПОЛУЧЕНИЕ ОТВЕТОВ АНКЕТЫ
# ==================================================

@dp.message(AdForm.photos, F.photo)
async def photo_step(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("photos", [])

    if len(photos) >= MAX_PHOTOS:
        await message.answer(
            f"Можно отправить максимум {MAX_PHOTOS} фотографий."
        )
        return

    photos.append(message.photo[-1].file_id)
    await state.update_data(photos=photos)

    await message.answer(
        f"✅ Фото добавлено: {len(photos)}/{MAX_PHOTOS}.\n"
        "Можете отправить ещё фотографии или нажать «Далее»."
    )


@dp.message(AdForm.title, F.text)
async def title_step(message: Message, state: FSMContext):
    value = message.text.strip()
    if len(value) < 2:
        await message.answer("Введите название товара.")
        return

    await state.update_data(title=value[:120])
    await message.answer(
        "✅ Название сохранено. Нажмите «Далее» или «Назад».",
        reply_markup=navigation_keyboard(1)
    )


@dp.message(AdForm.price, F.text)
async def price_step(message: Message, state: FSMContext):
    value = message.text.strip()
    if not value:
        await message.answer("Укажите цену.")
        return

    await state.update_data(price=value[:100])
    await message.answer(
        "✅ Цена сохранена. Нажмите «Далее» или «Назад».",
        reply_markup=navigation_keyboard(2)
    )


@dp.message(AdForm.condition, F.text)
async def condition_step(message: Message, state: FSMContext):
    value = message.text.strip()
    if not value:
        await message.answer("Укажите состояние товара.")
        return

    await state.update_data(condition=value[:250])
    await message.answer(
        "✅ Состояние сохранено. Нажмите «Далее» или «Назад».",
        reply_markup=navigation_keyboard(3)
    )


@dp.message(AdForm.date_bought, F.text)
async def date_step(message: Message, state: FSMContext):
    value = message.text.strip()
    if not value:
        await message.answer("Укажите дату или «Не указано».")
        return

    await state.update_data(date_bought=value[:100])
    await message.answer(
        "✅ Дата сохранена. Нажмите «Далее» или «Назад».",
        reply_markup=navigation_keyboard(4)
    )


@dp.message(AdForm.district, F.text)
async def district_step(message: Message, state: FSMContext):
    value = message.text.strip()
    if not value:
        await message.answer("Укажите район.")
        return

    await state.update_data(district=value[:100])
    await message.answer(
        "✅ Район сохранён. Нажмите «Далее» или «Назад».",
        reply_markup=navigation_keyboard(5)
    )


@dp.message(AdForm.address, F.text)
async def address_step(message: Message, state: FSMContext):
    value = message.text.strip()
    if not value:
        await message.answer("Укажите место или адрес.")
        return

    await state.update_data(address=value[:180])
    await message.answer(
        "✅ Место сохранено. Нажмите «Далее» или «Назад».",
        reply_markup=navigation_keyboard(6)
    )


@dp.message(AdForm.phone, F.text)
async def phone_step(message: Message, state: FSMContext):
    value = message.text.strip()
    digits = "".join(x for x in value if x.isdigit())

    if len(digits) < 7:
        await message.answer("Проверьте номер телефона.")
        return

    await state.update_data(phone=value[:50])
    await message.answer(
        "✅ Номер сохранён. Нажмите «Далее» или «Назад».",
        reply_markup=navigation_keyboard(7)
    )


@dp.message(AdForm.description, F.text)
async def description_step(message: Message, state: FSMContext):
    value = message.text.strip()

    if not value:
        await message.answer("Напишите описание для покупателей.")
        return

    await state.update_data(description=value[:700])
    await message.answer(
        "✅ Описание сохранено. Нажмите «Далее» или «Назад».",
        reply_markup=navigation_keyboard(8)
    )


# ==================================================
# НАВИГАЦИЯ НАЗАД / ДАЛЕЕ
# ==================================================

@dp.callback_query(F.data == "nav_back")
async def nav_back(callback: CallbackQuery, state: FSMContext):
    current = current_step_index(await state.get_state())

    if current is None:
        await callback.answer("Анкета не активна.", show_alert=True)
        return

    if current == 0:
        await callback.answer("Вы на первом шаге.")
        return

    await show_step_callback(callback, state, current - 1)
    await callback.answer()


@dp.callback_query(F.data == "nav_next")
async def nav_next(callback: CallbackQuery, state: FSMContext):
    current = current_step_index(await state.get_state())

    if current is None:
        await callback.answer("Анкета не активна.", show_alert=True)
        return

    data = await state.get_data()
    value = get_step_value(data, current)

    if not value:
        if current == 0:
            await callback.answer(
                "Сначала добавьте хотя бы одну фотографию.",
                show_alert=True
            )
        else:
            await callback.answer(
                "Сначала заполните этот шаг.",
                show_alert=True
            )
        return

    if current < len(STEPS) - 1:
        await show_step_callback(callback, state, current + 1)
        await callback.answer()
        return

    # Последний шаг: сначала проверяем подписку
    if not await is_subscribed(callback.from_user.id):
        await callback.message.answer(
            "🌸 <b>Перед оплатой подпишитесь на наш канал.</b>\n\n"
            "Нажмите «Подписаться», затем вернитесь и нажмите проверку.",
            reply_markup=subscription_keyboard(),
            parse_mode="HTML"
        )
        await callback.answer()
        return

    await callback.answer("Подписка подтверждена.")
    await begin_payment(callback.message, state)


# ==================================================
# ПОДПИСКА И ОПЛАТА
# ==================================================

async def begin_payment(message: Message, state: FSMContext):
    data = await state.get_data()

    required = [
        "photos", "title", "price", "condition",
        "date_bought", "district", "address",
        "phone", "description"
    ]

    if any(not data.get(key) for key in required):
        await message.answer(
            "⚠️ Не все поля заполнены. Вернитесь к анкете."
        )
        return

    await state.set_state(AdForm.receipt)

    await message.answer(
        f"💳 <b>Оплата размещения — {POST_PRICE} сом.</b>\n\n"
        "Нажмите кнопку оплаты.\n\n"
        "После перевода отправьте фотографию чека "
        "или PDF-файл сюда в бот.\n\n"
        "⚠️ Администратор вручную проверит поступление денег.",
        reply_markup=payment_keyboard(),
        parse_mode="HTML"
    )


@dp.callback_query(F.data == "check_sub")
async def check_sub(callback: CallbackQuery, state: FSMContext):
    current = await state.get_state()

    if current != AdForm.description.state:
        await callback.answer(
            "Сначала завершите заполнение анкеты.",
            show_alert=True
        )
        return

    if not await is_subscribed(callback.from_user.id):
        await callback.answer(
            "Подписка пока не обнаружена.",
            show_alert=True
        )
        return

    await callback.answer("Подписка подтверждена!")
    await callback.message.answer("✅ Подписка подтверждена!")
    await begin_payment(callback.message, state)


# ==================================================
# ПОЛУЧЕНИЕ ЧЕКА
# ==================================================

@dp.message(AdForm.receipt, F.photo | F.document)
async def receive_receipt(message: Message, state: FSMContext):
    user_id = message.from_user.id

    if not await is_subscribed(user_id):
        await state.set_state(AdForm.description)
        await message.answer(
            "Сначала подпишитесь на канал.",
            reply_markup=subscription_keyboard()
        )
        return

    data = await state.get_data()

    required = [
        "title", "price", "condition", "date_bought",
        "district", "address", "phone", "description", "photos"
    ]

    if any(not data.get(key) for key in required):
        await message.answer(
            "⚠️ Данные анкеты потеряны. Начните заново командой /start."
        )
        await state.clear()
        return

    if message.document:
        if message.document.mime_type != "application/pdf":
            await message.answer(
                "Отправьте чек фотографией или PDF-документом."
            )
            return

        receipt_type = "document"
        receipt_id = message.document.file_id
    else:
        receipt_type = "photo"
        receipt_id = message.photo[-1].file_id

    cursor = db.execute("""
        INSERT INTO users_posts
        (user_id, username, title, price, date_bought,
         condition, district, address, phone, description,
         photos, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
    """, (
        user_id,
        message.from_user.username or "",
        data["title"],
        data["price"],
        data["date_bought"],
        data["condition"],
        data["district"],
        data["address"],
        data["phone"],
        data["description"],
        ",".join(data["photos"])
    ))

    db.commit()
    post_id = cursor.lastrowid

    try:
        await bot.send_message(
            ADMIN_ID,
            f"💳 <b>НОВАЯ ЗАЯВКА №{post_id}</b>\n\n"
            f"{format_ad(data)}\n\n"
            f"👤 Продавец: {esc(message.from_user.full_name)}\n"
            f"🆔 ID: <code>{user_id}</code>\n\n"
            f"💰 Проверьте поступление {POST_PRICE} сом вручную.",
            reply_markup=admin_keyboard(post_id),
            parse_mode="HTML"
        )

        if receipt_type == "photo":
            await bot.send_photo(
                ADMIN_ID,
                receipt_id,
                caption=f"🧾 Чек заявки №{post_id}"
            )
        else:
            await bot.send_document(
                ADMIN_ID,
                receipt_id,
                caption=f"🧾 Чек заявки №{post_id}"
            )

    except Exception:
        logger.exception("Ошибка отправки заявки администратору")
        await message.answer(
            "⚠️ Не удалось отправить заявку. "
            "Попробуйте позже или обратитесь в поддержку."
        )
        return

    await state.clear()

    await message.answer(
        f"✅ <b>Заявка №{post_id} принята!</b>\n\n"
        "Администратор проверит оплату. "
        "После подтверждения объявление появится в канале.",
        reply_markup=main_keyboard(),
        parse_mode="HTML"
    )


# ==================================================
# ПУБЛИКАЦИЯ ОБЪЯВЛЕНИЙ КЛИЕНТОВ
# ==================================================

@dp.callback_query(F.data.startswith("approve_"))
async def approve_post(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        post_id = int(callback.data.split("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный номер.")
        return

    row = get_user_post(post_id)

    if not row or row["status"] != "pending":
        await callback.answer(
            "Заявка не найдена или уже обработана.",
            show_alert=True
        )
        return

    db.execute(
        "UPDATE users_posts SET status='publishing' WHERE id=?",
        (post_id,)
    )
    db.commit()

    data = dict(row)
    photo_ids = [
        item for item in data["photos"].split(",") if item
    ][:MAX_PHOTOS]

    try:
        if not photo_ids:
            raise RuntimeError("В заявке нет фотографий.")

        watermarked = []

        for photo_id in photo_ids:
            watermarked.append(
                await get_watermarked_photo(photo_id)
            )

        caption = format_ad(data)

        if len(watermarked) == 1:
            await bot.send_photo(
                CHANNEL_ID,
                watermarked[0],
                caption=caption,
                parse_mode="HTML"
            )
        else:
            media = []

            for index, photo in enumerate(watermarked):
                if index == 0:
                    media.append(
                        InputMediaPhoto(
                            media=photo,
                            caption=caption,
                            parse_mode="HTML"
                        )
                    )
                else:
                    media.append(InputMediaPhoto(media=photo))

            await bot.send_media_group(CHANNEL_ID, media)

        db.execute(
            "UPDATE users_posts SET status='published' WHERE id=?",
            (post_id,)
        )
        db.commit()

        try:
            await bot.send_message(
                data["user_id"],
                f"🎉 Ваше объявление №{post_id} опубликовано!\n\n"
                f"📢 {CHANNEL_LINK}"
            )
        except Exception:
            logger.exception("Не удалось уведомить продавца")

        await callback.message.answer(
            f"✅ Заявка №{post_id} опубликована."
        )
        await callback.answer("Опубликовано!")

    except Exception:
        logger.exception("Ошибка публикации заявки %s", post_id)

        db.execute(
            "UPDATE users_posts SET status='pending' WHERE id=?",
            (post_id,)
        )
        db.commit()

        await callback.answer(
            "Ошибка публикации. Проверьте права бота в канале.",
            show_alert=True
        )


@dp.callback_query(F.data.startswith("reject_"))
async def reject_post(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        post_id = int(callback.data.split("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный номер.")
        return

    row = get_user_post(post_id)

    if not row or row["status"] != "pending":
        await callback.answer(
            "Заявка не найдена или уже обработана.",
            show_alert=True
        )
        return

    db.execute(
        "UPDATE users_posts SET status='rejected' WHERE id=?",
        (post_id,)
    )
    db.commit()

    try:
        await bot.send_message(
            row["user_id"],
            "❌ Ваше объявление отклонено.\n"
            f"По вопросам обращайтесь: {SUPPORT}"
        )
    except Exception:
        logger.exception("Не удалось уведомить пользователя")

    await callback.message.answer(
        f"❌ Заявка №{post_id} отклонена."
    )
    await callback.answer("Готово.")


# ==================================================
# ПАРТНЁРСКИЕ ОБЪЯВЛЕНИЯ
# ==================================================

def save_partner_post(source, source_id, text, photo_paths):
    existing = db.execute("""
        SELECT id FROM partner_posts
        WHERE source=? AND source_id=?
    """, (source, source_id)).fetchone()

    if existing:
        logger.info("Партнёрский пост уже существует: %s", source_id)
        return None

    cursor = db.execute("""
        INSERT INTO partner_posts
        (source, source_id, text, photo_path, status, created_at)
        VALUES (?, ?, ?, ?, 'pending', ?)
    """, (
        source,
        source_id,
        text,
        json.dumps(photo_paths, ensure_ascii=False),
        datetime.now().isoformat()
    ))

    db.commit()
    return cursor.lastrowid


def get_partner_photo_paths(value):
    if not value:
        return []

    try:
        paths = json.loads(value)
        if isinstance(paths, list):
            return [
                path for path in paths
                if isinstance(path, str)
            ]
    except (json.JSONDecodeError, TypeError):
        pass

    # Совместимость со старыми записями базы
    if os.path.exists(value):
        return [value]

    return []


async def send_partner_to_admin(
    source,
    source_id,
    text,
    photo_paths=None
):
    photo_paths = photo_paths or []

    post_id = save_partner_post(
        source,
        source_id,
        text,
        photo_paths
    )

    if post_id is None:
        return

    link = (
        f"https://t.me/{source}/{source_id}"
        if source and not str(source).startswith("-")
        else "Ссылка недоступна"
    )

    caption = (
        "📥 <b>НОВОЕ ПАРТНЁРСКОЕ ОБЪЯВЛЕНИЕ</b>\n\n"
        f"Источник: @{esc(source)}\n"
        f"Ссылка: {esc(link)}\n\n"
        f"{format_partner_text(text)}\n\n"
        "⚠️ Перед публикацией необходимо получить "
        "разрешение владельца объявления."
    )

    valid_paths = [
        path for path in photo_paths
        if path and os.path.exists(path)
    ]

    if valid_paths:
        media = []

        for path in valid_paths[:10]:
            with open(path, "rb") as photo:
                media.append(
                    InputMediaPhoto(
                        media=BufferedInputFile(
                            photo.read(),
                            filename="partner.jpg"
                        )
                    )
                )

        if len(media) == 1:
            await bot.send_photo(ADMIN_ID, media[0].media)
        else:
            await bot.send_media_group(ADMIN_ID, media)

    await bot.send_message(
        ADMIN_ID,
        caption,
        reply_markup=partner_keyboard(post_id),
        parse_mode="HTML",
        disable_web_page_preview=True
    )


# ==================================================
# TELETHON МОНИТОРИНГ ПАРТНЁРСКИХ КАНАЛОВ
# ==================================================

async def partner_monitor():
    if not API_ID or not API_HASH or not TG_SESSION:
        logger.warning(
            "Партнёрский мониторинг выключен: "
            "нет TG_API_ID, TG_API_HASH или TG_SESSION."
        )
        return

    client = TelegramClient(
        StringSession(TG_SESSION),
        int(API_ID),
        API_HASH
    )

    try:
        await client.start()

        os.makedirs("partner_photos", exist_ok=True)

        @client.on(events.NewMessage(chats=PARTNER_CHANNELS))
        async def single_handler(event):
            try:
                if event.message.grouped_id:
                    return

                chat = await event.get_chat()
                source = chat.username or str(chat.id)
                text = event.raw_text or ""
                paths = []

                if event.message.photo:
                    path = await event.message.download_media(
                        file=(
                            f"partner_photos/"
                            f"{source}_{event.id}.jpg"
                        )
                    )
                    if path:
                        paths.append(path)

                await send_partner_to_admin(
                    source,
                    event.id,
                    text,
                    paths
                )

            except Exception:
                logger.exception(
                    "Ошибка обработки одиночного партнёрского поста"
                )

        @client.on(events.Album(chats=PARTNER_CHANNELS))
        async def album_handler(event):
            try:
                messages = event.messages
                if not messages:
                    return

                first = messages[0]
                chat = await first.get_chat()
                source = chat.username or str(chat.id)

                text = ""
                for item in messages:
                    if item.message:
                        text = item.message
                        break

                paths = []

                for index, item in enumerate(messages):
                    path = await item.download_media(
                        file=(
                            f"partner_photos/"
                            f"{source}_{first.id}_{index}.jpg"
                        )
                    )
                    if path:
                        paths.append(path)

                await send_partner_to_admin(
                    source,
                    first.id,
                    text,
                    paths
                )

            except Exception:
                logger.exception(
                    "Ошибка обработки партнёрского альбома"
                )

        logger.info("Партнёрский мониторинг запущен.")
        await client.run_until_disconnected()

    except Exception:
        logger.exception("Ошибка Telethon мониторинга")

    finally:
        await client.disconnect()


# ==================================================
# ПУБЛИКАЦИЯ ПАРТНЁРСКИХ ФОТО С ВОДЯНЫМ ЗНАКОМ
# ==================================================

async def send_partner_photos_to_channel(photo_paths, caption):
    valid_paths = [
        path for path in photo_paths
        if path and os.path.exists(path)
    ]

    if not valid_paths:
        await bot.send_message(
            CHANNEL_ID,
            caption,
            parse_mode="HTML"
        )
        return

    watermarked = []

    for path in valid_paths[:10]:
        with open(path, "rb") as photo:
            marked = watermark_image(photo.read())

        watermarked.append(
            BufferedInputFile(
                marked,
                filename="flower.jpg"
            )
        )

    if len(watermarked) == 1:
        if len(caption) <= 1024:
            await bot.send_photo(
                CHANNEL_ID,
                watermarked[0],
                caption=caption,
                parse_mode="HTML"
            )
        else:
            await bot.send_photo(
                CHANNEL_ID,
                watermarked[0]
            )
            await bot.send_message(
                CHANNEL_ID,
                caption,
                parse_mode="HTML"
            )
        return

    media = []

    for index, photo in enumerate(watermarked):
        if index == 0 and len(caption) <= 1024:
            media.append(
                InputMediaPhoto(
                    media=photo,
                    caption=caption,
                    parse_mode="HTML"
                )
            )
        else:
            media.append(InputMediaPhoto(media=photo))

    await bot.send_media_group(CHANNEL_ID, media)

    if len(caption) > 1024:
        await bot.send_message(
            CHANNEL_ID,
            caption,
            parse_mode="HTML"
        )


@dp.callback_query(F.data.startswith("partner_publish_"))
async def partner_publish(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        post_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный номер.")
        return

    row = get_partner_post(post_id)

    if not row:
        await callback.answer("Объявление не найдено.")
        return

    if row["status"] not in ("pending", "waiting"):
        await callback.answer(
            "Объявление уже обработано.",
            show_alert=True
        )
        return

    db.execute(
        "UPDATE partner_posts SET status='publishing' WHERE id=?",
        (post_id,)
    )
    db.commit()

    try:
        paths = get_partner_photo_paths(row["photo_path"])
        caption = format_partner_text(row["text"])

        await send_partner_photos_to_channel(
            paths,
            caption
        )

        db.execute(
            "UPDATE partner_posts SET status='published' WHERE id=?",
            (post_id,)
        )
        db.commit()

        await callback.message.answer(
            f"✅ Партнёрское объявление №{post_id} опубликовано."
        )
        await callback.answer("Готово!")

    except Exception:
        logger.exception(
            "Ошибка публикации партнёрского объявления"
        )

        db.execute(
            "UPDATE partner_posts SET status='pending' WHERE id=?",
            (post_id,)
        )
        db.commit()

        await callback.answer(
            "Не удалось опубликовать объявление.",
            show_alert=True
        )


@dp.callback_query(F.data.startswith("partner_wait_"))
async def partner_wait(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        post_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный номер.")
        return

    db.execute(
        "UPDATE partner_posts SET status='waiting' "
        "WHERE id=? AND status='pending'",
        (post_id,)
    )
    db.commit()

    await callback.answer("Ожидаем разрешения.")


@dp.callback_query(F.data.startswith("partner_reject_"))
async def partner_reject(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        post_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный номер.")
        return

    db.execute(
        "UPDATE partner_posts SET status='rejected' "
        "WHERE id=? AND status IN ('pending', 'waiting')",
        (post_id,)
    )
    db.commit()

    await callback.message.answer(
        "❌ Партнёрское объявление отклонено."
    )
    await callback.answer("Готово.")


# ==================================================
# ЗАПАСНОЙ ОТВЕТ
# ==================================================

@dp.message()
async def fallback(message: Message):
    await message.answer(
        "Используйте кнопки меню или отправьте /start.",
        reply_markup=main_keyboard()
    )


# ==================================================
# ЗАПУСК
# ==================================================

async def main():
    init_db()

    logger.info("Бот запускается.")

    monitor_task = None

    if API_ID and API_HASH and TG_SESSION:
        monitor_task = asyncio.create_task(
            partner_monitor()
        )

    try:
        await dp.start_polling(bot)

    finally:
        if monitor_task:
            monitor_task.cancel()

            try:
                await monitor_task
            except asyncio.CancelledError:
                pass

        await bot.session.close()
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
