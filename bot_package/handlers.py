import logging
from telethon import events, Button

from bot_package import database, config as ENV
from bot_package.oauth import gateway, is_admin

logger = logging.getLogger("handlers")


def get_keyboard(is_joined: bool, user_is_admin: bool = False):
    if user_is_admin:
        rows = [
            [Button.text("👑 Админ-панель", resize=True)],
        ]
    elif not is_joined:
        rows = [
            [Button.text("💪 Вступить", resize=True), Button.text("✍️ Обратная связь", resize=True)],
        ]
    else:
        rows = [
            [Button.text("💰 Баланс", resize=True), Button.text("📜 Отчёт", resize=True)],
            [Button.text("❌ Вывод", resize=True), Button.text("✍️ Обратная связь", resize=True)],
        ]

    return rows


async def notify_admins(text: str, msg_type: str = "system", sender_id: int = 0) -> None:
    """Рассылает уведомление всем администраторам из ADMIN_IDS с гарантией доставки."""
    for admin_id in ENV.admin_ids:
        await gateway.safe_send_message(
            target_id=admin_id,
            text=text,
            sender_id=sender_id,
            msg_type=msg_type,
        )


def register_handlers(client) -> None:
    least = 1000  # MIN_AMOUNT_DROPS
    cmd_prefix = f"/{ENV.stamp_name.lower()} "

    """Регистрация всех обработчиков событий Telethon."""

    # =========================================================================
    # БЛОК 1: КОМАНДЫ И ИНТЕРФЕЙС ПОЛЬЗОВАТЕЛЕЙ
    # =========================================================================

    @client.on(events.NewMessage(pattern=r"^/start$"))
    async def cmd_start(event):
        user_id = event.sender_id
        joined = database.user_exists(user_id)
        welcome_text = (
            "🌅 <b>Добро пожаловать в «СОБР» @SOBR_ML</b>\n\n"
            "Команды:\n"
            "/join — присоединиться\n"
            "/balance — баланс\n"
            "/report — отчёт\n"
            "/withdraw — вывод\n"
            "/feedback — обратная связь"
        )
        start_message = await gateway.safe_send_message(
            target_id=user_id,
            text=welcome_text,
            buttons=get_keyboard(is_joined=joined, user_is_admin=is_admin(user_id)),
            pin=True,  # Закрепляет сообщение без звука (notify=False)
        )
        logger.warning("\033[94mSTART ID:\033[0m %s", user_id)

    async def action_join(user_id: int, sender):
        if database.user_exists(user_id):
            await gateway.safe_send_message(
                target_id=user_id,
                text="Вы уже участник ⚡",
                buttons=get_keyboard(is_joined=True, user_is_admin=is_admin(user_id)),
            )
            return

        username = getattr(sender, "username", "") or ""
        full_name = f"{getattr(sender, 'first_name', '') or ''} {getattr(sender, 'last_name', '') or ''}".strip()
        database.add_user(user_id, username=username, full_name=full_name)

        logger.info("\033[94mNEW USER ID:\033[0m %s", user_id)
        await gateway.safe_send_message(
            target_id=user_id,
            text="🌅 Вы присоединились к проекту! Начислено 10 бонусных единиц.",
            buttons=get_keyboard(is_joined=True, user_is_admin=is_admin(user_id)),
        )

    async def action_balance(user_id: int):
        bal = database.get_user_balance(user_id)
        if bal is None:
            await gateway.safe_send_message(target_id=user_id, text="Сначала нажмите /join")
            return
        await gateway.safe_send_message(target_id=user_id, text=f"💰 Баланс: <b>{bal} {ENV.stamp_name}</b>")

    async def action_report(user_id: int):
        if not database.user_exists(user_id):
            await gateway.safe_send_message(target_id=user_id, text="Сначала нажмите /join")
            return
        database.set_user_state(user_id, "report")
        await gateway.safe_send_message(
            target_id=user_id,
            text="📜 Отправьте текст отчёта (<i>одним сообщением</i>):",
        )

    async def action_withdraw(user_id: int):
        bal = database.get_user_balance(user_id)
        if bal is None:
            await gateway.safe_send_message(target_id=user_id, text="Сначала нажмите /join")
            return
        database.set_user_state(user_id, "withdraw")
        await gateway.safe_send_message(target_id=user_id, text=f"Введите сумму (минимум {least}):")

    async def action_feedback(user_id: int):
        database.set_user_state(user_id, "feedback")
        await gateway.safe_send_message(
            target_id=user_id,
            text="✍️ Напишите ваш вопрос в поддержку одним сообщением:",
        )

    @client.on(events.NewMessage(pattern=r"^/join$"))
    async def cmd_join(event):
        await action_join(event.sender_id, await event.get_sender())

    @client.on(events.NewMessage(pattern=r"^/balance$"))
    async def cmd_balance(event):
        await action_balance(event.sender_id)

    @client.on(events.NewMessage(pattern=r"^/report$"))
    async def cmd_report(event):
        await action_report(event.sender_id)

    @client.on(events.NewMessage(pattern=r"^/withdraw$"))
    async def cmd_withdraw(event):
        await action_withdraw(event.sender_id)

    @client.on(events.NewMessage(pattern=r"^/feedback$"))
    async def cmd_feedback(event):
        await action_feedback(event.sender_id)

    # =========================================================================
    # БЛОК 2: КОМАНДЫ И ИНТЕРФЕЙС АДМИНИСТРАТОРОВ
    # =========================================================================

    async def show_admin_panel(user_id: int):
        if not is_admin(user_id):
            await gateway.safe_send_message(target_id=user_id, text="⛔ Доступ запрещён.")
            return

        stats = database.get_stats()
        proxy_info = f"WEB PROXY ({gateway.active_proxy_server})" if gateway.using_proxy else "Прямое соединение"
        text = (
            "👑 <b>Панель администратора</b>\n\n"
            f"📡 Канал связи: <code>{proxy_info}</code>\n"
            f"👥 Участников в БД: <b>{stats['users']}</b>\n"
            f"⏳ Сообщений в очереди (read=0): <b>{stats['pending_messages']}</b>\n\n"
            "<b>Команды управления:</b>\n"
            f"<code>{cmd_prefix}USER_ID AMOUNT</code> — начислить/списать баланс\n"
            "<code>/rate MSG_ID RATING</code> — поставить рейтинг сообщению в БД\n"
            "<code>/reply USER_ID TEXT</code> — ответить пользователю"
        )
        await gateway.safe_send_message(target_id=user_id, text=text)

    @client.on(events.NewMessage(pattern=r"^/admin$"))
    async def cmd_admin(event):
        await show_admin_panel(event.sender_id)

    @client.on(events.NewMessage(pattern=lambda text: text.startswith(cmd_prefix)))
    async def cmd_add_balance(event):
        if not is_admin(event.sender_id):
            return

        parts = event.raw_text.split()
        if len(parts) != 3:
            await gateway.safe_send_message(
                target_id=event.sender_id,
                text=f"❌ Неверный формат. Используйте:\n<code>{cmd_prefix}USER_ID {least}</code>",
            )
            return

        # Очищаем USER_ID от возможного префикса #id (например, #id12345 -> 12345)
        raw_uid = parts[1].lower().removeprefix("#id")

        if not raw_uid.isdigit() or not parts[2].lstrip("-").isdigit():
            await gateway.safe_send_message(
                target_id=event.sender_id,
                text=f"❌ Неверный формат. Используйте:\n<code>{cmd_prefix}USER_ID {least}</code>",
            )
            return

        target_uid = int(raw_uid)
        delta = int(parts[2])

        if not database.user_exists(target_uid):
            await gateway.safe_send_message(target_id=event.sender_id, text="❌ Пользователь не найден в БД.")
            return

        database.update_user_balance(target_uid, delta)
        new_bal = database.get_user_balance(target_uid)

        await gateway.safe_send_message(
            target_id=event.sender_id,
            text=f"✅ Баланс ID <code>{target_uid}</code> изменён на {delta:+}. Текущий: <b>{new_bal} {ENV.stamp_name}</b>",
        )
        await gateway.safe_send_message(
            target_id=target_uid,
            text=f"💰 Ваш баланс изменён на <b>{delta:+} {ENV.stamp_name}</b>. Текущий баланс: <b>{new_bal}</b>",
        )

    @client.on(events.NewMessage(pattern=r"^/rate\s+(\d+)\s+(\d+)$"))
    async def cmd_rate_message(event):
        if not is_admin(event.sender_id):
            return
        msg_id = int(event.pattern_match.group(1))
        rating = int(event.pattern_match.group(2))
        database.update_message_rating(msg_id, rating)
        await gateway.safe_send_message(
            target_id=event.sender_id,
            text=f"⭐ Сообщению <code>#msg{msg_id}</code> присвоен рейтинг: <b>{rating}</b>",
        )

    @client.on(events.NewMessage(pattern=r"^/reply\s+(\d+)\s+(.+)$"))
    async def cmd_reply_user(event):
        if not is_admin(event.sender_id):
            return
        target_uid = int(event.pattern_match.group(1))
        reply_text = event.pattern_match.group(2)
        await gateway.safe_send_message(
            target_id=target_uid,
            sender_id=event.sender_id,
            text=f"💬 <b>Ответ администрации:</b>\n{reply_text}",
            msg_type="admin_reply",
        )
        await gateway.safe_send_message(target_id=event.sender_id, text="✅ Ответ поставлен в очередь отправки.")

    # =========================================================================
    # БЛОК 3: ОБРАБОТКА ТЕКСТОВЫХ СООБЩЕНИЙ И МАШИНА СОСТОЯНИЙ (FSM)
    # =========================================================================

    # Глобальный триггер: при любой активности любого пользователя пробуем дослать очередь (read=0)
    @client.on(events.NewMessage(incoming=True))
    async def on_any_user_activity(event):
        gateway.trigger_flush()
        # Не вызываем events.StopPropagation, чтобы событие пошло дальше в команды и handle_text_message

    @client.on(events.NewMessage(incoming=True))
    async def handle_text_message(event):
        # Игнорируем команды, они обработаны выше
        text = (event.raw_text or "").strip()
        if not text or text.startswith("/"):
            return

        user_id = event.sender_id
        sender = await event.get_sender()
        first_name = getattr(sender, "first_name", "User") or "User"

        # Сохраняем ЛЮБОЕ входящее сообщение пользователя в БД (история переписки)
        in_msg_id = database.save_message(
            sender_id=user_id,
            target_id=0,
            text=text,
            direction="in",
            msg_type="user_input",
            read=1,
        )

        # Обработка нажатий Reply-кнопок
        if "админ-панель" in text.lower():
            database.set_user_state(user_id, None)
            await show_admin_panel(user_id)
            return

        last_word = text.lower().split()[-1]
        if last_word == "вступить":
            database.set_user_state(user_id, None)
            await action_join(user_id, sender)
            return
        elif last_word == "баланс":
            database.set_user_state(user_id, None)
            await action_balance(user_id)
            return
        elif last_word == "вывод":
            await action_withdraw(user_id)
            return
        elif last_word == "отчёт":
            await action_report(user_id)
            return
        elif last_word == "связь":
            await action_feedback(user_id)
            return

        # Обработка состояний диалога
        state, temp_amount = database.get_user_state(user_id)
        if state == "report":
            await notify_admins(
                f"📩 ОТЧЁТ #msg{in_msg_id} от {first_name} #id{user_id}:\n\n{text}",
                msg_type="report",
                sender_id=user_id,
            )
            await gateway.safe_send_message(target_id=user_id, text="Отчёт отправлен ⚡")
            database.set_user_state(user_id, None)
        elif state == "withdraw":
            if not text.isdigit():
                await gateway.safe_send_message(target_id=user_id, text="Введите целое число:")
                return
            #amount = int(text)  # <-- Эта строка была пропущена
            if int(text) < least:
                await gateway.safe_send_message(
                    target_id=user_id,
                    text=f"<u>Минимум {least} {ENV.stamp_name}</u>",
                )
                database.set_user_state(user_id, None)
                return
            bal = database.get_user_balance(user_id)
            if bal is None or amount > bal:
                await gateway.safe_send_message(target_id=user_id, text="Недостаточно средств ❌")
                database.set_user_state(user_id, None)
                return
            database.set_user_state(user_id, "wallet_waiting", temp_amount=amount)
            await gateway.safe_send_message(target_id=user_id, text="Введите адрес кошелька:")
        elif state == "wallet_waiting":
            await notify_admins(
                f"💸 ЗАЯВКА НА ВЫВОД #msg{in_msg_id} 💸 #id{user_id}\n"
                f"User: {first_name}\n"
                f"Amount: {temp_amount} {ENV.stamp_name}\n"
                f"Wallet: {text}",
                msg_type="withdraw",
                sender_id=user_id,
            )
            await gateway.safe_send_message(
                target_id=user_id,
                text="Заявка принята в обработку (функция автоматического вывода временно недоступна) ❌",
                buttons=get_keyboard(is_joined=True, user_is_admin=is_admin(user_id)),
            )
            database.set_user_state(user_id, None)
        elif state == "feedback":
            await notify_admins(
                f"📨 ОБРАТНАЯ СВЯЗЬ #msg{in_msg_id} от {first_name} #id{user_id}:\n\n{text}",
                msg_type="feedback",
                sender_id=user_id,
            )
            await gateway.safe_send_message(target_id=user_id, text="Сообщение отправлено в поддержку ⚡")
            database.set_user_state(user_id, None)