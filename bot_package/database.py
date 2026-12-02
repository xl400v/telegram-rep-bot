import os
import sqlite3
from typing import Optional, Tuple, List, Dict, Any
from bot_package import config as ENV

db_dir = os.path.dirname(ENV.database_url)
if db_dir:
    os.makedirs(db_dir, exist_ok=True)

conn = sqlite3.connect(ENV.database_url, check_same_thread=False)
conn.row_factory = sqlite3.Row
cur = conn.cursor()


def init() -> None:
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT,
        full_name TEXT,
        balance INTEGER DEFAULT 10,
        state TEXT DEFAULT NULL,
        temp_amount INTEGER DEFAULT 0
    )
    """)

    # Таблица всей переписки с гарантией доставки (read = 0 -> не доставлено, read = 1 -> доставлено)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id INTEGER NOT NULL,
        target_id INTEGER NOT NULL,
        direction TEXT NOT NULL,      -- 'in' (от юзера боту) или 'out' (от бота юзеру/админу)
        msg_type TEXT DEFAULT 'chat', -- 'chat', 'report', 'withdraw', 'feedback'
        text TEXT NOT NULL,
        rating INTEGER DEFAULT 0,
        read INTEGER DEFAULT 0,       -- 0 = ожидает отправки/прочтения, 1 = доставлено в Telegram
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    conn.commit()


# --- Работа с пользователями ---

def user_exists(user_id: int) -> bool:
    cur.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,))
    return cur.fetchone() is not None


def add_user(user_id: int, username: str = "", full_name: str = "") -> None:
    cur.execute(
        "INSERT OR IGNORE INTO users (user_id, username, full_name, balance) VALUES (?, ?, ?, 10)",
        (user_id, username, full_name),
    )
    conn.commit()


def get_user_balance(user_id: int) -> Optional[int]:
    cur.execute("SELECT balance FROM users WHERE user_id=?", (user_id,))
    row = cur.fetchone()
    return row["balance"] if row else None


def update_user_balance(user_id: int, delta: int) -> None:
    cur.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (delta, user_id))
    conn.commit()


def set_user_state(user_id: int, state: Optional[str], temp_amount: int = 0) -> None:
    # Если юзер еще не вступил (например, пишет /feedback), создаем временную запись или обновляем
    cur.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,))
    if not cur.fetchone():
        cur.execute(
            "INSERT INTO users (user_id, balance, state, temp_amount) VALUES (?, 0, ?, ?)",
            (user_id, state, temp_amount),
        )
    else:
        cur.execute(
            "UPDATE users SET state=?, temp_amount=? WHERE user_id=?",
            (state, temp_amount, user_id),
        )
    conn.commit()


def get_user_state(user_id: int) -> Tuple[Optional[str], int]:
    cur.execute("SELECT state, temp_amount FROM users WHERE user_id=?", (user_id,))
    row = cur.fetchone()
    if row:
        return row["state"], row["temp_amount"]
    return None, 0


# --- Очередь и история сообщений (id, rating, read) ---

def save_message(
    sender_id: int,
    target_id: int,
    text: str,
    direction: str = "out",
    msg_type: str = "chat",
    rating: int = 0,
    read: int = 0,
) -> int:
    """Сохраняет сообщение в БД до фактической отправки и возвращает его ID."""
    cur.execute(
        """
        INSERT INTO messages (sender_id, target_id, direction, msg_type, text, rating, read)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (sender_id, target_id, direction, msg_type, text, rating, read),
    )
    conn.commit()
    return cur.lastrowid


def mark_message_read(msg_id: int) -> None:
    """Отмечает сообщение как успешно доставленное (read = 1)."""
    cur.execute("UPDATE messages SET read = 1 WHERE id = ?", (msg_id,))
    conn.commit()


def update_message_rating(msg_id: int, rating: int) -> None:
    cur.execute("UPDATE messages SET rating = ? WHERE id = ?", (rating, msg_id))
    conn.commit()


def get_undelivered_messages() -> List[Dict[str, Any]]:
    """Возвращает все исходящие сообщения, которые еще не были доставлены (read = 0)."""
    cur.execute(
        "SELECT * FROM messages WHERE direction = 'out' AND read = 0 ORDER BY id ASC"
    )
    return [dict(row) for row in cur.fetchall()]


def get_stats() -> Dict[str, int]:
    cur.execute("SELECT COUNT(*) as cnt FROM users")
    users_cnt = cur.fetchone()["cnt"]
    cur.execute("SELECT COUNT(*) as cnt FROM messages WHERE read = 0 AND direction = 'out'")
    pending_cnt = cur.fetchone()["cnt"]
    return {"users": users_cnt, "pending_messages": pending_cnt}