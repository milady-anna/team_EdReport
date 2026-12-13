"""Сквозная проверка РАБОТАЮЩЕГО сервера по HTTP (локально или на Render).

    python smoke.py http://127.0.0.1:8000
    python smoke.py https://your-app.onrender.com

Проходит весь путь пользователя и печатает ✅/❌ по шагам. Тратит 5 кредитов
временного пользователя. Нужен только httpx (есть в requirements-dev.txt).
"""
import sys
import time
import uuid

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
USER = {"X-User-Id": str(uuid.uuid4())}
failed = 0


def check(name: str, ok: bool, details: str = "") -> None:
    global failed
    print(("✅" if ok else "❌"), name, details if not ok else "")
    failed += 0 if ok else 1


with httpx.Client(base_url=BASE, timeout=120) as c:
    r = c.get("/health", timeout=120)  # холодный старт Render может занять около минуты
    check("сервер отвечает", r.status_code == 200, r.text)
    print("   режим LLM:", r.json().get("llm_provider"))

    grades = c.get("/api/topics/grades", params={"subject": "ru"}).json()
    check("есть классы с темами", bool(grades), str(grades))
    topics = c.get("/api/topics", params={"grade": grades[0], "subject": "ru"}).json()
    check("есть темы", len(topics) >= 1)
    check("контекст темы не утекает", "context_material" not in c.get("/api/topics").text)

    before = c.get("/api/me/credits", headers=USER).json()
    check("новый пользователь: 400 кредитов", before["credits_left"] == 400, str(before))

    body = {"topic_id": topics[0]["topic_id"], "tasks_count": 10, "difficulty": "mixed",
            "distribution": {"easy": 3, "medium": 4, "hard": 3},
            "task_types": ["choice", "fill_blank", "true_false", "short_answer"]}
    check("неверная сумма уровней отклоняется",
          c.post("/api/generate", headers=USER,
                 json={**body, "distribution": {"easy": 1, "medium": 1, "hard": 1}}).status_code == 422)

    r = c.post("/api/generate", headers=USER, json=body)  # синхронно: ждём готовый лист
    check("генерация завершилась (200)", r.status_code == 200, r.text)
    session = r.json() if r.status_code == 200 else {}
    sid = session.get("session_id", "")
    check("статус done", session.get("status") == "done", str(session.get("error")))
    check("10 заданий", len(session.get("tasks", [])) == 10)

    after = c.get("/api/me/credits", headers=USER).json()
    check("списано ровно 5 кредитов", after["credits_left"] == 395, str(after))

    edited = session["tasks"][:9]
    r = c.patch(f"/api/sessions/{sid}", json={"version": session["version"], "tasks": edited})
    check("правка сохранена", r.status_code == 200 and len(r.json()["tasks"]) == 9, r.text)

    for kind in ("student", "teacher"):
        r = c.get(f"/api/sessions/{sid}/export", params={"kind": kind})
        check(f"DOCX ({kind}) скачивается", r.status_code == 200 and r.content[:2] == b"PK", str(r.status_code))

    check("ссылка работает без идентификации", httpx.get(f"{BASE}/api/sessions/{sid}").status_code == 200)

print("\nИтог:", "всё в порядке" if not failed else f"проваленных проверок: {failed}")
sys.exit(1 if failed else 0)
