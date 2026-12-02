# Используем официальный образ Python
FROM python:3.11-slim

# Устанавливаем uv
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Устанавливаем рабочую директорию
WORKDIR /app

# Копируем файлы конфигурации зависимостей
COPY pyproject.toml ./

# Копируем весь остальной код проекта
COPY . .

# Устанавливаем зависимости в системный Python (для упрощения запуска в контейнере)
RUN uv sync --no-dev

# Указываем переменную окружения, чтобы бот знал, где искать БД
# Если в .env указано 'sqlite3.db', путь станет '/app/sqlite3.db'
#ENV DATABASE_URL=/app/data/sqlite3.db

# Запускаем бота напрямую через uv
CMD ["uv", "run", "risebot"]