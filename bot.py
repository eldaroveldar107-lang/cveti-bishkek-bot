import os
import asyncio
import sqlite3
import logging
from io import BytesIO
from datetime import datetime

from PIL import Image, ImageDraw, ImageFont
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton,
    ReplyKeyboardRemove, InlineKeyboardMarkup, InlineKeyboardButton,
    InputMediaPhoto, BufferedInputFile
)

# -------------------- НАСТРОЙКИ ИЗ RAILWAY VARIABLES --------------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHANNEL_ID = os.getenv("CHANNEL_ID", "").strip()
PAYMENT_URL = os.getenv("PAYMENT_URL", "").strip()  # Ссылка на оплату 150 сом
QR_IMAGE_URL = os.getenv("QR_IMAGE_URL", "").strip()  # Необязательно: публичная ссылка на QR
DB_PATH = os.getenv("DB_PATH", "bot.db")

POST_PRICE = 150
MAX_PHOTOS = 5
BOT_USERNAME = "@CvetiBishkekKG_bot"

if not BOT_TOKEN or not ADMIN_ID or not CHANNEL_ID:
    raise RuntimeError(
        "Заполните Railway Variables: BOT_TOKEN, ADMIN_ID и CHANNEL_ID."
    )

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("cveti-bishkek")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# -------------------- БАЗА ДАННЫХ --------------------
def db_connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db_connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                seller_name TEXT,
                photo_ids TEXT NOT NULL,
                title TEXT NOT NULL,
                price TEXT NOT NULL,
                flower_date TEXT NOT NULL,
                district TEXT NOT NULL,
                street TEXT NOT NULL,
                description TEXT NOT NULL,
                phone TEXT NOT NULL,
                receipt_id TEXT,
                receipt_type TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                channel_message_ids TEXT,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()


def save_ad(user_id, username, seller_name, data, receipt_id, receipt_type):
    with db_connect() as conn:
        cur = conn.execute("""
            INSERT INTO ads (
                user_id, username, seller_name, photo_ids, title, price,
                flower_date, district, street, description, phone,
                receipt_id, receipt_type, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """, (
            user_id, username or "", seller_name or "",
            "|".join(data["photos"]), data["title"], data["price"],
            data["flower_date"], data["district"], data["street"],
            data["description"], data["phone"], receipt_id, receipt_type,
            datetime.now().isoformat(timespec="seconds")
        ))
        conn.commit()
        return cur.lastrowid


def get_ad(ad_id):
    with db_connect() as conn:
        return conn.execute("SELECT * FROM ads WHERE id=?", (ad_id,)).fetchone()


def set_status(ad_id, status, message_ids=None):
    with db_connect() as conn:
        conn.execute(
            "UPDATE ads SET status=?, channel_message_ids=? WHERE id=?",
            (status, message_ids or "", ad_id)
        )
        conn.commit()


def split_photo_ids(row):
    return [x for x in row["photo_ids"].split("|") if x]


# -------------------- ВОДЯНОЙ ЗНАК --------------------
def load_font(size):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            pass
    return ImageFont.load_default()


async def make_watermarked_photo(file_id):
    """Скачивает фото Telegram, наносит небольшой полупрозрачный диагональный watermark."""
    file = await bot.get_file(file_id)
    downloaded = await bot.download_file(file.file_path)
    raw = downloaded.read()

    image = Image.open(BytesIO(raw)).convert("RGBA")
    width, height = image.size

    # Размер текста адаптируется к размеру снимка.
    font_size = max(18, int(min(width, height) * 0.055))
    font = load_font(font_size)
    text = BOT_USERNAME

    # Отдельный слой позволяет повернуть надпись и сделать её полупрозрачной.
    bbox = font.getbbox(text)
    text_w = bbox[2] - bbox[0] + 36
    text_h = bbox[3] - bbox[1] + 36
    layer = Image.new("RGBA", (text_w, text_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.text((18 - bbox[0], 18 - bbox[1]), text, font=font,
              fill=(255, 255, 255, 88),
              stroke_width=max(1, font_size // 24),
              stroke_fill=(0, 0, 0, 28))

    rotated = layer.rotate(28, expand=True, resample=Image.Resampling.BICUBIC)
    x = (width - rotated.width) // 2
    y = (height - rotated.height) // 2

    # Не увеличиваем фотографию и не обрезаем её.
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    overlay.alpha_composite(rotated, (x, y))
    result = Image.alpha_composite(image, overlay).convert("RGB")

    output = BytesIO()
    result.save(output, format="JPEG", quality=94, optimize=True)
    output.seek(0)
    return BufferedInputFile(output.read(), filename="flower_watermarked.jpg")


# -------------------- АНКЕТА ПРОДАВЦА --------------------
class AdForm(StatesGroup):
    photos = State()
    title = State()
    price = State()
    flower_date = State()
    district = State()
    other_district = State()
    street = State()
    description = State()
    phone = State()
    confirm = State()
    receipt = State()


main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🌷 Разместить объявление")],
        [KeyboardButton(text="📢 Смотреть объявления")],
        [KeyboardButton(text="ℹ️ Как это работает")],
        [KeyboardButton(text="📞 Поддержка")]
    ],
    resize_keyboard=True
)

photo_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="✅ Готово, продолжить")],
        [KeyboardButton(text="❌ Отмена")]
    ],
    resize_keyboard=True
)

districts = [
    "Центр", "Аламедин-1", "Аламедин-2", "Аламедин-3",
    "Асанбай", "Джал", "Тунгуч", "Восток-5",
    "Кок-Жар", "Ак-Орго", "Ак-Ордо", "Арча-Бешик",
    "Дордой", "Калыс-Ордо", "Маевка", "Учкун",
    "Политех", "Рабочий городок", "Южные ворота",
    "1-й микрорайон", "2-й микрорайон", "3-й микрорайон",
    "4-й микрорайон", "5-й микрорайон", "6-й микрорайон",
    "7-й микрорайон", "8-й микрорайон", "9-й микрорайон",
    "10-й микрорайон", "11-й микрорайон", "12-й микрорайон",
    "Другой район / жилмассив"
]

district_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text=districts[i]), KeyboardButton(text=districts[i+1])]
        for i in range(0, len(districts)-1, 2)
    ] + [[KeyboardButton(text="Другой район (ввести вручную)")],
         [KeyboardButton(text="❌ Отмена")]],
    resize_keyboard=True
)


def cancel_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Отмена")]],
        resize_keyboard=True
    )


def ad_caption(data):
    return (
        "🌸 <b>ПЕРЕПРОДАЖА ЦВЕТОВ | БИШКЕК</b>\n\n"
        f"<b>Название:</b> {escape_html(data['title'])}\n"
        f"<b>Цена:</b> {escape_html(data['price'])}\n"
        f"<b>Дата покупки цветов:</b> {escape_html(data['flower_date'])}\n"
        f"<b>Район:</b> {escape_html(data['district'])}\n"
        f"<b>Адрес:</b> {escape_html(data['street'])}\n\n"
        f"<b>Для покупателей:</b>\n{escape_html(data['description'])}\n\n"
        f"<b>Контакты:</b> {escape_html(data['phone'])}\n\n"
        "📷 Перед покупкой рекомендуем уточнить актуальность букета у продавца."
    )


def escape_html(value):
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def get_preview_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Всё верно", callback_data="confirm_ad"),
        InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_ad")
    ]])


# -------------------- КОМАНДЫ И МЕНЮ --------------------
@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🌷 <b>Добро пожаловать в «Перепродажа цветов Бишкек»!</b>\n\n"
        "Здесь можно разместить объявление о продаже цветов "
        "и найти букеты от продавцов Бишкека.\n\n"
        f"📌 Стоимость размещения — {POST_PRICE} сом.\n"
        "Выберите нужный раздел:",
        reply_markup=main_menu,
        parse_mode="HTML"
    )


@dp.message(F.text == "ℹ️ Как это работает")
async def how_it_works(message: Message):
    await message.answer(
        "🌷 <b>Как разместить объявление?</b>\n\n"
        "1. Отправьте до 5 фотографий цветов.\n"
        "2. Напишите название букета.\n"
        "3. Укажите цену.\n"
        "4. Напишите дату покупки цветов.\n"
        "5. Выберите район и укажите точный адрес.\n"
        "6. Добавьте описание для покупателей и номер телефона.\n"
        f"7. Оплатите размещение — {POST_PRICE} сом — и отправьте чек.\n\n"
        "После проверки поступления оплаты администратор подтвердит "
        "публикацию. Объявление появится в канале автоматически.\n\n"
        f"На фотографии автоматически добавляется водяной знак {BOT_USERNAME}.",
        parse_mode="HTML"
    )


@dp.message(F.text == "📢 Смотреть объявления")
async def view_ads(message: Message):
    channel_link = os.getenv("CHANNEL_LINK", "").strip()
    if channel_link:
        await message.answer(f"🌷 Все объявления здесь:\n{channel_link}")
    else:
        await message.answer(
            "🌷 Все объявления находятся в нашем Telegram-канале. "
            "Ссылка скоро появится здесь."
        )


@dp.message(F.text == "📞 Поддержка")
async def support(message: Message):
    await message.answer("📞 По вопросам обращайтесь к администратору: @eldarov_312")


# -------------------- НАЧАЛО ЗАПОЛНЕНИЯ --------------------
@dp.message(F.text == "🌷 Разместить объявление")
async def new_ad(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(photos=[])
    await state.set_state(AdForm.photos)
    await message.answer(
        "📸 <b>Шаг 1 из 8 — фотографии</b>\n\n"
        "Отправьте фотографии букета. Можно добавить до 5 снимков.\n"
        "Когда закончите, нажмите «Готово, продолжить».",
        reply_markup=photo_menu,
        parse_mode="HTML"
    )


@dp.message(AdForm.photos, F.photo)
async def receive_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("photos", [])
    if len(photos) >= MAX_PHOTOS:
        await message.answer(f"Можно добавить не более {MAX_PHOTOS} фотографий.")
        return
    photos.append(message.photo[-1].file_id)
    await state.update_data(photos=photos)
    await message.answer(
        f"✅ Фото добавлено ({len(photos)}/{MAX_PHOTOS}). "
        "Отправьте ещё или нажмите «Готово, продолжить»."
    )


@dp.message(AdForm.photos, F.text == "✅ Готово, продолжить")
async def photos_done(message: Message, state: FSMContext):
    data = await state.get_data()
    if not data.get("photos"):
        await message.answer("Сначала отправьте хотя бы одну фотографию.")
        return
    await state.set_state(AdForm.title)
    await message.answer(
        "✍️ <b>Шаг 2 из 8 — название букета</b>\n\n"
        "Напишите название своими словами:",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML"
    )


@dp.message(AdForm.title)
async def get_title(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Напишите название букета текстом.")
        return
    await state.update_data(title=message.text.strip()[:120])
    await state.set_state(AdForm.price)
    await message.answer(
        "💰 <b>Шаг 3 из 8 — цена</b>\n\n"
        "Напишите цену так, как хотите показать покупателям. "
        "Например: «4000 сом, торг уместен».",
        parse_mode="HTML"
    )


@dp.message(AdForm.price)
async def get_price(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 1:
        await message.answer("Напишите цену текстом.")
        return
    await state.update_data(price=message.text.strip()[:100])
    await state.set_state(AdForm.flower_date)
    await message.answer(
        "📅 <b>Шаг 4 из 8 — дата покупки цветов</b>\n\n"
        "Укажите дату, когда купили цветы. Например: 24.12.2026.",
        parse_mode="HTML"
    )


@dp.message(AdForm.flower_date)
async def get_flower_date(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Укажите дату покупки цветов.")
        return
    await state.update_data(flower_date=message.text.strip()[:80])
    await state.set_state(AdForm.district)
    await message.answer(
        "📍 <b>Шаг 5 из 8 — выберите район или жилмассив</b>",
        reply_markup=district_keyboard,
        parse_mode="HTML"
    )


@dp.message(AdForm.district)
async def get_district(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Выберите район кнопкой.")
        return
    if message.text == "Другой район (ввести вручную)" or message.text == "Другой район / жилмассив":
        await state.set_state(AdForm.other_district)
        await message.answer("Напишите название своего района или жилмассива:")
        return
    if message.text not in districts:
        await message.answer("Пожалуйста, выберите район из списка или вариант «Другой район».")
        return
    await state.update_data(district=message.text)
    await state.set_state(AdForm.street)
    await message.answer(
        "🏠 <b>Шаг 6 из 8 — точный адрес</b>\n\n"
        "Напишите улицу, номер дома или ориентир, где можно забрать цветы.",
        reply_markup=cancel_keyboard(),
        parse_mode="HTML"
    )


@dp.message(AdForm.other_district)
async def get_other_district(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Напишите название района.")
        return
    await state.update_data(district=message.text.strip()[:100])
    await state.set_state(AdForm.street)
    await message.answer(
        "🏠 <b>Шаг 6 из 8 — точный адрес</b>\n\n"
        "Напишите улицу, номер дома или ориентир, где можно забрать цветы.",
        parse_mode="HTML"
    )


@dp.message(AdForm.street)
async def get_street(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 3:
        await message.answer("Укажите улицу и по возможности номер дома или ориентир.")
        return
    await state.update_data(street=message.text.strip()[:180])
    await state.set_state(AdForm.description)
    await message.answer(
        "📝 <b>Шаг 7 из 8 — описание для покупателей</b>\n\n"
        "Напишите всё, что покупателю важно знать: состояние цветов, "
        "количество, торг, доставка и другие подробности.",
        parse_mode="HTML"
    )


@dp.message(AdForm.description)
async def get_description(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Добавьте короткое описание для покупателей.")
        return
    await state.update_data(description=message.text.strip()[:700])
    await state.set_state(AdForm.phone)
    await message.answer("📞 <b>Шаг 8 из 8 — номер продавца</b>\n\nУкажите номер телефона для связи:", parse_mode="HTML")


@dp.message(AdForm.phone)
async def get_phone(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 5:
        await message.answer("Укажите номер телефона для связи.")
        return
    await state.update_data(phone=message.text.strip()[:50])
    await state.set_state(AdForm.confirm)
    data = await state.get_data()
    caption = ad_caption(data)
    await message.answer(
        "🔎 <b>Проверьте объявление перед отправкой:</b>\n\n" + caption,
        reply_markup=ReplyKeyboardRemove(),
        parse_mode="HTML"
    )
    # Показываем первое фото в предпросмотре.
    await message.answer_photo(
        data["photos"][0],
        caption="📸 Фото вашего объявления. В канале на снимках будет водяной знак.",
        reply_markup=get_preview_keyboard()
    )


# -------------------- ОПЛАТА И ЧЕК --------------------
@dp.callback_query(F.data == "confirm_ad")
async def confirm_ad(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != AdForm.confirm.state:
        await callback.answer("Заявка уже обработана.")
        return

    await state.set_state(AdForm.receipt)
    text = (
        f"💳 <b>Оплата размещения — {POST_PRICE} сом</b>\n\n"
        "Нажмите кнопку оплаты. После перевода отправьте сюда фото "
        "или файл чека.\n\n"
        "⚠️ Чек сам по себе не подтверждает поступление денег. "
        "Администратор проверит перевод и только после этого опубликует объявление."
    )
    buttons = []
    if PAYMENT_URL:
        buttons.append([InlineKeyboardButton(text=f"💳 Оплатить {POST_PRICE} сом", url=PAYMENT_URL)])
    payment_kb = InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None

    await callback.message.answer(text, reply_markup=payment_kb, parse_mode="HTML")
    if QR_IMAGE_URL:
        try:
            await callback.message.answer_photo(QR_IMAGE_URL, caption="QR-код для оплаты.")
        except Exception as e:
            logger.warning("Не удалось отправить QR: %s", e)
    await callback.message.answer("📎 После оплаты отправьте фотографию или PDF/файл чека.")
    await callback.answer()


@dp.message(AdForm.receipt, F.photo | F.document)
async def get_receipt(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.photo:
        receipt_id = message.photo[-1].file_id
        receipt_type = "photo"
    else:
        receipt_id = message.document.file_id
        receipt_type = "document"

    ad_id = save_ad(
        message.from_user.id,
        message.from_user.username,
        message.from_user.full_name,
        data,
        receipt_id,
        receipt_type
    )

    admin_text = (
        f"🌷 <b>НОВАЯ ЗАЯВКА №{ad_id}</b>\n\n"
        + ad_caption(data)
        + f"\n\n<b>Продавец:</b> {escape_html(message.from_user.full_name)}"
        + f"\n<b>Telegram ID:</b> <code>{message.from_user.id}</code>"
        + f"\n\n💳 Проверьте поступление {POST_PRICE} сом вручную."
    )
    admin_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Оплата поступила — опубликовать", callback_data=f"approve:{ad_id}")],
        [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject:{ad_id}")]
    ])

    await bot.send_message(ADMIN_ID, admin_text, parse_mode="HTML", reply_markup=admin_kb)
    if receipt_type == "photo":
        await bot.send_photo(ADMIN_ID, receipt_id, caption=f"💳 Чек по заявке №{ad_id}")
    else:
        await bot.send_document(ADMIN_ID, receipt_id, caption=f"💳 Чек по заявке №{ad_id}")

    await message.answer(
        "✅ <b>Заявка отправлена администратору!</b>\n\n"
        "После проверки поступления оплаты объявление будет опубликовано автоматически. "
        "Вы получите сообщение от бота.",
        reply_markup=main_menu,
        parse_mode="HTML"
    )
    await state.clear()


# -------------------- ПУБЛИКАЦИЯ И ОТКЛОНЕНИЕ --------------------
@dp.callback_query(F.data.startswith("approve:"))
async def approve_ad(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    ad_id = int(callback.data.split(":", 1)[1])
    row = get_ad(ad_id)
    if not row:
        await callback.answer("Заявка не найдена.", show_alert=True)
        return
    if row["status"] != "pending":
        await callback.answer(f"Эта заявка уже обработана: {row['status']}", show_alert=True)
        return

    # Блокируем повторную публикацию до отправки в канал.
    set_status(ad_id, "publishing")
    photos = split_photo_ids(row)
    data = {
        "title": row["title"], "price": row["price"],
        "flower_date": row["flower_date"], "district": row["district"],
        "street": row["street"], "description": row["description"],
        "phone": row["phone"]
    }
    caption = ad_caption(data)

    try:
        watermarked_photos = []
        for file_id in photos[:MAX_PHOTOS]:
            watermarked_photos.append(await make_watermarked_photo(file_id))

        # Telegram sendMediaGroup требует минимум 2 фотографии.
        if len(watermarked_photos) == 1:
            sent_one = await bot.send_photo(
                CHANNEL_ID,
                watermarked_photos[0],
                caption=caption,
                parse_mode="HTML"
            )
            message_ids = str(sent_one.message_id)
        else:
            media = []
            for index, watermarked in enumerate(watermarked_photos):
                if index == 0:
                    media.append(InputMediaPhoto(media=watermarked, caption=caption, parse_mode="HTML"))
                else:
                    media.append(InputMediaPhoto(media=watermarked))
            sent = await bot.send_media_group(CHANNEL_ID, media)
            message_ids = ",".join(str(m.message_id) for m in sent)
        set_status(ad_id, "published", message_ids)

        try:
            await bot.send_message(
                row["user_id"],
                f"🎉 Оплата подтверждена! Ваше объявление №{ad_id} опубликовано в канале."
            )
        except Exception:
            pass

        await callback.message.answer(f"✅ Заявка №{ad_id} опубликована в канале.")
        await callback.answer("Опубликовано!")
    except Exception as e:
        logger.exception("Ошибка публикации заявки %s", ad_id)
        set_status(ad_id, "pending")
        await callback.answer("Не удалось опубликовать. Проверьте права бота в канале и логи Railway.", show_alert=True)
        await callback.message.answer(f"⚠️ Ошибка публикации заявки №{ad_id}: {escape_html(str(e))}", parse_mode="HTML")


@dp.callback_query(F.data.startswith("reject:"))
async def reject_ad(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return
    ad_id = int(callback.data.split(":", 1)[1])
    row = get_ad(ad_id)
    if not row or row["status"] != "pending":
        await callback.answer("Заявка не найдена или уже обработана.")
        return
    set_status(ad_id, "rejected")
    try:
        await bot.send_message(
            row["user_id"],
            f"❌ Заявка №{ad_id} отклонена. По вопросам обратитесь к @eldarov_312."
        )
    except Exception:
        pass
    await callback.message.answer(f"Заявка №{ad_id} отклонена.")
    await callback.answer("Готово.")


# -------------------- ОТМЕНА --------------------
@dp.message(Command("cancel"))
@dp.message(F.text == "❌ Отмена")
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Заявка отменена. Вы вернулись в главное меню.", reply_markup=main_menu)


@dp.message()
async def fallback(message: Message):
    await message.answer("Выберите действие кнопкой в меню или отправьте /start.", reply_markup=main_menu)


# -------------------- ЗАПУСК --------------------
async def main():
    init_db()
    logger.info("Цветочный бот запускается...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
