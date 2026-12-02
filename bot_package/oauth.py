import asyncio
import logging
import os
from typing import Optional, List
import aiohttp
from telethon import TelegramClient, Button
from telethon.network import ConnectionTcpMTProxyRandomizedIntermediate

from bot_package import config as ENV, database

logger = logging.getLogger("oauth")


def is_admin(user_id: int) -> bool:
    """Проверка прав администратора через глобальную переменную ADMIN_IDS."""
    return user_id in ENV.admin_ids


async def check_direct_telegram_access(timeout: float = 4.0) -> bool:
    """Проверяет, доступен ли Telegram API напрямую без прокси."""
    url = f"https://telegram.org/{ENV.bot_token}/getMe"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=timeout) as resp:
                return resp.status in (200, 401, 404)
    except Exception as e:
        logger.warning("\033[91mПрямой доступ к Telegram API отсутствует (%s).\033[0m", e)
        return False


class TelegramGateway:
    retry_delay = 1800  # SECONDS

    """Обертка над Telethon с поддержкой авто-выбора MTProto Web Proxy и гарантированной доставки."""

    def __init__(self):
        self.client: Optional[TelegramClient] = None
        self.using_proxy: bool = False
        self.active_proxy_server: Optional[str] = None
        session_dir = os.path.dirname(ENV.database_url) or "."
        self.session_path = os.path.join(session_dir, "bot_session")
        self._flush_event = asyncio.Event()  # Сигнал о новой активности пользователя
        self._send_lock = asyncio.Lock()  # Блокировка от одновременной отправки и дублей

    def _build_client(self, proxy_server: Optional[str] = None) -> TelegramClient:
        if proxy_server and ENV.proxy_secret:
            # Разбираем host:port (если порт не указан, для t.me/proxy стандартный порт 443)
            if ":" in proxy_server:
                host, port_str = proxy_server.split(":", 1)
                port = int(port_str)
            else:
                host, port = proxy_server, 443

            logger.debug("\033[94mИнициализация клиента через MTProto Web Proxy:\033[0m %s:%s", host, port)
            return TelegramClient(
                self.session_path,
                ENV.api_id,
                ENV.api_hash,
                connection=ConnectionTcpMTProxyRandomizedIntermediate,
                proxy=(host, port, ENV.proxy_secret),
            )

        logger.info("\033[94mИнициализация клиента с прямым подключением к Telegram...\033[0m")
        return TelegramClient(
            self.session_path,
            ENV.api_id,
            ENV.api_hash,
        )

    def trigger_flush(self) -> None:
        """Немедленно будит фоновый воркер для отправки очереди при активности пользователя."""
        self._flush_event.set()

    async def connect_and_authorize(self) -> TelegramClient:
        """Авторизуется по BOT_TOKEN. При недоступности прямого канала перебирает PROXY_SERVERS."""
        direct_ok = await check_direct_telegram_access()

        if direct_ok:
            try:
                client = self._build_client(proxy_server=None)
                await client.start(bot_token=ENV.bot_token)
                self.client = client
                self.using_proxy = False
                logger.warning("✅ \033[92mУспешная авторизация напрямую через BOT_TOKEN.\033[0m")
                return self.client
            except Exception as e:
                logger.error("\033[91mОшибка прямого подключения Telethon:\033[0m %s", e)

        # Если прямого ответа нет — пробуем подключиться через WEB PROXY из .env
        if ENV.proxy_servers and ENV.proxy_secret:
            for server in ENV.proxy_servers:
                try:
                    client = self._build_client(proxy_server=server)
                    await asyncio.wait_for(client.start(bot_token=ENV.bot_token), timeout=8.0)
                    self.client = client
                    self.using_proxy = True
                    self.active_proxy_server = server
                    logger.warning("✅ \033[92mУспешная авторизация через WEB PROXY (%s).\033[0m", server)
                    return self.client
                except Exception as e:
                    logger.error("\033[91mНе удалось подключиться через прокси %s:\033[0m %s", server, e)

        # Фоллбэк: если прокси не заданы в .env, запускаем стандартный клиент (Telethon сам будет реконнектиться)
        logger.warning("⚠️ \033[94mПрокси не заданы или недоступны. Запуск в стандартном режиме ожидания сети.\033[0m")
        self.client = self._build_client(proxy_server=None)
        await self.client.start(bot_token=ENV.bot_token)
        return self.client

    async def safe_send_message(
        self,
        target_id: int,
        text: str,
        sender_id: int = 0,
        msg_type: str = "chat",
        rating: int = 0,
        buttons: Optional[List[List[Button]]] = None,
        parse_mode: str = "html",
        pin: bool = False,
    ) -> int:
        """
        1. Сначала сохраняет сообщение в БД (read=0).
        2. Пытается отправить его в Telegram.
        3. При успехе отмечает в БД read=1.
        """
        async with self._send_lock:
            msg_db_id = database.save_message(
                sender_id=sender_id,
                target_id=target_id,
                text=text,
                direction="out",
                msg_type=msg_type,
                rating=rating,
                read=0,
            )

            if not self.client or not self.client.is_connected():
                logger.warning("\033[92mКанал Telegram недоступен. Сообщение #msg%s сохранено в очередь БД.\033[0m", msg_db_id)
                return msg_db_id

            try:
                sent_msg = await self.client.send_message(
                    entity=target_id,
                    message=text,
                    buttons=buttons,
                    parse_mode=parse_mode,
                )
                database.mark_message_read(msg_db_id)

                if pin and sent_msg:
                    try:
                        await sent_msg.pin(notify=False)
                    except Exception as pin_err:
                        logger.warning("\033[91mНе удалось закрепить сообщение #msg%s:\033[0m %s", msg_db_id, pin_err)

            except Exception as e:
                logger.critical("\033[91mОшибка доставки сообщения #msg%s пользователю #id%s:\033[0m %s", msg_db_id, target_id, e)

            return msg_db_id

    async def flush_undelivered_worker(self) -> None:
        while True:
            try:
                # Ждём либо сигнала активности пользователя, либо истечения указанных минут
                await asyncio.wait_for(self._flush_event.wait(), timeout=self.retry_delay)
            except asyncio.TimeoutError:
                pass
            finally:
                self._flush_event.clear()

            if not self.client or not self.client.is_connected():
                continue

            # Небольшая пауза ДО выборки из БД, чтобы текущий хендлер успел штатно отправить свой ответ
            await asyncio.sleep(2)

            async with self._send_lock:
                pending = database.get_undelivered_messages()
                for msg in pending:
                    try:
                        await self.client.send_message(
                            entity=msg["target_id"],
                            message=msg["text"],
                            parse_mode="html",
                        )
                        database.mark_message_read(msg["id"])
                        logger.info(
                            "📨 \033[94mОтложенное сообщение #msg%s успешно доставлено #id%s.\033[0m",
                            msg["id"],
                            msg["target_id"],
                        )
                    except Exception as e:
                        logger.error(
                            "\033[91mПовторная отправка #msg%s не удалась (%s).\033[0m Следующая попытка через %s минут или при активности.",
                            msg["id"],
                            e,
                        int(self.retry_delay/60),
                    )
                    break  # Прерываем цикл — следующая попытка через 'retry_delay' или по триггеру активности


gateway = TelegramGateway()