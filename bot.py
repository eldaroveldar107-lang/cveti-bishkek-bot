import os
import asyncio
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import Message

TOKEN = os.getenv("BOT_TOKEN")

bot = Bot(token=TOKEN)
dp = Dispatcher()

@dp.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "🌷 Добро пожаловать в Цветы Бишкек!\n\n"
        "Здесь вы можете разместить объявление о продаже цветов.\n\n"
        "Чтобы подать объявление, напишите нам:\n"
        "@eldarov_312"
    )

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
