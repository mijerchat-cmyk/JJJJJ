# Запуск (в папке проекта):  python patch_clean.py
# Убирает остатки групп и старой регистрации, чинит баги. Всё или ничего. Копии: *.bak
import glob, os, re, shutil, subprocess, sys, tempfile

problems, files, crlf = [], {}, {}

def load(p):
    with open(p, 'rb') as f: raw = f.read().decode('utf-8')
    crlf[p] = '\r\n' in raw
    files[p] = raw.replace('\r\n', '\n')

def sub(p, old, new='', many=False):
    n = files[p].count(old)
    if n == 0 or (n != 1 and not many):
        problems.append('%s: «%s» найдено %d раз' % (p, old.strip()[:60], n)); return
    files[p] = files[p].replace(old, new)

def cut(p, start, end, new='', include_end=False):
    s = files[p]
    a = s.find(start)
    b = s.find(end, a + len(start)) if a >= 0 else -1
    if s.count(start) != 1 or b < 0:
        problems.append('%s: не нашёл блок «%s»' % (p, start.strip()[:60])); return
    if include_end: b += len(end)
    files[p] = s[:a] + new + s[b:]

H, M, U, W, A = 'frontend/index.html', 'main.py', 'app/users.py', 'app/workspace.py', 'app/web_assets.py'
for p in (H, M, U, W, A): load(p)
if "CLIENT_VERSION = 'v22-clean'" in files[H]:
    print('Патч уже применён.'); sys.exit(0)

# ---------- групповые звонки ----------
cut(H, '<style id="v9-group-call-css">', '</style>', include_end=True)
cut(H, '<script id="v9-group-call">', '</script>', include_end=True)
sub(H, 'GroupCall.rejoin(); ')
sub(H, '    GroupCall.leave(true);\n')
sub(H, '      default: GroupCall.onSignal(msg); break;\n')
sub(H, " || GroupCall.active()")
sub(H, '    if(chat.id === activeChatId) GroupCall.pollStatus(chat);\n')
sub(H, "      case 'replaced': try{ ws?.close(); }catch{} break;\n")
cut(H, "document.getElementById('call-audio-btn').addEventListener", 'function useAudioRecorder(){',
    "document.getElementById('call-audio-btn').addEventListener('click', () => { const chat = openChats.get(activeChatId); if(chat) CallManager.call(chat.id, chat.display_name, false); });\n"
    "document.getElementById('call-video-btn').addEventListener('click', () => { const chat = openChats.get(activeChatId); if(chat) CallManager.call(chat.id, chat.display_name, true); });\n\n")

# ---------- группы и каналы ----------
cut(H, '<!-- Создание / настройки канала и группы -->', '<div class="call-overlay" id="call-overlay" hidden>')
cut(H, '    <button class="create-action" data-space-kind="group"', '  </section>\n</div>\n\n<!-- Добавить контакт по username')
cut(H, '        <div class="chat-tabs" id="chat-tabs"', '        <div id="chat-list" class="chat-list">')
sub(H, '<style id="no-groups">[data-space-kind="group"],.chat-tab[data-filter="groups"]{display:none!important}</style>\n')
sub(H, "const chatTabs     = document.getElementById('chat-tabs');\n")
sub(H, "let chatFilter = 'all';\n")
cut(H, 'chatTabs.addEventListener(', '// ---------- helpers')
sub(H, "    if(chatFilter !== 'all' && (chat.kind || 'personal') !== chatFilter) continue;\n")
cut(H, "document.querySelectorAll('[data-space-kind]')", "document.querySelectorAll('[data-settings-section]')")
for kind, tag, val in (('group','strong','t.createGroup'), ('channel','strong','t.createChannel'),
                       ('group','small','e.groupHint'), ('channel','small','e.channelHint')):
    sub(H, "  document.querySelector('[data-space-kind=\"%s\"] %s').textContent=%s;\n" % (kind, tag, val))
cut(H, 'async function loadSpaces(){', '// Контакты, добавленные по user id')
cut(H, '// Публичные каналы/группы в том же списке поиска', 'function escapeHtml(str){')
cut(H, 'async function runSearch(query){', 'function renderSearchItem(user){', '''async function runSearch(query){
  try{
    const res = await fetch(`${API_BASE}/api/users/search/${encodeURIComponent(query)}`);
    const me = getCurrentUser();
    let users = [];
    if(res.ok){
      const data = await res.json();
      users = (Array.isArray(data) ? data : [data]).filter(u => u && u.username !== me?.username);
    }
    searchResults.innerHTML = users.length ? '' : `<div class="search-empty">Ничего не нашлось</div>`;
    users.forEach(u => searchResults.appendChild(renderSearchItem(u)));
  }catch(err){
    searchResults.innerHTML = `<div class="search-error">${escapeHtml(err.message)}</div>`;
  }
}

''')
cut(H, '// Количество участников канала/группы', 'async function refreshMessages(chat')
sub(H, '  if(isSpace) refreshSpaceMemberCount(chat.id);\n')
sub(H, 'if(chat.kind) refreshSpaceMemberCount(chat.id); else refreshPresence();', 'refreshPresence();')
sub(H, "  if(chat.kind === 'group' || chat.kind === 'channel') openSpaceModal('edit', null, chat.id);\n  else openProfileModal(chat);", '  openProfileModal(chat);')
cut(H, "const spaceModal = document.getElementById('space-modal');", '// Перетаскиваемое окно своей камеры в звонке')
sub(H, '  loadSpaces().then(handleJoinLink);\n')
files[H] = re.sub(r"\n[^\n]*'tgclone_pending_join', jc\)[^\n]*", '', files[H])

# ---------- БАГ: резервная копия запрашивала удалённые группы и падала ----------
sub(H, "let spaces = []; try{ spaces = await getJSON('/api/spaces/' + encodeURIComponent(userId)); }catch{}   // группы убраны", 'let spaces = [];')

# ---------- БАГ: в настройках вместо названия «undefinedundefined» ----------
sel = ".settings-menu-btn:not([data-settings-section=\"backup\"])"
sub(H, "document.querySelectorAll('.settings-menu-btn').forEach(", "document.querySelectorAll('%s').forEach(" % sel)
sub(H, "const labels=document.querySelectorAll('.settings-menu-btn');", "const labels=document.querySelectorAll('%s');" % sel)

# ---------- старые тексты ----------
sub(H, 'контакты и группы, которыми вы владеете.', 'контакты.')
sub(H, 'в контакты или в канал/группу', 'в контакты')
sub(H, 'Начните новый разговор или пространство.', 'Начните новый разговор.', many=True)
sub(H, 'Свайп влево — отмена · вверх — зафиксировать', 'Нажмите ➤ чтобы отправить, × чтобы отменить')
sub(H, "const CLIENT_VERSION = 'v21-video';", "const CLIENT_VERSION = 'v22-clean';")

# ---------- сервер: старая регистрация без проверки почты (дыра) ----------
cut(M, '        # Создание пользователя\n        if self.path == "/api/users":', '        # Отправка сообщения (текст или голосовое)\n')
sub(M, 'from app.users import create_user, get_user,', 'from app.users import get_user,')
sub(M, 'APP_VERSION = "v19-e2ee"', 'APP_VERSION = "v20-clean"')
cut(U, 'def create_user(username, display_name):', 'def get_user(user_id):')
cut(U, 'def _free_username(email, name):', '# ---------- статус «в сети»')
sub(U, 'import random\nimport re\n')
cut(W, 'def create_device(user_id, name):', '# ---------- закреплённые чаты')
sub(A, 'чаты, группы, голосовые и видеозвонки', 'чаты, голосовые и видеозвонки')

# ---------- проверки ----------
for word in ('GroupCall', 'openSpaceModal', 'loadSpaces', '/api/spaces', 'spaceModalState', 'renderSpaceMenu',
             'handleJoinLink', 'refreshSpaceMemberCount', 'chatTabs', 'renderSpaceSearchItem', 'data-space-kind="'):
    if word in files[H]: problems.append('остался след: ' + word)
for p in (M, U, W, A):
    try: compile(files[p], p, 'exec')
    except SyntaxError as e: problems.append('%s: ошибка в строке %s' % (p, e.lineno))
node = shutil.which('node')
if node and not problems:
    for i, js in enumerate(re.findall(r'<script[^>]*>(.*?)</script>', files[H], re.S)):
        t = os.path.join(tempfile.gettempdir(), 'mj_%d.js' % i)
        with open(t, 'w', encoding='utf-8') as f: f.write(js)
        r = subprocess.run([node, '--check', t], capture_output=True, text=True, errors='replace')
        if r.returncode: problems.append('ошибка JavaScript: ' + r.stderr[:300])
if problems:
    print('НИЧЕГО НЕ ИЗМЕНЕНО:')
    for x in problems: print(' -', x)
    sys.exit(1)

# ---------- старые патчи и копии убираем в _old (не удаляем) ----------
os.makedirs('_old', exist_ok=True)
old = glob.glob('patch_*.py') + glob.glob('*.bak') + glob.glob('app/*.bak') + glob.glob('frontend/*.bak') + glob.glob('tests/test_google_auth.py')
for p in old:
    if os.path.basename(p) != os.path.basename(__file__):
        os.replace(p, os.path.join('_old', p.replace('\\', '_').replace('/', '_')))
for p, s in files.items():
    shutil.copyfile(p, p + '.bak')
    with open(p, 'wb') as f: f.write((s.replace('\n', '\r\n') if crlf[p] else s).encode('utf-8'))
ig = open('.gitignore', encoding='utf-8').read() if os.path.exists('.gitignore') else ''
if '_old/' not in ig:
    with open('.gitignore', 'a', encoding='utf-8') as f: f.write('\n_old/\n*.bak\n')
if not node: print('Node не найден: JavaScript не проверен.')
print('Готово. Теперь: git add . ; git commit -m "clean" ; git push')