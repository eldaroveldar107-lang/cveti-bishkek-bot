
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

if ADMIN_ID <= 0:
    raise RuntimeError("Проверь ADMIN_ID в Railway Variables.")

db_directory = os.path.dirname(DB_PATH)
if db_directory:
    os.makedirs(db_directory, exist_ok=True)

os.makedirs("partner_photos", exist_ok=True)


# ==================================================
# ЛОГИ
# ==================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

logger = logging.getLogger("flower_bot")


# ==================================================
# TELEGRAM BOT
# ==================================================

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


# ==================================================
# СОСТОЯНИЯ
# ==================================================

class AdForm(StatesGroup):
    title = State()
    price = State()
    date_bought = State()
    condition = State()
    district = State()
    address = State()
    phone = State()
    description = State()
    photos = State()
    receipt = State()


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
# ВОДЯНОЙ ЗНАК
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

    result = Image.alpha_composite(
        image,
        layer
    )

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
# ФОРМАТ ОБЪЯВЛЕНИЙ
# ==================================================

def format_ad(data):

    return (
        f"🌸 <b>{esc(data['title'])}</b>\n\n"
        f"💰 Цена: {esc(data['price'])}\n"
        f"📅 Дата покупки: {esc(data['date_bought'])}\n"
        f"🌷 Состояние: {esc(data['condition'])}\n"
        f"📍 Район: {esc(data['district'])}\n"
        f"🏠 Адрес: {esc(data['address'])}\n"
        f"📞 Телефон: {esc(data['phone'])}\n\n"
        f"📝 Описание:\n{esc(data['description'])}\n\n"
        "📢 Перепродажа цветов Бишкек 🇰🇬\n"
        f"🤖 {BOT_USERNAME}"
    )


def format_partner_text(text):

    original = (text or "").strip()

    if not original:
        original = "Подробности уточняйте у продавца."

    # Не допускаем превышения лимита Telegram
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
# START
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
        "1. Заполните анкету.\n"
        "2. Добавьте фотографии.\n"
        "3. Подпишитесь на канал.\n"
        f"4. Оплатите {POST_PRICE} сом.\n"
        "5. Отправьте чек.\n"
        "6. Дождитесь проверки администратора.\n\n"
        "После подтверждения оплаты объявление "
        "появится в нашем канале.",
        parse_mode="HTML"
    )

    await callback.answer()


# ==================================================
# СОЗДАНИЕ ОБЪЯВЛЕНИЯ
# ==================================================

@dp.callback_query(F.data == "new_ad")
async def new_ad(callback: CallbackQuery, state: FSMContext):

    await state.clear()

    await state.update_data(photos=[])

    await state.set_state(AdForm.title)

    await callback.message.answer(
        "🌸 <b>Шаг 1 из 9</b>\n\n"
        "Напишите название товара или букета:",
        parse_mode="HTML"
    )

    await callback.answer()


@dp.message(AdForm.title)
async def title_step(message: Message, state: FSMContext):

    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Введите название текстом.")
        return

    await state.update_data(
        title=message.text.strip()[:120]
    )

    await state.set_state(AdForm.price)

    await message.answer(
        "💰 <b>Шаг 2 из 9</b>\n\nУкажите цену в сомах:",
        parse_mode="HTML"
    )


@dp.message(AdForm.price)
async def price_step(message: Message, state: FSMContext):

    if not message.text or not message.text.strip():
        await message.answer("Укажите цену.")
        return

    await state.update_data(
        price=message.text.strip()[:100]
    )

    await state.set_state(AdForm.date_bought)

    await message.answer(
        "📅 <b>Шаг 3 из 9</b>\n\n"
        "Когда купили товар? Если неизвестно, напишите «Не указано».",
        parse_mode="HTML"
    )


@dp.message(AdForm.date_bought)
async def date_step(message: Message, state: FSMContext):

    if not message.text:
        await message.answer("Введите дату или «Не указано».")
        return

    await state.update_data(
        date_bought=message.text.strip()[:100]
    )

    await state.set_state(AdForm.condition)

    await message.answer(
        "🌷 <b>Шаг 4 из 9</b>\n\n"
        "Укажите состояние и свежесть цветов:",
        parse_mode="HTML"
    )


@dp.message(AdForm.condition)
async def condition_step(message: Message, state: FSMContext):

    if not message.text:
        await message.answer("Опишите состояние товара.")
        return

    await state.update_data(
        condition=message.text.strip()[:250]
    )

    await state.set_state(AdForm.district)

    await message.answer(
        "📍 <b>Шаг 5 из 9</b>\n\n"
        "Укажите район или жилмассив Бишкека:",
        parse_mode="HTML"
    )


@dp.message(AdForm.district)
async def district_step(message: Message, state: FSMContext):

    if not message.text:
        await message.answer("Укажите район.")
        return

    await state.update_data(
        district=message.text.strip()[:100]
    )

    await state.set_state(AdForm.address)

    await message.answer(
        "🏠 <b>Шаг 6 из 9</b>\n\n"
        "Укажите улицу, номер дома или ориентир:",
        parse_mode="HTML"
    )


@dp.message(AdForm.address)
async def address_step(message: Message, state: FSMContext):

    if not message.text:
        await message.answer("Укажите адрес.")
        return

    await state.update_data(
        address=message.text.strip()[:180]
    )

    await state.set_state(AdForm.phone)

    await message.answer(
        "📞 <b>Шаг 7 из 9</b>\n\n"
        "Укажите номер телефона продавца:",
        parse_mode="HTML"
    )


@dp.message(AdForm.phone)
async def phone_step(message: Message, state: FSMContext):

    if not message.text:
        await message.answer("Введите номер телефона.")
        return

    digits = "".join(
        x for x in message.text if x.isdigit()
    )

    if len(digits) < 7:
        await message.answer("Проверьте номер телефона.")
        return

    await state.update_data(
        phone=message.text.strip()[:50]
    )

    await state.set_state(AdForm.description)

    await message.answer(
        "📝 <b>Шаг 8 из 9</b>\n\n"
        "Напишите описание товара для покупателей:",
        parse_mode="HTML"
    )


@dp.message(AdForm.description)
async def description_step(message: Message, state: FSMContext):

    if not message.text:
        await message.answer("Напишите описание текстом.")
        return

    await state.update_data(
        description=message.text.strip()[:700]
    )

    await state.set_state(AdForm.photos)

    await message.answer(
        "📸 <b>Шаг 9 из 9</b>\n\n"
        f"Отправьте от 1 до {MAX_PHOTOS} фотографий.\n\n"
        "Когда закончите, напишите ГОТОВО.",
        parse_mode="HTML"
    )


# ==================================================
# ФОТОГРАФИИ ПОЛЬЗОВАТЕЛЕЙ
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
        "Отправьте ещё или напишите ГОТОВО."
    )


# ==================================================
# ПОДПИСКА И ОПЛАТА
# ==================================================

async def begin_payment(message: Message, state: FSMContext):

    data = await state.get_data()

    if not data.get("photos"):
        await message.answer("Сначала отправьте хотя бы одно фото.")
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


@dp.message(AdForm.photos, F.text)
async def finish_photos(message: Message, state: FSMContext):

    if message.text.strip().upper() != "ГОТОВО":
        await message.answer(
            "Отправьте фотографию или напишите ГОТОВО."
        )
        return

    data = await state.get_data()

    if not data.get("photos"):
        await message.answer(
            "Сначала отправьте хотя бы одну фотографию."
        )
        return

    if not await is_subscribed(message.from_user.id):

        await message.answer(
            "🌸 <b>Для размещения объявления необходимо "
            "подписаться на наш канал.</b>\n\n"
            "После подписки нажмите кнопку проверки.",
            reply_markup=subscription_keyboard(),
            parse_mode="HTML"
        )

        return

    await begin_payment(message, state)


@dp.callback_query(F.data == "check_sub")
async def check_sub(callback: CallbackQuery, state: FSMContext):

    current = await state.get_state()

    if current != AdForm.photos.state:
        await callback.answer(
            "Начните или продолжите заполнение объявления.",
            show_alert=True
        )
        return

    if not await is_subscribed(callback.from_user.id):

        await callback.answer(
            "Подписка пока не обнаружена.",
            show_alert=True
        )
        return

    data = await state.get_data()

    if not data.get("photos"):
        await callback.answer(
            "Сначала добавьте фотографии и напишите ГОТОВО.",
            show_alert=True
        )
        return

    await callback.answer("Подписка подтверждена!")

    await callback.message.answer(
        "✅ Подписка подтверждена!"
    )

    await begin_payment(callback.message, state)


# ==================================================
# ПОЛУЧЕНИЕ ЧЕКА
# ==================================================

@dp.message(AdForm.receipt, F.photo | F.document)
async def receive_receipt(message: Message, state: FSMContext):

    user_id = message.from_user.id

    if not await is_subscribed(user_id):

        await state.set_state(AdForm.photos)

        await message.answer(
            "Сначала подпишитесь на канал.",
            reply_markup=subscription_keyboard()
        )
        return

    data = await state.get_data()

    required = [
        "title", "price", "date_bought", "condition",
        "district", "address", "phone", "description", "photos"
    ]

    if any(not data.get(key) for key in required):
        await message.answer(
            "⚠️ Данные объявления потеряны. "
            "Начните заполнение заново командой /start."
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

    caption = format_ad(data)

    try:

        await bot.send_message(
            ADMIN_ID,
            f"💳 <b>НОВАЯ ЗАЯВКА №{post_id}</b>\n\n"
            f"{caption}\n\n"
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
            "⚠️ Не удалось отправить заявку администратору. "
            "Попробуйте позже или обратитесь в поддержку."
        )
        return

    await state.clear()

    await message.answer(
        f"✅ <b>Заявка №{post_id} принята!</b>\n\n"
        "Администратор проверит оплату.\n"
        "После подтверждения объявление появится в канале.",
        reply_markup=main_keyboard(),
        parse_mode="HTML"
    )


# ==================================================
# ПУБЛИКАЦИЯ ПОЛЬЗОВАТЕЛЬСКИХ ОБЪЯВЛЕНИЙ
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

    if not row:
        await callback.answer("Объявление не найдено.")
        return

    if row["status"] != "pending":
        await callback.answer(
            "Эта заявка уже обработана.",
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
                    media.append(
                        InputMediaPhoto(media=photo)
                    )

            await bot.send_media_group(
                CHANNEL_ID,
                media
            )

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

def save_partner_post(source, source_id, text, photo_path):

    existing = db.execute("""
        SELECT id FROM partner_posts
        WHERE source=? AND source_id=?
    """, (source, source_id)).fetchone()

    if existing:
        logger.info(
            "Партнёрский пост уже существует: %s",
            source_id
        )
        return None

    cursor = db.execute("""
        INSERT INTO partner_posts
        (source, source_id, text, photo_path, status, created_at)
        VALUES (?, ?, ?, ?, 'pending', ?)
    """, (
        source,
        source_id,
        text,
        photo_path,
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

    # Совместимость со старыми записями SQLite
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

    saved_value = json.dumps(
        photo_paths,
        ensure_ascii=False
    )

    post_id = save_partner_post(
        source,
        source_id,
        text,
        saved_value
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

        for path in valid_paths:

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

            await bot.send_photo(
                ADMIN_ID,
                media[0].media
            )

        else:

            await bot.send_media_group(
                ADMIN_ID,
                media
            )

    await bot.send_message(
        ADMIN_ID,
        caption,
        reply_markup=partner_keyboard(post_id),
        parse_mode="HTML",
        disable_web_page_preview=True
    )


# ==================================================
# TELETHON МОНИТОРИНГ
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

        # Одиночные объявления
        @client.on(events.NewMessage(chats=PARTNER_CHANNELS))
        async def single_handler(event):

            try:

                if event.message.grouped_id:
                    return

                chat = await event.get_chat()

                source = chat.username or str(chat.id)

                text = event.raw_text or ""

                photo_paths = []

                if event.message.photo:

                    path = await event.message.download_media(
                        file=(
                            f"partner_photos/"
                            f"{source}_{event.id}.jpg"
                        )
                    )

                    if path:
                        photo_paths.append(path)

                await send_partner_to_admin(
                    source,
                    event.id,
                    text,
                    photo_paths
                )

            except Exception:

                logger.exception(
                    "Ошибка обработки одиночного партнёрского поста"
                )

        # Альбомы
        @client.on(events.Album(chats=PARTNER_CHANNELS))
        async def album_handler(event):

            try:

                messages = event.messages

                if not messages:
                    return

                first_message = messages[0]

                chat = await first_message.get_chat()

                source = chat.username or str(chat.id)

                text = ""

                for item in messages:
                    if item.message:
                        text = item.message
                        break

                photo_paths = []

                for index, item in enumerate(messages):

                    path = await item.download_media(
                        file=(
                            f"partner_photos/"
                            f"{source}_{first_message.id}_{index}.jpg"
                        )
                    )

                    if path:
                        photo_paths.append(path)

                await send_partner_to_admin(
                    source,
                    first_message.id,
                    text,
                    photo_paths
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
# ПУБЛИКАЦИЯ ПАРТНЁРСКИХ ОБЪЯВЛЕНИЙ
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

    for path in valid_paths:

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

            media.append(
                InputMediaPhoto(media=photo)
            )

    await bot.send_media_group(
        CHANNEL_ID,
        media
    )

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

        photo_paths = get_partner_photo_paths(
            row["photo_path"]
        )

        caption = format_partner_text(row["text"])

        await send_partner_photos_to_channel(
            photo_paths,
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
