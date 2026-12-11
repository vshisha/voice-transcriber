import asyncio
import logging
import os
import tempfile
from pathlib import Path

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

GROQ_URL = "https://api.groq.com/openai/v1"
WHISPER_MODEL = "whisper-large-v3-turbo"
EDITOR_MODEL = "openai/gpt-oss-20b"

MAX_FILE_SIZE = 20 * 1024 * 1024
MAX_CONCURRENT_REQUESTS = 2

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
logger = logging.getLogger(__name__)

if not BOT_TOKEN or not GROQ_API_KEY:
    raise RuntimeError("Не заданы BOT_TOKEN или GROQ_API_KEY в .env")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

EDITOR_PROMPT = """Ты — редактор расшифровок русскоязычных голосовых сообщений.

Сделай текст удобным для чтения, не меняя содержание.

Правила:
1. Исправляй пунктуацию, орфографию и очевидные грамматические ошибки.
2. Разбивай текст на логические абзацы.
3. Удаляй только очевидные слова-паразиты и случайные повторы.
4. Удаляй междометия вроде «господи», «блин», «ну»,
   только если они не несут смысловой нагрузки.
5. Не меняй имена, фамилии, названия организаций и специальные термины.
6. Не угадывай неразборчивые или ошибочно распознанные слова.
7. Если слово невозможно уверенно восстановить, оставляй его как есть.
8. Не перефразируй предложения и не меняй порядок слов без необходимости.
9. Не заменяй союзы и связующие слова.
10. Сохраняй все факты, суммы, даты и смысловые детали.
11. Не добавляй пояснений, комментариев и вступлений.

Верни только отредактированный текст."""


async def transcribe_audio(session, file_path):
    url = f"{GROQ_URL}/audio/transcriptions"

    with open(file_path, "rb") as audio_file:
        form = aiohttp.FormData()
        form.add_field(
            "file",
            audio_file,
            filename=Path(file_path).name,
            content_type="application/octet-stream"
        )
        form.add_field("model", WHISPER_MODEL)
        form.add_field("language", "ru")
        form.add_field("response_format", "json")

        async with session.post(
            url,
            data=form,
            headers={"Authorization": f"Bearer {GROQ_API_KEY}"}
        ) as response:
            if response.status != 200:
                error = await response.text()
                logger.error("Whisper HTTP %s: %s", response.status, error)
                raise RuntimeError("Ошибка распознавания аудио")

            result = await response.json()

    return result.get("text", "").strip()


async def format_text(session, source_text):
    url = f"{GROQ_URL}/chat/completions"

    payload = {
        "model": EDITOR_MODEL,
        "temperature": 0.1,
        "reasoning_effort": "low",
        "messages": [
            {"role": "system", "content": EDITOR_PROMPT},
            {"role": "user", "content": "Расшифровка:\n" + source_text}
        ]
    }

    async with session.post(
        url,
        json=payload,
        headers={"Authorization": f"Bearer {GROQ_API_KEY}"}
    ) as response:
        if response.status != 200:
            error = await response.text()
            logger.error("Editor HTTP %s: %s", response.status, error)
            raise RuntimeError("Ошибка редактирования текста")

        result = await response.json()

    return result["choices"][0]["message"].get("content", "").strip()


def split_text(text, limit=4000):
    parts = []

    while len(text) > limit:
        position = text.rfind("\n", 0, limit)
        if position < limit // 2:
            position = text.rfind(" ", 0, limit)
        if position < limit // 2:
            position = limit

        parts.append(text[:position].strip())
        text = text[position:].strip()

    if text:
        parts.append(text)

    return parts


@dp.message(CommandStart())
async def start_handler(message: Message):
    await message.answer(
        "Отправь голосовое сообщение или перешли мне аудиозапись.\n\n"
        "Я распознаю речь, исправлю пунктуацию, разобью текст на абзацы "
        "и уберу лишние слова-паразиты, сохранив исходный смысл."
    )


@dp.message(F.voice | F.audio | F.document)
async def audio_handler(message: Message):
    file_id = None
    filename = "audio"
    file_size = 0

    if message.voice:
        file_id = message.voice.file_id
        filename = "voice.ogg"
        file_size = message.voice.file_size or 0

    elif message.audio:
        file_id = message.audio.file_id
        filename = message.audio.file_name or "audio.mp3"
        file_size = message.audio.file_size or 0

    elif message.document:
        document = message.document
        mime_type = document.mime_type or ""
        filename = document.file_name or "audio"

        if not mime_type.startswith("audio/"):
            await message.answer(
                "Отправь голосовое сообщение или аудиофайл."
            )
            return

        file_id = document.file_id
        file_size = document.file_size or 0

    if file_size > MAX_FILE_SIZE:
        await message.answer("Файл слишком большой. Максимум — 20 МБ.")
        return

    status = await message.answer("Получил аудио. Начинаю обработку...")
    temp_path = None

    try:
        async with semaphore:
            suffix = Path(filename).suffix or ".audio"

            with tempfile.NamedTemporaryFile(
                suffix=suffix,
                delete=False
            ) as temp_file:
                temp_path = temp_file.name

            await bot.download(file_id, destination=temp_path)

            if os.path.getsize(temp_path) > MAX_FILE_SIZE:
                raise RuntimeError("Файл превышает допустимый размер")

            timeout = aiohttp.ClientTimeout(total=180)

            async with aiohttp.ClientSession(timeout=timeout) as session:
                await status.edit_text("Распознаю речь...")
                recognized = await transcribe_audio(session, temp_path)

                if not recognized:
                    await status.edit_text(
                        "Не удалось распознать речь в аудиозаписи."
                    )
                    return

                await status.edit_text("Редактирую текст...")
                formatted = await format_text(session, recognized)

            if not formatted:
                formatted = recognized

            parts = split_text(formatted)
            await status.edit_text(parts[0])

            for part in parts[1:]:
                await message.answer(part)

    except Exception:
        logger.exception("Ошибка обработки сообщения")
        try:
            await status.edit_text(
                "Не удалось обработать аудио. Попробуй отправить запись ещё раз."
            )
        except Exception:
            pass

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


async def main():
    logger.info("Voice Transcriber запускается")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
