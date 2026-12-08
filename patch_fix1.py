# Запуск (в папке проекта):  python patch_fix1.py
# 1) Резервная копия больше не затирает файлы в Drive меньшим набором (объединяет с тем, что уже лежит).
# 2) Перед сохранением на устройстве без истории сначала идёт восстановление из Drive.
# 3) Исправлена ошибка http-404 при сохранении (из-за удалённых групп).
# 4) «Проверить копию» считает и маленькие файлы d_..., показывает реальное число сообщений.
# 5) Красное предупреждение, если есть несохранённые в Drive сообщения.
# 6) Фото в чате больше не сжимается в маленькое.
# 7) Убраны лишние запросы к удалённым группам.
# Всё или ничего. Копия: frontend/index.html.bak
import shutil, sys

P = 'frontend/index.html'
problems = []


def once(s, old, new, name):
    n = s.count(old)
    if n != 1:
        problems.append('%s: найдено %d раз (нужно 1)' % (name, n))
        return s
    return s.replace(old, new, 1)


def cut(s, start, end, new, name, include_end=False):
    if s.count(start) != 1:
        problems.append('%s: начало найдено %d раз (нужно 1)' % (name, s.count(start)))
        return s
    a = s.index(start)
    b = s.find(end, a + len(start))
    if b < 0:
        problems.append('%s: конец не найден' % name)
        return s
    if include_end:
        b += len(end)
    return s[:a] + new + s[b:]


MERGE_FN = r'''// Подмешивает в список то, что уже лежит в файле чата в Drive (чтобы не затереть историю меньшим набором).
async function mergeWithDrive(local, fileId, fname){
  let old = null;
  try{ old = await decryptJSON(state.mk, await driveRead(fileId), fname); }
  catch(e){ if(e instanceof DriveError) throw e; return local; }
  const have = new Set(local.map(m => m.id));
  const tomb = new Set((await kvGet2('tomb')) || []);
  const extra = [];
  for(const m of (old && old.messages) || []){
    if(!m || !m.id || have.has(m.id) || tomb.has(m.id)) continue;
    if(RELAY.db && await rget('msgs', m.id)) continue;   // есть на устройстве (в т.ч. удалённое у себя) — локальное главнее
    extra.push(m);
  }
  if(!extra.length) return local;
  return local.concat(extra).sort((a, b) => (a.created_at || '') < (b.created_at || '') ? -1 : ((a.created_at || '') > (b.created_at || '') ? 1 : 0));
}
'''

BACKUP_LOOP = r'''let total = 0, uploaded = 0; const now = new Date().toISOString();
    for(const it of items){
      const key = it.kind + ':' + it.id, fname = pre + 'chat_' + it.kind + '_' + it.id + '.enc';
      const lhash = await sha256hex(JSON.stringify(it.messages));
      const prev = manifest.chats[key];
      if(!(prev && prev.lh === lhash && byName.has(fname))){
        let msgs = it.messages;
        if(RELAY.on && byName.has(fname)) msgs = await mergeWithDrive(msgs, byName.get(fname), fname);
        const hash = await sha256hex(JSON.stringify(msgs));
        const text = await encryptJSON(state.mk, {kind: it.kind, id: it.id, title: it.title, messages: msgs}, fname);
        const r = await driveWrite(fname, text, byName.get(fname)); byName.set(fname, r.id); uploaded++;
        manifest.chats[key] = {file: fname, hash, lh: lhash, count: msgs.length, title: it.title, kind: it.kind, id: it.id, updated: now};
      }
      if(o.onProgress) o.onProgress(key);
    }
    total = Object.values(manifest.chats).reduce((n, c) => n + (c.count || 0), 0);
    '''

VERIFY_BODY = r'''const mname = pre + 'manifest.enc';
  const deltaNames = files.map(f => f.name).filter(n => n.startsWith(pre + 'd_')).sort();
  if(!byName.has(mname) && !deltaNames.length) throw new Error('no-backup');
  const ids = new Set(), chatKeys = new Set();
  if(byName.has(mname)){
    let manifest;
    try{ manifest = await decryptJSON(state.mk, await driveRead(byName.get(mname)), mname); }catch(e){ if(e instanceof DriveError) throw e; throw new Error('corrupt'); }
    for(const [key, info] of Object.entries(manifest.chats || {})){
      const id = byName.get(info.file); if(!id) throw new Error('corrupt');
      let data;
      try{ data = await decryptJSON(state.mk, await driveRead(id), info.file); }catch(e){ if(e instanceof DriveError) throw e; throw new Error('corrupt'); }
      if(await sha256hex(JSON.stringify(data.messages)) !== info.hash) throw new Error('corrupt');
      await histPut(key, {kind: data.kind, id: data.id, title: data.title, messages: data.messages, restoredAt: new Date().toISOString()});
      chatKeys.add(key);
      for(const m of data.messages || []) ids.add(m.id);
    }
  }
  // маленькие файлы d_... — в них лежит всё новое, что ещё не склеено в обычную копию
  for(const n of deltaNames){
    let d;
    try{ d = await decryptJSON(state.mk, await driveRead(byName.get(n)), n); }catch(e){ if(e instanceof DriveError) throw e; throw new Error('corrupt'); }
    for(const rec of d.msgs || []){ if(rec && rec.id){ ids.add(rec.id); if(rec.chat_key) chatKeys.add(rec.chat_key); } }
    for(const id of d.dels || []) ids.delete(id);
  }
  return {chats: chatKeys.size, messages: ids.size};'''

NO_BACKUP_LINE = r'''if(m === 'no-backup') return ({ru: 'В Drive нет резервной копии', uz: 'Drive\u02bbda zaxira nusxa yo\u02bbq', en: 'No backup found in Drive'})[document.documentElement.lang] || 'No backup found in Drive';
  '''

FIX_CSS = '''<style id="fix1">
/* Фото в чате: у пузыря чёткая ширина, чтобы картинка не сжималась в маленькое */
.msg.image-message{width:290px;max-width:76%;padding:3px;}
.msg.image-message:has(.media-pending){width:auto;}
.msg.image-message img{display:block;width:100%;height:auto;min-width:0;min-height:0;max-width:100%;max-height:360px;object-fit:cover;}
</style>
'''


def main():
    with open(P, 'rb') as f:
        raw = f.read().decode('utf-8')
    crlf = '\r\n' in raw
    s = raw.replace('\r\n', '\n')
    if 'mergeWithDrive' in s:
        print('Патч уже применён.')
        sys.exit(1)

    # --- резервная копия
    s = once(s, 'let running = null;\n', MERGE_FN + 'let running = null;\n', 'merge: функция')
    s = once(s, "    await connectDrive(!o.auto);\n",
             "    await connectDrive(!o.auto);\n    if(RELAY.on && !RELAY.restoredAt) await relayRestore();   // на устройстве без истории сначала восстановление\n",
             'backup: сначала восстановление')
    s = cut(s, 'let total = 0, uploaded = 0; const now = new Date().toISOString();', 'manifest.updated = now;',
            BACKUP_LOOP, 'backup: цикл по чатам')
    s = once(s, 'writeMeta({last: now, chats: items.length, msgs: total}); if(RELAY.on){',
             'writeMeta({last: now, chats: Object.keys(manifest.chats).length, msgs: total}); if(RELAY.on){', 'backup: счётчики')
    s = once(s, "  const spaces = await getJSON('/api/spaces/' + encodeURIComponent(userId));\n",
             "  let spaces = []; try{ spaces = await getJSON('/api/spaces/' + encodeURIComponent(userId)); }catch{}   // группы убраны\n",
             'backup: группы (http-404)')

    # --- проверка копии
    s = cut(s, "const mname = pre + 'manifest.enc'; if(!byName.has(mname)) throw new Error('no-backup');",
            '  return {chats, messages: msgs};', VERIFY_BODY, 'verify: тело', include_end=True)
    s = once(s, "if(m === 'bad-password') return t.wrongPw;", NO_BACKUP_LINE + "if(m === 'bad-password') return t.wrongPw;", 'verify: текст ошибки')

    # --- красное предупреждение о несохранённом
    s = once(s, """'<p class="section-note" id="bk-relay">'""",
             """'<p class="' + (RELAY.dirtyCount > 0 ? 'backup-err' : 'section-note') + '" id="bk-relay">'""", 'warn: несохранённое')

    # --- фото
    s = once(s, "img.src = m.audio_data; img.alt = m.text || 'photo'; img.loading = 'lazy';",
             "img.src = m.audio_data; img.alt = m.text || 'photo';\n"
             "  img.addEventListener('load', () => { if(convMessages.scrollHeight - convMessages.scrollTop - convMessages.clientHeight < 700) convMessages.scrollTop = convMessages.scrollHeight; });",
             'photo: загрузка')
    s = once(s, '<style id="no-groups">', FIX_CSS + '<style id="no-groups">', 'photo: стили')

    # --- лишние запросы к удалённым группам
    s = once(s, 'async function loadSpaces(){\n', 'async function loadSpaces(){\n  return;   // группы убраны из продукта\n', 'groups: loadSpaces')
    s = once(s, 'fetch(`${API_BASE}/api/spaces/search/${encodeURIComponent(query)}`)', 'Promise.resolve({ok: false})', 'groups: поиск')

    s = once(s, "const CLIENT_VERSION = 'v19-e2ee';", "const CLIENT_VERSION = 'v20-fix1';", 'версия страницы')

    if problems:
        print('НИЧЕГО НЕ ИЗМЕНЕНО. Не нашёл:')
        for x in problems:
            print(' -', x)
        sys.exit(1)
    if crlf:
        s = s.replace('\n', '\r\n')
    shutil.copyfile(P, P + '.bak')
    with open(P, 'wb') as f:
        f.write(s.encode('utf-8'))
    print('Готово. Теперь: git add . ; git commit -m "fix1" ; git push')


main()