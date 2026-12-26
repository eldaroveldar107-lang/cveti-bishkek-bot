
import os
import asyncio
import sqlite3
import logging
import html
from io import BytesIO
from datetime import datetime
from typing import Optional

from PIL import Image, ImageDraw, ImageFont
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message, CallbackQuery, ReplyKeyboardMarkup, KeyboardButton,
    ReplyKeyboardRemove, InlineKeyboardMarkup, InlineKeyboardButton,
    InputMediaPhoto, BufferedInputFile
)

# -------------------- НАСТРОЙКИ RAILWAY --------------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHANNEL_ID = os.getenv("CHANNEL_ID", "@SveTi_BisHkeK").strip()
CHANNEL_LINK = os.getenv("CHANNEL_LINK", "https://t.me/SveTi_BisHkeK").strip()
SUBSCRIPTION_CHANNEL = os.getenv("SUBSCRIPTION_CHANNEL", "@SveTi_BisHkeK").strip()
PAYMENT_URL = "https://payqr.kg/#00020101021132680012p2p.dengi.kg01048580111279425116786310129965021675211202121302123409%D0%AD%D0%9B%D0%AC%D0%94%D0%90%D0%A0%20%D0%9E.520473995303417540450005906O!Bank63049941"
QR_IMAGE_URL = os.getenv("QR_IMAGE_URL", "").strip()
DB_PATH = os.getenv("DB_PATH", "bot.db")

POST_PRICE = 50
MAX_PHOTOS = 5
BOT_USERNAME = "@CvetiBishkekKG_bot"
SUPPORT_USERNAME = "@eldarov_312"

if not BOT_TOKEN or ADMIN_ID <= 0 or not CHANNEL_ID:
    raise RuntimeError("Railway Variables must include BOT_TOKEN, ADMIN_ID and CHANNEL_ID.")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("cveti-bishkek")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())


# -------------------- SQLITE --------------------
def db_connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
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
                condition TEXT NOT NULL DEFAULT 'Не указано',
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
        columns = {row[1] for row in conn.execute("PRAGMA table_info(ads)").fetchall()}
        if "condition" not in columns:
            conn.execute("ALTER TABLE ads ADD COLUMN condition TEXT NOT NULL DEFAULT 'Не указано'")
        conn.commit()


def save_ad(user_id, username, seller_name, data, receipt_id, receipt_type):
    with db_connect() as conn:
        cur = conn.execute("""
            INSERT INTO ads (
                user_id, username, seller_name, photo_ids, title, price,
                flower_date, condition, district, street, description, phone,
                receipt_id, receipt_type, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """, (
            user_id, username or "", seller_name or "",
            "|".join(data["photos"]), data["title"], data["price"],
            data["flower_date"], data.get("condition", "Не указано"), data["district"], data["street"],
            data["description"], data["phone"], receipt_id, receipt_type,
            datetime.now().isoformat(timespec="seconds")
        ))
        conn.commit()
        return cur.lastrowid


def get_ad(ad_id):
    with db_connect() as conn:
        return conn.execute("SELECT * FROM ads WHERE id=?", (ad_id,)).fetchone()


def set_status(ad_id, status, message_ids=""):
    with db_connect() as conn:
        conn.execute(
            "UPDATE ads SET status=?, channel_message_ids=? WHERE id=?",
            (status, message_ids, ad_id)
        )
        conn.commit()


def split_photo_ids(row):
    return [x for x in row["photo_ids"].split("|") if x]


# -------------------- WATERMARK --------------------
def load_font(size):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ):
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


async def make_watermarked_photo(file_id):
    """
    Скачивает оригинал, наносит водяной знак и возвращает новый файл.
    Оригинал продавца не изменяется.
    """
    tg_file = await bot.get_file(file_id)
    downloaded = await bot.download_file(tg_file.file_path)
    raw = downloaded.read()

    image = Image.open(BytesIO(raw)).convert("RGBA")
    width, height = image.size

    font_size = max(22, int(min(width, height) * 0.060))
    font = load_font(font_size)
    text = BOT_USERNAME

    bbox = font.getbbox(text)
    text_w = bbox[2] - bbox[0] + 36
    text_h = bbox[3] - bbox[1] + 36

    layer = Image.new("RGBA", (text_w, text_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.text(
        (18 - bbox[0], 18 - bbox[1]),
        text,
        font=font,
        fill=(255, 255, 255, 185),
        stroke_width=max(2, font_size // 18),
        stroke_fill=(0, 0, 0, 115),
    )

    rotated = layer.rotate(28, expand=True, resample=Image.Resampling.BICUBIC)

    max_w = int(width * 0.92)
    max_h = int(height * 0.30)
    scale = min(1.0, max_w / rotated.width, max_h / rotated.height)

    if scale < 1.0:
        rotated = rotated.resize(
            (max(1, int(rotated.width * scale)), max(1, int(rotated.height * scale))),
            Image.Resampling.LANCZOS,
        )

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    x = (width - rotated.width) // 2
    y = (height - rotated.height) // 2
    overlay.alpha_composite(rotated, (x, y))

    result = Image.alpha_composite(image, overlay).convert("RGB")
    logger.info(
        "Watermark rendered for photo %s (%sx%s), font=%s",
        file_id, width, height, font_size
    )

    output = BytesIO()
    result.save(output, format="JPEG", quality=95, optimize=True)
    output.seek(0)
    return BufferedInputFile(output.read(), filename="flower_watermarked.jpg")


# -------------------- АНКЕТА --------------------
class AdForm(StatesGroup):
    photos = State()
    title = State()
    price = State()
    flower_date = State()
    condition = State()
    district = State()
    other_district = State()
    street = State()
    description = State()
    phone = State()
    confirm = State()
    receipt = State()
    subscription = State()


STEP_ORDER = [
    AdForm.photos,
    AdForm.title,
    AdForm.price,
    AdForm.flower_date,
    AdForm.condition,
    AdForm.district,
    AdForm.street,
    AdForm.description,
    AdForm.phone,
]

STEP_NAMES = {
    AdForm.photos.state: "фотографии",
    AdForm.title.state: "название букета",
    AdForm.price.state: "цена",
    AdForm.flower_date.state: "дата покупки цветов",
    AdForm.condition.state: "состояние и свежесть цветов",
    AdForm.district.state: "район",
    AdForm.other_district.state: "район",
    AdForm.street.state: "точный адрес",
    AdForm.description.state: "описание",
    AdForm.phone.state: "номер телефона",
}

DISTRICTS = [
    "Центр", "Аламедин-1", "Аламедин-2", "Аламедин-3",
    "Асанбай", "Джал", "Тунгуч", "Восток-5", "Кок-Жар",
    "Ак-Орго", "Ак-Ордо", "Арча-Бешик", "Дордой",
    "Калыс-Ордо", "Маевка", "Учкун", "Политех",
    "Рабочий городок", "Южные ворота",
    "1-й микрорайон", "2-й микрорайон", "3-й микрорайон",
    "4-й микрорайон", "5-й микрорайон", "6-й микрорайон",
    "7-й микрорайон", "8-й микрорайон", "9-й микрорайон",
    "10-й микрорайон", "11-й микрорайон", "12-й микрорайон",
]

MAIN_MENU = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🌷 Разместить объявление")],
        [KeyboardButton(text="📢 Смотреть объявления")],
        [KeyboardButton(text="ℹ️ Как это работает")],
        [KeyboardButton(text="📞 Поддержка")],
    ],
    resize_keyboard=True,
)

PHOTO_DONE_KB = InlineKeyboardMarkup(inline_keyboard=[
    [
        InlineKeyboardButton(text="⬅️ Назад", callback_data="nav:back"),
        InlineKeyboardButton(text="➡️ Вперёд", callback_data="photos_done")
    ]
])


def nav_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⬅️ Назад", callback_data="nav:back"),
        InlineKeyboardButton(text="➡️ Вперёд", callback_data="nav:next"),
    ]])


def district_keyboard():
    rows = []
    for i in range(0, len(DISTRICTS), 2):
        row = [InlineKeyboardButton(text=DISTRICTS[i], callback_data=f"district:{i}")]
        if i + 1 < len(DISTRICTS):
            row.append(InlineKeyboardButton(text=DISTRICTS[i + 1], callback_data=f"district:{i+1}"))
        rows.append(row)

    rows.append([
        InlineKeyboardButton(
            text="✍️ Другой район — написать вручную",
            callback_data="district:other"
        )
    ])
    rows.append([
        InlineKeyboardButton(text="⬅️ Назад", callback_data="nav:back"),
        InlineKeyboardButton(text="➡️ Вперёд", callback_data="nav:next"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def esc(value):
    return html.escape(str(value), quote=False)


def ad_caption(data):
    return (
        "🌸 <b>ПЕРЕПРОДАЖА ЦВЕТОВ | БИШКЕК</b>\n\n"
        f"<b>Название:</b> {esc(data['title'])}\n"
        f"<b>Цена:</b> {esc(data['price'])}\n"
        f"<b>Дата покупки цветов:</b> {esc(data['flower_date'])}\n"
        f"<b>Состояние цветов:</b> {esc(data.get('condition', 'Не указано'))}\n"
        f"<b>Район:</b> {esc(data['district'])}\n"
        f"<b>Адрес:</b> {esc(data['street'])}\n\n"
        f"<b>Для покупателей:</b>\n{esc(data['description'])}\n\n"
        f"<b>Контакты:</b> {esc(data['phone'])}\n\n"
        "📷 Перед покупкой уточните у продавца актуальность букета."
    )


async def ask_step(message: Message, state: FSMContext, step):
    await state.set_state(step)
    data = await state.get_data()

    if step == AdForm.photos:
        count = len(data.get("photos", []))
        await message.answer(
            f"📸 <b>Шаг 1 из 9 — фотографии</b>\n\n"
            f"Отправьте от 1 до {MAX_PHOTOS} фотографий букета.\n"
            f"Добавлено: {count}/{MAX_PHOTOS}. Когда закончите, нажмите кнопку ниже.",
            reply_markup=PHOTO_DONE_KB,
            parse_mode="HTML",
        )

    elif step == AdForm.title:
        await message.answer(
            "✍️ <b>Шаг 2 из 9 — название букета</b>\n\nНапишите название своими словами:",
            reply_markup=nav_keyboard(), parse_mode="HTML",
        )

    elif step == AdForm.price:
        await message.answer(
            "💰 <b>Шаг 3 из 9 — цена</b>\n\n"
            "Напишите цену так, как хотите показать покупателям. "
            "Например: «4000 сом, торг уместен».",
            reply_markup=nav_keyboard(), parse_mode="HTML",
        )

    elif step == AdForm.flower_date:
        await message.answer(
            "📅 <b>Шаг 4 из 9 — дата покупки цветов</b>\n\n"
            "Укажите дату покупки в формате ДД.ММ.ГГГГ. Например: 24.12.2026.",
            reply_markup=nav_keyboard(), parse_mode="HTML",
        )

    elif step == AdForm.condition:
        await message.answer(
            "🌷 <b>Шаг 5 из 9 — состояние и свежесть цветов</b>\n\n"
            "Опишите состояние букета: свежий, немного подвял, есть повреждённые цветы и т. п.",
            reply_markup=nav_keyboard(), parse_mode="HTML",
        )

    elif step == AdForm.district:
        await message.answer(
            "📍 <b>Шаг 6 из 9 — выберите район или жилмассив</b>",
            reply_markup=district_keyboard(), parse_mode="HTML",
        )

    elif step == AdForm.other_district:
        await message.answer(
            "📍 Напишите название района или жилмассива:",
            reply_markup=nav_keyboard(),
        )

    elif step == AdForm.street:
        await message.answer(
            "🏠 <b>Шаг 7 из 9 — точный адрес</b>\n\n"
            "Напишите улицу, номер дома или ориентир, где можно забрать цветы.",
            reply_markup=nav_keyboard(), parse_mode="HTML",
        )

    elif step == AdForm.description:
        await message.answer(
            "📝 <b>Шаг 8 из 9 — описание для покупателей</b>\n\n"
            "Расскажите о состоянии цветов, количестве, доставке, торге "
            "и других важных подробностях.",
            reply_markup=nav_keyboard(), parse_mode="HTML",
        )

    elif step == AdForm.phone:
        await message.answer(
            "📞 <b>Шаг 9 из 9 — номер продавца</b>\n\nУкажите номер телефона для связи.",
            reply_markup=nav_keyboard(), parse_mode="HTML",
        )


FIELD_FOR_STATE = {
    AdForm.title.state: "title",
    AdForm.price.state: "price",
    AdForm.flower_date.state: "flower_date",
    AdForm.condition.state: "condition",
    AdForm.district.state: "district",
    AdForm.other_district.state: "district",
    AdForm.street.state: "street",
    AdForm.description.state: "description",
    AdForm.phone.state: "phone",
}


def field_is_valid(step, data):
    if step == AdForm.photos:
        return bool(data.get("photos"))

    key = FIELD_FOR_STATE.get(step.state if hasattr(step, "state") else step)
    value = data.get(key, "") if key else ""

    if not isinstance(value, str) or not value.strip():
        return False
    if key == "title":
        return len(value.strip()) >= 2
    if key == "price":
        return len(value.strip()) >= 1
    if key == "flower_date":
        try:
            datetime.strptime(value.strip(), "%d.%m.%Y")
            return True
        except ValueError:
            return False
    if key == "condition":
        return len(value.strip()) >= 2
    if key == "district":
        return len(value.strip()) >= 2
    if key == "street":
        return len(value.strip()) >= 3
    if key == "description":
        return len(value.strip()) >= 2
    if key == "phone":
        digits = "".join(ch for ch in value if ch.isdigit())
        return len(digits) >= 7

    return bool(value.strip())


async def current_step(state: FSMContext):
    raw = await state.get_state()

    for step in STEP_ORDER:
        if step.state == raw:
            return step

    if raw == AdForm.other_district.state:
        return AdForm.other_district

    return None


async def show_preview(message: Message, state: FSMContext):
    data = await state.get_data()
    await state.set_state(AdForm.confirm)

    await message.answer(
        "🔎 <b>Проверьте объявление перед отправкой:</b>\n\n" + ad_caption(data),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Назад и изменить", callback_data="preview:back")],
            [InlineKeyboardButton(text="✅ Всё верно", callback_data="confirm_ad")],
        ]),
    )

    preview_photo = await make_watermarked_photo(data["photos"][0])
    await message.answer_photo(
        preview_photo,
        caption=f"📸 Предпросмотр фото с водяным знаком {BOT_USERNAME}. В канале будут обработаны все фотографии.",
    )


# -------------------- START И МЕНЮ --------------------
@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🌷 <b>Добро пожаловать в «Перепродажа цветов Бишкек»!</b>\n\n"
        "Здесь можно разместить объявление о продаже цветов "
        "и найти букеты от продавцов Бишкека.\n\n"
        f"📌 Стоимость размещения — {POST_PRICE} сом.\n\nВыберите нужный раздел:",
        reply_markup=MAIN_MENU, parse_mode="HTML",
    )


@dp.message(F.text == "📢 Смотреть объявления")
async def view_ads(message: Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🌸 Перейти в Telegram-канал", url=CHANNEL_LINK)
    ]])

    await message.answer(
        "🌷 Все объявления о продаже цветов из Бишкека находятся в нашем канале.\n\n"
        "Смотрите фотографии, цены и связывайтесь с продавцами напрямую!",
        reply_markup=kb,
    )


@dp.message(F.text == "ℹ️ Как это работает")
async def how_it_works(message: Message):
    await message.answer(
        "🌷 <b>Как разместить объявление?</b>\n\n"
        "1. Добавьте до 5 фотографий.\n"
        "2. Напишите название и цену.\n"
        "3. Укажите дату покупки и состояние цветов.\n"
        "4. Выберите район и напишите точный адрес.\n"
        "5. Добавьте описание и номер телефона.\n"
        "6. Подпишитесь на наш канал.\n"
        f"7. Оплатите размещение — {POST_PRICE} сом — и отправьте чек.\n\n"
        "Администратор вручную проверит поступление денег. "
        "После подтверждения бот автоматически опубликует объявление.\n"
        f"На фотографиях будет небольшой водяной знак {BOT_USERNAME}.",
        parse_mode="HTML",
    )


@dp.message(F.text == "📞 Поддержка")
async def support(message: Message):
    await message.answer(
        f"📞 По вопросам обращайтесь к администратору: {SUPPORT_USERNAME}"
    )


# -------------------- НАЧАЛО АНКЕТЫ И ПОЛУЧЕНИЕ ФОТО --------------------
@dp.message(F.text == "🌷 Разместить объявление")
async def new_ad(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(photos=[])
    await ask_step(message, state, AdForm.photos)


@dp.message(AdForm.photos, F.photo)
async def receive_photo(message: Message, state: FSMContext):
    data = await state.get_data()
    photos = data.get("photos", [])

    if len(photos) >= MAX_PHOTOS:
        await message.answer(f"Можно добавить максимум {MAX_PHOTOS} фотографий.")
        return

    photos.append(message.photo[-1].file_id)
    await state.update_data(photos=photos)

    await message.answer(
        f"✅ Фото добавлено ({len(photos)}/{MAX_PHOTOS}). "
        "Отправьте ещё или нажмите «Готово, продолжить».",
        reply_markup=PHOTO_DONE_KB,
    )


@dp.callback_query(F.data == "photos_done")
async def photos_done(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()

    if not data.get("photos"):
        await callback.answer(
            "Сначала отправьте хотя бы одну фотографию.",
            show_alert=True
        )
        return

    await callback.answer()
    await ask_step(callback.message, state, AdForm.title)


# -------------------- ВВОД ТЕКСТОВЫХ ПОЛЕЙ --------------------
@dp.message(AdForm.title)
async def receive_title(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Введите название букета текстом (минимум 2 символа).")
        return

    await state.update_data(title=message.text.strip()[:120])
    await message.answer(
        "✅ Название сохранено. Нажмите «Вперёд», чтобы продолжить, или «Назад», чтобы исправить.",
        reply_markup=nav_keyboard()
    )


@dp.message(AdForm.price)
async def receive_price(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("Введите цену текстом, например: 4000 сом, торг уместен.")
        return

    await state.update_data(price=message.text.strip()[:120])
    await message.answer(
        "✅ Цена сохранена. Нажмите «Вперёд» или «Назад».",
        reply_markup=nav_keyboard()
    )


@dp.message(AdForm.flower_date)
async def receive_date(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Введите дату в формате ДД.ММ.ГГГГ, например 24.12.2026.")
        return

    value = message.text.strip()

    try:
        datetime.strptime(value, "%d.%m.%Y")
    except ValueError:
        await message.answer("Дата должна быть в формате ДД.ММ.ГГГГ, например 24.12.2026.")
        return

    await state.update_data(flower_date=value)
    await message.answer(
        "✅ Дата сохранена. Нажмите «Вперёд» или «Назад».",
        reply_markup=nav_keyboard()
    )


@dp.message(AdForm.condition)
async def receive_condition(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Коротко опишите состояние и свежесть цветов.")
        return

    await state.update_data(condition=message.text.strip()[:250])
    await message.answer(
        "✅ Состояние сохранено. Нажмите «Вперёд» или «Назад».",
        reply_markup=nav_keyboard()
    )


@dp.callback_query(AdForm.district, F.data.startswith("district:"))
async def choose_district(callback: CallbackQuery, state: FSMContext):
    choice = callback.data.split(":", 1)[1]

    if choice == "other":
        await state.set_state(AdForm.other_district)
        await callback.answer()
        await callback.message.answer(
            "✍️ Напишите свой район или жилмассив:",
            reply_markup=nav_keyboard(),
        )
        return

    try:
        index = int(choice)
        district = DISTRICTS[index]
    except (ValueError, IndexError):
        await callback.answer(
            "Не удалось выбрать район. Попробуйте ещё раз.",
            show_alert=True
        )
        return

    await state.update_data(district=district)
    await callback.answer(f"Выбрано: {district}")
    await callback.message.answer(
        f"✅ Район выбран: {district}. Нажмите «Вперёд» или «Назад».",
        reply_markup=nav_keyboard(),
    )


@dp.message(AdForm.other_district)
async def receive_other_district(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Напишите название района или жилмассива.")
        return

    await state.update_data(district=message.text.strip()[:100])
    await message.answer(
        "✅ Район сохранён. Нажмите «Вперёд» или «Назад».",
        reply_markup=nav_keyboard()
    )


@dp.message(AdForm.street)
async def receive_street(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 3:
        await message.answer("Укажите улицу и по возможности номер дома или ориентир.")
        return

    await state.update_data(street=message.text.strip()[:180])
    await message.answer(
        "✅ Адрес сохранён. Нажмите «Вперёд» или «Назад».",
        reply_markup=nav_keyboard()
    )


@dp.message(AdForm.description)
async def receive_description(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("Добавьте описание для покупателей.")
        return

    await state.update_data(description=message.text.strip()[:700])
    await message.answer(
        "✅ Описание сохранено. Нажмите «Вперёд» или «Назад».",
        reply_markup=nav_keyboard()
    )


@dp.message(AdForm.phone)
async def receive_phone(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Введите номер телефона.")
        return

    value = message.text.strip()
    digits = "".join(ch for ch in value if ch.isdigit())

    if len(digits) < 7:
        await message.answer("Проверьте номер: в нём должно быть не менее 7 цифр.")
        return

    await state.update_data(phone=value[:50])
    await message.answer(
        "✅ Номер сохранён. Нажмите «Вперёд», чтобы проверить объявление, или «Назад».",
        reply_markup=nav_keyboard()
    )


# -------------------- НАЗАД / ВПЕРЁД --------------------
@dp.callback_query(F.data == "nav:back")
async def nav_back(callback: CallbackQuery, state: FSMContext):
    step = await current_step(state)

    if step is None:
        await callback.answer("Сейчас нельзя вернуться назад.", show_alert=True)
        return

    if step == AdForm.other_district:
        target = AdForm.district
    else:
        try:
            idx = next(i for i, item in enumerate(STEP_ORDER) if item.state == step.state)
        except StopIteration:
            await callback.answer("Не удалось определить шаг.", show_alert=True)
            return

        if idx == 0:
            await callback.answer("Это первый шаг анкеты.", show_alert=True)
            return

        target = STEP_ORDER[idx - 1]

    await callback.answer()
    await ask_step(callback.message, state, target)


@dp.callback_query(F.data == "nav:next")
async def nav_next(callback: CallbackQuery, state: FSMContext):
    step = await current_step(state)

    if step is None:
        await callback.answer("Сейчас нельзя перейти дальше.", show_alert=True)
        return

    data = await state.get_data()

    if not field_is_valid(step, data):
        missing = STEP_NAMES.get(step.state, "текущее поле")

        if step == AdForm.photos:
            reason = "Добавьте хотя бы одну фотографию."
        elif step == AdForm.flower_date:
            reason = "Введите правильную дату в формате ДД.ММ.ГГГГ."
        else:
            reason = f"Сначала заполните поле «{missing}»."

        await callback.answer(reason, show_alert=True)
        return

    if step == AdForm.other_district:
        target = AdForm.street
    else:
        try:
            idx = next(i for i, item in enumerate(STEP_ORDER) if item.state == step.state)
        except StopIteration:
            await callback.answer("Не удалось определить шаг.", show_alert=True)
            return

        if idx >= len(STEP_ORDER) - 1:
            await callback.answer()
            await show_preview(callback.message, state)
            return

        target = STEP_ORDER[idx + 1]

    await callback.answer()
    await ask_step(callback.message, state, target)


@dp.callback_query(F.data == "preview:back")
async def preview_back(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    await ask_step(callback.message, state, AdForm.phone)


# -------------------- ОБЯЗАТЕЛЬНАЯ ПОДПИСКА НА КАНАЛ --------------------
def subscription_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌷 Подписаться на канал", url=CHANNEL_LINK)],
        [InlineKeyboardButton(text="✅ Я подписался — проверить", callback_data="check_subscription")],
    ])


async def user_is_subscribed(user_id: int) -> bool:
    member = await bot.get_chat_member(
        chat_id=SUBSCRIPTION_CHANNEL,
        user_id=user_id
    )

    status = getattr(member, "status", None)

    if status in ("creator", "administrator", "member"):
        return True

    if status == "restricted" and getattr(member, "is_member", False):
        return True

    return False


async def send_payment_instructions(message: Message, state: FSMContext):
    if not PAYMENT_URL and not QR_IMAGE_URL:
        await message.answer(
            "⚠️ Оплата пока не настроена. Администратору нужно проверить PAYMENT_URL в Railway Variables."
        )
        return

    await state.set_state(AdForm.receipt)

    rows = []
    if PAYMENT_URL:
        rows.append([
            InlineKeyboardButton(
                text=f"💳 Оплатить {POST_PRICE} сом",
                url=PAYMENT_URL
            )
        ])

    payment_kb = InlineKeyboardMarkup(inline_keyboard=rows) if rows else None

    await message.answer(
        f"💳 <b>Оплата размещения — {POST_PRICE} сом</b>\n\n"
        "Нажмите кнопку оплаты. После перевода отправьте сюда фотографию или PDF/файл чека.\n\n"
        "⚠️ Чек сам по себе не подтверждает поступление денег. Администратор вручную проверит оплату и только после этого опубликует объявление.",
        reply_markup=payment_kb,
        parse_mode="HTML",
    )

    if QR_IMAGE_URL:
        try:
            await message.answer_photo(
                QR_IMAGE_URL,
                caption="🌷 QR-код для оплаты размещения."
            )
        except Exception:
            logger.exception("QR_IMAGE_URL could not be sent")
            await message.answer(
                "Не удалось показать QR-код. Используйте кнопку оплаты выше."
            )

    await message.answer("📎 После оплаты отправьте чек фотографией или PDF/файлом.")


# -------------------- ПРЕДПРОСМОТР И ОПЛАТА --------------------
@dp.callback_query(F.data == "confirm_ad")
async def confirm_ad(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != AdForm.confirm.state:
        await callback.answer("Это объявление уже обработано.", show_alert=True)
        return

    data = await state.get_data()

    required = [
        "photos", "title", "price", "flower_date", "condition",
        "district", "street", "description", "phone"
    ]

    if any(not data.get(key) for key in required):
        await callback.answer(
            "В анкете есть незаполненные поля. Вернитесь назад и заполните их.",
            show_alert=True
        )
        return

    if not PAYMENT_URL and not QR_IMAGE_URL:
        await callback.answer(
            "Оплата ещё не настроена. Сообщите администратору.",
            show_alert=True
        )
        await callback.message.answer(
            "⚠️ Оплата временно не настроена. Администратору нужно проверить PAYMENT_URL в Railway Variables."
        )
        return

    await state.set_state(AdForm.subscription)

    await callback.message.answer(
        "🌷 <b>Остался один шаг!</b>\n\n"
        "Чтобы отправить объявление на размещение, подпишитесь на наш Telegram-канал "
        "<b>«Перепродажа цветов Бишкек 🇰🇬»</b>.\n\n"
        "После подписки нажмите «Я подписался — проверить». Без подтверждённой подписки перейти к оплате нельзя.",
        reply_markup=subscription_keyboard(),
        parse_mode="HTML",
    )

    await callback.answer()


@dp.callback_query(F.data == "check_subscription")
async def check_subscription(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != AdForm.subscription.state:
        await callback.answer(
            "Сначала завершите заполнение объявления.",
            show_alert=True
        )
        return

    try:
        subscribed = await user_is_subscribed(callback.from_user.id)
    except Exception:
        logger.exception("Subscription check failed")
        await callback.answer(
            "Не удалось проверить подписку. Убедитесь, что бот добавлен администратором канала.",
            show_alert=True,
        )
        return

    if not subscribed:
        await callback.answer(
            "Пока не вижу подписку. Подпишитесь на канал и попробуйте ещё раз.",
            show_alert=True
        )
        return

    await callback.answer("Подписка подтверждена!")
    await callback.message.answer("✅ Отлично! Подписка подтверждена.")
    await send_payment_instructions(callback.message, state)


# -------------------- ПОЛУЧЕНИЕ ЧЕКА --------------------
@dp.message(AdForm.receipt, F.photo | F.document)
async def get_receipt(message: Message, state: FSMContext):
    try:
        subscribed = await user_is_subscribed(message.from_user.id)
    except Exception:
        logger.exception("Subscription re-check failed")
        await message.answer("⚠️ Не удалось проверить подписку. Напишите администратору.")
        return

    if not subscribed:
        await state.set_state(AdForm.subscription)
        await message.answer(
            "⚠️ Перед отправкой чека нужно быть подписанным на наш канал.",
            reply_markup=subscription_keyboard(),
        )
        return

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
        receipt_type,
    )

    admin_text = (
        f"🌷 <b>НОВАЯ ЗАЯВКА №{ad_id}</b>\n\n"
        + ad_caption(data)
        + f"\n\n<b>Продавец:</b> {esc(message.from_user.full_name)}"
        + f"\n<b>Telegram ID:</b> <code>{message.from_user.id}</code>"
        + f"\n\n💳 Проверьте поступление {POST_PRICE} сом вручную."
        + "\n\n📸 Ниже будут фотографии с водяным знаком для проверки перед публикацией."
    )

    await bot.send_message(ADMIN_ID, admin_text, parse_mode="HTML")

    # Пересылаем чек администратору.
    if receipt_type == "photo":
        await bot.send_photo(
            ADMIN_ID,
            receipt_id,
            caption=f"💳 Чек по заявке №{ad_id}"
        )
    else:
        await bot.send_document(
            ADMIN_ID,
            receipt_id,
            caption=f"💳 Чек по заявке №{ad_id}"
        )

    # ДО ПУБЛИКАЦИИ: наносим водяной знак на каждую фотографию
    # и отправляем обработанные фотографии администратору на проверку.
    photos = data.get("photos", [])[:MAX_PHOTOS]
    watermark_errors = []

    for index, photo_id in enumerate(photos, start=1):
        try:
            watermarked_photo = await make_watermarked_photo(photo_id)

            await bot.send_photo(
                ADMIN_ID,
                watermarked_photo,
                caption=(
                    f"📸 Заявка №{ad_id}\n"
                    f"Фото {index} из {len(photos)}\n"
                    f"Водяной знак: {BOT_USERNAME}"
                ),
            )

        except Exception:
            logger.exception(
                "Watermark preview failed for ad %s, photo %s",
                ad_id,
                index
            )
            watermark_errors.append(index)

    if watermark_errors:
        await bot.send_message(
            ADMIN_ID,
            "⚠️ Не удалось подготовить фотографии с водяным знаком: "
            + ", ".join(map(str, watermark_errors))
            + ". Проверьте ошибку перед публикацией."
        )
    else:
        await bot.send_message(
            ADMIN_ID,
            f"✅ Все {len(photos)} фотографий заявки №{ad_id} подготовлены с водяным знаком."
        )

    admin_kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="✅ Оплата поступила — опубликовать",
                callback_data=f"approve:{ad_id}"
            )
        ],
        [
            InlineKeyboardButton(
                text="❌ Отклонить",
                callback_data=f"reject:{ad_id}"
            )
        ],
    ])

    await bot.send_message(
        ADMIN_ID,
        f"Заявка №{ad_id}: проверьте оплату и фотографии, затем выберите действие.",
        reply_markup=admin_kb,
    )

    await message.answer(
        f"✅ Заявка №{ad_id} отправлена администратору!\n\n"
        "После ручной проверки оплаты объявление будет опубликовано в канале.",
        reply_markup=MAIN_MENU,
    )

    await state.clear()


@dp.message(AdForm.receipt)
async def receipt_only_file(message: Message):
    await message.answer("Пожалуйста, отправьте чек фотографией или PDF/файлом.")


# -------------------- ПУБЛИКАЦИЯ / ОТКЛОНЕНИЕ --------------------
@dp.callback_query(F.data.startswith("approve:"))
async def approve_ad(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        ad_id = int(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("Некорректный номер заявки.", show_alert=True)
        return

    row = get_ad(ad_id)

    if not row:
        await callback.answer("Заявка не найдена.", show_alert=True)
        return

    if row["status"] != "pending":
        await callback.answer(
            f"Заявка уже обработана: {row['status']}",
            show_alert=True
        )
        return

    # Статус меняется до публикации, чтобы повторное нажатие не создало дубль.
    set_status(ad_id, "publishing")

    photos = split_photo_ids(row)

    data = {
        "title": row["title"],
        "price": row["price"],
        "flower_date": row["flower_date"],
        "condition": row["condition"],
        "district": row["district"],
        "street": row["street"],
        "description": row["description"],
        "phone": row["phone"],
    }

    caption = ad_caption(data)

    try:
        logger.info(
            "Starting watermark processing for ad %s; photos=%s",
            ad_id,
            len(photos[:MAX_PHOTOS])
        )

        # ВАЖНО: перед отправкой в общий канал обрабатываем ВСЕ оригиналы.
        # Если хотя бы одно фото не обработалось, публикация не состоится.
        watermarked = []

        for fid in photos[:MAX_PHOTOS]:
            watermarked_photo = await make_watermarked_photo(fid)
            watermarked.append(watermarked_photo)

        if not watermarked or len(watermarked) != len(photos[:MAX_PHOTOS]):
            raise RuntimeError(
                "Не все фотографии удалось обработать водяным знаком."
            )

        logger.info(
            "Watermark processing complete for ad %s; processed=%s",
            ad_id,
            len(watermarked)
        )

        # В канал отправляются только фотографии с водяным знаком.
        if len(watermarked) == 1:
            sent = await bot.send_photo(
                CHANNEL_ID,
                watermarked[0],
                caption=caption,
                parse_mode="HTML"
            )
            message_ids = str(sent.message_id)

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

            sent_messages = await bot.send_media_group(CHANNEL_ID, media)
            message_ids = ",".join(
                str(item.message_id) for item in sent_messages
            )

        set_status(ad_id, "published", message_ids)

        try:
            await bot.send_message(
                row["user_id"],
                f"🎉 Оплата подтверждена! Ваше объявление №{ad_id} опубликовано в канале {CHANNEL_LINK}",
            )
        except Exception:
            logger.warning("Could not notify seller for ad %s", ad_id)

        await callback.message.answer(
            f"✅ Заявка №{ad_id} опубликована в канале."
        )
        await callback.answer("Опубликовано!")

    except Exception as exc:
        logger.exception("Publication failed for ad %s", ad_id)
        set_status(ad_id, "pending")

        await callback.answer(
            "Не удалось опубликовать. Проверьте, что бот — администратор канала с правом публикации.",
            show_alert=True,
        )

        await callback.message.answer(
            f"⚠️ Ошибка публикации заявки №{ad_id}: {esc(str(exc))}",
            parse_mode="HTML",
        )


@dp.callback_query(F.data.startswith("reject:"))
async def reject_ad(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        ad_id = int(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("Некорректный номер заявки.", show_alert=True)
        return

    row = get_ad(ad_id)

    if not row or row["status"] != "pending":
        await callback.answer(
            "Заявка не найдена или уже обработана.",
            show_alert=True
        )
        return

    set_status(ad_id, "rejected")

    try:
        await bot.send_message(
            row["user_id"],
            f"❌ Заявка №{ad_id} отклонена. По вопросам обратитесь к {SUPPORT_USERNAME}.",
        )
    except Exception:
        logger.warning(
            "Could not notify seller about rejection %s",
            ad_id
        )

    await callback.message.answer(f"Заявка №{ad_id} отклонена.")
    await callback.answer("Готово.")


# -------------------- ЗАЩИТА ОТ НЕПОДХОДЯЩИХ СООБЩЕНИЙ --------------------
@dp.message()
async def fallback(message: Message):
    await message.answer(
        "Чтобы продолжить заполнение, используйте кнопки под сообщениями бота "
        "и отправляйте ответ на текущий вопрос. Для возврата в меню отправьте /start.",
        reply_markup=MAIN_MENU,
    )


# -------------------- ЗАПУСК --------------------
async def main():
    init_db()
    logger.info("Flower resale bot starting")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
