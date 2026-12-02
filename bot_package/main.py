import asyncio
import logging
import importlib.util
import sys

# 1. Предварительная проверка зависимостей до импорта пакетов
REQUIRED_PACKAGES = ["telethon", "pydantic", "cryptg", "aiohttp"]


def check_dependencies() -> None:
    missing = [pkg for pkg in REQUIRED_PACKAGES if importlib.util.find_spec(pkg) is None]
    if missing:
        print(
            f"\033[91m[CRITICAL] Отсутствуют необходимые библиотеки: {', '.join(missing)}\n"
            f"Установите их через: uv sync  или  pip install {' '.join(missing)}\033[0m",
            file=sys.stderr,
        )
        sys.exit(1)


check_dependencies()


from bot_package import handlers, database, config as ENV  # noqa: E402
from bot_package.oauth import gateway  # noqa: E402

logging.basicConfig(
    level=getattr(logging, ENV.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)-8s | \033[93m%(name)-8s\033[0m | %(message)s",
)
logger = logging.getLogger("main")


async def async_main() -> None:
    if not ENV.bot_token:
        logger.critical("\033[91mОШИБКА: BOT_TOKEN не задан в файле .env!\033[0m")
        sys.exit(1)

    # Инициализация таблиц БД
    database.init()
    logger.info("\033[94mБаза данных инициализирована:\033[0m %s", ENV.database_url)

    # Авторизация и выбор канала связи (напрямую или через MTProto Web Proxy)
    client = await gateway.connect_and_authorize()

    # Регистрация обработчиков пользователей и администраторов
    handlers.register_handlers(client)

    # Запуск фоновой задачи досылки сообщений из БД (где read = 0)
    asyncio.create_task(gateway.flush_undelivered_worker())

    mode = f"WEB PROXY ({gateway.active_proxy_server})" if gateway.using_proxy else "DIRECT API"
    logger.warning("\033[92m==== BOT STARTED [%s] ====\033[0m", mode)

    await client.run_until_disconnected()


def run() -> None:
    try:
        asyncio.run(async_main())
    except KeyboardInterrupt:
        logger.info("\033[94mБот остановлен пользователем.\033[0m")
    except Exception as e:
        logger.critical("\033[92mНепредвиденная ошибка при работе бота:\033[0m %s", e, exc_info=True)


if __name__ == "__main__":
    run()