import uuid
from datetime import datetime, timezone

from app.database import get_connection

DEFAULT_SETTINGS = {
    "language": "ru",
    "app_theme": "night",
    "chat_theme": "aurora",
    "font_size": "medium",
    "design": "glass",
    "density": "comfortable",
}


def get_settings(user_id):
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            conn.execute("INSERT INTO user_settings (user_id) VALUES (?)", (user_id,))
            conn.commit()
            row = conn.execute("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    return dict(row)


def update_settings(user_id, values):
    settings = get_settings(user_id)
    allowed = set(DEFAULT_SETTINGS)
    settings.update({key: str(value) for key, value in values.items() if key in allowed})
    with get_connection() as conn:
        conn.execute(
            """UPDATE user_settings SET language=?, app_theme=?, chat_theme=?, font_size=?, design=?, density=?
               WHERE user_id=?""",
            (settings["language"], settings["app_theme"], settings["chat_theme"], settings["font_size"], settings["design"], settings["density"], user_id),
        )
        conn.commit()
    return get_settings(user_id)


# =====================================================
# Группы и каналы убраны из продукта (вернём позже).
# Старые данные групп один раз стираем — флаг хранится в relay_state.
# =====================================================

def purge_groups():
    """Один раз стирает всё, что осталось от групп: сами группы, участников, ссылки-приглашения,
    сообщения и отметки «прочитано». Таблицы остаются (пустые), чтобы ничего больше не ломалось."""
    with get_connection() as conn:
        done = conn.execute("SELECT 1 FROM relay_state WHERE key = 'groups_purged'").fetchone()
        if done:
            return False
        for table in ("space_messages", "space_members", "space_invites", "space_reads", "spaces"):
            conn.execute("DELETE FROM " + table)
        conn.execute(
            "INSERT OR IGNORE INTO relay_state (key, value) VALUES ('groups_purged', ?)",
            (datetime.now(timezone.utc).isoformat(),),
        )
        conn.commit()
    return True


def create_device(user_id, name):
    device = {"id": str(uuid.uuid4()), "user_id": user_id, "name": name, "created_at": datetime.now(timezone.utc).isoformat()}
    with get_connection() as conn:
        conn.execute("INSERT INTO devices (id, user_id, name, created_at) VALUES (?, ?, ?, ?)", tuple(device.values()))
        conn.commit()
    return device


def get_devices(user_id):
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM devices WHERE user_id = ? ORDER BY created_at DESC", (user_id,)).fetchall()
    return [dict(row) for row in rows]


# ---------- закреплённые чаты ----------
MAX_PINNED = 5


def list_pinned(user_id):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT chat_id FROM pinned_chats WHERE user_id = ? ORDER BY pinned_at", (user_id,)
        ).fetchall()
    return [r["chat_id"] for r in rows]


def set_pinned(user_id, chat_id, pinned):
    """Возвращает (список, ошибка)."""
    with get_connection() as conn:
        if pinned:
            have = [r["chat_id"] for r in conn.execute(
                "SELECT chat_id FROM pinned_chats WHERE user_id = ?", (user_id,)).fetchall()]
            if chat_id not in have and len(have) >= MAX_PINNED:
                return have, "Можно закрепить не больше %d чатов" % MAX_PINNED
            conn.execute(
                "INSERT OR IGNORE INTO pinned_chats (user_id, chat_id, pinned_at) VALUES (?, ?, ?)",
                (user_id, chat_id, datetime.now(timezone.utc).isoformat()))
        else:
            conn.execute("DELETE FROM pinned_chats WHERE user_id = ? AND chat_id = ?", (user_id, chat_id))
        conn.commit()
    return list_pinned(user_id), None
