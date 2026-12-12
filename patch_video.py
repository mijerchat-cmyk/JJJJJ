# Запуск (в папке проекта):  python patch_video.py
# Отправка обычных видео до 50 МБ: кнопка «Видео» в скрепке, предпросмотр, плеер в чате, скачивание.
# Большие файлы пишутся в Drive отдельной загрузкой. Серверная часть не меняется:
# видео едет как «файл» с типом video/..., поэтому шифрование и сервер работают как раньше.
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


CLIP_BLOCK = r'''const VIDEO_MAX_BYTES = 50 * 1024 * 1024;
const VIDEO_MIMES = {mp4: 'video/mp4', m4v: 'video/mp4', mov: 'video/quicktime', webm: 'video/webm', mkv: 'video/x-matroska', '3gp': 'video/3gpp', avi: 'video/x-msvideo'};
function videoMime(file){
  const t = String(file.type || '');
  if(t.startsWith('video/')) return t;
  return VIDEO_MIMES[fileExt(file.name)] || null;
}

// Видео из сообщения превращаем в ссылку на файл в памяти только когда человек нажал «играть».
const clipUrls = new Map();
async function clipBlobUrl(m){
  if(clipUrls.has(m.id)) return clipUrls.get(m.id);
  const blob = await (await fetch(m.audio_data)).blob();
  const url = URL.createObjectURL(blob);
  clipUrls.set(m.id, url);
  return url;
}
function ClipMessage(m){
  const bubble = document.createElement('div');
  bubble.className = 'msg ' + (m.out ? 'out' : 'in') + ' clip-message';
  const card = document.createElement('div'); card.className = 'clip-card';
  const play = document.createElement('div'); play.className = 'clip-play'; play.textContent = '\u25B6';
  const info = document.createElement('div'); info.className = 'clip-info';
  info.textContent = (m.text || 'video') + ' \u00B7 ' + formatFileSize(dataUrlByteSize(m.audio_data));
  card.append(play, info);
  card.addEventListener('click', async () => {
    play.textContent = '\u2026';
    try{
      const v = document.createElement('video');
      v.className = 'clip-video'; v.controls = true; v.playsInline = true; v.src = await clipBlobUrl(m);
      card.replaceWith(v);
      v.play().catch(() => {});
    }catch{ play.textContent = '\u26A0'; }
  });
  const actions = document.createElement('div'); actions.className = 'clip-actions';
  const dl = document.createElement('button'); dl.type = 'button'; dl.className = 'clip-dl'; dl.textContent = '\u2B07 \u0421\u043A\u0430\u0447\u0430\u0442\u044C';
  dl.addEventListener('click', async () => {
    try{
      const a = document.createElement('a');
      a.href = await clipBlobUrl(m); a.download = m.text || 'video.mp4';
      document.body.appendChild(a); a.click(); a.remove();
    }catch{}
  });
  actions.appendChild(dl);
  bubble.append(card, actions);
  return bubble;
}

'''

DRIVE_BIG = r'''async function driveWrite(name, text, existingId){
  if(text.length > 4 * 1024 * 1024){
    try{ return await driveWriteBig(name, text, existingId); }
    catch(e){ if(e instanceof DriveError && String(e.message) === 'auth') throw e; /* иначе пробуем обычной загрузкой */ }
  }
  return driveWriteSmall(name, text, existingId);
}
// Большие файлы (видео): сначала открываем сессию загрузки, потом отправляем всё одним куском.
async function driveWriteBig(name, text, existingId){
  const meta = existingId ? {name} : {name, parents: ['appDataFolder']};
  const url = existingId ? 'https://www.googleapis.com/upload/drive/v3/files/' + encodeURIComponent(existingId) + '?uploadType=resumable&fields=id,name'
                         : 'https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id,name';
  const start = await driveFetch(url, {method: existingId ? 'PATCH' : 'POST', headers: {'Content-Type': 'application/json; charset=UTF-8', 'X-Upload-Content-Type': 'text/plain'}, body: JSON.stringify(meta)});
  const loc = start.headers.get('Location');
  if(!loc) throw new DriveError('no-upload-url');
  const res = await fetch(loc, {method: 'PUT', headers: {'Content-Type': 'text/plain'}, body: text});
  if(!res.ok) throw new DriveError('http-' + res.status);
  return res.json();
}
async function driveWriteSmall(name, text, existingId){
'''

FLUSH_LOOP = r'''for(let i = 0; i < dirty.length; ){
      const part = [], msgs = [], dels = []; let bytes = 0;
      while(i < dirty.length && part.length < DELTA_MAX_RECORDS && (bytes < 12e6 || !part.length)){
        const d = dirty[i++]; part.push(d);
        const r = d.t === 'msg' ? await rget('msgs', d.id) : null;
        if(r){ msgs.push(r); bytes += (r.audio_data ? r.audio_data.length : 0) + 500; } else dels.push(d.id);
      }'''

VIDEO_PREVIEW = r'''else if(kind === 'video'){
    url = URL.createObjectURL(file);
    const v = document.createElement('video'); v.className = 'sp-image'; v.src = url; v.controls = true; v.playsInline = true; v.preload = 'metadata';
    card.appendChild(v);
    card.appendChild(fileCard(file.name || 'video', formatFileSize(file.size)));
  }
  else{ card.appendChild(fileCard(file.name || 'file', formatFileSize(file.size))); }'''

VIDEO_SEND = r'''}else if(kind === 'video'){
    const vm = videoMime(file);
    if(!vm){ showAttachError('Выберите видео'); return; }
    if(file.size > VIDEO_MAX_BYTES){ showAttachError('Видео слишком большое (максимум 50 МБ)'); return; }
    blob = new Blob([file], {type: vm}); kind = 'file';   // на сервер видео едет как файл с типом video/...
  }else if(blob.size > FILE_MAX_BYTES){ showAttachError('Файл слишком большой (максимум 8 МБ)'); return; }'''

CSS = '''<style id="video-css">
.attach-menu button.at-tile{width:84px;}
.at-tile[data-attach="video"] .at-ico{background:color-mix(in srgb,var(--accent) 75%,#d9534f);}
.msg.clip-message{padding:4px;width:280px;max-width:80%;}
.clip-card{position:relative;aspect-ratio:16/10;border-radius:14px;background:#0b0d12;display:grid;place-items:center;cursor:pointer;overflow:hidden;}
.clip-play{width:56px;height:56px;border-radius:50%;background:rgba(255,255,255,.2);display:grid;place-items:center;font-size:22px;color:#fff;}
.clip-info{position:absolute;left:10px;right:10px;bottom:8px;font-size:11px;color:#fff;opacity:.85;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}
.clip-video{display:block;width:100%;max-height:420px;border-radius:14px;background:#000;}
.clip-actions{display:flex;justify-content:flex-end;padding:4px 4px 0;}
.clip-dl{border:0;background:transparent;color:inherit;font:inherit;font-size:12px;opacity:.8;cursor:pointer;}
</style>
'''


def main():
    with open(P, 'rb') as f:
        raw = f.read().decode('utf-8')
    crlf = '\r\n' in raw
    s = raw.replace('\r\n', '\n')
    if 'ClipMessage' in s:
        print('Патч уже применён.')
        sys.exit(1)

    # --- кнопка и выбор файла
    s = once(s, '<button type="button" class="at-tile" data-attach="file">',
             '<button type="button" class="at-tile" data-attach="video"><span class="at-ico">\U0001F3AC</span>Видео</button>\n            <button type="button" class="at-tile" data-attach="file">',
             'меню: кнопка Видео')
    s = once(s, '<input type="file" id="attach-file-input" hidden>',
             '<input type="file" id="attach-file-input" hidden>\n          <input type="file" id="attach-video-input" accept="video/*" hidden>', 'меню: выбор видео')
    s = once(s, "(option.dataset.attach === 'photo' ? attachPhotoInput : attachFileInput).click();",
             "({photo: attachPhotoInput, video: document.getElementById('attach-video-input')}[option.dataset.attach] || attachFileInput).click();",
             'меню: открыть нужный выбор')
    s = once(s, "attachFileInput.addEventListener('change', () => { const file = attachFileInput.files?.[0]; attachFileInput.value = ''; if(file) confirmSend('file', file); });",
             "attachFileInput.addEventListener('change', () => { const file = attachFileInput.files?.[0]; attachFileInput.value = ''; if(file) confirmSend('file', file); });\n"
             "document.getElementById('attach-video-input').addEventListener('change', event => { const file = event.target.files?.[0]; event.target.value = ''; if(file) confirmSend('video', file); });",
             'меню: после выбора видео')

    # --- окно подтверждения
    s = once(s, "title.textContent = kind === 'photo' ? 'Отправить фото?' : 'Отправить файл?';",
             "title.textContent = kind === 'photo' ? 'Отправить фото?' : (kind === 'video' ? 'Отправить видео?' : 'Отправить файл?');", 'подтверждение: заголовок')
    s = once(s, "  else{ card.appendChild(fileCard(file.name || 'file', formatFileSize(file.size))); }",
             '  ' + VIDEO_PREVIEW, 'подтверждение: предпросмотр')

    # --- отправка и проверка размера
    s = once(s, "}else if(blob.size > FILE_MAX_BYTES){ showAttachError('Файл слишком большой (максимум 8 МБ)'); return; }",
             VIDEO_SEND, 'отправка: проверка видео')

    # --- плеер в чате
    s = once(s, 'function FileMessage(m){\n',
             CLIP_BLOCK + "function FileMessage(m){\n  if(/^data:video\\//i.test(m.audio_data || '')) return ClipMessage(m);\n", 'чат: плеер видео')

    # --- большие файлы в Drive
    s = once(s, 'async function driveWrite(name, text, existingId){\n', DRIVE_BIG, 'Drive: большие файлы')
    s = once(s, """    for(let i = 0; i < dirty.length; i += DELTA_MAX_RECORDS){
      const part = dirty.slice(i, i + DELTA_MAX_RECORDS), msgs = [], dels = [];
      for(const d of part){ const r = d.t === 'msg' ? await rget('msgs', d.id) : null; if(r) msgs.push(r); else dels.push(d.id); }""",
             '    ' + FLUSH_LOOP, 'Drive: видео в отдельный файл')

    # --- стили и версия
    s = once(s, '<style id="no-groups">', CSS + '<style id="no-groups">', 'стили')
    if "const CLIENT_VERSION = 'v20-fix1';" in s:
        s = s.replace("const CLIENT_VERSION = 'v20-fix1';", "const CLIENT_VERSION = 'v21-video';", 1)
    else:
        s = once(s, "const CLIENT_VERSION = 'v19-e2ee';", "const CLIENT_VERSION = 'v21-video';", 'версия страницы')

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
    print('Готово. Теперь: git add . ; git commit -m "video" ; git push')


main()