# Запуск (в папке проекта):  python patch_server.py
#
# Что делает (серверная часть):
#   1) убирает группы: код, эндпоинты, звонки в группах, старые данные групп (один раз);
#   2) включает сквозное шифрование личных чатов: хранение ключей, приём только зашифрованных
#      сообщений, проверка подписей в жалобах.
#
# Всё или ничего: сначала всё готовится и проверяется в памяти, и только потом пишутся файлы.
# Копии старых файлов: *.bak.  Если что-то не сошлось — ничего не меняется, скрипт пишет почему.
import base64
import builtins
import os
import shutil
import symtable
import sys
import zlib

NEW_FILES = {
    'main.py': (
        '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'
        'yP4DcArChQ=='
    ),
    'app/calls.py': (
        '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'
        'MyRG33IC0xhMSWpaBH8FtZtWJg=='
    ),
    'app/workspace.py': (
        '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'
    ),
    'app/e2ee.py': (
        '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'
    ),
}

# По этим строкам убеждаемся, что файлы именно те, которые мы ожидаем (иначе ничего не трогаем).
EXPECT = {
    'main.py': [
        'APP_VERSION = "v18-email-login"', 'from app import drive_auth', 'def _sync_targets(self):',
        '"/api/drive/poke"', 'class Handler(BaseHTTPRequestHandler):', 'def _admin_guard(self, user_id):',
        '"/api/space-messages"', 'calls.group_room_status',
        'RELAY MODE: ON (сервер удаляет сообщения после подтверждения устройств)',
    ],
    'app/calls.py': [
        'GROUP_CALL_MAX = 6', 'def _group_join(handler, user_id, message):', 'def compute_accept_key(key):',
        'def ice_servers():', 'def handle_client_message(handler, state, message):',
    ],
    'app/workspace.py': [
        'DEFAULT_PERMISSIONS = {', 'MAX_PINNED = 5', 'def update_settings(user_id, values):',
        'def create_invite(space_id, created_by, hours=None, max_uses=None):', 'def list_pinned(user_id):',
    ],
    'app/relay.py': ['def enabled():', 'def sweeper_loop('],
}

problems = []


def read(path):
    with open(path, 'rb') as f:
        raw = f.read().decode('utf-8')
    return raw.replace('\r\n', '\n'), '\r\n' in raw


def write(path, text, crlf):
    with open(path, 'wb') as f:
        f.write((text.replace('\n', '\r\n') if crlf else text).encode('utf-8'))


def once(s, old, new, name):
    n = s.count(old)
    if n != 1:
        problems.append('%s: найдено %d раз (нужно 1)' % (name, n))
        return s
    return s.replace(old, new, 1)


def cut(s, start, end, name, replacement=''):
    """Вырезает кусок от start (включительно) до end (не включая end)."""
    if s.count(start) != 1:
        problems.append('%s: начало найдено %d раз (нужно 1)' % (name, s.count(start)))
        return s
    a = s.index(start)
    b = s.find(end, a + len(start))
    if b < 0:
        problems.append('%s: конец не найден' % name)
        return s
    return s[:a] + replacement + s[b:]


def undefined_names(src, filename):
    """Имена, которые код использует, но нигде не определены (это была бы ошибка при работе сайта)."""
    top = symtable.symtable(src, filename, 'exec')
    known = set(dir(builtins)) | {'__file__', '__name__', '__doc__', '__class__'}
    module = {s.get_name() for s in top.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}
    bad = set()

    def walk(table):
        for s in table.get_symbols():
            name = s.get_name()
            if name in known:
                continue
            if table.get_type() == 'module':
                if s.is_referenced() and name not in module:
                    bad.add(name)
            elif s.is_global() and s.is_referenced() and name not in module:
                bad.add(name)
        for child in table.get_children():
            walk(child)

    walk(top)
    return sorted(bad)


# ------------------------------------------------------------------ 1. читаем и проверяем исходные файлы
texts, crlf = {}, {}
for path, marks in EXPECT.items():
    if not os.path.exists(path):
        problems.append('%s: файл не найден (запускай скрипт в папке проекта)' % path)
        continue
    texts[path], crlf[path] = read(path)
    for mark in marks:
        if mark not in texts[path]:
            if path == 'main.py' and 'v19-e2ee' in texts[path]:
                print('Этот патч уже применён (main.py уже версии v19-e2ee). Ничего не делаю.')
                sys.exit(0)
            problems.append('%s: не нашёл ожидаемую строку: %s' % (path, mark))

for path in ('app/messages.py', 'app/users.py', 'app/blocks.py'):
    if not os.path.exists(path):
        problems.append('%s: файл не найден' % path)
    else:
        texts[path], crlf[path] = read(path)
if os.path.exists('app/web_assets.py'):
    texts['app/web_assets.py'], crlf['app/web_assets.py'] = read('app/web_assets.py')

if problems:
    print('НИЧЕГО НЕ ИЗМЕНЕНО. Проблемы:')
    for p in problems:
        print(' -', p)
    sys.exit(1)

# ------------------------------------------------------------------ 2. готовим новые версии в памяти
result = {}
for path, blob in NEW_FILES.items():
    result[path] = zlib.decompress(base64.b64decode(blob)).decode('utf-8')

# --- messages.py: убираем «группы» из непрочитанного и отметку прочтения группы
s = texts['app/messages.py']
s = cut(s, '        # группы: сообщения от других после последнего прочтения\n', '    return out\n', 'messages: непрочитанное в группах')
s = cut(s, 'def mark_space_read(space_id, user_id):\n', 'def get_conversations(user_id):\n', 'messages: mark_space_read')
result['app/messages.py'] = s

# --- users.py: при удалении аккаунта стираем и ключи шифрования
s = texts['app/users.py']
s = once(s, '            "DELETE FROM users WHERE id = ?",\n',
         '            "DELETE FROM user_keys WHERE user_id = ?",\n            "DELETE FROM users WHERE id = ?",\n', 'users: delete_account')
result['app/users.py'] = s

# --- blocks.py: доказательства в жалобах (подписи) и шифрование
NEW_CLIENT_EVIDENCE = '''def _client_evidence(items):
    """Доказательства, присланные приложением автора жалобы (на сервере сообщения лежат только
    в зашифрованном виде или уже удалены). Сильно ограничиваем и помечаем как присланные автором.
    Если к сообщению приложена подпись отправителя — проверяем её по открытому ключу из базы:
    verified=True значит, что слова действительно написал этот человек."""
    out = []
    for it in (items or [])[:10]:
        if not isinstance(it, dict):
            continue
        item = {"from": str(it.get("from", ""))[:80], "text": str(it.get("text", ""))[:300],
                "at": str(it.get("at", ""))[:40], "source": "reporter"}
        if isinstance(it.get("sg"), dict):
            item["uid"] = str(it.get("uid", ""))[:64]
            item["sg"] = it["sg"]
        out.append(item)
    from app import e2ee
    return e2ee.verify_evidence(out)


'''
NEW_EVIDENCE_LINES = '''        from app import e2ee as e2ee_mod
        if e2ee_mod.enabled():
            # сообщения на сервере зашифрованы: доказательства присылает приложение автора жалобы
            evidence, target_id, space_id = [], target_user_id, None
        else:
            evidence, target_id, space_id = _evidence(conn, reporter_id, message_id, target_user_id)
'''
s = texts['app/blocks.py']
s = cut(s, 'def _client_evidence(items):\n', 'def create_report(', 'blocks: _client_evidence', NEW_CLIENT_EVIDENCE)
s = once(s, '        evidence, target_id, space_id = _evidence(conn, reporter_id, message_id, target_user_id)\n',
         NEW_EVIDENCE_LINES, 'blocks: create_report')
result['app/blocks.py'] = s

# --- web_assets.py: тексты правил и политики (необязательный файл)
if 'app/web_assets.py' in texts:
    s = texts['app/web_assets.py']
    E2EE_SECTION = (
        '<h2>Сквозное шифрование</h2>'
        '<p>Сообщения в личных чатах (текст, голосовые, кружки, фото и файлы) шифруются на устройстве отправителя и открываются '
        'только на устройстве получателя. Сервер видит лишь зашифрованные данные и прочитать их не может. '
        'Серверу видно, кто кому и когда писал и какого типа сообщение (текст, фото, голосовое и т. п.), но не его содержимое.</p>'
        '<p>У каждого человека свои ключи шифрования. Открытые ключи хранятся на сервере, закрытые — только в запертом виде: '
        'замком служит главный ключ вашей резервной копии, которого у сервера нет. Поэтому для работы чатов нужна резервная копия '
        '(пароль и код восстановления). Если вы потеряете и пароль, и код восстановления, прочитать старые сообщения не сможет никто.</p>'
        '<p>При жалобе приложение жалобщика прикладывает выбранное сообщение и несколько предыдущих в открытом виде. '
        'Каждое сообщение подписано отправителем, поэтому слова другого человека выдумать нельзя.</p>'
    )
    s = once(s, '<li>Списки контактов, блокировок, участие в группах, настройки оформления.</li>',
             '<li>Списки контактов, блокировок, настройки оформления.</li>', 'web_assets: список данных')
    s = once(s, 'При удалении аккаунта удаляются профиль, сообщения, контакты, группы, которыми вы владеете, и связанные записи.',
             'При удалении аккаунта удаляются профиль, сообщения, контакты и связанные записи.', 'web_assets: удаление')
    s = once(s, '<li>Группы, которыми вы владеете (вместе с перепиской), и ваше участие в чужих группах.</li></ul>',
             '</ul>', 'web_assets: страница удаления')
    s = once(s, 'Пока сообщение в пути, оно видно серверу: сквозное шифрование между участниками пока не применяется.',
             'Пока сообщение в пути, сервер хранит его только в зашифрованном виде и прочитать не может (сквозное шифрование). '
             'Серверу видно, кто кому и когда писал и какого типа сообщение, но не содержимое.', 'web_assets: «в пути»')
    s = once(s, '("удаляются профиль, сообщения, контакты, группы", "удаляются профиль, контакты, группы"),',
             '("удаляются профиль, сообщения, контакты", "удаляются профиль, контакты"),', 'web_assets: удаление в режиме трубы')
    s = once(s, '_RELAY_REPLACE = (',
             '_RELAY_REPLACE = (\n    ("<h2>Доступ к камере и микрофону</h2>", "' + E2EE_SECTION + '<h2>Доступ к камере и микрофону</h2>"),', 'web_assets: раздел о шифровании')
    s = once(s, 'Редакция от 18.10.2026', 'Редакция от 24.11.2026', 'web_assets: дата')
    result['app/web_assets.py'] = s

# ------------------------------------------------------------------ 3. проверяем результат
for path, src in sorted(result.items()):
    try:
        compile(src, path, 'exec')
    except SyntaxError as exc:
        problems.append('%s: синтаксическая ошибка в строке %s: %s' % (path, exc.lineno, exc.msg))
        continue
    for name in undefined_names(src, path):
        problems.append('%s: использует неизвестное имя «%s»' % (path, name))

for path in ('app/messages.py',):
    if 'space_reads' in result[path] or 'space_members' in result[path]:
        problems.append('%s: остались следы групп' % path)

if problems:
    print('НИЧЕГО НЕ ИЗМЕНЕНО. Проблемы:')
    for p in problems:
        print(' -', p)
    sys.exit(1)

# ------------------------------------------------------------------ 4. пишем файлы
base_crlf = crlf['main.py']
for path, src in sorted(result.items()):
    use_crlf = crlf.get(path, base_crlf)
    if os.path.exists(path):
        shutil.copyfile(path, path + '.bak')
    write(path, src, use_crlf)
    print('записан', path)
if os.path.exists('app/space_messages.py'):
    os.replace('app/space_messages.py', 'app/space_messages.py.bak')
    print('убран app/space_messages.py (копия: app/space_messages.py.bak)')

print('Готово (сервер). Теперь запусти ещё python patch_client.py, затем:')
print('  git add . ; git commit -m "e2ee, no groups" ; git push')