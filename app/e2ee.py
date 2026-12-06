"""Сквозное шифрование личных чатов (работает вместе с RELAY_MODE=on).

Сервер здесь только «почтальон». Он хранит:
  • открытые ключи людей (ими запирают сообщения и проверяют подписи);
  • для каждого человека его закрытые ключи в ЗАПЕРТОМ виде — замок это главный ключ
    резервной копии, которого у сервера нет, поэтому открыть их сервер не может;
  • сами сообщения только в зашифрованном виде (пока они не доставлены).

Прочитать сообщения сервер не может. Подписи нужны для жалоб: приложение жалобщика
присылает модератору расшифрованные сообщения, а подпись отправителя доказывает,
что слова действительно написал он (жалобщик не может их выдумать).

Переменная окружения E2EE=off выключает шифрование (на всякий случай).
"""
import base64
import hashlib
import json
import os
from datetime import datetime, timezone

from app.database import get_connection

ALLOWED_TYPES = ("text", "voice", "video", "image", "file")
MEDIA_TYPES = ("voice", "video", "image", "file")
MAX_ENVELOPE = 20000          # длина «конверта» с текстом сообщения
MAX_BLOB = 8000               # длина запертого закрытого ключа
SIG_PREFIX = "mijer-sig-v1"

MSG_PLAIN = "Включено сквозное шифрование: обновите страницу (Ctrl+F5) и повторите"
MSG_BAD_TYPE = "Неверный тип сообщения"


# ---------------------------------------------------------------- настройки
def enabled():
    from app import relay
    if os.environ.get("E2EE", "").strip().lower() in ("off", "0", "false", "no"):
        return False
    return relay.enabled()


def init():
    """Создаёт таблицу ключей (нужна всегда: её чистит удаление аккаунта) и запоминает,
    когда шифрование включили впервые: сообщения старше этой отметки — «старая история»."""
    with get_connection() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS user_keys ("
            "user_id TEXT PRIMARY KEY, enc_pub TEXT NOT NULL, sig_pub TEXT NOT NULL, "
            "blob TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        conn.commit()
    if enabled():
        since()


def since():
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("INSERT OR IGNORE INTO relay_state (key, value) VALUES ('e2ee_since', ?)", (now,))
        conn.commit()
        row = conn.execute("SELECT value FROM relay_state WHERE key = 'e2ee_since'").fetchone()
    return row["value"] if row else now


# ---------------------------------------------------------------- ключи людей
def get_public(user_id):
    with get_connection() as conn:
        row = conn.execute("SELECT enc_pub, sig_pub FROM user_keys WHERE user_id = ?", (user_id,)).fetchone()
    return {"enc_pub": row["enc_pub"], "sig_pub": row["sig_pub"]} if row else None


def get_mine(user_id):
    """Свои ключи вместе с запертым закрытым ключом (отдаётся только со своего устройства)."""
    with get_connection() as conn:
        row = conn.execute("SELECT enc_pub, sig_pub, blob FROM user_keys WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        return {"enc_pub": None, "sig_pub": None, "blob": None}
    return {"enc_pub": row["enc_pub"], "sig_pub": row["sig_pub"], "blob": row["blob"]}


def _valid_pub(value):
    try:
        raw = base64.b64decode(str(value), validate=True)
    except Exception:  # noqa: BLE001
        return False
    if len(raw) != 65 or raw[0] != 4:
        return False
    return _on_curve(int.from_bytes(raw[1:33], "big"), int.from_bytes(raw[33:], "big"))


def _valid_blob(value):
    if not isinstance(value, str) or not value or len(value) > MAX_BLOB:
        return False
    try:
        data = json.loads(value)
    except ValueError:
        return False
    return isinstance(data, dict) and isinstance(data.get("iv"), str) and isinstance(data.get("ct"), str)


def register(user_id, enc_pub, sig_pub, blob):
    """Кто первый записал ключи, тот и записал (так два устройства не затрут друг друга).
    Возвращает (http_status, ответ)."""
    if not (_valid_pub(enc_pub) and _valid_pub(sig_pub) and _valid_blob(blob)):
        return 400, {"error": "Неверные ключи"}
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO user_keys (user_id, enc_pub, sig_pub, blob, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, enc_pub, sig_pub, blob, now),
        )
        conn.commit()
        if cur.rowcount == 1:
            return 200, {"ok": True, "created": True}
        row = conn.execute("SELECT enc_pub, sig_pub FROM user_keys WHERE user_id = ?", (user_id,)).fetchone()
    if row and row["enc_pub"] == enc_pub and row["sig_pub"] == sig_pub:
        return 200, {"ok": True, "existing": True}
    return 409, {"error": "Ключи шифрования уже созданы на другом устройстве", "code": "keys-exist"}


def reset(user_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM user_keys WHERE user_id = ?", (user_id,))
        conn.commit()


# ---------------------------------------------------------------- формат сообщения
def check_wire(text, msg_type, audio_data):
    """Сервер принимает только зашифрованные сообщения. Возвращает (ok, текст_ошибки)."""
    if msg_type not in ALLOWED_TYPES:
        return False, MSG_BAD_TYPE
    t = str(text or "")
    if not t or len(t) > MAX_ENVELOPE:
        return False, MSG_PLAIN
    try:
        env = json.loads(t)
    except ValueError:
        return False, MSG_PLAIN
    if not isinstance(env, dict) or env.get("e2e") != 1 or not set(env) <= {"e2e", "s", "i", "c"}:
        return False, MSG_PLAIN
    for key in ("s", "i", "c"):
        if not isinstance(env.get(key), str) or not env[key]:
            return False, MSG_PLAIN
    if msg_type in MEDIA_TYPES:
        if not (isinstance(audio_data, str) and audio_data.startswith("e2e1:") and len(audio_data) > 40):
            return False, MSG_PLAIN
    elif audio_data:
        return False, MSG_PLAIN
    return True, ""


# ---------------------------------------------------------------- подпись ECDSA P-256 (проверка)
_P = int("FFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF", 16)
_N = int("FFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551", 16)
_B = int("5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B", 16)
_G = (int("6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296", 16),
      int("4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5", 16))


def _on_curve(x, y):
    if not (0 <= x < _P and 0 <= y < _P):
        return False
    return (y * y - (x * x * x - 3 * x + _B)) % _P == 0


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % _P == 0:
            return None
        lam = (3 * x1 * x1 - 3) * pow(2 * y1, -1, _P) % _P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, _P) % _P
    x3 = (lam * lam - x1 - x2) % _P
    return x3, (lam * (x1 - x3) - y1) % _P


def _mul(k, point):
    result = None
    addend = point
    while k:
        if k & 1:
            result = _add(result, addend)
        addend = _add(addend, addend)
        k >>= 1
    return result


def verify_signature(pub_b64, message, sig_b64):
    """Проверяет подпись ECDSA P-256 / SHA-256 (подпись — 64 байта r||s, как отдаёт браузер)."""
    try:
        pub = base64.b64decode(str(pub_b64), validate=True)
        sig = base64.b64decode(str(sig_b64), validate=True)
        if len(pub) != 65 or pub[0] != 4 or len(sig) != 64:
            return False
        qx, qy = int.from_bytes(pub[1:33], "big"), int.from_bytes(pub[33:], "big")
        if not _on_curve(qx, qy):
            return False
        r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
        if not (1 <= r < _N and 1 <= s < _N):
            return False
        e = int.from_bytes(hashlib.sha256(message.encode("utf-8")).digest(), "big")
        w = pow(s, -1, _N)
        point = _add(_mul(e * w % _N, _G), _mul(r * w % _N, (qx, qy)))
        return point is not None and point[0] % _N == r
    except Exception:  # noqa: BLE001
        return False


def signed_text(sender, to, ts, msg_type, media_hash, text):
    """Ровно та строка, которую подписывает приложение отправителя."""
    return "\n".join([SIG_PREFIX, sender, to, str(ts), msg_type, media_hash, text])


def verify_evidence(items):
    """К жалобе приложение прикладывает сообщения и подписи отправителей. Проверяем подпись каждого
    по открытому ключу из базы: verified=True — слова действительно написал этот человек."""
    keys = {}
    for item in items:
        sg = item.get("sg")
        if not isinstance(sg, dict):
            item.pop("sg", None)
            item.pop("uid", None)
            continue
        uid = str(item.get("uid", ""))[:64]
        to = str(sg.get("to", ""))[:64]
        ty = str(sg.get("ty", "text"))[:16]
        text = str(sg.get("t", ""))[:1500]
        sig = str(sg.get("s", ""))[:200]
        try:
            ts = int(sg.get("ts"))
        except (TypeError, ValueError):
            ts = 0
        if uid not in keys:
            keys[uid] = (get_public(uid) or {}).get("sig_pub")
        pub = keys[uid]
        ok = bool(pub) and ty == "text" and item.get("text", "") == text[:300] \
            and verify_signature(pub, signed_text(uid, to, ts, ty, "", text), sig)
        item["uid"] = uid
        item["sg"] = {"to": to, "ts": ts, "ty": ty, "t": text, "s": sig}
        item["verified"] = ok
    return items
