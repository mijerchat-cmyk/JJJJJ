# Запуск (в папке проекта):  python patch_2.py
# Патч 2: профиль собеседника (Медиа / Голосовые / Файлы / Ссылки).
# Всё или ничего. Копия: frontend/index.html.bak
import shutil, sys
problems = []

def once(s, old, new, name):
    n = s.count(old)
    if n != 1:
        problems.append('%s: найдено %d раз (нужно 1)' % (name, n))
        return s
    return s.replace(old, new, 1)

def cut(s, start, end, new, name):
    if s.count(start) != 1:
        problems.append('%s: начало найдено %d раз (нужно 1)' % (name, s.count(start))); return s
    a = s.index(start)
    b = s.find(end, a + len(start))
    if b < 0 or s.count(end) != 1:
        problems.append('%s: конец найден %d раз (нужно 1)' % (name, s.count(end))); return s
    return s[:a] + new + s[b:]

CSS = r'''<style id="patch2">
.profile-media-item.pm-tile{position:relative;cursor:pointer;-webkit-touch-callout:none;user-select:none;}
.pm-date{position:absolute;left:5px;bottom:5px;font-size:10px;padding:1px 6px;border-radius:8px;background:rgba(0,0,0,.55);color:#fff;}
.pm-more{position:absolute;right:4px;top:4px;width:26px;height:26px;border-radius:50%;border:0;background:rgba(0,0,0,.5);color:#fff;cursor:pointer;}
.pm-play{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:34px;height:34px;border-radius:50%;background:rgba(0,0,0,.5);color:#fff;display:grid;place-items:center;pointer-events:none;}
.pf-row{padding:9px 10px;border-radius:12px;background:var(--surface-hi);border:1px solid var(--border-soft);margin-bottom:6px;cursor:pointer;user-select:none;-webkit-touch-callout:none;}
.pf-row .fcard-dl{border:0;background:rgba(255,255,255,.12);color:inherit;cursor:pointer;}
.pv-play{width:36px;height:36px;border-radius:50%;border:0;background:var(--accent);color:#fff;cursor:pointer;flex:0 0 auto;}
.pv-body{flex:1;min-width:0;display:flex;flex-direction:column;gap:5px;}
.pv-bar{width:100%;accent-color:var(--accent);}
.pv-meta{display:flex;justify-content:space-between;font-size:11px;color:var(--text-faint);}
.pv-more{border:0;background:transparent;color:var(--text-dim);font-size:18px;cursor:pointer;padding:4px 8px;}
.profile-voice-item{user-select:none;-webkit-touch-callout:none;}
.pl-text{display:flex;flex-direction:column;min-width:0;flex:1;}
.pl-date{font-size:11px;color:var(--text-faint);}
.lightbox video{max-width:100%;max-height:100%;}
</style>
<style id="no-groups">'''

JS = r'''const PROF_LONG_MS = 500;
let profAudio = null;
function profStopAudio(){ if(profAudio){ try{ profAudio.pause(); }catch{} profAudio = null; } }
{ const closeBtn = document.querySelector('[data-close-modal="profile-modal"]'); if(closeBtn) closeBtn.addEventListener('click', profStopAudio); }
function profDate(iso){ try{ return new Date(iso).toLocaleString(document.documentElement.lang || undefined, {day:'numeric', month:'short', hour:'2-digit', minute:'2-digit'}); }catch{ return ''; } }
function profName(m, kind){
  if(kind === 'file') return m.text || 'file';
  const mime = (/^data:([^;,]+)/.exec(String(m.audio_data || '')) || [])[1] || '';
  let ext = (mime.split('/')[1] || 'bin').split('+')[0];
  ext = ({jpeg:'jpg', quicktime:'mov', 'x-matroska':'mkv', mpeg:'mp3'})[ext] || ext;
  const d = new Date(m.created_at), p = n => String(n).padStart(2, '0');
  const stamp = isNaN(d) ? String(Date.now()) : d.getFullYear() + p(d.getMonth() + 1) + p(d.getDate()) + '_' + p(d.getHours()) + p(d.getMinutes()) + p(d.getSeconds());
  return kind + '_' + stamp + '.' + ext;
}
async function profSave(src, name){
  let url = null;
  try{
    const blob = await (await fetch(src)).blob();
    url = URL.createObjectURL(blob);
  }catch{ url = src; }
  const a = document.createElement('a'); a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => { if(url !== src) URL.revokeObjectURL(url); }, 15000);
}
function profSheet(contentEl, src, name){
  const back = document.createElement('div'); back.className = 'sp-backdrop';
  const card = document.createElement('div'); card.className = 'sp-card';
  if(contentEl){ contentEl.style.marginBottom = '4px'; card.appendChild(contentEl); }
  const actions = document.createElement('div'); actions.className = 'sp-actions';
  const close = document.createElement('button'); close.type = 'button'; close.textContent = 'Закрыть';
  const save = document.createElement('button'); save.type = 'button'; save.className = 'primary'; save.textContent = 'Сохранить';
  const shut = () => back.remove();
  close.addEventListener('click', shut);
  back.addEventListener('click', e => { if(e.target === back) shut(); });
  save.addEventListener('click', () => { shut(); profSave(src, name); });
  actions.append(close, save); card.appendChild(actions); back.appendChild(card); document.body.appendChild(back);
}
function profHold(el, fn){
  let t = null, fired = false, sx = 0, sy = 0;
  el.addEventListener('pointerdown', e => { fired = false; sx = e.clientX; sy = e.clientY; clearTimeout(t); t = setTimeout(() => { fired = true; if(navigator.vibrate) navigator.vibrate(15); fn(); }, PROF_LONG_MS); });
  el.addEventListener('pointermove', e => { if(Math.hypot(e.clientX - sx, e.clientY - sy) > 10) clearTimeout(t); });
  ['pointerup', 'pointercancel', 'pointerleave'].forEach(n => el.addEventListener(n, () => clearTimeout(t)));
  el.addEventListener('contextmenu', e => { e.preventDefault(); if(!fired){ fired = true; fn(); } });
  el.addEventListener('click', e => { if(fired){ e.stopImmediatePropagation(); e.preventDefault(); fired = false; } }, true);
}
function profVideoViewer(src, name){
  const box = document.createElement('div'); box.className = 'lightbox';
  const v = document.createElement('video'); v.src = src; v.controls = true; v.autoplay = true; v.playsInline = true;
  const close = document.createElement('button'); close.className = 'lb-close'; close.type = 'button'; close.textContent = '✕';
  const save = document.createElement('button'); save.className = 'lb-dl'; save.type = 'button'; save.textContent = '⬇';
  const shut = () => { try{ v.pause(); }catch{} box.remove(); document.removeEventListener('keydown', onKey); };
  const onKey = e => { if(e.key === 'Escape') shut(); };
  document.addEventListener('keydown', onKey);
  close.addEventListener('click', shut);
  save.addEventListener('click', () => profSave(src, name));
  box.addEventListener('click', e => { if(e.target === box) shut(); });
  box.append(v, save, close); document.body.appendChild(box);
}
function profDuration(src){
  return new Promise(res => {
    const a = new Audio(); a.preload = 'metadata'; let done = false;
    const fin = v => { if(!done){ done = true; res(v); } };
    a.addEventListener('loadedmetadata', () => {
      if(Number.isFinite(a.duration)) return fin(a.duration);
      a.currentTime = 1e101;
      a.addEventListener('timeupdate', () => { fin(Number.isFinite(a.duration) ? a.duration : 0); a.currentTime = 0; }, {once: true});
    });
    a.addEventListener('error', () => fin(0));
    setTimeout(() => fin(0), 4000);
    a.src = src;
  });
}
function profVoiceRow(m){
  const row = document.createElement('div'); row.className = 'profile-voice-item';
  const play = document.createElement('button'); play.type = 'button'; play.className = 'pv-play'; play.textContent = '▶';
  const body = document.createElement('div'); body.className = 'pv-body';
  const bar = document.createElement('input'); bar.type = 'range'; bar.min = '0'; bar.max = '1000'; bar.value = '0'; bar.className = 'pv-bar';
  const meta = document.createElement('div'); meta.className = 'pv-meta';
  const timeEl = document.createElement('span'); timeEl.textContent = '0:00';
  const dateEl = document.createElement('span'); dateEl.textContent = profDate(m.created_at);
  meta.append(timeEl, dateEl); body.append(bar, meta);
  const more = document.createElement('button'); more.type = 'button'; more.className = 'pv-more'; more.textContent = '⋮';
  row.append(play, body, more);
  const name = profName(m, 'voice');
  const sheet = () => profSheet(null, m.audio_data, name);
  let audio = null, dur = 0;
  profDuration(m.audio_data).then(d => { dur = d; if(!audio || audio.paused) timeEl.textContent = formatTime(dur); });
  const ensure = () => {
    if(audio) return audio;
    audio = new Audio(m.audio_data); audio.preload = 'metadata';
    audio.addEventListener('play', () => { play.textContent = '❚❚'; });
    audio.addEventListener('pause', () => { play.textContent = '▶'; });
    audio.addEventListener('ended', () => { play.textContent = '▶'; bar.value = '0'; timeEl.textContent = formatTime(dur); });
    audio.addEventListener('timeupdate', () => {
      const total = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : dur;
      if(total) bar.value = String(Math.round(audio.currentTime / total * 1000));
      timeEl.textContent = formatTime(audio.currentTime) + ' / ' + formatTime(total);
    });
    return audio;
  };
  play.addEventListener('click', async e => {
    e.stopPropagation();
    const a = ensure();
    if(a.paused){ if(profAudio && profAudio !== a) profAudio.pause(); profAudio = a; try{ await a.play(); }catch{} }
    else a.pause();
  });
  bar.addEventListener('input', () => { const a = ensure(); const total = Number.isFinite(a.duration) && a.duration > 0 ? a.duration : dur; if(total) a.currentTime = total * (Number(bar.value) / 1000); });
  more.addEventListener('click', e => { e.stopPropagation(); sheet(); });
  profHold(row, sheet);
  return row;
}
function renderProfileTab(tab){
  profStopAudio();
  const chat = openChats.get(profileModalUserId);
  const container = document.getElementById('profile-tab-content');
  container.innerHTML = '';
  if(!chat) return;
  const msgs = chat.messages || [];
  const isClip = m => m.type === 'file' && String(m.audio_data || '').startsWith('data:video/');
  const empty = text => { container.innerHTML = '<div class="profile-empty-tab">' + text + '</div>'; };
  if(tab === 'media'){
    const items = msgs.filter(m => m.audio_data && (m.type === 'image' || m.type === 'video' || isClip(m))).reverse();
    if(!items.length){ empty('Фото и видео в этом чате пока нет'); return; }
    const grid = document.createElement('div'); grid.className = 'profile-media-grid'; container.appendChild(grid);
    items.forEach(m => {
      const video = m.type === 'video' || isClip(m);
      const name = profName(m, video ? 'video' : 'photo');
      const cell = document.createElement('div'); cell.className = 'profile-media-item pm-tile';
      let el;
      if(video){ el = document.createElement('video'); el.src = m.audio_data; el.muted = true; el.playsInline = true; el.preload = 'metadata'; }
      else{ el = document.createElement('img'); el.src = m.audio_data; el.alt = 'photo'; el.loading = 'lazy'; }
      cell.appendChild(el);
      if(video){ const pl = document.createElement('span'); pl.className = 'pm-play'; pl.textContent = '▶'; cell.appendChild(pl); }
      const d = document.createElement('span'); d.className = 'pm-date'; d.textContent = profDate(m.created_at); cell.appendChild(d);
      const more = document.createElement('button'); more.type = 'button'; more.className = 'pm-more'; more.textContent = '⋮'; cell.appendChild(more);
      const sheet = () => profSheet(null, m.audio_data, name);
      more.addEventListener('click', e => { e.stopPropagation(); sheet(); });
      profHold(cell, sheet);
      cell.addEventListener('click', () => { if(video) profVideoViewer(m.audio_data, name); else openLightbox(m.audio_data, name); });
      grid.appendChild(cell);
    });
    return;
  }
  if(tab === 'voice'){
    const items = msgs.filter(m => m.type === 'voice' && m.audio_data).reverse();
    if(!items.length){ empty('Голосовых сообщений пока нет'); return; }
    items.forEach(m => container.appendChild(profVoiceRow(m)));
    return;
  }
  if(tab === 'files'){
    const items = msgs.filter(m => m.type === 'file' && m.audio_data && !isClip(m)).reverse();
    if(!items.length){ empty('Файлов в этом чате пока нет'); return; }
    items.forEach(m => {
      const name = profName(m, 'file');
      const sz = [formatFileSize(dataUrlByteSize(m.audio_data)), profDate(m.created_at)].filter(Boolean).join(' · ');
      const more = document.createElement('button'); more.type = 'button'; more.className = 'fcard-dl'; more.textContent = '⋮';
      const row = document.createElement('div'); row.className = 'pf-row';
      row.appendChild(fileCard(name, sz, more));
      const sheet = () => profSheet(fileCard(name, sz), m.audio_data, name);
      more.addEventListener('click', e => { e.stopPropagation(); sheet(); });
      profHold(row, sheet);
      row.addEventListener('click', sheet);
      container.appendChild(row);
    });
    return;
  }
  const links = [];
  msgs.forEach(m => {
    if(m.type && m.type !== 'text') return;
    (String(m.text || '').match(/https?:\/\/[^\s<>"']+/gi) || []).forEach(u => { if(!links.some(x => x.url === u)) links.push({url: u, at: m.created_at}); });
  });
  if(!links.length){ empty('Ссылок в этом чате пока нет'); return; }
  links.reverse().forEach(l => {
    const a = document.createElement('a'); a.className = 'profile-file-item'; a.href = l.url; a.target = '_blank'; a.rel = 'noopener noreferrer';
    const icon = document.createElement('span'); icon.textContent = '🔗';
    const box = document.createElement('span'); box.className = 'pl-text';
    const name = document.createElement('span'); name.className = 'file-name'; name.textContent = l.url;
    const date = document.createElement('span'); date.className = 'pl-date'; date.textContent = profDate(l.at);
    box.append(name, date); a.append(icon, box); container.appendChild(a);
  });
}

'''

def main():
    p = 'frontend/index.html'
    with open(p, 'rb') as f:
        raw = f.read().decode('utf-8')
    crlf = '\r\n' in raw
    s = raw.replace('\r\n', '\n')
    if 'id="patch2"' in s:
        print('Патч уже применён.'); sys.exit(1)
    s = cut(s, 'function renderProfileTab(tab){',
            "document.querySelectorAll('#profile-tabs .profile-tab').forEach(tab => tab.addEventListener(",
            JS, 'профиль: вкладки')
    s = once(s, '<style id="no-groups">', CSS, 'стили')
    if problems:
        print('НИЧЕГО НЕ ИЗМЕНЕНО. Не нашёл:')
        for x in problems: print(' -', x)
        sys.exit(1)
    if crlf: s = s.replace('\n', '\r\n')
    shutil.copyfile(p, p + '.bak')
    with open(p, 'wb') as f: f.write(s.encode('utf-8'))
    print('Готово. Теперь: git add . ; git commit -m "patch 2" ; git push')

main()