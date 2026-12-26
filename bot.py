
import asyncio
import logging
import os
import sqlite3
import tempfile
import io
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup,
    InlineKeyboardButton, BufferedInputFile
)
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from PIL import Image, ImageDraw, ImageFont

from telethon import TelegramClient, events
from telethon.sessions import StringSession


# =========================
# НАСТРОЙКИ
# =========================

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "8952815492"))

CHANNEL_ID = os.getenv("CHANNEL_ID", "@SveTi_BisHkeK")
CHANNEL_LINK = "https://t.me/SveTi_BisHkeK"

BOT_USERNAME = "@CvetiBishkekKG_bot"
SUPPORT = "@eldarov_312"

POST_PRICE = 50
MAX_PHOTOS = 5

PAYMENT_URL = (
    "https://payqr.kg/#00020101021132680012p2p.dengi.kg"
    "010485801112794251167863101299650216752112021213"
    "02123409%D0%AD%D0%9B%D0%AC%D0%94%D0%90%D0%A0%20"
    "О.520473995303417540450005906O!Bank63049941"
)

PARTNER_CHANNELS = [
    "cvety_bish",
    "Second_Flower_Bish"
]

API_ID = os.getenv("TG_API_ID", "")
API_HASH = os.getenv("TG_API_HASH", "")
TG_SESSION = os.getenv("TG_SESSION", "")

DB_PATH = os.getenv("DB_PATH", "bot.db")


# =========================
# БАЗА ДАННЫХ
# =========================

db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row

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

db.commit()


# =========================
# ЗАПУСК БОТА
# =========================

if not BOT_TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в Railway")

bot = Bot(BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# =========================
# СОСТОЯНИЯ ФОРМЫ
# =========================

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


# =========================
# КНОПКИ
# =========================

def main_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="🌸 Разместить объявление",
            callback_data="new_ad"
        )],
        [InlineKeyboardButton(
            text="📢 Смотреть объявления",
            url=CHANNEL_LINK
        )],
        [InlineKeyboardButton(
            text="ℹ️ Как это работает",
            callback_data="how"
        )],
        [InlineKeyboardButton(
            text="☎️ Поддержка",
            url="https://t.me/" + SUPPORT.replace("@", "")
        )]
    ])


def subscription_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text="📢 Подписаться на канал",
            url=CHANNEL_LINK
        )],
        [InlineKeyboardButton(
            text="✅ Я подписался — проверить",
            callback_data="check_sub"
        )]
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
        [InlineKeyboardButton(
            text="✅ Разрешение получено — опубликовать",
            callback_data=f"partner_publish_{post_id}"
        )],
        [InlineKeyboardButton(
            text="⏳ Ожидаю разрешения",
            callback_data=f"partner_wait_{post_id}"
        )],
        [InlineKeyboardButton(
            text="❌ Отклонить",
            callback_data=f"partner_reject_{post_id}"
        )]
    ])


# =========================
# ПРОВЕРКА ПОДПИСКИ
# =========================

async def is_subscribed(user_id):
    try:
        member = await bot.get_chat_member(
            CHANNEL_ID, user_id
        )
        return member.status not in ("left", "kicked")
    except Exception:
        return False


# =========================
# ВОДЯНОЙ ЗНАК
# =========================

def watermark_image(image_bytes):
    image = Image.open(io.BytesIO(image_bytes)).convert("RGBA")

    watermark = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(watermark)

    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 28)
    except Exception:
        font = ImageFont.load_default()

    text = BOT_USERNAME

    draw.text(
        (20, image.height // 2),
        text,
        font=font,
        fill=(255, 255, 255, 150),
        stroke_width=1,
        stroke_fill=(0, 0, 0, 90)
    )

    watermark = watermark.rotate(
        25, expand=False
    )

    result = Image.alpha_composite(image, watermark)

    output = io.BytesIO()
    result.convert("RGB").save(output, format="JPEG", quality=90)

    return output.getvalue()


# =========================
# ФОРМАТ ОБЪЯВЛЕНИЯ
# =========================

def format_ad(data):
    return (
        f"🌸 <b>{data['title']}</b>\n\n"
        f"💰 Цена: {data['price']}\n"
        f"📅 Дата покупки: {data['date_bought']}\n"
        f"🌷 Состояние: {data['condition']}\n"
        f"📍 Район: {data['district']}\n"
        f"🏠 Адрес: {data['address']}\n"
        f"📞 Телефон: {data['phone']}\n\n"
        f"📝 Описание: {data['description']}\n\n"
        f"📢 Перепродажа цветов Бишкек 🇰🇬\n"
        f"🤖 {BOT_USERNAME}"
    )


# =========================
# START
# =========================

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "🌸 Добро пожаловать!\n\n"
        "Здесь можно купить или продать цветы, "
        "мишек, подарки и другие товары.\n\n"
        "Размещение объявления — 50 сом.",
        reply_markup=main_keyboard()
    )


@dp.callback_query(F.data == "how")
async def how(callback: CallbackQuery):
    await callback.message.answer(
        "🌸 Как разместить объявление:\n\n"
        "1. Заполните форму.\n"
        "2. Подпишитесь на наш канал.\n"
        "3. Оплатите 50 сом.\n"
        "4. Отправьте чек.\n"
        "5. Дождитесь проверки администратора.\n\n"
        "После одобрения объявление появится в канале."
    )
    await callback.answer()


# =========================
# СОЗДАНИЕ ОБЪЯВЛЕНИЯ
# =========================

@dp.callback_query(F.data == "new_ad")
async def new_ad(callback: CallbackQuery, state: FSMContext):
    await state.clear()

    await state.set_state(AdForm.title)

    await callback.message.answer(
        "🌸 Напишите название товара:"
    )
    await callback.answer()


@dp.message(AdForm.title)
async def title_step(message: Message, state: FSMContext):
    await state.update_data(title=message.text)
    await state.set_state(AdForm.price)
    await message.answer("💰 Укажите цену:")


@dp.message(AdForm.price)
async def price_step(message: Message, state: FSMContext):
    await state.update_data(price=message.text)
    await state.set_state(AdForm.date_bought)
    await message.answer("📅 Когда купили товар? Если неизвестно, напишите «Не указано».")


@dp.message(AdForm.date_bought)
async def date_step(message: Message, state: FSMContext):
    await state.update_data(date_bought=message.text)
    await state.set_state(AdForm.condition)
    await message.answer("🌷 Укажите состояние товара:")


@dp.message(AdForm.condition)
async def condition_step(message: Message, state: FSMContext):
    await state.update_data(condition=message.text)
    await state.set_state(AdForm.district)
    await message.answer("📍 Укажите район:")


@dp.message(AdForm.district)
async def district_step(message: Message, state: FSMContext):
    await state.update_data(district=message.text)
    await state.set_state(AdForm.address)
    await message.answer("🏠 Укажите улицу или адрес:")


@dp.message(AdForm.address)
async def address_step(message: Message, state: FSMContext):
    await state.update_data(address=message.text)
    await state.set_state(AdForm.phone)
    await message.answer("📞 Укажите номер телефона продавца:")


@dp.message(AdForm.phone)
async def phone_step(message: Message, state: FSMContext):
    await state.update_data(phone=message.text)
    await state.set_state(AdForm.description)
    await message.answer("📝 Напишите описание товара:")


@dp.message(AdForm.description)
async def description_step(message: Message, state: FSMContext):
    await state.update_data(description=message.text)
    await state.set_state(AdForm.photos)
    await state.update_data(photos=[])

    await message.answer(
        "📸 Отправьте фотографии товара.\n"
        "Можно отправить до 5 фотографий.\n"
        "Когда закончите, напишите ГОТОВО."
    )


@dp.message(AdForm.photos, F.photo)
async def photo_step(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("photos", [])

    if len(photos) >= MAX_PHOTOS:
        await message.answer("Можно отправить максимум 5 фотографий.")
        return

    photos.append(message.photo[-1].file_id)
    await state.update_data(photos=photos)

    await message.answer(
        f"Фото добавлено: {len(photos)}/{MAX_PHOTOS}. "
        "Отправьте ещё или напишите ГОТОВО."
    )


@dp.message(AdForm.photos, F.text)
async def finish_photos(message: Message, state: FSMContext):
    if message.text.upper() != "ГОТОВО":
        await message.answer("Отправьте фото или напишите ГОТОВО.")
        return

    data = await state.get_data()

    if not data.get("photos"):
        await message.answer("Сначала отправьте хотя бы одно фото.")
        return

    if not await is_subscribed(message.from_user.id):
        await message.answer(
            "Чтобы разместить объявление, подпишитесь на наш канал.",
            reply_markup=subscription_keyboard()
        )
        return

    await state.update_data(photos=data["photos"])

    await message.answer(
        "💳 Стоимость размещения — 50 сом.\n\n"
        "Нажмите кнопку оплаты, затем отправьте чек.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(
                text="💳 Оплатить 50 сом",
                url=PAYMENT_URL
            )]
        ])
    )

    await state.clear()
    await state.set_state(None)

    await bot.send_message(
        message.from_user.id,
        "После оплаты отправьте сюда скриншот чека."
    )

    # Данные формы сохраняются до получения чека.
    await save_draft(message.from_user.id, data)


# =========================
# ЧЕРНОВИКИ И ОПЛАТА
# =========================

drafts = {}


async def save_draft(user_id, data):
    drafts[user_id] = data


@dp.callback_query(F.data == "check_sub")
async def check_sub(callback: CallbackQuery):
    if await is_subscribed(callback.from_user.id):
        await callback.message.answer(
            "✅ Подписка подтверждена. Продолжайте размещение."
        )
    else:
        await callback.message.answer(
            "❌ Подписка пока не обнаружена. Подпишитесь и проверьте снова.",
            reply_markup=subscription_keyboard()
        )
    await callback.answer()


@dp.message(F.photo)
async def receive_receipt(message: Message):
    user_id = message.from_user.id

    if user_id not in drafts:
        return

    if not await is_subscribed(user_id):
        await message.answer(
            "Сначала подпишитесь на канал.",
            reply_markup=subscription_keyboard()
        )
        return

    data = drafts[user_id]

    cursor = db.execute("""
        INSERT INTO users_posts
        (user_id, username, title, price, date_bought,
         condition, district, address, phone, description, photos)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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

    await bot.send_message(
        ADMIN_ID,
        f"💳 <b>Новая заявка №{post_id}</b>\n"
        f"От пользователя: {user_id}\n\n"
        f"{caption}\n\n"
        f"Чек приложен следующим сообщением.",
        reply_markup=admin_keyboard(post_id)
    )

    await bot.send_photo(
        ADMIN_ID,
        message.photo[-1].file_id,
        caption="🧾 Чек об оплате"
    )

    for photo_id in data["photos"][:1]:
        await bot.send_photo(ADMIN_ID, photo_id)

    drafts.pop(user_id, None)

    await message.answer(
        "✅ Чек получен! Администратор проверит оплату "
        "и рассмотрит объявление."
    )


# =========================
# ПУБЛИКАЦИЯ КЛИЕНТСКИХ ЗАЯВОК
# =========================

@dp.callback_query(F.data.startswith("approve_"))
async def approve_post(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.")
        return

    post_id = int(callback.data.split("_")[1])

    row = db.execute(
        "SELECT * FROM users_posts WHERE id=?",
        (post_id,)
    ).fetchone()

    if not row:
        await callback.answer("Объявление не найдено.")
        return

    data = dict(row)
    caption = format_ad(data)

    photo_ids = data["photos"].split(",")

    photo_file = await bot.get_file(photo_ids[0])
    downloaded = await bot.download_file(photo_file.file_path)
    photo_bytes = downloaded.read()

    marked = watermark_image(photo_bytes)

    await bot.send_photo(
        CHANNEL_ID,
        BufferedInputFile(marked, filename="advertisement.jpg"),
        caption=caption,
        parse_mode="HTML"
    )

    db.execute(
        "UPDATE users_posts SET status='published' WHERE id=?",
        (post_id,)
    )
    db.commit()

    await bot.send_message(
        data["user_id"],
        "🎉 Ваше объявление опубликовано в нашем канале!"
    )

    await callback.message.answer("✅ Опубликовано.")
    await callback.answer()


@dp.callback_query(F.data.startswith("reject_"))
async def reject_post(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.")
        return

    post_id = int(callback.data.split("_")[1])

    row = db.execute(
        "SELECT user_id FROM users_posts WHERE id=?",
        (post_id,)
    ).fetchone()

    if row:
        db.execute(
            "UPDATE users_posts SET status='rejected' WHERE id=?",
            (post_id,)
        )
        db.commit()

        await bot.send_message(
            row["user_id"],
            "❌ Ваше объявление отклонено. "
            "По вопросам обратитесь к администратору."
        )

    await callback.message.answer("Заявка отклонена.")
    await callback.answer()


# =========================
# ПАРТНЁРСКИЙ МОНИТОРИНГ
# =========================

def format_partner_text(text):
    text = text.strip() if text else "Не указано"

    return (
        "🌸 <b>Объявление</b>\n\n"
        f"{text}\n\n"
        "📍 Район: Не указано\n"
        "🏠 Адрес: Не указано\n"
        "📞 Телефон: Не указан\n"
        "📅 Дата покупки: Не указана\n"
        "🌷 Состояние: Не указано\n\n"
        "📢 Перепродажа цветов Бишкек 🇰🇬\n"
        f"🤖 {BOT_USERNAME}"
    )


async def send_partner_to_admin(source, source_id, text, photo_path=None):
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
    post_id = cursor.lastrowid

    caption = (
        "📥 <b>Новое объявление из партнёрского канала</b>\n\n"
        f"Источник: @{source}\n"
        f"Ссылка: https://t.me/{source}/{source_id}\n\n"
        f"{format_partner_text(text)}\n\n"
        "⚠️ Сначала получите разрешение владельца объявления."
    )

    if photo_path and os.path.exists(photo_path):
        with open(photo_path, "rb") as photo:
            await bot.send_photo(
                ADMIN_ID,
                BufferedInputFile(photo.read(), filename="partner.jpg"),
                caption=caption,
                reply_markup=partner_keyboard(post_id),
                parse_mode="HTML"
            )
    else:
        await bot.send_message(
            ADMIN_ID,
            caption,
            reply_markup=partner_keyboard(post_id),
            parse_mode="HTML",
            disable_web_page_preview=True
        )


async def partner_monitor():
    if not API_ID or not API_HASH or not TG_SESSION:
        logging.warning(
            "Партнёрский мониторинг не запущен: "
            "нет TG_API_ID, TG_API_HASH или TG_SESSION."
        )
        return

    client = TelegramClient(
        StringSession(TG_SESSION),
        int(API_ID),
        API_HASH
    )

    await client.start()

    @client.on(events.NewMessage(chats=PARTNER_CHANNELS))
    async def handler(event):
        try:
            chat = await event.get_chat()
            source = chat.username or str(chat.id)
            text = event.raw_text or ""

            photo_path = None

            if event.message.photo:
                os.makedirs("partner_photos", exist_ok=True)
                photo_path = await event.message.download_media(
                    file=f"partner_photos/{event.id}.jpg"
                )

            await send_partner_to_admin(
                source,
                event.id,
                text,
                photo_path
            )

        except Exception:
            logging.exception("Ошибка обработки партнёрского поста")

    logging.info("Мониторинг партнёрских каналов запущен.")
    await client.run_until_disconnected()


# =========================
# ПУБЛИКАЦИЯ ПАРТНЁРСКОГО ОБЪЯВЛЕНИЯ
# =========================

@dp.callback_query(F.data.startswith("partner_publish_"))
async def partner_publish(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.")
        return

    post_id = int(callback.data.split("_")[-1])

    row = db.execute(
        "SELECT * FROM partner_posts WHERE id=?",
        (post_id,)
    ).fetchone()

    if not row:
        await callback.answer("Объявление не найдено.")
        return

    if row["status"] == "published":
        await callback.answer("Уже опубликовано.")
        return

    caption = format_partner_text(row["text"])

    photo_path = row["photo_path"]

    if photo_path and os.path.exists(photo_path):
        with open(photo_path, "rb") as photo:
            marked = watermark_image(photo.read())

        await bot.send_photo(
            CHANNEL_ID,
            BufferedInputFile(marked, filename="partner.jpg"),
            caption=caption,
            parse_mode="HTML"
        )
    else:
        await bot.send_message(
            CHANNEL_ID,
            caption,
            parse_mode="HTML",
            disable_web_page_preview=True
        )

    db.execute(
        "UPDATE partner_posts SET status='published' WHERE id=?",
        (post_id,)
    )
    db.commit()

    await callback.message.answer("✅ Партнёрское объявление опубликовано.")
    await callback.answer()


@dp.callback_query(F.data.startswith("partner_wait_"))
async def partner_wait(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.")
        return

    post_id = int(callback.data.split("_")[-1])

    db.execute(
        "UPDATE partner_posts SET status='waiting' WHERE id=?",
        (post_id,)
    )
    db.commit()

    await callback.answer("Отмечено: ожидаем разрешения.")


@dp.callback_query(F.data.startswith("partner_reject_"))
async def partner_reject(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.")
        return

    post_id = int(callback.data.split("_")[-1])

    db.execute(
        "UPDATE partner_posts SET status='rejected' WHERE id=?",
        (post_id,)
    )
    db.commit()

    await callback.message.answer("Объявление отклонено.")
    await callback.answer()


# =========================
# ЗАПУСК
# =========================

async def main():
    logging.basicConfig(level=logging.INFO)

    if API_ID and API_HASH and TG_SESSION:
        asyncio.create_task(partner_monitor())

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
