# Backend: генератор раздаточного материала

## Запуск
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # LLM_PROVIDER=fake работает без токенов
uvicorn main:app --reload                             # документация: http://127.0.0.1:8000/docs
```
БД создаётся и наполняется темами при старте автоматически. Старый `app.db` можно оставить (схема обновится) или удалить.

## Тесты
```bash
pytest                                  # 15 ключевых тестов, ~3 секунды
pytest tests_extended                   # расширенный набор (отложенные тесты)
pytest tests tests_extended             # всё вместе, 134 теста
python smoke.py http://127.0.0.1:8000   # сквозная проверка запущенного сервера
python smoke.py https://<ваш-сервис>.onrender.com
```
Сценарии описаны в `TEST_SCENARIOS.md`, история изменений в `CHANGELOG.md`.

## API
| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/topics?grade=1&subject=ru` | темы для `<select>` |
| GET | `/api/topics/grades?subject=ru` | классы, для которых есть темы |
| GET | `/api/me/credits` | остаток кредитов (заголовок `X-User-Id`) |
| POST | `/api/generate` | синхронная генерация, ответ `200` с готовым листом (10–40 секунд) |
| GET | `/api/sessions/{id}` | лист по персональной ссылке |
| PATCH | `/api/sessions/{id}` | сохранить правки (`tasks`, `version` необязательна) |
| GET | `/api/sessions/{id}/export?kind=student\|teacher` | DOCX |

Коды ошибок: 401/400 нет или неверный `X-User-Id`, 404 тема или сессия, 409 генерация уже идёт или конфликт версий, 422 неверные данные формы, 429 лимит исчерпан, 502 сбой модели (кредиты возвращены).

## Деплой на Render
Root Directory: `backend`. Фронтенду нужен таймаут запроса не меньше 90 секунд. Start: `uvicorn main:app --host 0.0.0.0 --port $PORT`.
Переменные: `LLM_PROVIDER=gigachat`, `GIGACHAT_CREDENTIALS`, `CORS_ORIGINS=https://<фронт>.vercel.app`.
Диск бесплатного плана стирается при рестарте: темы возвращаются из `seed/topics.json`, пользователи и сессии нет.

## Структура
`main.py` приложение · `config.py` настройки · `database.py` схема и сидирование · `schemas.py` модели
`routers/` эндпоинты · `services/credits.py` кредиты · `services/sessions.py` сессии и генерация
`services/prompting.py` план, промпт, разбор ответа · `services/llm/` заглушка и GigaChat · `services/docx_builder.py` DOCX
