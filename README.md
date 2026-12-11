# Транскрибатор

Telegram-бот для распознавания и редактирования голосовых сообщений.

## Возможности

- Распознавание речи через Groq Whisper.
- Редактирование текста через Groq GPT OSS 20B.
- Исправление пунктуации и орфографии.
- Разделение текста на абзацы.
- Удаление очевидных слов-паразитов и повторов.
- Поддержка нескольких пользователей.

## Установка на Ubuntu

Клонировать репозиторий:

    git clone https://github.com/vshisha/voice-transcriber.git
    cd voice-transcriber

Запустить установщик от root:

    bash install.sh

Установщик запросит:
- токен Telegram-бота;
- API-ключ Groq.

Ключи сохраняются в локальном файле `.env`, который не загружается в GitHub.

## Управление службой

Статус:

    systemctl status voice-transcriber

Просмотр журнала:

    journalctl -u voice-transcriber -n 100 --no-pager

Перезапуск:

    systemctl restart voice-transcriber
