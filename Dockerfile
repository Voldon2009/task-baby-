# 1. Базовый образ: маленький Linux с уже установленным Python 3.12
FROM python:3.12-slim

# 2. Python не пишет .pyc-файлы и сразу выводит логи (их видно на хостинге)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

# 3. Рабочая папка внутри образа
WORKDIR /app

# 4. Сначала только зависимости: этот слой кешируется и не пересобирается,
#    пока requirements.txt не изменился
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 5. Потом весь код и данные (кроме того, что в .dockerignore)
COPY . .

# 6. Запускаем не от root — так безопаснее
RUN useradd --create-home appuser
USER appuser

# 7. Документация: приложение слушает этот порт
EXPOSE 8000

# 8. Запуск: gunicorn — «боевой» сервер для Flask. Порт берётся из переменной PORT
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 60 app:app"]
