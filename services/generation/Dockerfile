FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py demo.py demo_bank.py demo_theory.py engine.py models.py provider.py model_registry.py yandex_provider.py references.py reflexive_tasks.py textbook_catalog.py lesson_guidance.py quality_review.py .

USER 10001
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
