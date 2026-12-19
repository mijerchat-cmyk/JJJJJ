# Запуск (в папке проекта):  python patch_4.py
# Патч 4: редактор фото перед отправкой (поворот, обрезка, рисование, текст, смайлики, качество).
# Всё или ничего. Копия: frontend/index.html.bak
import shutil, sys
problems = []

def once(s, old, new, name):
    n = s.count(old)
    if n != 1:
        problems.append('%s: найдено %d раз (нужно 1)' % (name, n))
        return s
    return s.replace(old, new, 1)

CSS = r'''<style id="patch4">
.pe-root{position:fixed;inset:0;z-index:100;background:#0b0c10;color:#fff;display:flex;flex-direction:column;height:100dvh;user-select:none;-webkit-user-select:none;}
.pe-head{display:flex;align-items:center;gap:8px;padding:calc(10px + env(safe-area-inset-top)) 12px 10px;}
.pe-head .pe-sp{flex:1;}
.pe-btn{border:0;background:rgba(255,255,255,.12);color:#fff;border-radius:12px;padding:9px 14px;font-size:15px;cursor:pointer;}
.pe-btn:disabled{opacity:.5;}
.pe-btn.primary{background:var(--accent,#3a78d8);font-weight:600;}
.pe-stage{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;overflow:hidden;}
.pe-canvas{display:block;touch-action:none;background:#111;}
.pe-opts{padding:10px 12px;min-height:64px;max-height:170px;overflow-y:auto;display:flex;flex-direction:column;gap:8px;touch-action:pan-y;}
.pe-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
.pe-color{width:28px;height:28px;border-radius:50%;border:2px solid rgba(255,255,255,.35);cursor:pointer;padding:0;}
.pe-color.on{border-color:#fff;box-shadow:0 0 0 2px var(--accent,#3a78d8);}
.pe-tools{display:flex;padding:6px 6px calc(8px + env(safe-area-inset-bottom));border-top:1px solid rgba(255,255,255,.1);}
.pe-tool{flex:1;border:0;background:transparent;color:rgba(255,255,255,.7);display:flex;flex-direction:column;align-items:center;gap:2px;padding:6px 0;font-size:10px;cursor:pointer;border-radius:10px;}
.pe-tool .ic{font-size:20px;line-height:1.1;}
.pe-tool.on{color:#fff;background:rgba(255,255,255,.14);}
.pe-emojis{display:flex;flex-wrap:wrap;gap:4px;}
.pe-emojis button{border:0;background:transparent;font-size:26px;cursor:pointer;padding:2px 4px;border-radius:8px;}
.pe-input{flex:1;min-width:120px;padding:9px 12px;border-radius:10px;border:1px solid rgba(255,255,255,.25);background:rgba(255,255,255,.08);color:#fff;font-size:15px;}
.pe-range{flex:1;min-width:120px;accent-color:var(--accent,#3a78d8);}
.pe-note{font-size:12px;color:rgba(255,255,255,.65);}
</style>
<style id="no-groups">'''

JS = r'''<script id="patch4-js">
(function(){
  const COLORS = ['#ffffff', '#000000', '#ff3b30', '#ff9500', '#ffcc00', '#34c759', '#007aff', '#af52de'];
  const EMOJIS = ['😀', '😂', '🤣', '😍', '😎', '😮', '😢', '😡', '🤔', '🙏', '👍', '👎', '👏', '❤️', '🔥', '🎉', '💯', '✨', '⭐', '🌹', '🎁', '🍕', '☀️', '🌈', '💀', '🥳'];
  const QUALITY = {low: {label: 'Низкое', max: 960, q: 0.6}, mid: {label: 'Среднее', max: 1600, q: 0.8}, high: {label: 'Высокое', max: 2560, q: 0.92}};
  const MAX_BASE = 3000;
  const EMOJI_FONT = '"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif';
  const TEXT_K = 400, EMOJI_K = 250, BRUSH_K = 1500;
  const TOOLS = [['rotate', '↻', 'Поворот'], ['crop', '✂', 'Обрезка'], ['draw', '✎', 'Рисунок'], ['text', 'T', 'Текст'], ['emoji', '😊', 'Смайлы'], ['quality', '⚙', 'Качество']];

  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const isDark = hex => { const n = parseInt(hex.slice(1), 16); const r = (n >> 16) & 255, g = (n >> 8) & 255, b = n & 255; return 0.299 * r + 0.587 * g + 0.114 * b < 90; };
  const mctx = document.createElement('canvas').getContext('2d');
  function el(tag, cls, text){ const n = document.createElement(tag); if(cls) n.className = cls; if(text != null) n.textContent = text; return n; }

  function loadImage(file){
    return new Promise((resolve, reject) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = () => { URL.revokeObjectURL(url); reject(new Error('load')); };
      img.src = url;
    });
  }

  function drawItems(ctx, list){
    for(const it of list){
      if(it.type === 'stroke'){
        const p = it.pts;
        ctx.strokeStyle = it.color; ctx.lineWidth = it.size; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        ctx.beginPath(); ctx.moveTo(p[0][0], p[0][1]);
        if(p.length === 1) ctx.lineTo(p[0][0] + 0.01, p[0][1]);
        for(let i = 1; i < p.length - 1; i++){
          const mx = (p[i][0] + p[i + 1][0]) / 2, my = (p[i][1] + p[i + 1][1]) / 2;
          ctx.quadraticCurveTo(p[i][0], p[i][1], mx, my);
        }
        if(p.length > 1) ctx.lineTo(p[p.length - 1][0], p[p.length - 1][1]);
        ctx.stroke();
      }else if(it.type === 'text'){
        ctx.font = 'bold ' + it.size + 'px sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.lineJoin = 'round'; ctx.lineWidth = Math.max(2, it.size / 7);
        ctx.strokeStyle = isDark(it.color) ? 'rgba(255,255,255,.85)' : 'rgba(0,0,0,.65)';
        ctx.strokeText(it.text, it.x, it.y);
        ctx.fillStyle = it.color; ctx.fillText(it.text, it.x, it.y);
      }else if(it.type === 'emoji'){
        ctx.font = it.size + 'px ' + EMOJI_FONT; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillStyle = '#000'; ctx.fillText(it.ch, it.x, it.y);
      }
    }
  }
  function bounds(it){
    if(it.type === 'text'){
      mctx.font = 'bold ' + it.size + 'px sans-serif';
      const w = mctx.measureText(it.text).width;
      return {x: it.x - w / 2, y: it.y - it.size * 0.6, w, h: it.size * 1.2};
    }
    return {x: it.x - it.size * 0.6, y: it.y - it.size * 0.6, w: it.size * 1.2, h: it.size * 1.2};
  }

  window.openPhotoEditor = async function(file, onDone){
    let img;
    try{ img = await loadImage(file); }
    catch{ alert('Не удалось открыть это фото для редактирования'); return; }

    const sc = Math.min(1, MAX_BASE / Math.max(img.naturalWidth, img.naturalHeight));
    let base = document.createElement('canvas');
    base.width = Math.max(1, Math.round(img.naturalWidth * sc));
    base.height = Math.max(1, Math.round(img.naturalHeight * sc));
    base.getContext('2d').drawImage(img, 0, 0, base.width, base.height);

    let items = [], selected = null, mode = 'draw', crop = null, quality = 'mid', color = '#ff3b30', drag = null, estTok = 0;
    const vals = {brush: 10, text: 25, emoji: 25};

    // ---------- разметка
    const root = el('div', 'pe-root');
    const head = el('div', 'pe-head');
    const cancelBtn = el('button', 'pe-btn', '✕'); cancelBtn.type = 'button';
    const undoBtn = el('button', 'pe-btn', '↶'); undoBtn.type = 'button';
    const doneBtn = el('button', 'pe-btn primary', 'Готово'); doneBtn.type = 'button';
    head.append(cancelBtn, undoBtn, el('span', 'pe-sp'), doneBtn);
    const stage = el('div', 'pe-stage');
    const view = el('canvas', 'pe-canvas');
    stage.appendChild(view);
    const opts = el('div', 'pe-opts');
    const tools = el('div', 'pe-tools');
    const toolBtns = {};
    TOOLS.forEach(([id, ic, label]) => {
      const b = el('button', 'pe-tool'); b.type = 'button';
      b.append(el('span', 'ic', ic), el('span', '', label));
      b.addEventListener('click', () => { if(id === 'rotate') rotate(); else setMode(id); });
      toolBtns[id] = b; tools.appendChild(b);
    });
    root.append(head, stage, opts, tools);
    document.body.appendChild(root);

    // ---------- вспомогательное
    function px(){ return view.width / (view.getBoundingClientRect().width || view.width); }
    function toBase(e){
      const r = view.getBoundingClientRect();
      return [(e.clientX - r.left) * view.width / (r.width || 1), (e.clientY - r.top) * view.height / (r.height || 1)];
    }
    function fit(){
      const w = stage.clientWidth - 16, h = stage.clientHeight - 16;
      if(w <= 0 || h <= 0) return;
      const s = Math.min(w / base.width, h / base.height);
      view.style.width = Math.floor(base.width * s) + 'px';
      view.style.height = Math.floor(base.height * s) + 'px';
    }
    function bake(){ drawItems(base.getContext('2d'), items); items = []; selected = null; }

    function drawSelection(ctx, it){
      const b = bounds(it), k = px(), pad = 6 * k;
      ctx.save(); ctx.strokeStyle = '#fff'; ctx.lineWidth = 2 * k; ctx.setLineDash([8 * k, 6 * k]);
      ctx.strokeRect(b.x - pad, b.y - pad, b.w + pad * 2, b.h + pad * 2); ctx.restore();
    }
    function drawCrop(ctx){
      const c = crop, W = base.width, H = base.height, k = px();
      ctx.fillStyle = 'rgba(0,0,0,.55)';
      ctx.fillRect(0, 0, W, c.y); ctx.fillRect(0, c.y + c.h, W, H - c.y - c.h);
      ctx.fillRect(0, c.y, c.x, c.h); ctx.fillRect(c.x + c.w, c.y, W - c.x - c.w, c.h);
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 2 * k; ctx.strokeRect(c.x, c.y, c.w, c.h);
      ctx.strokeStyle = 'rgba(255,255,255,.45)'; ctx.lineWidth = k;
      for(let i = 1; i < 3; i++){
        ctx.beginPath(); ctx.moveTo(c.x + c.w * i / 3, c.y); ctx.lineTo(c.x + c.w * i / 3, c.y + c.h); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(c.x, c.y + c.h * i / 3); ctx.lineTo(c.x + c.w, c.y + c.h * i / 3); ctx.stroke();
      }
      ctx.fillStyle = '#fff';
      const s = 16 * k;
      [[c.x, c.y], [c.x + c.w, c.y], [c.x, c.y + c.h], [c.x + c.w, c.y + c.h]].forEach(p => ctx.fillRect(p[0] - s / 2, p[1] - s / 2, s, s));
      const m = 10 * k;
      [[c.x + c.w / 2, c.y], [c.x + c.w / 2, c.y + c.h], [c.x, c.y + c.h / 2], [c.x + c.w, c.y + c.h / 2]].forEach(p => ctx.fillRect(p[0] - m / 2, p[1] - m / 2, m, m));
    }
    function render(){
      if(view.width !== base.width || view.height !== base.height){ view.width = base.width; view.height = base.height; fit(); }
      const ctx = view.getContext('2d');
      ctx.clearRect(0, 0, view.width, view.height);
      ctx.drawImage(base, 0, 0);
      drawItems(ctx, items);
      if((mode === 'text' || mode === 'emoji') && selected) drawSelection(ctx, selected);
      if(mode === 'crop' && crop) drawCrop(ctx);
    }

    // ---------- действия
    function rotate(){
      bake();
      const n = document.createElement('canvas'); n.width = base.height; n.height = base.width;
      const ctx = n.getContext('2d'); ctx.translate(base.height, 0); ctx.rotate(Math.PI / 2); ctx.drawImage(base, 0, 0);
      base = n;
      if(mode === 'crop') crop = {x: 0, y: 0, w: base.width, h: base.height};
      render();
    }
    function applyCrop(){
      const c = crop;
      if(!c || (c.w >= base.width - 1 && c.h >= base.height - 1 && c.x <= 1 && c.y <= 1)){ setMode('draw'); return; }
      bake();
      const w = Math.max(1, Math.round(c.w)), h = Math.max(1, Math.round(c.h));
      const n = document.createElement('canvas'); n.width = w; n.height = h;
      n.getContext('2d').drawImage(base, Math.round(c.x), Math.round(c.y), w, h, 0, 0, w, h);
      base = n; crop = null; setMode('draw');
    }
    function undo(){
      if(!items.length) return;
      const it = items.pop(); if(selected === it) selected = null;
      render(); buildOptions();
    }
    function addText(){
      const it = {type: 'text', text: 'Текст', color, size: vals.text * base.width / TEXT_K, x: base.width / 2, y: base.height / 2};
      items.push(it); selected = it; render(); buildOptions();
      const inp = opts.querySelector('.pe-input'); if(inp){ inp.focus(); inp.select(); }
    }
    function addEmoji(ch){
      const it = {type: 'emoji', ch, size: vals.emoji * base.width / EMOJI_K, x: base.width / 2, y: base.height / 2};
      items.push(it); selected = it; render(); buildOptions();
    }
    function flatten(maxDim){
      const s = Math.min(1, maxDim / Math.max(base.width, base.height));
      const c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(base.width * s)); c.height = Math.max(1, Math.round(base.height * s));
      const ctx = c.getContext('2d');
      ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
      ctx.drawImage(base, 0, 0, c.width, c.height);
      ctx.save(); ctx.scale(c.width / base.width, c.height / base.height); drawItems(ctx, items); ctx.restore();
      return c;
    }
    const toBlob = (c, q) => new Promise(res => c.toBlob(res, 'image/jpeg', q));

    // ---------- панель настроек
    function colorRow(){
      const row = el('div', 'pe-row');
      COLORS.forEach(c => {
        const b = el('button', 'pe-color' + (c === color ? ' on' : '')); b.type = 'button'; b.style.background = c;
        b.addEventListener('click', () => {
          color = c;
          if(selected && selected.type === 'text'){ selected.color = c; render(); }
          row.querySelectorAll('.pe-color').forEach(x => x.classList.toggle('on', x === b));
        });
        row.appendChild(b);
      });
      return row;
    }
    function sizeRow(key){
      const row = el('div', 'pe-row');
      const lim = {brush: [3, 50], text: [8, 100], emoji: [8, 100]}[key];
      const K = {brush: BRUSH_K, text: TEXT_K, emoji: EMOJI_K}[key];
      let v = vals[key];
      if(selected && selected.type === key) v = clamp(Math.round(selected.size * K / base.width), lim[0], lim[1]);
      const r = el('input', 'pe-range'); r.type = 'range'; r.min = String(lim[0]); r.max = String(lim[1]); r.value = String(v);
      r.addEventListener('input', () => {
        const nv = Number(r.value); vals[key] = nv;
        if(selected && selected.type === key){ selected.size = nv * base.width / K; render(); }
      });
      row.append(el('span', 'pe-note', 'Размер'), r);
      if(key !== 'brush'){
        const del = el('button', 'pe-btn', '🗑'); del.type = 'button';
        del.addEventListener('click', () => { if(selected){ items.splice(items.indexOf(selected), 1); selected = null; render(); buildOptions(); } });
        row.appendChild(del);
      }
      return row;
    }
    function textRow(){
      const row = el('div', 'pe-row');
      const inp = el('input', 'pe-input'); inp.type = 'text'; inp.maxLength = 60; inp.placeholder = 'Выбери надпись или добавь новую';
      const has = selected && selected.type === 'text';
      inp.disabled = !has; if(has) inp.value = selected.text;
      inp.addEventListener('input', () => { if(selected && selected.type === 'text'){ selected.text = inp.value || ' '; render(); } });
      const add = el('button', 'pe-btn', '＋ Надпись'); add.type = 'button';
      add.addEventListener('click', addText);
      row.append(inp, add);
      return row;
    }
    function emojiGrid(){
      const g = el('div', 'pe-emojis');
      EMOJIS.forEach(ch => { const b = el('button', '', ch); b.type = 'button'; b.addEventListener('click', () => addEmoji(ch)); g.appendChild(b); });
      return g;
    }
    async function estimate(info){
      const tok = ++estTok; info.textContent = '…';
      const Q = QUALITY[quality];
      const blob = await toBlob(flatten(Q.max), Q.q);
      if(tok === estTok && info.isConnected && blob) info.textContent = '≈ ' + formatFileSize(blob.size);
    }
    function buildOptions(){
      opts.innerHTML = '';
      if(mode === 'draw'){ opts.append(colorRow(), sizeRow('brush')); }
      else if(mode === 'text'){ opts.append(textRow(), colorRow(), sizeRow('text')); }
      else if(mode === 'emoji'){ opts.append(emojiGrid(), sizeRow('emoji')); }
      else if(mode === 'crop'){
        const row = el('div', 'pe-row');
        const apply = el('button', 'pe-btn primary', 'Применить обрезку'); apply.type = 'button'; apply.addEventListener('click', applyCrop);
        const reset = el('button', 'pe-btn', 'Сбросить'); reset.type = 'button';
        reset.addEventListener('click', () => { crop = {x: 0, y: 0, w: base.width, h: base.height}; render(); });
        row.append(apply, reset, el('span', 'pe-note', 'Тяни за углы и стороны рамки'));
        opts.appendChild(row);
      }else if(mode === 'quality'){
        const row = el('div', 'pe-row');
        const info = el('span', 'pe-note', '');
        Object.keys(QUALITY).forEach(k => {
          const b = el('button', 'pe-btn' + (k === quality ? ' primary' : ''), QUALITY[k].label); b.type = 'button';
          b.addEventListener('click', () => { quality = k; row.querySelectorAll('.pe-btn').forEach(x => x.classList.toggle('primary', x === b)); estimate(info); });
          row.appendChild(b);
        });
        row.appendChild(info); opts.appendChild(row);
        estimate(info);
      }
    }
    function setMode(m){
      mode = m; selected = null;
      crop = m === 'crop' ? {x: 0, y: 0, w: base.width, h: base.height} : null;
      Object.keys(toolBtns).forEach(id => toolBtns[id].classList.toggle('on', id === m));
      buildOptions(); render();
    }

    // ---------- касания
    function hitItem(pt){
      const pad = 10 * px();
      for(let i = items.length - 1; i >= 0; i--){
        const it = items[i]; if(it.type !== mode) continue;
        const b = bounds(it);
        if(pt[0] >= b.x - pad && pt[0] <= b.x + b.w + pad && pt[1] >= b.y - pad && pt[1] <= b.y + b.h + pad) return it;
      }
      return null;
    }
    function cropSide(pt){
      const t = 28 * px(), c = crop;
      const L = Math.abs(pt[0] - c.x) < t, R = Math.abs(pt[0] - (c.x + c.w)) < t;
      const T = Math.abs(pt[1] - c.y) < t, B = Math.abs(pt[1] - (c.y + c.h)) < t;
      const inX = pt[0] > c.x - t && pt[0] < c.x + c.w + t, inY = pt[1] > c.y - t && pt[1] < c.y + c.h + t;
      let side = '';
      if(T && inX) side += 't'; else if(B && inX) side += 'b';
      if(L && inY) side += 'l'; else if(R && inY) side += 'r';
      return side || 'move';
    }
    function cropMove(pt){
      const d = drag, o = d.orig, W = base.width, H = base.height;
      const dx = pt[0] - d.start[0], dy = pt[1] - d.start[1];
      if(d.side === 'move'){
        crop = {x: clamp(o.x + dx, 0, W - o.w), y: clamp(o.y + dy, 0, H - o.h), w: o.w, h: o.h};
        return;
      }
      const min = Math.min(60 * px(), Math.min(W, H) / 2);
      let x1 = o.x, y1 = o.y, x2 = o.x + o.w, y2 = o.y + o.h;
      if(d.side.includes('l')) x1 = clamp(o.x + dx, 0, x2 - min);
      if(d.side.includes('r')) x2 = clamp(o.x + o.w + dx, x1 + min, W);
      if(d.side.includes('t')) y1 = clamp(o.y + dy, 0, y2 - min);
      if(d.side.includes('b')) y2 = clamp(o.y + o.h + dy, y1 + min, H);
      crop = {x: x1, y: y1, w: x2 - x1, h: y2 - y1};
    }
    view.addEventListener('contextmenu', e => e.preventDefault());
    view.addEventListener('pointerdown', e => {
      e.preventDefault();
      try{ view.setPointerCapture(e.pointerId); }catch{}
      const pt = toBase(e);
      if(mode === 'draw'){
        const it = {type: 'stroke', color, size: Math.max(2, vals.brush * base.width / BRUSH_K), pts: [pt]};
        items.push(it); drag = {kind: 'stroke', it};
        drawItems(view.getContext('2d'), [it]);
      }else if(mode === 'text' || mode === 'emoji'){
        const hit = hitItem(pt);
        selected = hit;
        if(hit) drag = {kind: 'move', it: hit, dx: pt[0] - hit.x, dy: pt[1] - hit.y};
        render(); buildOptions();
      }else if(mode === 'crop' && crop){
        drag = {kind: 'crop', side: cropSide(pt), start: pt, orig: Object.assign({}, crop)};
      }
    });
    view.addEventListener('pointermove', e => {
      if(!drag) return;
      const pt = toBase(e);
      if(drag.kind === 'stroke'){
        const pts = drag.it.pts, last = pts[pts.length - 1];
        pts.push(pt);
        const ctx = view.getContext('2d');
        ctx.strokeStyle = drag.it.color; ctx.lineWidth = drag.it.size; ctx.lineCap = 'round'; ctx.lineJoin = 'round';
        ctx.beginPath(); ctx.moveTo(last[0], last[1]); ctx.lineTo(pt[0], pt[1]); ctx.stroke();
      }else if(drag.kind === 'move'){
        drag.it.x = pt[0] - drag.dx; drag.it.y = pt[1] - drag.dy; render();
      }else if(drag.kind === 'crop'){
        cropMove(pt); render();
      }
    });
    ['pointerup', 'pointercancel'].forEach(n => view.addEventListener(n, () => {
      const was = drag; drag = null;
      if(was && was.kind === 'stroke') render();
    }));

    // ---------- закрытие и результат
    const onResize = () => { fit(); render(); };
    const onKey = e => { if(e.key === 'Escape') close(); };
    function close(){ window.removeEventListener('resize', onResize); document.removeEventListener('keydown', onKey); root.remove(); }
    window.addEventListener('resize', onResize);
    document.addEventListener('keydown', onKey);
    cancelBtn.addEventListener('click', close);
    undoBtn.addEventListener('click', undo);
    doneBtn.addEventListener('click', async () => {
      doneBtn.disabled = true;
      const Q = QUALITY[quality];
      let blob = null;
      try{ blob = await toBlob(flatten(Q.max), Q.q); }catch{}
      if(!blob){ alert('Не удалось сохранить фото'); doneBtn.disabled = false; return; }
      const name = (file.name || 'photo').replace(/\.[^.]+$/, '') + '.jpg';
      close();
      onDone(new File([blob], name, {type: 'image/jpeg'}));
    });

    setMode('draw');
    requestAnimationFrame(() => { fit(); render(); });
  };
})();
</script>
</body>'''

OLD_TAIL = "actions.append(cancel, ok); card.appendChild(actions); back.appendChild(card); document.body.appendChild(back);"
NEW_TAIL = r'''const canEdit = kind === 'photo' && String(file.type).startsWith('image/') && file.type !== 'image/gif' && file.type !== 'image/svg+xml';
  if(canEdit){
    const edit = document.createElement('button'); edit.type = 'button'; edit.textContent = '✎ Изменить';
    edit.addEventListener('click', () => openPhotoEditor(file, nf => {
      file = nf; if(url) URL.revokeObjectURL(url); url = URL.createObjectURL(nf);
      const im = card.querySelector('.sp-image'); if(im) im.src = url;
    }));
    actions.append(cancel, edit, ok);
  }else{ actions.append(cancel, ok); }
  card.appendChild(actions); back.appendChild(card); document.body.appendChild(back);'''

def main():
    p = 'frontend/index.html'
    with open(p, 'rb') as f:
        raw = f.read().decode('utf-8')
    crlf = '\r\n' in raw
    s = raw.replace('\r\n', '\n')
    if 'id="patch4"' in s:
        print('Патч уже применён.'); sys.exit(1)
    s = once(s, OLD_TAIL, NEW_TAIL, 'окно отправки фото')
    s = once(s, '<style id="no-groups">', CSS, 'стили')
    s = once(s, '</body>', JS, 'редактор')
    if problems:
        print('НИЧЕГО НЕ ИЗМЕНЕНО. Не нашёл:')
        for x in problems: print(' -', x)
        sys.exit(1)
    if crlf: s = s.replace('\n', '\r\n')
    shutil.copyfile(p, p + '.bak')
    with open(p, 'wb') as f: f.write(s.encode('utf-8'))
    print('Готово. Теперь: git add . ; git commit -m "patch 4" ; git push')

main()