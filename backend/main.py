from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routers import topics

# Создаём приложение
app = FastAPI(
    title="Генератор раздаточного материала",
    description="API для генерации учебных заданий через GigaChat",
    version="0.1.0"
)

# Настраиваем CORS (чтобы фронтенд мог обращаться к бэкенду)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # адреса фронтенда
    allow_credentials=True,
    allow_methods=["*"],  # разрешаем все методы (GET, POST и т.д.)
    allow_headers=["*"],  # разрешаем все заголовки
)

app.include_router(topics.router)

# Эндпоинт для проверки работоспособности
@app.get("/health")
async def health_check():
    """
    Проверка работоспособности сервера.
    Используется для мониторинга и деплоя.
    """
    return {
        "status": "ok",
        "message": "Сервер работает",
        "version": "0.1.0"
    }

# Корневой эндпоинт (главная страница API)
@app.get("/")
async def root():
    """
    Главная страница API.
    Показывает базовую информацию о сервисе.
    """
    return {
        "service": "Генератор раздаточного материала",
        "docs": "/docs",  # ссылка на автоматическую документацию
        "health": "/health"
    }
