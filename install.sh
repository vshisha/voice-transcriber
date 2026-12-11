#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
SERVICE_NAME="voice-transcriber"

if [[ $EUID -ne 0 ]]; then
    echo "Запусти установщик от root: sudo bash install.sh"
    exit 1
fi

if [[ ! -f "$APP_DIR/.env" ]]; then
    CREATE_ENV="yes"
else
    read -rp "Файл .env уже существует. Заменить ключи? [y/N]: " answer
    CREATE_ENV="no"
    [[ "$answer" =~ ^[Yy]$ ]] && CREATE_ENV="yes"
fi

if [[ "$CREATE_ENV" == "yes" ]]; then
    read -rsp "Введи токен Telegram: " BOT_TOKEN
    echo
    read -rsp "Введи API-ключ Groq: " GROQ_API_KEY
    echo

    if [[ -z "$BOT_TOKEN" || -z "$GROQ_API_KEY" ]]; then
        echo "Ошибка: оба ключа обязательны."
        exit 1
    fi

    umask 077
    printf 'BOT_TOKEN=%s\nGROQ_API_KEY=%s\n' \
        "$BOT_TOKEN" "$GROQ_API_KEY" > "$APP_DIR/.env"

    unset BOT_TOKEN GROQ_API_KEY
    chmod 600 "$APP_DIR/.env"
    echo "Файл .env создан."
fi

cd "$APP_DIR"

python3 -m venv venv
"$APP_DIR/venv/bin/pip" install --upgrade pip
"$APP_DIR/venv/bin/pip" install -r requirements.txt

cat > "/etc/systemd/system/${SERVICE_NAME}.service" <<UNIT
[Unit]
Description=Voice Transcriber Telegram Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/venv/bin/python ${APP_DIR}/bot.py
Restart=always
RestartSec=10
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable --now "$SERVICE_NAME"

echo
echo "Установка завершена."
systemctl status "$SERVICE_NAME" --no-pager
