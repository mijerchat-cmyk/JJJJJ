# Запуск (в папке проекта):  python patch_1.py
# Патч 1: меню на ПК, отправка не пропадает при смене чата, видео из скрепки с плеером.
# Всё или ничего. Копия: frontend/index.html.bak
import shutil, sys
problems = []

def once(s, old, new, name):
    n = s.count(old)
    if n != 1:
        problems.append('%s: найдено %d раз (нужно 1)' % (name, n))
        return s
    return s.replace(old, new, 1)

CSS = r'''<style id="patch1">
@media (min-width:761px){.conv-back{display:flex;}}
.msg.clip-message{padding:3px;border-radius:18px;max-width:min(300px,78%);overflow:hidden;}
.msg.clip-message video{display:block;width:100%;max-height:360px;border-radius:15px;background:#000;}
.msg.clip-message .msg-meta{padding:2px 8px 0;}
</style>
<style id="no-groups">'''

CLIP = r'''function ClipMessage(m){
  const bubble = document.createElement('div');
  bubble.className = 'msg ' + (m.out ? 'out' : 'in') + ' clip-message';
  const v = document.createElement('video');
  v.src = m.audio_data; v.controls = true; v.playsInline = true; v.preload = 'metadata';
  bubble.appendChild(v);
  return bubble;
}
function FileMessage(m){
  if(String(m.audio_data || '').startsWith('data:video/')) return ClipMessage(m);'''

SCRIPT = r'''<script id="patch1-js">
// Незаконченные отправки (фото, видео, голосовые) не пропадают при смене чата.
function trackPending(chatId, el){
  el.dataset.chat = chatId;
  el.remove = function(){ el.dataset.done = '1'; Element.prototype.remove.call(el); };
  (window.__pendingUploads = window.__pendingUploads || new Set()).add(el);
}
function pendingActive(){
  let n = 0;
  (window.__pendingUploads || new Set()).forEach(el => { if(el.dataset.done === '1') window.__pendingUploads.delete(el); else n++; });
  return n;
}
(function(){
  const orig = window.renderMessages;
  window.renderMessages = function(chat){
    orig(chat);
    (window.__pendingUploads || new Set()).forEach(el => {
      if(el.dataset.done !== '1' && el.dataset.chat === chat.id) convMessages.appendChild(el);
    });
    if(pendingActive()) convMessages.scrollTop = convMessages.scrollHeight;
  };
})();
window.addEventListener('beforeunload', e => { if(pendingActive()){ e.preventDefault(); e.returnValue = ''; } });

// Выход из чата на ПК: стрелка в шапке и клавиша Esc.
function closeActiveChat(){
  if(!activeChatId) return;
  if(typeof closeChatSearch === 'function') closeChatSearch();
  MsgUI.clearReply(); MsgUI.closeMenu();
  activeChatId = null;
  convActive.hidden = true; convEmpty.hidden = false;
  conversation.classList.remove('open');
  document.querySelector('.app-shell').classList.remove('chat-open');
  renderChatList();
}
convBack.addEventListener('click', () => { if(window.matchMedia('(min-width:761px)').matches) closeActiveChat(); });
document.addEventListener('keydown', e => {
  if(e.key !== 'Escape' || !activeChatId) return;
  if(document.activeElement && document.activeElement.id === 'conv-search-input') return;
  if(document.querySelector('.modal-backdrop:not([hidden]), .sp-backdrop, .msg-menu-backdrop, .msg-dialog-backdrop, .lightbox, #call-overlay:not([hidden])')) return;
  closeActiveChat();
});
</script>
</body>'''

def main():
    p = 'frontend/index.html'
    with open(p, 'rb') as f:
        raw = f.read().decode('utf-8')
    crlf = '\r\n' in raw
    s = raw.replace('\r\n', '\n')
    if 'id="patch1"' in s:
        print('Патч уже применён.'); sys.exit(1)

    s = once(s, ".settings-content{min-height:0;overflow:visible;}\n.app-shell.chat-open .app-nav{display:none;}\n",
             ".settings-content{min-height:0;overflow:visible;}\n", 'меню на ПК')
    s = once(s, '<input type="file" id="attach-photo-input" accept="image/*" hidden>',
             '<input type="file" id="attach-photo-input" accept="image/*,video/*" hidden>', 'выбор видео в скрепке')
    s = once(s, "confirmSend('photo', file)",
             "confirmSend(String(file.type).startsWith('video/') ? 'file' : 'photo', file)", 'видео как файл-плеер')
    s = once(s, 'function FileMessage(m){', CLIP, 'плеер видео')
    s = once(s, '<style id="no-groups">', CSS, 'стили')
    s = once(s, "convMessages.appendChild(pending); convMessages.scrollTop=convMessages.scrollHeight;",
             "convMessages.appendChild(pending); trackPending(chat.id, pending); convMessages.scrollTop=convMessages.scrollHeight;", 'отправка голосовых/кружков')
    s = once(s, "convMessages.appendChild(pending); convMessages.scrollTop = convMessages.scrollHeight;",
             "convMessages.appendChild(pending); trackPending(chat.id, pending); convMessages.scrollTop = convMessages.scrollHeight;", 'отправка фото/файлов')
    s = once(s, '</body>', SCRIPT, 'скрипт')

    if problems:
        print('НИЧЕГО НЕ ИЗМЕНЕНО. Не нашёл:')
        for x in problems: print(' -', x)
        sys.exit(1)
    if crlf: s = s.replace('\n', '\r\n')
    shutil.copyfile(p, p + '.bak')
    with open(p, 'wb') as f: f.write(s.encode('utf-8'))
    print('Готово. Теперь: git add . ; git commit -m "patch 1" ; git push')

main()