import sqlite3
import os

# Путь к файлу базы данных
DB_PATH = os.path.join(os.path.dirname(__file__), "app.db")

def get_connection():
    """Создает подключение к БД и включает поддержку внешних ключей."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # Возвращает строки как словари
    
    # ВАЖНО: В SQLite внешние ключи по умолчанию отключены. Включаем их.
    conn.execute("PRAGMA foreign_keys = ON")
    
    return conn

def init_db():
    """Создает таблицы по новой схеме (v3)."""
    conn = get_connection()
    cursor = conn.cursor()

    # 1. Таблица тем (с разделением кода и названия предмета)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS topics (
            topic_id TEXT PRIMARY KEY,
            subject_code TEXT NOT NULL,
            subject_title TEXT NOT NULL,
            grade INTEGER NOT NULL CHECK (grade BETWEEN 1 AND 11),
            title TEXT NOT NULL,
            context_material TEXT NOT NULL CHECK (length(context_material) <= 2000),
            examples TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Индекс для быстрого поиска тем по предмету и классу
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_topics_subject_grade 
        ON topics(subject_code, grade)
    """)

    # 2. Таблица пользователей (ОБЪЕДИНЕНА со статистикой)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id TEXT PRIMARY KEY,
            credits_used INTEGER NOT NULL DEFAULT 0,
            last_reset DATE NOT NULL,
            requests_count INTEGER NOT NULL DEFAULT 0,
            exports_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 3. Таблица сессий (с параметрами генерации и историей правок)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            topic_id TEXT NOT NULL,
            params TEXT NOT NULL,
            credits_charged INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP,
            result_data TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(user_id),
            FOREIGN KEY (topic_id) REFERENCES topics(topic_id)
        )
    """)

    conn.commit()
    conn.close()
    print("✅ База данных обновлена по схеме v3!")

if __name__ == "__main__":
    init_db()