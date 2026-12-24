
import os
import asyncio

from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage


# НАСТРОЙКИ
TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHANNEL_ID = os.getenv("CHANNEL_ID")
QR_IMAGE_URL = os.getenv("QR_IMAGE_URL", "")

if not TOKEN or not ADMIN_ID or not CHANNEL_ID:
    raise RuntimeError(
        "Не настроены BOT_TOKEN, ADMIN_ID или CHANNEL_ID"
    )

bot = Bot(token=TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Временное хранение заявок
pending = {}


# ЭТАПЫ ЗАПОЛНЕНИЯ ОБЪЯВЛЕНИЯ
class AdForm(StatesGroup):
    category = State()
    photo = State()
    title = State()
    quantity = State()
    price = State()
    description = State()
    phone = State()
    confirm = State()
    receipt = State()


# ГЛАВНОЕ МЕНЮ
main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="📢 Разместить объявление")],
        [KeyboardButton(text="🌹 Смотреть объявления")],
        [KeyboardButton(text="ℹ️ Как это работает")],
        [KeyboardButton(text="📞 Поддержка")]
    ],
    resize_keyboard=True
)

categories = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🌹 Розы"),
         KeyboardButton(text="🌷 Тюльпаны")],
        [KeyboardButton(text="💐 Сборные букеты"),
         KeyboardButton(text="🌸 Пионы")],
        [KeyboardButton(text="🌺 Другие цветы")],
        [KeyboardButton(text="❌ Отмена")]
    ],
    resize_keyboard=True
)


# КОМАНДА START
@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "🌷 Добро пожаловать в «Цветы Бишкек»!\n\n"
        "Здесь вы можете продать свои цветы "
        "или найти красивый букет.\n\n"
        "📢 Размещение объявления — 150 сом.\n\n"
        "Выберите нужный раздел:",
        reply_markup=main_menu
    )


# КАК ЭТО РАБОТАЕТ
@dp.message(F.text == "ℹ️ Как это работает")
async def how_it_works(message: Message):
    await message.answer(
        "🌷 Как разместить объявление:\n\n"
        "1. Выберите категорию цветов.\n"
        "2. Отправьте фотографию.\n"
        "3. Укажите название и количество.\n"
        "4. Укажите цену и описание.\n"
        "5. Оставьте номер телефона.\n"
        "6. Оплатите 150 сом по QR-коду.\n"
        "7. Отправьте чек.\n\n"
        "После личной проверки оплаты "
        "администратор подтвердит публикацию.\n"
        "Бот автоматически разместит объявление в канале."
    )


# ПРОСМОТР КАНАЛА
@dp.message(F.text == "🌹 Смотреть объявления")
async def view_ads(message: Message):
    await message.answer(
        "🌹 Все объявления доступны в нашем канале:\n"
        "https://t.me/SveTi_BisHkeK"
    )


# ПОДДЕРЖКА
@dp.message(F.text == "📞 Поддержка")
async def support(message: Message):
    await message.answer(
        "📞 По вопросам обращайтесь к администратору:\n"
        "@eldarov_312"
    )


# НАЧАЛО ОБЪЯВЛЕНИЯ
@dp.message(F.text == "📢 Разместить объявление")
async def new_ad(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(AdForm.category)

    await message.answer(
        "🌷 Выберите категорию цветов:",
        reply_markup=categories
    )


# ВЫБОР КАТЕГОРИИ
@dp.message(AdForm.category)
async def get_category(message: Message, state: FSMContext):
    allowed = [
        "🌹 Розы",
        "🌷 Тюльпаны",
        "💐 Сборные букеты",
        "🌸 Пионы",
        "🌺 Другие цветы"
    ]

    if message.text not in allowed:
        await message.answer("Пожалуйста, выберите категорию кнопкой.")
        return

    await state.update_data(category=message.text)
    await state.set_state(AdForm.photo)

    await message.answer(
        "📸 Отправьте фотографию цветов:",
        reply_markup=ReplyKeyboardRemove()
    )


# ФОТО
@dp.message(AdForm.photo, F.photo)
async def get_photo(message: Message, state: FSMContext):
    await state.update_data(photo=message.photo[-1].file_id)
    await state.set_state(AdForm.title)
    await message.answer("🌹 Напишите название букета:")


# НАЗВАНИЕ
@dp.message(AdForm.title)
async def get_title(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Напишите название текстом.")
        return

    await state.update_data(title=message.text[:100])
    await state.set_state(AdForm.quantity)

    await message.answer("🌷 Укажите количество цветов:")


# КОЛИЧЕСТВО
@dp.message(AdForm.quantity)
async def get_quantity(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Укажите количество цифрами.")
        return

    await state.update_data(quantity=message.text[:50])
    await state.set_state(AdForm.price)

    await message.answer("💰 Укажите цену в сомах:")


# ЦЕНА
@dp.message(AdForm.price)
async def get_price(message: Message, state: FSMContext):
    if not message.text or not message.text.isdigit():
        await message.answer("Введите цену только цифрами.")
        return

    if int(message.text) <= 0:
        await message.answer("Цена должна быть больше нуля.")
        return

    await state.update_data(price=message.text)
    await state.set_state(AdForm.description)

    await message.answer("📝 Напишите описание цветов:")


# ОПИСАНИЕ
@dp.message(AdForm.description)
async def get_description(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Напишите описание текстом.")
        return

    await state.update_data(description=message.text[:500])
    await state.set_state(AdForm.phone)

    await message.answer("📞 Укажите номер телефона для покупателей:")


# ТЕЛЕФОН
@dp.message(AdForm.phone)
async def get_phone(message: Message, state: FSMContext):
    if not message.text:
        await message.answer("Укажите номер телефона текстом.")
        return

    await state.update_data(phone=message.text[:40])
    await state.set_state(AdForm.confirm)

    data = await state.get_data()

    preview = (
        "🌷 ПРОВЕРЬТЕ ОБЪЯВЛЕНИЕ\n\n"
        f"Категория: {data['category']}\n"
        f"Название: {data['title']}\n"
        f"Количество: {data['quantity']}\n"
        f"Цена: {data['price']} сом\n"
        f"Описание: {data['description']}\n"
        f"Телефон: {data['phone']}\n\n"
        "Всё правильно?"
    )

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Всё верно",
                    callback_data="confirm_ad"
                ),
                InlineKeyboardButton(
                    text="❌ Отмена",
                    callback_data="cancel_ad"
                )
            ]
        ]
    )

    await message.answer_photo(
        data["photo"],
        caption=preview,
        reply_markup=keyboard
    )


# ПОДТВЕРЖДЕНИЕ ОБЪЯВЛЕНИЯ
@dp.callback_query(F.data == "confirm_ad")
async def confirm_ad(callback: CallbackQuery, state: FSMContext):
    if await state.get_state() != AdForm.confirm.state:
        await callback.answer("Заявка уже обработана.")
        return

    await state.set_state(AdForm.receipt)
    payment_text = (
            "💳 ОПЛАТА РАЗМЕЩЕНИЯ\n\n"
            "Стоимость публикации — 150 сом.\n\n"
            "Нажмите кнопку ниже для оплаты через O!Bank.\n"
            "После оплаты отправьте фотографию чека.\n\n"
            "Администратор проверит поступление денег "
            "и подтвердит публикацию."
        )

        payment_keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="💳 Оплатить 150 сом",
                        url="https://payqr.kg/#00020101021132680012p2p.dengi.kg01048580111283539104885910129965021675211202121302123409%D0%AD%D0%9B%D0%AC%D0%94%D0%90%D0%A0%20%D0%9E.5204739953034175405150005906O!Bank63047A35"
                    )
                ]
            ]
        )

        await callback.message.answer(
            payment_text,
            reply_markup=payment_keyboard
        )

    await callback.message.answer(
            "После оплаты отправьте фотографию чека."
        )

    await callback.answer()

# ОТМЕНА ИЗ ПРЕДПРОСМОТРА
@dp.callback_query(F.data == "cancel_ad")
async def cancel_ad_callback(
    callback: CallbackQuery,
    state: FSMContext
):
    await state.clear()
    await callback.message.answer(
        "Заявка отменена.",
        reply_markup=main_menu
    )
    await callback.answer()


# ПОЛУЧЕНИЕ ЧЕКА
@dp.message(
    AdForm.receipt,
    F.photo | F.document
)
async def get_receipt(message: Message, state: FSMContext):
    user_id = message.from_user.id
    data = await state.get_data()

    if message.photo:
        receipt_id = message.photo[-1].file_id
    else:
        receipt_id = message.document.file_id

    pending[user_id] = {
        **data,
        "receipt": receipt_id
    }

    admin_text = (
        "🌷 НОВАЯ ЗАЯВКА\n\n"
        f"Категория: {data['category']}\n"
        f"Название: {data['title']}\n"
        f"Количество: {data['quantity']}\n"
        f"Цена: {data['price']} сом\n"
        f"Описание: {data['description']}\n"
        f"Телефон: {data['phone']}\n"
        f"Продавец: {message.from_user.full_name}\n"
        f"Telegram ID: {user_id}\n\n"
        "💳 Проверьте поступление 150 сом."
    )

    await bot.send_photo(
        ADMIN_ID,
        data["photo"],
        caption=admin_text
    )

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Оплата поступила — опубликовать",
                    callback_data=f"approve:{user_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=f"reject:{user_id}"
                )
            ]
        ]
    )

    await bot.send_document(
        ADMIN_ID,
        receipt_id,
        caption=f"💳 Чек продавца: {data['title']}",
        reply_markup=keyboard
    )

    await message.answer(
        "✅ Ваша заявка отправлена администратору!\n\n"
        "После проверки оплаты вы получите уведомление.",
        reply_markup=main_menu
    )

    await state.clear()


# АДМИН ПОДТВЕРЖДАЕТ ОПЛАТУ И ПУБЛИКУЕТ
@dp.callback_query(F.data.startswith("approve:"))
async def approve_ad(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    user_id = int(callback.data.split(":")[1])
    data = pending.get(user_id)

    if not data:
        await callback.answer(
            "Заявка не найдена. Возможно, бот перезапускался.",
            show_alert=True
        )
        return

    caption = (
        f"🌷 {data['title']}\n\n"
        f"Категория: {data['category']}\n"
        f"Количество: {data['quantity']}\n"
        f"💰 Цена: {data['price']} сом\n\n"
        f"📝 {data['description']}\n\n"
        f"📞 Связаться с продавцом: {data['phone']}\n\n"
        "🌷 Больше объявлений — @SveTi_BisHkeK"
    )

    await bot.send_photo(
        CHANNEL_ID,
        data["photo"],
        caption=caption
    )

    try:
        await bot.send_message(
            user_id,
            "🎉 Отлично! Оплата подтверждена.\n\n"
            "Ваше объявление опубликовано в канале "
            "@SveTi_BisHkeK."
        )
    except Exception:
        pass

    del pending[user_id]

    await callback.message.answer(
        "✅ Оплата подтверждена. Объявление опубликовано!"
    )
    await callback.answer("Опубликовано!")


# АДМИН ОТКЛОНЯЕТ ЗАЯВКУ
@dp.callback_query(F.data.startswith("reject:"))
async def reject_ad(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Нет доступа.", show_alert=True)
        return

    user_id = int(callback.data.split(":")[1])
    data = pending.pop(user_id, None)

    if not data:
        await callback.answer("Заявка не найдена.")
        return

    try:
        await bot.send_message(
            user_id,
            "❌ Ваша заявка отклонена.\n"
            "По вопросам обратитесь к @eldarov_312."
        )
    except Exception:
        pass

    await callback.message.answer("Заявка отклонена.")
    await callback.answer("Готово.")


# ОТМЕНА
@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Заявка отменена.",
        reply_markup=main_menu
    )


# ЗАПУСК
async def main():
    print("Бот запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
