from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import json
import socket
import threading
import time

from app.database import init_db
from app.users import get_user, find_by_username, update_user
from app.messages import (
    create_message, get_conversation, get_conversations,
    mark_read, mark_played, set_pinned, delete_message,
)
from app.workspace import get_settings, update_settings
from app.contacts import add_contact, get_contact_ids, remove_contact, get_contact_aliases, set_contact_alias
from app.blocks import block_user, unblock_user, is_blocked, get_blocked_ids
APP_VERSION = "v20-clean"

from app import messages as messages_mod
from app import workspace as pins_mod
from app import blocks as blocks_mod
from app import google_auth
from app import devices as devices_mod
from app import relay as relay_mod
from app import email_auth
from app import drive_auth
from app import e2ee as e2ee_mod
import re
try:
    from app import web_assets          # PWA и страницы правил (необязательный файл)
except ImportError:
    web_assets = None
from app import users as users_mod
from app import calls


USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,20}$")


def clean_profile(data):
    """Проверяет username / имя / галочку правил при регистрации. Возвращает (username, name, error, status)."""
    username = str(data.get("username", "")).strip()
    display_name = str(data.get("display_name", "")).strip()
    if not USERNAME_RE.match(username):
        return None, None, "Username: 3–20 символов, латиница, цифры и «_»", 400
    if not display_name or len(display_name) > 40:
        return None, None, "Введите имя (до 40 символов)", 400
    if not data.get("accepted_terms"):
        return None, None, "Нужно принять правила и политику конфиденциальности", 400
    if find_by_username(username):
        return None, None, "Этот username уже занят", 409
    return username, display_name, None, 200


BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"


class Handler(BaseHTTPRequestHandler):

    # По умолчанию BaseHTTPRequestHandler отвечает как HTTP/1.0 — а апгрейд
    # до WebSocket (RFC 6455) требует именно HTTP/1.1. Локально (браузер
    # соединяется с сервером напрямую) это сходило с рук, но через прокси
    # Railway такой хендшейк рвался почти сразу после открытия — сервер
    # писал в лог "closed ... lifetime=0.2s frames=0 reason=read-returned-none"
    # ещё до того, как долетал самый первый ws-фрейм ("hello") от клиента.
    protocol_version = "HTTP/1.1"

    def send_bytes(self, status, body, content_type, cache="no-cache"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _device_auth(self):
        """Проверяет заголовки X-Device-Id / X-Device-Token. Возвращает (user_id, device_id) или (None, None)."""
        device_id = str(self.headers.get("X-Device-Id", "")).strip()
        user_id = devices_mod.authenticate(device_id, self.headers.get("X-Device-Token", ""))
        return (user_id, device_id) if user_id else (None, None)

    def _login_response(self, user):
        """Ответ при входе: данные пользователя + id и токен нового сеанса устройства."""
        result = dict(user)
        try:
            result.update(devices_mod.register_device(user["id"], self.headers.get("User-Agent", "")))
        except Exception as exc:  # вход не должен ломаться из-за списка устройств
            print("REGISTER DEVICE ERROR:", exc)
        return result

    def send_json(self, status, data):
        self._status = status
        response = json.dumps(
            data,
            ensure_ascii=False
        ).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)

    # ---- WebSocket (звонки) ----------------------------------------

    def send_ws_json(self, message):
        """Thread-safe: вызывается и из своего же потока (pong), и из ЧУЖОГО
        потока (когда собеседник шлёт нам offer/answer/ice-candidate)."""
        payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
        frame = calls.encode_frame(payload)
        lock = getattr(self, "_ws_write_lock", None)
        if lock is None:
            self.wfile.write(frame)
            return
        with lock:
            self.wfile.write(frame)

    def close_ws(self):
        """Будит поток этого соединения, если он сейчас заблокирован на
        чтении сокета — используется, когда тот же user_id переподключился
        с другой вкладки/устройства."""
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _handle_ws_calls(self):
        ws_key = self.headers.get("Sec-WebSocket-Key")
        if not ws_key:
            self.send_json(400, {"error": "Missing Sec-WebSocket-Key"})
            return

        accept = calls.compute_accept_key(ws_key)
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()

        self._ws_write_lock = threading.Lock()
        state = {}
        opened_at = time.monotonic()
        frames_seen = 0
        close_reason = "unknown"

        try:
            while True:
                opcode, payload = calls.decode_frame(self.rfile.read)
                if opcode is None:
                    close_reason = "read-returned-none (peer closed / socket dead)"
                    break

                frames_seen += 1

                if opcode == 0x8:  # close
                    close_reason = "close-frame (clean, peer requested)"
                    break

                if opcode == 0x9:  # ping -> pong
                    with self._ws_write_lock:
                        self.wfile.write(calls.encode_frame(payload, opcode=0xA))
                    continue

                if opcode != 0x1:  # интересует только текст (JSON)
                    continue

                try:
                    message = json.loads(payload.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue

                if isinstance(message, dict):
                    calls.handle_client_message(self, state, message)
        except (ConnectionResetError, BrokenPipeError, OSError) as exc:
            close_reason = f"{type(exc).__name__}: {exc}"
        except Exception as exc:  # noqa: BLE001 — любая другая ошибка не должна остаться незамеченной
            close_reason = f"UNEXPECTED {type(exc).__name__}: {exc}"
            raise
        finally:
            lifetime = time.monotonic() - opened_at
            user_id = state.get("user_id")
            print(
                f"[ws][{calls._REPLICA if hasattr(calls, '_REPLICA') else '?'}] "
                f"closed user={user_id} lifetime={lifetime:.1f}s frames={frames_seen} reason={close_reason}",
                flush=True,
            )
            if user_id:
                calls.unregister(user_id, self)

    def send_file(self, file_path):
        try:
            content = file_path.read_bytes()

            self.send_response(200)

            if file_path.suffix == ".html":
                self.send_header(
                    "Content-Type",
                    "text/html; charset=utf-8"
                )
            elif file_path.suffix == ".css":
                self.send_header(
                    "Content-Type",
                    "text/css; charset=utf-8"
                )
            elif file_path.suffix == ".js":
                self.send_header(
                    "Content-Type",
                    "application/javascript; charset=utf-8"
                )
            else:
                self.send_header(
                    "Content-Type",
                    "application/octet-stream"
                )

            self.send_header(
                "Content-Length",
                str(len(content))
            )

            self.end_headers()
            self.wfile.write(content)

        except FileNotFoundError:
            self.send_json(404, {
                "error": "File not found"
            })

    def _admin_guard(self, user_id):
        """Админ-доступ = аккаунт из ADMIN_IDS/ADMIN_USERNAMES + секретный ключ
        ADMIN_KEY в заголовке X-Admin-Key (в адресную строку/логи ключ не попадает)."""
        if not blocks_mod.is_admin(user_id):
            self.send_json(403, {"error": "Только для администратора"})
            return False
        ok, error, status = blocks_mod.check_admin_key(self.headers.get("X-Admin-Key", ""))
        if not ok:
            self.send_json(status, {"error": error})
            return False
        return True

    def handle_one_request(self):
        # Один обработчик обслуживает несколько запросов по одному соединению —
        # кэш тела запроса надо сбрасывать перед каждым новым запросом.
        self.__dict__.pop("_json_cache", None)
        self._status = 0
        super().handle_one_request()

    def read_json_body(self):
        if hasattr(self, "_json_cache"):
            return self._json_cache
        self._json_cache = self._read_json_body_raw()
        return self._json_cache

    def _read_json_body_raw(self):
        try:
            content_length = int(
                self.headers.get("Content-Length", 0)
            )

            if content_length <= 0:
                return None

            body = self.rfile.read(content_length)

            return json.loads(
                body.decode("utf-8")
            )

        except (ValueError, json.JSONDecodeError):
            return None

    # =====================================================
    # GET
    # =====================================================

    def _guard(self, method):
        """Личные запросы: только со своего устройства и только за себя."""
        path = self.path.split("?")[0]
        data = {} if method == "GET" else self.read_json_body()
        if not isinstance(data, dict):
            data = {}
        ids = None
        if method == "GET":
            q = parse_qs(urlsplit(self.path).query)
            one = lambda k: (q.get(k) or [""])[0]
            for p in ("/api/activity/", "/api/pinned-chats/", "/api/unread/", "/api/contacts/",
                      "/api/blocks/", "/api/conversations/", "/api/settings/"):
                if path.startswith(p):
                    ids = [path[len(p):].split("/")[0]]
            if path.startswith("/api/presence/"):
                ids = [one("viewer")]
            if path.startswith("/api/messages"):
                ids = [one("user_a"), one("viewer") or one("user_a")]
            if path == "/api/admin/check":
                ids = [one("user")]
            if path == "/api/admin/reports":
                ids = [one("admin")]
        elif method == "POST":
            fields = {"/api/messages": "from_user", "/api/messages/read": "reader_id",
                      "/api/messages/played": "user_id", "/api/messages/pin": "user_id",
                      "/api/messages/delete": "user_id", "/api/reactions": "user_id",
                      "/api/activity": "user_id", "/api/presence": "user_id",
                      "/api/pinned-chats": "user_id", "/api/reports": "reporter_id",
                      "/api/admin/resolve": "admin", "/api/contacts": "owner_id",
                      "/api/contacts/remove": "owner_id", "/api/contacts/alias": "owner_id",
                      "/api/blocks": "blocker_id", "/api/blocks/remove": "blocker_id"}
            if self.path in fields:
                ids = [str(data.get(fields[self.path], "")).strip()]
        else:
            for p in ("/api/users/", "/api/settings/", "/api/contacts/"):
                if path.startswith(p):
                    ids = [path[len(p):].split("/")[0]]
        if ids is None:
            return True
        user_id, _device = self._device_auth()
        if not user_id:
            self.send_json(401, {"error": "Сеанс недействителен. Войдите заново", "session_invalid": True})
            return False
        if any(i != user_id for i in ids):
            self.send_json(403, {"error": "Нет доступа"})
            return False
        return True

    def do_GET(self):
        if not self._guard("GET"):
            return

        # Апгрейд до WebSocket для сигналинга звонков — держим на том же
        # порту, что и остальной API, чтобы не городить второй порт/прокси.
        if self.path == "/ws/calls" and self.headers.get("Upgrade", "").lower() == "websocket":
            self._handle_ws_calls()
            return

        # Главная страница Mijer Chat
        if self.path.split("?")[0] in ("/", "/index.html"):
            self.send_file(
                FRONTEND_DIR / "index.html"
            )
            return

        # ---- установка как приложение (PWA) и страницы правил ----
        route = self.path.split("?")[0]
        if web_assets:
            if route == "/manifest.webmanifest":
                self.send_bytes(200, web_assets.manifest().encode("utf-8"), "application/manifest+json; charset=utf-8")
                return
            if route == "/sw.js":
                self.send_bytes(200, web_assets.SERVICE_WORKER.encode("utf-8"), "application/javascript; charset=utf-8", "no-cache")
                return
            if route in ("/icon-192.png", "/icon-512.png"):
                self.send_bytes(200, web_assets.icon(512 if "512" in route else 192), "image/png", "public, max-age=86400")
                return
            if route in ("/terms", "/privacy", "/delete-account"):
                self.send_bytes(200, web_assets.page(route[1:]), "text/html; charset=utf-8")
                return

        # ---- «печатает…»: /api/activity/<viewer>/<chat_id> ----
        if route.startswith("/api/activity/"):
            parts = route[len("/api/activity/"):].split("/")
            if len(parts) == 2:
                viewer, chat_id = parts
                acts = [a for a in users_mod.get_activity(viewer) if a["user_id"] == chat_id]
                for a in acts:
                    u = get_user(a["user_id"])
                    a["name"] = u["display_name"] if u else ""
                self.send_json(200, acts)
                return

        # ---- закреплённые чаты: /api/pinned-chats/<user_id> ----
        if route.startswith("/api/pinned-chats/"):
            self.send_json(200, pins_mod.list_pinned(route[len("/api/pinned-chats/"):]))
            return

        # ---- непрочитанные: /api/unread/<user_id> ----
        if route.startswith("/api/unread/"):
            self.send_json(200, messages_mod.unread_summary(route[len("/api/unread/"):]))
            return

        # ---- админ ----
        if route == "/api/admin/check":
            q = parse_qs(urlsplit(self.path).query)
            self.send_json(200, {"is_admin": blocks_mod.is_admin((q.get("user") or [""])[0])})
            return
        if route == "/api/admin/reports":
            q = parse_qs(urlsplit(self.path).query)
            if not self._admin_guard((q.get("admin") or [""])[0]):
                return
            self.send_json(200, blocks_mod.list_reports_for_admin())
            return

        # ---- ключи шифрования ----
        # Открытые ключи человека (они не секретные: ими запирают письма и проверяют подписи).
        if route.startswith("/api/keys/"):
            keys = e2ee_mod.get_public(route[len("/api/keys/"):])
            self.send_json(200, keys or {"enc_pub": None, "sig_pub": None})
            return
        # Свои ключи вместе с запертым закрытым ключом — только со своего устройства.
        if route == "/api/keys-blob":
            user_id, _device = self._device_auth()
            if not user_id:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            self.send_json(200, e2ee_mod.get_mine(user_id))
            return

        # Публичные настройки для страницы (Google Client ID не секретный)
        if self.path == "/api/config":
            self.send_json(200, {"google_client_id": google_auth.client_id(),
                                 "email_login": email_auth.configured(),
                                 "relay_mode": relay_mod.enabled(), "drive_offline": drive_auth.configured(),
                                 "e2ee": e2ee_mod.enabled(),
                                 "e2ee_since": e2ee_mod.since() if e2ee_mod.enabled() else ""})
            return

        # Проверка сервера
        if self.path == "/api/ice-config":
            self.send_json(200, {"iceServers": calls.ice_servers()})
            return

        if self.path == "/api/health":
            self.send_json(200, {
                "status": "ok",
                "project": "Mijer Chat",
                "version": APP_VERSION
            })
            return

        if self.path.startswith("/api/settings/"):
            user_id = self.path.replace("/api/settings/", "", 1)
            if not get_user(user_id):
                self.send_json(404, {"error": "User not found"})
                return
            self.send_json(200, get_settings(user_id))
            return

        # Статус «в сети»: /api/presence/<user_id>?viewer=<id>
        if self.path.startswith("/api/presence/"):
            target = self.path.replace("/api/presence/", "", 1).split("?")[0]
            q = parse_qs(urlsplit(self.path).query)
            info = users_mod.get_presence(target, (q.get("viewer") or [""])[0])
            if info:
                self.send_json(200, info)
            else:
                self.send_json(404, {"error": "User not found"})
            return

        # Контакты пользователя (добавленные по user id) — отдаём сразу
        # профили, а не голые id, фронту не нужно резолвить их отдельно.
        # Плюс личный никнейм (alias), если задан — виден только owner_id.
        if self.path.startswith("/api/contacts/"):
            owner_id = self.path.replace("/api/contacts/", "", 1)
            contact_ids = get_contact_ids(owner_id)
            aliases = get_contact_aliases(owner_id)
            users = []
            for contact_id in contact_ids:
                user = get_user(contact_id)
                if user:
                    user = dict(user)
                    user["alias"] = aliases.get(contact_id)
                    users.append(user)
            self.send_json(200, users)
            return

        if self.path == "/api/relay/pull":
            if not relay_mod.enabled():
                self.send_json(404, {"error": "Relay mode is off"})
                return
            user_id, device_id = self._device_auth()
            if not user_id:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            result = relay_mod.pull(user_id, device_id)
            if result is None:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            self.send_json(200, result)
            return

        if self.path == "/api/session/check":
            user_id, device_id = self._device_auth()
            if not user_id:
                self.send_json(401, {"error": "Сеанс завершён", "session_invalid": True})
                return
            self.send_json(200, {"ok": True, "device_id": device_id})
            return

        if self.path.startswith("/api/devices/"):
            requested = self.path.replace("/api/devices/", "", 1)
            user_id, device_id = self._device_auth()
            if not user_id or user_id != requested:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            self.send_json(200, devices_mod.list_devices(user_id, device_id))
            return

        # История переписки между двумя пользователями
        if self.path.startswith("/api/messages"):
            parsed = urlsplit(self.path)
            params = parse_qs(parsed.query)

            user_a = params.get("user_a", [None])[0]
            user_b = params.get("user_b", [None])[0]

            if not user_a or not user_b:
                self.send_json(400, {
                    "error": "user_a and user_b are required"
                })
                return

            viewer = params.get("viewer", [None])[0]
            messages = get_conversation(user_a, user_b, viewer=viewer)
            self.send_json(200, messages)
            return

        # Список пользователей, которых заблокировал user_id
        if self.path.startswith("/api/blocks/"):
            user_id = self.path.replace("/api/blocks/", "", 1)
            blocked_ids = get_blocked_ids(user_id)
            users = []
            for blocked_id in blocked_ids:
                user = get_user(blocked_id)
                if user:
                    users.append(user)
            self.send_json(200, users)
            return

        # Список всех собеседников пользователя (входящие и исходящие)
        if self.path.startswith("/api/conversations/"):
            user_id = self.path.replace(
                "/api/conversations/",
                "",
                1
            )

            other_ids = get_conversations(user_id)
            users = []
            for other_id in other_ids:
                user = get_user(other_id)
                if user:
                    users.append(user)

            self.send_json(200, users)
            return

        # Поиск пользователя по username
        if self.path.startswith("/api/users/search/"):
            username = self.path.replace(
                "/api/users/search/",
                "",
                1
            )

            user = find_by_username(username)

            if user:
                self.send_json(200, user)
            else:
                self.send_json(404, {
                    "error": "User not found"
                })

            return

        # Получение пользователя по ID
        if self.path.startswith("/api/users/"):
            user_id = self.path.replace(
                "/api/users/",
                "",
                1
            )

            user = get_user(user_id)

            if user:
                self.send_json(200, user)
            else:
                self.send_json(404, {
                    "error": "User not found"
                })

            return

        self.send_json(404, {
            "error": "Not found"
        })

    # =====================================================
    # POST
    # =====================================================

    # ---- мгновенные обновления: сервер «пинает» нужных людей по WebSocket,
    # а страница сразу перезагружает чат (вместо опроса раз в 0,7 с) ----
    def _sync_targets(self):
        path = self.path.split("?")[0]
        data = self.read_json_body() or {}
        if not isinstance(data, dict):
            return None
        g = lambda k: str(data.get(k, "")).strip()
        # Во все списки входит и сам автор действия: так его ДРУГИЕ устройства
        # (ноутбук, пока пишешь с телефона) тоже сразу видят изменение.
        if path == "/api/messages":
            return "msg", [g("to_user"), g("from_user")]
        if path == "/api/messages/read":
            return "msg", [g("other_id"), g("reader_id")]
        if path in ("/api/messages/played", "/api/messages/pin", "/api/messages/delete", "/api/reactions"):
            m = messages_mod.get_message(g("message_id"))
            if m:
                return "msg", [m["from_user"], m["to_user"], g("user_id")]
            return None
        if path == "/api/activity":
            return "activity", [g("chat_id")]
        return None

    def do_POST(self):
        self._status = 0
        try:
            sync = self._sync_targets()
        except Exception as error:
            print("SYNC TARGETS ERROR:", error)
            sync = None
        self._do_post_inner()
        if sync and 200 <= self._status < 300:
            for uid in set(sync[1]):
                if uid:
                    calls.push(uid, {"type": "sync", "scope": sync[0]})

    def _do_post_inner(self):
        if not self._guard("POST"):
            return

        # Устройство записало новое в Drive — даём знать остальным устройствам этого аккаунта.
        if self.path == "/api/drive/poke":
            user_id, _device = self._device_auth()
            if not user_id:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            calls.push(user_id, {"type": "sync", "scope": "drive"})
            self.send_json(200, {"ok": True})
            return

        # Долгий доступ к Drive: обмен кода/ключа в Google. Сервер ничего не запоминает.
        if self.path in ("/api/drive/token", "/api/drive/refresh"):
            data = self.read_json_body() or {}
            if not drive_auth.configured():
                self.send_json(501, {"error": "Долгий доступ к Drive не настроен на сервере (GOOGLE_CLIENT_SECRET)"})
                return
            user_id, _device = self._device_auth()
            if not user_id:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            if self.path == "/api/drive/token":
                result, error, status = drive_auth.exchange_code(user_id, data.get("code", ""))
            else:
                result, error, status = drive_auth.refresh(data.get("refresh_token", ""))
            if error:
                self.send_json(status, error if isinstance(error, dict) else {"error": error})
                return
            self.send_json(status, result)
            return

        # Ключи шифрования: записать (кто первый, тот и записал) или сбросить.
        # Только со своего устройства: пользователь определяется по токену устройства.
        if self.path in ("/api/keys", "/api/keys/reset"):
            user_id, _device = self._device_auth()
            if not user_id:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            if self.path == "/api/keys/reset":
                e2ee_mod.reset(user_id)
                self.send_json(200, {"ok": True})
                return
            data = self.read_json_body() or {}
            status, payload = e2ee_mod.register(user_id, data.get("enc_pub"), data.get("sig_pub"), data.get("blob"))
            self.send_json(status, payload)
            return

        # Вход / регистрация через Google.
        # Без username/имени: вход существующего или ответ needs_registration.
        # С username/именем и галочкой: создание нового аккаунта.
        if self.path == "/api/auth/google":
            data = self.read_json_body() or {}
            claims, error = google_auth.verify_id_token(str(data.get("credential", "")))
            if error:
                self.send_json(401, {"error": error})
                return
            email = str(claims.get("email", "")).strip().lower()
            user = users_mod.find_by_google_sub(claims["sub"])
            if not user and email:
                user = users_mod.find_by_email(email)
                if user:
                    users_mod.link_google_sub(user["id"], claims["sub"])
            if user:
                if user.get("banned"):
                    self.send_json(403, {"error": "Ваш аккаунт заблокирован за нарушение правил"})
                    return
                self.send_json(200, self._login_response(user))
                return
            if not str(data.get("username", "")).strip() and not str(data.get("display_name", "")).strip():
                self.send_json(200, {"needs_registration": True, "email": email,
                                     "suggested_name": str(claims.get("name", ""))[:40]})
                return
            username, display_name, error, status = clean_profile(data)
            if error:
                self.send_json(status, {"error": error})
                return
            try:
                user = users_mod.create_verified_user(username, display_name, email, claims["sub"])
                self.send_json(201, self._login_response(user))
            except Exception as exc:
                print("GOOGLE SIGNUP ERROR:", exc)
                self.send_json(500, {"error": "Не удалось создать аккаунт"})
            return

        # Вход по коду из письма: 1) отправить код
        if self.path == "/api/auth/email/send":
            data = self.read_json_body() or {}
            ip = (self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                  or self.client_address[0])
            cooldown, error, status = email_auth.send_code(data.get("email", ""), ip)
            if error:
                self.send_json(status, {"error": error})
                return
            self.send_json(200, {"ok": True, "cooldown": cooldown})
            return

        # 2) проверить код: существующий аккаунт — вход, новый — needs_registration + ticket
        if self.path == "/api/auth/email/verify":
            data = self.read_json_body() or {}
            email = email_auth.normalize_email(data.get("email", ""))
            ticket, error, status = email_auth.verify_code(email, data.get("code", ""))
            if error:
                self.send_json(status, {"error": error})
                return
            user = users_mod.find_by_email(email)
            if user:
                email_auth.clear_ticket(email)
                if user.get("banned"):
                    self.send_json(403, {"error": "Ваш аккаунт заблокирован за нарушение правил"})
                    return
                self.send_json(200, self._login_response(user))
                return
            self.send_json(200, {"needs_registration": True, "ticket": ticket})
            return

        # 3) регистрация нового аккаунта по подтверждённой почте
        if self.path == "/api/auth/email/register":
            data = self.read_json_body() or {}
            email = email_auth.normalize_email(data.get("email", ""))
            if not email or not email_auth.check_ticket(email, str(data.get("ticket", ""))):
                self.send_json(401, {"error": "Почта не подтверждена или время вышло. Запросите код заново"})
                return
            if users_mod.find_by_email(email):
                self.send_json(409, {"error": "Аккаунт с этой почтой уже существует. Войдите по коду"})
                return
            username, display_name, error, status = clean_profile(data)
            if error:
                self.send_json(status, {"error": error})
                return
            try:
                user = users_mod.create_verified_user(username, display_name, email)
                email_auth.clear_ticket(email)
                self.send_json(201, self._login_response(user))
            except Exception as exc:
                print("EMAIL SIGNUP ERROR:", exc)
                self.send_json(500, {"error": "Не удалось создать аккаунт"})
            return

        # Отправка сообщения (текст или голосовое)
        # ---- закрепить чат: {user_id, chat_id, pinned} ----
        if self.path == "/api/pinned-chats":
            data = self.read_json_body() or {}
            uid, cid = str(data.get("user_id", "")).strip(), str(data.get("chat_id", "")).strip()
            if not get_user(uid) or not cid:
                self.send_json(400, {"error": "user_id and chat_id are required"})
                return
            result, error = pins_mod.set_pinned(uid, cid, bool(data.get("pinned", True)))
            if error:
                self.send_json(400, {"error": error, "pinned": result})
            else:
                self.send_json(200, result)
            return

        # ---- активность («печатает…»): {user_id, chat_id, kind} ----
        if self.path == "/api/activity":
            data = self.read_json_body() or {}
            users_mod.set_activity(str(data.get("user_id", "")), str(data.get("chat_id", "")), str(data.get("kind", "none")))
            self.send_json(200, {"ok": True})
            return

        # ---- реакция: {message_id, user_id, emoji} ----
        if self.path == "/api/reactions":
            data = self.read_json_body() or {}
            mid, uid = str(data.get("message_id", "")), str(data.get("user_id", ""))
            msg = messages_mod.get_message(mid)
            if not (msg and uid in (msg["from_user"], msg["to_user"])):
                self.send_json(404, {"error": "Message not found"})
                return
            messages_mod.set_reaction(mid, uid, str(data.get("emoji", "")))
            self.send_json(200, {"ok": True})
            return

        # ---- жалоба: {reporter_id, target_user_id?, message_id?, reason, details?} ----
        if self.path == "/api/reports":
            data = self.read_json_body() or {}
            rid = str(data.get("reporter_id", "")).strip()
            if not get_user(rid):
                self.send_json(404, {"error": "User not found"})
                return
            result, error = blocks_mod.create_report(
                rid, str(data.get("target_user_id", "")).strip() or None, str(data.get("reason", "")),
                str(data.get("details", "")), str(data.get("message_id", "")).strip() or None,
                data.get("evidence") if isinstance(data.get("evidence"), list) else None,
                str(data.get("space_id", "")).strip() or None)
            if error:
                self.send_json(400, {"error": error})
            else:
                self.send_json(201, result)
            return

        # ---- решение администратора: {admin, target_user_id, action: dismiss|ban|unban} ----
        if self.path == "/api/admin/resolve":
            data = self.read_json_body() or {}
            if not self._admin_guard(str(data.get("admin", ""))):
                return
            action = str(data.get("action", ""))
            if action not in ("dismiss", "ban", "unban"):
                self.send_json(400, {"error": "action: dismiss | ban | unban"})
                return
            target = str(data.get("target_user_id", ""))
            if blocks_mod.is_admin(target) and action == "ban":
                self.send_json(400, {"error": "Нельзя заблокировать администратора"})
                return
            blocks_mod.resolve_reports(target, action)
            self.send_json(200, {"ok": True})
            return

        if self.path == "/api/messages":

            data = self.read_json_body()

            if not data:
                self.send_json(400, {
                    "error": "Invalid JSON"
                })
                return

            from_user = str(data.get("from_user", "")).strip()
            to_user = str(data.get("to_user", "")).strip()
            if users_mod.is_banned(from_user):
                self.send_json(403, {"error": "Ваш аккаунт заблокирован за нарушение правил"})
                return
            text = str(data.get("text", "")).strip()
            msg_type = str(data.get("type", "text")).strip() or "text"
            audio_data = data.get("audio_data")
            waveform = data.get("waveform")
            reply_to = data.get("reply_to") or None
            forwarded_from = data.get("forwarded_from") or None

            # Сквозное шифрование: открытый текст сервер не принимает вообще.
            # Всё, что раньше лежало отдельными полями (ответ, пересылка, волна голосового),
            # теперь едет внутри зашифрованного конверта, поэтому здесь эти поля пустые.
            if e2ee_mod.enabled():
                ok, error = e2ee_mod.check_wire(text, msg_type, audio_data)
                if not ok:
                    self.send_json(400, {"error": error})
                    return
                waveform = reply_to = forwarded_from = None

            if not from_user or not to_user:
                self.send_json(400, {
                    "error": "from_user and to_user are required"
                })
                return

            if msg_type in ("voice", "video", "image", "file"):
                if not audio_data:
                    self.send_json(400, {
                        "error": "audio_data is required for media messages"
                    })
                    return
            else:
                if not text:
                    self.send_json(400, {
                        "error": "text is required"
                    })
                    return

            if not get_user(from_user) or not get_user(to_user):
                self.send_json(404, {
                    "error": "User not found"
                })
                return

            if is_blocked(to_user, from_user):
                self.send_json(403, {
                    "error": "You are blocked by this user"
                })
                return

            try:
                message = create_message(
                    from_user,
                    to_user,
                    text=text,
                    msg_type=msg_type,
                    audio_data=audio_data,
                    waveform=waveform,
                    reply_to=reply_to,
                    forwarded_from=forwarded_from,
                )
                self.send_json(201, message)

            except Exception as error:
                print("CREATE MESSAGE ERROR:", error)

                self.send_json(500, {
                    "error": "Failed to send message"
                })

            return

        # ---- статусы / закрепление / удаление личных сообщений ----
        if self.path == "/api/messages/read":
            data = self.read_json_body() or {}
            reader_id = str(data.get("reader_id", "")).strip()
            other_id = str(data.get("other_id", "")).strip()
            if not reader_id or not other_id:
                self.send_json(400, {"error": "reader_id and other_id are required"})
                return
            self.send_json(200, {"updated": mark_read(reader_id, other_id)})
            return

        if self.path == "/api/messages/played":
            data = self.read_json_body() or {}
            message_id = str(data.get("message_id", "")).strip()
            user_id = str(data.get("user_id", "")).strip()
            self.send_json(200, {"ok": mark_played(message_id, user_id)})
            return

        if self.path == "/api/messages/pin":
            data = self.read_json_body() or {}
            message_id = str(data.get("message_id", "")).strip()
            user_id = str(data.get("user_id", "")).strip()
            msg = set_pinned(message_id, user_id, bool(data.get("pinned", True)))
            if not msg:
                self.send_json(404, {"error": "Message not found"})
                return
            self.send_json(200, msg)
            return

        if self.path == "/api/messages/delete":
            data = self.read_json_body() or {}
            message_id = str(data.get("message_id", "")).strip()
            user_id = str(data.get("user_id", "")).strip()
            ok, error = delete_message(message_id, user_id, bool(data.get("for_everyone")))
            if not ok:
                self.send_json(403 if error and "только у себя" in error else 404, {"error": error})
                return
            self.send_json(200, {"ok": True})
            return

        # Пульс присутствия: {user_id, hide_status?}
        if self.path == "/api/presence":
            data = self.read_json_body() or {}
            uid = str(data.get("user_id", "")).strip()
            if not get_user(uid):
                self.send_json(404, {"error": "User not found"})
                return
            if "status_visibility" in data:
                if not users_mod.set_status_visibility(uid, str(data.get("status_visibility"))):
                    self.send_json(400, {"error": "status_visibility: everyone | contacts | nobody"})
                    return
            users_mod.touch_user(uid)
            self.send_json(200, users_mod.get_presence(uid, uid))
            return

        # Добавить контакт по username (тому самому @тегу, что в профиле).
        if self.path == "/api/contacts":
            data = self.read_json_body() or {}
            owner_id = str(data.get("owner_id", "")).strip()
            username = str(data.get("username", "")).strip()
            if not owner_id or not username:
                self.send_json(400, {"error": "owner_id and username are required"})
                return
            if not get_user(owner_id):
                self.send_json(404, {"error": "User not found"})
                return
            target = find_by_username(username)
            if not target:
                self.send_json(404, {"error": "Пользователь с таким username не найден"})
                return
            add_contact(owner_id, target["id"])
            self.send_json(201, target)
            return

        if self.path == "/api/contacts/remove":
            data = self.read_json_body() or {}
            owner_id = str(data.get("owner_id", "")).strip()
            contact_user_id = str(data.get("contact_user_id", "")).strip()
            remove_contact(owner_id, contact_user_id)
            self.send_json(200, {"ok": True})
            return

        # Личный никнейм контакта — задаёт/меняет только владелец списка,
        # собеседник об этом не узнаёт и его настоящее имя не меняется.
        if self.path == "/api/contacts/alias":
            data = self.read_json_body() or {}
            owner_id = str(data.get("owner_id", "")).strip()
            contact_user_id = str(data.get("contact_user_id", "")).strip()
            alias = str(data.get("alias", "")).strip()
            if not owner_id or not contact_user_id:
                self.send_json(400, {"error": "owner_id and contact_user_id are required"})
                return
            set_contact_alias(owner_id, contact_user_id, alias)
            self.send_json(200, {"ok": True, "alias": alias or None})
            return

        # Заблокировать пользователя (по username — как и всё остальное).
        # Заблокированный больше не может писать/звонить тому, кто его
        # заблокировал; в обратную сторону ограничений нет.
        if self.path == "/api/blocks":
            data = self.read_json_body() or {}
            blocker_id = str(data.get("blocker_id", "")).strip()
            blocked_username = str(data.get("username", "")).strip().lstrip("@")
            if not blocker_id or not blocked_username:
                self.send_json(400, {"error": "blocker_id and username are required"})
                return
            target = find_by_username(blocked_username)
            if not target:
                self.send_json(404, {"error": "User not found"})
                return
            block_user(blocker_id, target["id"])
            self.send_json(200, {"ok": True})
            return

        if self.path == "/api/blocks/remove":
            data = self.read_json_body() or {}
            blocker_id = str(data.get("blocker_id", "")).strip()
            blocked_id = str(data.get("blocked_id", "")).strip()
            unblock_user(blocker_id, blocked_id)
            self.send_json(200, {"ok": True})
            return

        if self.path in ("/api/relay/ack", "/api/relay/event"):
            if not relay_mod.enabled():
                self.send_json(404, {"error": "Relay mode is off"})
                return
            user_id, device_id = self._device_auth()
            if not user_id:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            data = self.read_json_body() or {}
            if self.path == "/api/relay/ack":
                done = relay_mod.ack(user_id, device_id, data.get("ids"), data.get("level", 1))
                if done is None:
                    self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                    return
                self.send_json(200, {"ok": True, "acked": done})
                return
            ev, targets = relay_mod.post_event(user_id, device_id, str(data.get("kind", "")), data.get("chat"), data.get("payload"))
            if not ev:
                self.send_json(400, {"error": targets})
                return
            for uid in targets:
                calls.push(uid, {"type": "sync", "scope": "msg"})
            self.send_json(201, ev)
            return

        if self.path in ("/api/devices/revoke", "/api/devices/revoke-others", "/api/session/logout"):
            user_id, device_id = self._device_auth()
            if not user_id:
                self.send_json(401, {"error": "Сеанс недействителен", "session_invalid": True})
                return
            if self.path == "/api/session/logout":
                devices_mod.revoke_device(user_id, device_id)
                self.send_json(200, {"ok": True})
            elif self.path == "/api/devices/revoke-others":
                self.send_json(200, {"ok": True, "revoked": devices_mod.revoke_other_devices(user_id, device_id)})
            else:
                data = self.read_json_body() or {}
                target = str(data.get("device_id", "")).strip()
                if not target:
                    self.send_json(400, {"error": "device_id is required"})
                    return
                self.send_json(200, {"ok": devices_mod.revoke_device(user_id, target)})
            return

        self.send_json(404, {
            "error": "Not found"
        })

    def do_PUT(self):
        if not self._guard("PUT"):
            return
        if self.path.startswith("/api/users/"):
            user_id = self.path.replace("/api/users/", "", 1)
            data = self.read_json_body() or {}
            current = get_user(user_id)
            username = str(data.get("username", "")).strip()
            display_name = str(data.get("display_name", "")).strip()
            duplicate = find_by_username(username)
            if not current:
                self.send_json(404, {"error": "User not found"})
            elif not username or not display_name:
                self.send_json(400, {"error": "Username and display_name are required"})
            elif duplicate and duplicate["id"] != user_id:
                self.send_json(409, {"error": "Username already exists"})
            else:
                self.send_json(200, update_user(user_id, username, display_name))
                calls.push(user_id, {"type": "sync", "scope": "profile"})
            return

        if self.path.startswith("/api/settings/"):
            user_id = self.path.replace("/api/settings/", "", 1)
            if not get_user(user_id):
                self.send_json(404, {"error": "User not found"})
                return
            self.send_json(200, update_settings(user_id, self.read_json_body() or {}))
            return

        self.send_json(404, {"error": "Not found"})

    def do_DELETE(self):
        if not self._guard("DELETE"):
            return
        # Удаление аккаунта: DELETE /api/users/<id>  тело: {confirm: "<username>"}
        if self.path.startswith("/api/users/"):
            uid = self.path[len("/api/users/"):].split("?")[0]
            data = self.read_json_body() or {}
            user = get_user(uid)
            if not user:
                self.send_json(404, {"error": "User not found"})
            elif str(data.get("confirm", "")).strip().lower() != user["username"].lower():
                self.send_json(400, {"error": "Введите свой username для подтверждения"})
            else:
                users_mod.delete_account(uid)
                self.send_json(200, {"ok": True})
            return

        # /api/contacts/<owner_id>/<contact_user_id> -> убрать контакт
        if self.path.startswith("/api/contacts/"):
            remainder = self.path.replace("/api/contacts/", "", 1)
            parts = remainder.split("/")
            if len(parts) == 2:
                owner_id, contact_user_id = parts
                self.send_json(200, {"contacts": remove_contact(owner_id, contact_user_id)})
                return

        self.send_json(404, {"error": "Not found"})


# =====================================================
# START
# =====================================================

init_db()
e2ee_mod.init()
pins_mod.purge_groups()

import os

PORT = int(os.environ.get("PORT", 8000))

# По умолчанию очередь входящих соединений всего 5 — при сотнях одновременных
# пользователей соединения отваливались. Увеличиваем.
ThreadingHTTPServer.request_queue_size = 512

server = ThreadingHTTPServer(
    ("0.0.0.0", PORT),
    Handler
)

if relay_mod.enabled():
    relay_mod.init()

    def _notify_undelivered(user_ids):
        for uid in user_ids:
            calls.push(uid, {"type": "sync", "scope": "msg"})

    threading.Thread(target=relay_mod.sweeper_loop, args=(_notify_undelivered, float(os.environ.get("RELAY_SWEEP_SECONDS", "60"))), daemon=True).start()
    print("RELAY MODE: ON (сервер удаляет сообщения после подтверждения устройств)", flush=True)

print(
    f"Mijer Chat server started on port {PORT} (replica={os.environ.get('RAILWAY_REPLICA_ID', 'local')[:8]})",
    flush=True,
)

server.serve_forever()
