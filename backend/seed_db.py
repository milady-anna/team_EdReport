import json
import os
import sqlite3
from database import get_connection

SEED_FILE = os.path.join(os.path.dirname(__file__), "seed", "topics.json")

def seed_topics():
    if not os.path.exists(SEED_FILE):
        print(f"❌ Файл {SEED_FILE} не найден!")
        return

    with open(SEED_FILE, "r", encoding="utf-8") as f:
        topics = json.load(f)

    conn = get_connection()
    cursor = conn.cursor()

    inserted = 0
    for topic in topics:
        # Валидация длины контекста (согласно ограничениям v3)
        if len(topic["context_material"]) > 2000:
            print(f"⚠️ Тема {topic['topic_id']}: контекст слишком длинный, обрезан.")
            topic["context_material"] = topic["context_material"][:2000]
        
        # examples храним как JSON-строку
        examples_json = json.dumps(topic["examples"], ensure_ascii=False)

        try:
            cursor.execute("""
                INSERT OR IGNORE INTO topics 
                (topic_id, subject_code, subject_title, grade, title, context_material, examples)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                topic["topic_id"],
                topic["subject_code"],
                topic["subject_title"],
                topic["grade"],
                topic["title"],
                topic["context_material"],
                examples_json
            ))
            if cursor.rowcount > 0:
                inserted += 1
        except sqlite3.IntegrityError as e:
            print(f"Ошибка вставки темы {topic['topic_id']}: {e}")

    conn.commit()
    conn.close()
    print(f"✅ Успешно добавлено/обновлено тем: {inserted} из {len(topics)}")

if __name__ == "__main__":
    seed_topics()