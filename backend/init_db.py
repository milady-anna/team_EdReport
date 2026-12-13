"""Ручная инициализация БД: python init_db.py
Приложение делает это само при старте, скрипт нужен для локальной проверки."""
import logging

from database import init_db

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    init_db()
    print("База данных готова.")
