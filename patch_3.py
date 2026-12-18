# Запуск (в папке проекта):  python patch_3.py
# Патч 3: фото в чате как в Telegram (скруглённый пузырь, время и галочки внутри, без обрезки).
# Всё или ничего. Копия: frontend/index.html.bak
import shutil, sys
problems = []

def once(s, old, new, name):
    n = s.count(old)
    if n != 1:
        problems.append('%s: найдено %d раз (нужно 1)' % (name, n))
        return s
    return s.replace(old, new, 1)

CSS = r'''<style id="patch3">
.msg.image-message{padding:0;border:0;border-radius:18px;overflow:hidden;width:fit-content;max-width:min(320px,78%);line-height:0;position:relative;}
.msg.in.image-message{border-bottom-left-radius:5px;}
.msg.out.image-message{border-bottom-right-radius:5px;}
.msg.image-message img{display:block;width:auto;height:auto;max-width:100%;max-height:380px;min-width:140px;min-height:100px;object-fit:cover;border-radius:0;background:var(--bg-alt);cursor:pointer;}
.msg.image-message .msg-meta{position:absolute;right:8px;bottom:7px;margin:0;padding:2px 7px;border-radius:11px;background:rgba(0,0,0,.45);color:#fff;font-size:11px;line-height:1.3;}
.msg.image-message .msg-meta .ticks{background:transparent;padding:0 0 0 2px;}
.msg.image-message .msg-reactions{padding:5px 8px;line-height:1.3;}
.msg.image-message .msg-quote,.msg.image-message .msg-forwarded{margin:6px 8px 4px;line-height:1.3;}
.msg.image-message .media-pending{margin:0;}
</style>
<style id="no-groups">'''

SCRIPT = r'''<script id="patch3-js">
// Когда фото догрузилось и размер чата поменялся, не даём ленте «уехать» от низа.
convMessages.addEventListener('load', e => {
  if(e.target && e.target.tagName === 'IMG' && convMessages.scrollHeight - convMessages.scrollTop - convMessages.clientHeight < 700){
    convMessages.scrollTop = convMessages.scrollHeight;
  }
}, true);
</script>
</body>'''

def main():
    p = 'frontend/index.html'
    with open(p, 'rb') as f:
        raw = f.read().decode('utf-8')
    crlf = '\r\n' in raw
    s = raw.replace('\r\n', '\n')
    if 'id="patch3"' in s:
        print('Патч уже применён.'); sys.exit(1)
    s = once(s, '<style id="no-groups">', CSS, 'стили')
    s = once(s, '</body>', SCRIPT, 'скрипт')
    if problems:
        print('НИЧЕГО НЕ ИЗМЕНЕНО. Не нашёл:')
        for x in problems: print(' -', x)
        sys.exit(1)
    if crlf: s = s.replace('\n', '\r\n')
    shutil.copyfile(p, p + '.bak')
    with open(p, 'wb') as f: f.write(s.encode('utf-8'))
    print('Готово. Теперь: git add . ; git commit -m "patch 3" ; git push')

main()