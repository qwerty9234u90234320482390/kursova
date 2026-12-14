"""Конфігурація застосунку (значення беруться зі змінних середовища)."""
import os


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-change-me")
    DATABASE_URL = os.environ.get(
        "DATABASE_URL", "postgresql://finance:finance@localhost:5432/finance"
    )
    # відкрита реєстрація нових користувачів (вимкніть у продакшні: ALLOW_REGISTRATION=0)
    ALLOW_REGISTRATION = os.environ.get("ALLOW_REGISTRATION", "1") == "1"

    # Пошта для надсилання звітів (SMTP). Без SMTP_HOST надсилання вимкнено.
    SMTP_HOST = os.environ.get("SMTP_HOST", "")
    SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_USER = os.environ.get("SMTP_USER", "")
    SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
    SMTP_FROM = os.environ.get("SMTP_FROM", "")
    SMTP_STARTTLS = os.environ.get("SMTP_STARTTLS", "1") == "1"

    # фонова розсилка звітів і створення повторюваних операцій (вимкніть: SCHEDULER_ENABLED=0)
    SCHEDULER_ENABLED = os.environ.get("SCHEDULER_ENABLED", "1") == "1"
    SCHEDULER_INTERVAL = int(os.environ.get("SCHEDULER_INTERVAL", "60"))
