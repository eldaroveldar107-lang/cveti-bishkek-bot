import asyncio
import json
import os
import sqlite3
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

# =========================
# НАСТРОЙКИ ИЗ RAILWAY
# =========================
BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHANNEL_ID = os.getenv("CHANNEL_ID", "@SveTi_BisHkeK")

# Ссылка на оплату O!Bank, которую вы прислали.
# При необходимости её можно заменить переменной PAYMENT_URL в Railway.
PAYMENT_URL = os.getenv(
    "PAYMENT_URL",
    "https://payqr.kg/#00020101021132680012p2p.dengi.kg01048580111283539104885910129965021675211202121302123409%D0%AD%D0%9B%D0%AC%D0%94%D0%90%D0%A0%20%D0%9E.5204739953034175405150005906O!Bank63047A35",
)

DB_PATH = os.getenv("DB_PATH", "flowers_bot.sqlite3")

if not BOT_TOKEN:
    raise RuntimeError("В Railway не задана переменная BOT_TOKEN.")
if ADMIN_ID <= 0:
    raise RuntimeError("В Railway неправильно задана переменная ADMIN_ID.")
if not CHANNEL_ID:
    raise RuntimeError("В Railway не задана переменная CHANNEL_ID.")


# =========================
# БАЗА ЗАЯВОК
# =========================
def db_connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db_connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                data_json TEXT NOT NULL,
                receipt_file_id TEXT NOT NULL,
                receipt_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                channel_message_id INTEGER,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def create_ad(user_id, data, receipt_file_id, receipt_type):
    with db_connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO ads
            (user_id, data_json, receipt_file_id, receipt_type, status, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?)
            """,
            (
                user_id,
                json.dumps(data, ensure_ascii=False),
                receipt_file_id,
                receipt_type,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
        return cursor.lastrowid


def get_ad(ad_id):
    with db_connect() as conn:
        row = conn.execute(
            "SELECT * FROM ads WHERE id = ?", (ad_id,)
        ).fetchone()
        if not row:
            return None
        result = dict(row)
        result["data"] = json.loads(result.pop("data_json"))
        return result


def set_ad_status(ad_id, old_status, new_status, channel_message_id=None):
    with db_connect() as conn:
        cursor = conn.execute(
            """
            UPDATE ads
            SET status = ?, channel_message_id = ?
            WHERE id = ? AND status = ?
            """,
            (new_status, channel_message_id, ad_id, old_status),
        )
        conn.commit()
        return cursor.rowcount == 1


# =========================
# СОСТОЯНИЯ АНКЕТЫ
# =========================
class AdForm(StatesGroup):
    category = State()
    photo = State()
    title = State()
    quantity = State()
    price = State()
    description = State()
    district = State()
    district_custom = State()
    phone = State()
    confirm = State()
    receipt = State()


main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📢 Разместить объявление")],
        [KeyboardButton(text="🌹 Смотреть объявления")],
        [KeyboardButton(text="ℹ️ Как это работает")],
        [KeyboardButton(text="📞 Поддержка")],
    ],
    resize_keyboard=True,
)

categories = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🌹 Розы"), KeyboardButton(text="🌷 Тюльпаны")],
        [KeyboardButton(text="💐 Сборные букеты"), KeyboardButton(text="🌸 Пионы")],
        [KeyboardButton(text="🌺 Другие цветы")],
        [KeyboardButton(text="❌ Отмена")],
    ],
    resize_keyboard=True,
)

category_names = {
    "🌹 Розы",
    "🌷 Тюльпаны",
    "💐 Сборные букеты",
    "🌸 Пионы",
    "🌺 Другие цветы",
}

# Районы и жилмассивы Бишкека. Продавец также может указать свой вариант.
DISTRICTS = [
    "🏙 Центр",
    "📍 Ак-Ордо",
    "📍 Ак-Орго",
    "📍 Арча-Бешик",
    "📍 Джал",
    "📍 Асанбай",
    "📍 Кок-Жар",
    "📍 Восток-5",
    "📍 Аламедин-1",
    "📍 Аламедин-6",
    "📍 Тунгуч",
    "📍 Дордой",
    "📍 Учкун",
    "📍 Калыс-Ордо",
    "📍 Рабочий городок",
    "📍 Ошский рынок",
    "📍 Западный автовокзал",
]


def district_keyboard():
    rows = []
    for i in range(0, len(DISTRICTS), 2):
        rows.append([KeyboardButton(text=x) for x in DISTRICTS[i:i + 2]])
    rows.append([KeyboardButton(text="✍️ Другой район / адрес")])
    rows.append([KeyboardButton(text="❌ Отмена")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)


def cancel_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="❌ Отмена")]],
        resize_keyboard=True,
    )


def admin_keyboard(ad_id):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Оплата поступила — опубликовать",
                    callback_data=f"approve:{ad_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=f"reject:{ad_id}",
                )
            ],
        ]
    )


def preview_text(data):
    return (
        "🌷 ПРОВЕРЬТЕ ОБЪЯВЛЕНИЕ\n\n"
        f"Категория: {data['category']}\n"
        f"Название: {data['title']}\n"
        f"Количество: {data['quantity']}\n"
        f"Цена: {data['price']} сом\n"
        f"Описание: {data['description']}\n"
        f"📍 Район: {data['district']}\n"
        f"Телефон: {data['phone']}\n\n"
        "Всё правильно?"
    )


def public_caption(data):
    return (
        f"🌷 {data['title']}\n\n"
        f"Категория: {data['category']}\n"
        f"Количество: {data['quantity']}\n"
        f"💰 Цена: {data['price']} сом\n\n"
        f"📝 {data['description']}\n\n"
        f"📍 Район / место получения: {data['district']}\n"
        f"📞 Связаться с продавцом: {data['phone']}\n\n"
        "🌷 Больше объявлений: @SveTi_BisHkeK"
    )


# =========================
# ЗАПУСК И МЕНЮ
# =========================
dp = Dispatcher(storage=MemoryStorage())


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🌷 Добро пожаловать в «Цветы Бишкек»!\n\n"
        "Здесь вы можете разместить объявление о продаже цветов "
        "или посмотреть предложения продавцов.\n\n"
        "📢 Стоимость размещения — 150 сом.\n\n"
        "Выберите нужный раздел:",
        reply_markup=main_menu,
    )


@dp.message(F.text == "ℹ️ Как это работает")
async def how_it_works(message: Message):
    await message.answer(
        "🌷 Как разместить объявление:\n\n"
        "1. Выберите категорию цветов.\n"
        "2. Отправьте фотографию.\n"
        "3. Укажите название и количество.\n"
        "4. Укажите цену и описание.\n"
        "5. Выберите район или укажите адрес.\n"
        "6. Оставьте номер телефона.\n"
        "7. Оплатите 150 сом по кнопке O!Bank.\n"
        "8. Отправьте фото или файл чека.\n\n"
        "Администратор лично проверит поступление денег. "
        "После подтверждения бот автоматически опубликует объявление "
        "в канале.",
    )


@dp.message(F.text == "🌹 Смотреть объявления")
async def view_ads(message: Message):
    await message.answer(
        "🌹 Все объявления доступны в нашем канале:\n"
        "https://t.me/SveTi_BisHkeK"
    )


@dp.message(F.text == "📞 Поддержка")
async def support(message: Message):
    await message.answer(
        "📞 По вопросам обращайтесь к администратору:\n"
        "@eldarov_312"
    )


# =========================
# ОТМЕНА
# =========================
@dp.message(Command("cancel"))
@dp.message(F.text == "❌ Отмена")
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Заявка отменена.",
        reply_markup=main_menu,
    )


# =========================
# СОЗДАНИЕ ОБЪЯВЛЕНИЯ
# =========================
@dp.message(F.text == "📢 Разместить объявление")
async def new_ad(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(AdForm.category)
    await message.answer(
        "🌷 Выберите категорию цветов:",
        reply_markup=categories,
    )


@dp.message(AdForm.category)
async def get_category(message: Message, state: FSMContext):
    if message.text not in category_names:
        await message.answer("Пожалуйста, выберите категорию кнопкой.")
        return

    await state.update_data(category=message.text)
    await state.set_state(AdForm.photo)
    await message.answer(
        "📸 Отправьте фотографию цветов:",
        reply_markup=ReplyKeyboardRemove(),
    )


@dp.message(AdForm.photo, F.photo)
async def get_photo(message: Message, state: FSMContext):
    await state.update_data(photo=message.photo[-1].file_id)
    await state.set_state(AdForm.title)
    await message.answer("🌹 Напишите название букета:", reply_markup=cancel_keyboard())


@dp.message(AdForm.photo)
async def photo_required(message: Message):
    await message.answer("Пожалуйста, отправьте именно фотографию.")


@dp.message(AdForm.title)
async def get_title(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("Напишите название текстом.")
        return

    await state.update_data(title=message.text.strip()[:80])
    await state.set_state(AdForm.quantity)
    await message.answer("🌷 Укажите количество цветов:", reply_markup=cancel_keyboard())


@dp.message(AdForm.quantity)
async def get_quantity(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("Укажите количество текстом, например: 25 роз.")
        return

    await state.update_data(quantity=message.text.strip()[:50])
    await state.set_state(AdForm.price)
    await message.answer("💰 Укажите цену в сомах цифрами:", reply_markup=cancel_keyboard())


@dp.message(AdForm.price)
async def get_price(message: Message, state: FSMContext):
    if not message.text or not message.text.strip().isdigit():
        await message.answer("Введите цену только цифрами, например: 1500.")
        return

    if int(message.text.strip()) <= 0:
        await message.answer("Цена должна быть больше нуля.")
        return

    await state.update_data(price=message.text.strip())
    await state.set_state(AdForm.description)
    await message.answer("📝 Напишите описание цветов:", reply_markup=cancel_keyboard())


@dp.message(AdForm.description)
async def get_description(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("Напишите описание текстом.")
        return

    await state.update_data(description=message.text.strip()[:350])
    await state.set_state(AdForm.district)
    await message.answer(
        "📍 Выберите район или жилмассив, где находятся цветы.\n\n"
        "Покупатели увидят это место в объявлении и будут знать, откуда забирать заказ.",
        reply_markup=district_keyboard(),
    )


@dp.message(AdForm.district)
async def get_district(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Выберите район кнопкой или нажмите «Другой район / адрес».")
        return

    if message.text == "✍️ Другой район / адрес":
        await state.set_state(AdForm.district_custom)
        await message.answer(
            "✍️ Напишите свой район, жилмассив или ближайший ориентир:",
            reply_markup=cancel_keyboard(),
        )
        return

    if message.text not in DISTRICTS:
        await message.answer("Пожалуйста, выберите район кнопкой или укажите свой вариант.")
        return

    await state.update_data(district=message.text)
    await state.set_state(AdForm.phone)
    await message.answer(
        "📞 Укажите номер телефона для покупателей:",
        reply_markup=cancel_keyboard(),
    )


@dp.message(AdForm.district_custom)
async def get_custom_district(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("Напишите район или ориентир текстом.")
        return

    await state.update_data(district=message.text.strip()[:100])
    await state.set_state(AdForm.phone)
    await message.answer(
        "📞 Укажите номер телефона для покупателей:",
        reply_markup=cancel_keyboard(),
    )


@dp.message(AdForm.phone)
async def get_phone(message: Message, state: FSMContext):
    if not message.text or not message.text.strip():
        await message.answer("Укажите номер телефона текстом.")
        return

    await state.update_data(phone=message.text.strip()[:40])
    await state.set_state(AdForm.confirm)

    data = await state.get_data()
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Всё верно", callback_data="confirm_ad"),
                InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_ad"),
            ]
        ]
    )

    await message.answer_photo(
        data["photo"],
        caption=preview_text(data),
        reply_markup=keyboard,
    )


@dp.callback_query(F.data == "cancel_ad")
async def cancel_preview(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer(
        "Заявка отменена.",
        reply_markup=main_menu,
    )
    await callback.answer()


@dp.callback_query(F.data == "confirm_ad")
async def confirm_ad(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != AdForm.confirm.state:
        await callback.answer("Заявка уже обработана.", show_alert=True)
        return

    await state.set_state(AdForm.receipt)

    payment_text = (
        "💳 ОПЛАТА РАЗМЕЩЕНИЯ\n\n"
        "Стоимость публикации — 150 сом.\n\n"
        "Нажмите кнопку ниже для оплаты через O!Bank.\n"
        "После оплаты отправьте сюда фотографию или файл чека.\n\n"
        "Администратор лично проверит поступление денег "
        "и подтвердит публикацию."
    )

    payment_keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💳 Оплатить 150 сом",
                    url=PAYMENT_URL,
                )
            ]
        ]
    )

    await callback.message.answer(
        payment_text,
        reply_markup=payment_keyboard,
    )
    await callback.message.answer(
        "После оплаты отправьте фотографию или PDF-файл чека."
    )
    await callback.answer()


# =========================
# ПОЛУЧЕНИЕ ЧЕКА И УВЕДОМЛЕНИЕ АДМИНА
# =========================
@dp.message(AdForm.receipt, F.photo)
async def receive_photo_receipt(message: Message, state: FSMContext, bot: Bot):
    await save_and_send_application(
        message=message,
        state=state,
        bot=bot,
        receipt_file_id=message.photo[-1].file_id,
        receipt_type="photo",
    )


@dp.message(AdForm.receipt, F.document)
async def receive_document_receipt(message: Message, state: FSMContext, bot: Bot):
    await save_and_send_application(
        message=message,
        state=state,
        bot=bot,
        receipt_file_id=message.document.file_id,
        receipt_type="document",
    )


async def save_and_send_application(
    message: Message,
    state: FSMContext,
    bot: Bot,
    receipt_file_id: str,
    receipt_type: str,
):
    data = await state.get_data()
    if not data or "photo" not in data:
        await state.clear()
        await message.answer(
            "Не удалось найти данные объявления. Начните заново: /start",
            reply_markup=main_menu,
        )
        return

    ad_data = {
        "category": data["category"],
        "photo": data["photo"],
        "title": data["title"],
        "quantity": data["quantity"],
        "price": data["price"],
        "description": data["description"],
        "district": data["district"],
        "phone": data["phone"],
        "seller_name": message.from_user.full_name,
        "seller_username": message.from_user.username or "",
    }

    ad_id = create_ad(
        user_id=message.from_user.id,
        data=ad_data,
        receipt_file_id=receipt_file_id,
        receipt_type=receipt_type,
    )

    admin_text = (
        f"🌷 НОВАЯ ЗАЯВКА №{ad_id}\n\n"
        f"Категория: {ad_data['category']}\n"
        f"Название: {ad_data['title']}\n"
        f"Количество: {ad_data['quantity']}\n"
        f"Цена: {ad_data['price']} сом\n"
        f"Описание: {ad_data['description']}\n"
        f"Район / место получения: {ad_data['district']}\n"
        f"Телефон: {ad_data['phone']}\n\n"
        f"Продавец: {ad_data['seller_name']}\n"
        f"Telegram ID: {message.from_user.id}\n\n"
        "⚠️ Сначала проверьте в O!Bank, что 150 сом действительно поступили. "
        "Только после этого нажмите «Оплата поступила — опубликовать»."
    )

    # Фото объявления отправляется администратору отдельно.
    await bot.send_photo(
        ADMIN_ID,
        ad_data["photo"],
        caption=f"Фото объявления №{ad_id}: {ad_data['title']}",
    )

    # Чек и кнопки решения приходят администратору одним сообщением.
    if receipt_type == "photo":
        await bot.send_photo(
            ADMIN_ID,
            receipt_file_id,
            caption=admin_text,
            reply_markup=admin_keyboard(ad_id),
        )
    else:
        await bot.send_document(
            ADMIN_ID,
            receipt_file_id,
            caption=admin_text,
            reply_markup=admin_keyboard(ad_id),
        )

    await message.answer(
        f"✅ Заявка №{ad_id} отправлена администратору!\n\n"
        "После проверки поступления оплаты вы получите уведомление. "
        "Объявление появится в канале только после подтверждения.",
        reply_markup=main_menu,
    )
    await state.clear()


@dp.message(AdForm.receipt)
async def receipt_required(message: Message):
    await message.answer("Пожалуйста, отправьте фото чека или PDF-файл.")


# =========================
# АДМИН: ПОДТВЕРДИТЬ И ОПУБЛИКОВАТЬ
# =========================
@dp.callback_query(F.data.startswith("approve:"))
async def approve_ad(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        ad_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный номер заявки.", show_alert=True)
        return

    ad = get_ad(ad_id)
    if not ad:
        await callback.answer("Заявка не найдена.", show_alert=True)
        return

    if ad["status"] != "pending":
        await callback.answer("Эта заявка уже обработана.", show_alert=True)
        return

    # Сначала блокируем повторное нажатие, затем публикуем.
    if not set_ad_status(ad_id, "pending", "publishing"):
        await callback.answer("Заявка уже обрабатывается.", show_alert=True)
        return

    try:
        sent = await bot.send_photo(
            CHANNEL_ID,
            ad["data"]["photo"],
            caption=public_caption(ad["data"]),
        )
    except Exception as error:
        set_ad_status(ad_id, "publishing", "pending")
        await callback.answer(
            "Не удалось опубликовать. Проверьте, что бот — администратор канала.",
            show_alert=True,
        )
        await callback.message.answer(f"Ошибка публикации заявки №{ad_id}: {error}")
        return

    set_ad_status(
        ad_id,
        "publishing",
        "published",
        channel_message_id=sent.message_id,
    )

    try:
        await bot.send_message(
            ad["user_id"],
            f"🎉 Оплата подтверждена!\n\n"
            f"Ваше объявление №{ad_id} опубликовано в канале "
            "@SveTi_BisHkeK.",
        )
    except Exception:
        pass

    await callback.message.answer(
        f"✅ Заявка №{ad_id}: оплата подтверждена, объявление опубликовано."
    )
    await callback.answer("Опубликовано!")


# =========================
# АДМИН: ОТКЛОНИТЬ
# =========================
@dp.callback_query(F.data.startswith("reject:"))
async def reject_ad(callback: CallbackQuery, bot: Bot):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    try:
        ad_id = int(callback.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный номер заявки.", show_alert=True)
        return

    ad = get_ad(ad_id)
    if not ad or ad["status"] != "pending":
        await callback.answer("Заявка не найдена или уже обработана.", show_alert=True)
        return

    if not set_ad_status(ad_id, "pending", "rejected"):
        await callback.answer("Заявка уже обрабатывается.", show_alert=True)
        return

    try:
        await bot.send_message(
            ad["user_id"],
            f"❌ Ваша заявка №{ad_id} отклонена.\n"
            "По вопросам обратитесь к @eldarov_312.",
        )
    except Exception:
        pass

    await callback.message.answer(f"Заявка №{ad_id} отклонена.")
    await callback.answer("Готово.")


# =========================
# ЗАПУСК
# =========================
async def main():
    init_db()
    bot = Bot(token=BOT_TOKEN)
    print("Цветы Бишкек: бот запущен.")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())


