FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY services/__init__.py ./services/__init__.py
COPY services/delivery ./services/delivery

EXPOSE 8003

CMD ["uvicorn", "services.delivery.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8003"]
