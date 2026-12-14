"""Export teacher feedback and rated material versions for local review."""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile


DATABASE = Path(__file__).resolve().parents[1] / "data" / "gateway.sqlite3"
SETTINGS_FIELDS = (
    "subject", "grade", "kind", "difficulty", "assignment_count", "variant_count", "task_count", "task_types",
)
FEEDBACK_QUERY = """
    SELECT f.material_id, f.revision, f.rating, f.comment, f.mode, f.created_at, f.updated_at,
           m.body AS project, v.body AS version
      FROM material_feedback AS f
      JOIN materials AS m ON m.owner = f.owner AND m.id = f.material_id
      JOIN versions AS v ON v.owner = f.owner AND v.material_id = f.material_id AND v.revision = f.revision
     WHERE f.rating <= ?
     ORDER BY f.created_at, f.material_id, f.revision
"""


def export_row(row: sqlite3.Row) -> dict:
    project = json.loads(row["project"])
    version = json.loads(row["version"])
    settings = project["settings"]
    topics = [
        {
            "title": topic["title"],
            "subtopics": [
                {"title": subtopic["title"], "paragraph": (subtopic.get("textbook") or {}).get("locator")}
                for subtopic in topic.get("subtopics", [])
            ],
        }
        for topic in project["topics"]
    ]
    return {
        "material_id": row["material_id"],
        "revision": row["revision"],
        "rating": row["rating"],
        "outcome": "positive" if row["rating"] >= 4 else "negative",
        "comment": row["comment"],
        "mode": row["mode"],
        "model": version.get("model"),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "settings": {key: settings[key] for key in SETTINGS_FIELDS if key in settings},
        "topics": topics,
        "material": version["material"],
    }


def export_feedback(database: Path, output: Path, max_rating: int) -> int:
    if not database.is_file():
        raise ValueError(f"База данных не найдена. Укажите её путь через --database. {database}")
    if output.exists():
        raise ValueError(f"Файл уже существует. Выберите новый путь. {output}")

    location = database.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(location, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'material_feedback'"
        ).fetchone()
        if table is None:
            raise ValueError("В базе пока нет таблицы отзывов. Запустите обновлённый шлюз для этой базы.")
        rows = connection.execute(FEEDBACK_QUERY, (max_rating,))
        count = 0
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                for row in rows:
                    json.dump(export_row(row), stream, ensure_ascii=False, separators=(",", ":"))
                    stream.write("\n")
                    count += 1
                stream.flush()
                os.link(temporary, output)
            finally:
                temporary.unlink()
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Выгрузить оценки преподавателей и оценённые версии материалов в JSONL.")
    parser.add_argument("--database", type=Path, default=DATABASE, help="Путь к SQLite-базе шлюза.")
    parser.add_argument("--output", type=Path, required=True, help="Путь для нового файла JSONL.")
    parser.add_argument("--max-rating", type=int, choices=range(1, 6), default=5, help="Включить оценки до указанной включительно.")
    args = parser.parse_args()
    try:
        count = export_feedback(args.database, args.output, args.max_rating)
    except (OSError, sqlite3.Error, ValueError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Сохранено отзывов — {count}. {args.output}")


if __name__ == "__main__":
    main()
