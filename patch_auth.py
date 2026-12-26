# Запуск (в папке проекта):  python patch_auth.py
# Сервер пускает к личным данным и звонкам только по ключу устройства. Всё или ничего. Копии: *.bak
import shutil, sys

GUARD = '''    def _guard(self, method):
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

'''

JS = '''// Ключ устройства добавляется ко всем запросам на свой сервер.
const plainFetch = window.fetch.bind(window);
window.fetch = function(input, init){
  const url = typeof input === 'string' ? input : '';
  if(url.startsWith('/api/') || url.startsWith(window.location.origin + '/api/')){
    const headers = new Headers((init && init.headers) || {});
    const d = getDevice();
    if(d && !headers.has('X-Device-Id')){ headers.set('X-Device-Id', d.id); headers.set('X-Device-Token', d.token); }
    init = Object.assign({}, init, {headers});
  }
  return plainFetch(input, init);
};
function helloMsg(userId){ const d = getDevice() || {}; return {type:'hello', user_id: userId, device_id: d.id, token: d.token}; }
'''

WS = '''        from app import devices
        if devices.authenticate(message.get("device_id"), message.get("token")) != user_id:
            return
'''

problems = []
files = {}
for p in ('main.py', 'app/calls.py', 'frontend/index.html'):
    with open(p, 'rb') as f:
        raw = f.read().decode('utf-8')
    files[p] = [raw.replace('\r\n', '\n'), '\r\n' in raw]

def edit(p, old, new, count=1):
    s = files[p][0]
    n = s.count(old)
    if n != count:
        problems.append('%s: "%s" найдено %d раз (нужно %d)' % (p, old.strip(), n, count))
    else:
        files[p][0] = s.replace(old, new)

if 'def _guard(' in files['main.py'][0]:
    print('Патч уже применён.'); sys.exit(0)

edit('main.py', '    def do_GET(self):\n', GUARD + '    def do_GET(self):\n        if not self._guard("GET"):\n            return\n')
for head, m in (('_do_post_inner', 'POST'), ('do_PUT', 'PUT'), ('do_DELETE', 'DELETE')):
    line = '    def %s(self):\n' % head
    edit('main.py', line, line + '        if not self._guard("%s"):\n            return\n' % m)
edit('app/calls.py', '        register(user_id, handler)\n', WS + '        register(user_id, handler)\n')
edit('frontend/index.html', "const ACCOUNTS_KEY = 'tgclone_accounts';\n", JS + "const ACCOUNTS_KEY = 'tgclone_accounts';\n")
edit('frontend/index.html', "send({ type:'hello', user_id: myId })", "send(helloMsg(myId))", 2)

if not problems:
    for p in ('main.py', 'app/calls.py'):
        try:
            compile(files[p][0], p, 'exec')
        except SyntaxError as e:
            problems.append('%s: ошибка в строке %s' % (p, e.lineno))
if problems:
    print('НИЧЕГО НЕ ИЗМЕНЕНО:')
    for x in problems: print(' -', x)
    sys.exit(1)
for p, (s, crlf) in files.items():
    shutil.copyfile(p, p + '.bak')
    with open(p, 'wb') as f:
        f.write((s.replace('\n', '\r\n') if crlf else s).encode('utf-8'))
print('Готово. Теперь: git add . ; git commit -m "auth" ; git push')