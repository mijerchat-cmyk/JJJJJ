# Запуск (в папке проекта):  python patch_client.py
# Сквозное шифрование личных чатов в странице + скрытие групп. Нужен уже применённый patch_server.py.
# Всё или ничего. Копия: frontend/index.html.bak
import shutil, sys
problems = []


def once(s, old, new, name):
    n = s.count(old)
    if n != 1:
        problems.append('%s: найдено %d раз (нужно 1)' % (name, n))
        return s
    return s.replace(old, new, 1)


def times(s, old, new, count, name):
    n = s.count(old)
    if n != count:
        problems.append('%s: найдено %d раз (нужно %d)' % (name, n, count))
        return s
    return s.replace(old, new)


def cut(s, start, end, name, replacement='', include_end=False):
    """Вырезает кусок от start (включительно) до end (end остаётся, если include_end=False)."""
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
    return s[:a] + replacement + s[b:]


# =====================================================================================
# Сквозное шифрование: код, который кладём в скрипт резервной копии
# =====================================================================================
E2E_BLOCK = '// ================= СКВОЗНОЕ ШИФРОВАНИЕ ЛИЧНЫХ ЧАТОВ =================\n// Сообщение «запирается» на устройстве отправителя и открывается только на устройстве получателя.\n// У каждого человека своя пара ключей: один для шифрования, второй для подписи. Закрытые ключи на\n// сервере лежат только в запертом виде: замок — главный ключ резервной копии, которого у сервера нет.\n// Серверу достаются лишь «коробки» и открытые ключи. Подпись отправителя нужна для жалоб: так жалобщик\n// не может выдумать слова, которых человек не писал.\nconst E2E = {cfg: {on: false, since: \'\'}, ready: false, uid: null, id: null, self: null, error: \'\', peers: new Map(), pairs: new Map(), booting: null};\nconst E2E_ENC = {name: \'ECDH\', namedCurve: \'P-256\'};\nconst E2E_SIG = {name: \'ECDSA\', namedCurve: \'P-256\'};\nconst E2E_TXT = {\n  ru: {notready: \'Шифрование ещё не готово. Включите резервную копию (Настройки → Резервная копия) и повторите.\',\n       nokeys: \'У собеседника ещё не включено шифрование. Попросите его открыть приложение и включить резервную копию.\',\n       peerfail: \'Не удалось получить ключ собеседника. Проверьте интернет и повторите.\',\n       lost: \'🔒 Не удалось расшифровать сообщение\', status: \'Шифрование\', on: \'включено\', off: \'не готово\',\n       reset: \'Сбросить шифрование\', resetAsk: \'Сбросить ключи шифрования? Старые сообщения на этом аккаунте открыть будет нельзя. Продолжить?\',\n       blob: \'Ключ шифрования закрыт другим паролем. Если вы заново создавали резервную копию, нажмите «Сбросить шифрование».\'},\n  uz: {notready: \'Shifrlash hali tayyor emas. Zaxira nusxani yoqing (Sozlamalar → Zaxira nusxa) va qayta urinib ko‘ring.\',\n       nokeys: \'Suhbatdoshda shifrlash hali yoqilmagan. Undan ilovani ochib, zaxira nusxani yoqishni so‘rang.\',\n       peerfail: \'Suhbatdosh kaliti olinmadi. Internetni tekshirib, qayta urinib ko‘ring.\',\n       lost: \'🔒 Xabarni ochib bo‘lmadi\', status: \'Shifrlash\', on: \'yoqilgan\', off: \'tayyor emas\',\n       reset: \'Shifrlashni tiklash\', resetAsk: \'Shifrlash kalitlari tiklansinmi? Bu hisobdagi eski xabarlarni ochib bo‘lmaydi. Davom etasizmi?\',\n       blob: \'Shifrlash kaliti boshqa parol bilan yopilgan. Zaxira nusxani qayta yaratgan bo‘lsangiz, «Shifrlashni tiklash» tugmasini bosing.\'},\n  en: {notready: \'Encryption is not ready yet. Turn on the backup (Settings → Backup) and try again.\',\n       nokeys: \'Your contact has not turned on encryption yet. Ask them to open the app and turn on the backup.\',\n       peerfail: \'Could not get your contact\\u2019s key. Check your connection and try again.\',\n       lost: \'🔒 Could not decrypt this message\', status: \'Encryption\', on: \'on\', off: \'not ready\',\n       reset: \'Reset encryption\', resetAsk: \'Reset encryption keys? Old messages on this account will no longer be readable. Continue?\',\n       blob: \'The encryption key is locked with a different password. If you created the backup again, tap \\u201cReset encryption\\u201d.\'}\n};\nfunction e2eT(key){ return (E2E_TXT[document.documentElement.lang] || E2E_TXT.en)[key]; }\nfunction e2eReady(){ const u = me(); return !!(E2E.ready && E2E.id && u && E2E.uid === u.id); }\nfunction e2eForget(){ E2E.ready = false; E2E.uid = null; E2E.id = null; E2E.self = null; E2E.error = \'\'; E2E.peers.clear(); E2E.pairs.clear(); E2E.booting = null; }\nasync function e2eHash(bytes){ return Array.from(new Uint8Array(await subtle().digest(\'SHA-256\', bytes))).map(x => x.toString(16).padStart(2, \'0\')).join(\'\'); }\nfunction e2eAad(from, to, type, part){ return enc.encode(\'mijer-msg-v1|\' + from + \'|\' + to + \'|\' + type + \'|\' + part); }\nfunction e2eSigText(from, to, ts, type, hash, text){ return [\'mijer-sig-v1\', from, to, String(ts), type, hash, text].join(\'\\n\'); }\nfunction e2eSplit(dataUrl){            // data:<тип>;base64,<данные> → {mime, bytes}\n  const s = String(dataUrl), c = s.indexOf(\',\');\n  if(!s.startsWith(\'data:\') || c < 0 || !/;base64$/.test(s.slice(0, c))) throw new Error(\'bad-data-url\');\n  return {mime: s.slice(5, c).replace(/;base64$/, \'\'), bytes: fromB64(s.slice(c + 1))};\n}\n\n// ---- свои ключи\nasync function e2eGenerate(){\n  const s = subtle();\n  const a = await s.generateKey(E2E_ENC, true, [\'deriveBits\']);\n  const g = await s.generateKey(E2E_SIG, true, [\'sign\', \'verify\']);\n  return {v: 1,\n    enc: {priv: toB64(await s.exportKey(\'pkcs8\', a.privateKey)), pub: toB64(await s.exportKey(\'raw\', a.publicKey))},\n    sig: {priv: toB64(await s.exportKey(\'pkcs8\', g.privateKey)), pub: toB64(await s.exportKey(\'raw\', g.publicKey))}};\n}\nasync function e2eImport(b){\n  const s = subtle();\n  return {encPriv: await s.importKey(\'pkcs8\', fromB64(b.enc.priv), E2E_ENC, false, [\'deriveBits\']),\n          sigPriv: await s.importKey(\'pkcs8\', fromB64(b.sig.priv), E2E_SIG, false, [\'sign\']),\n          encPub: b.enc.pub, sigPub: b.sig.pub};\n}\nasync function e2eMine(){\n  const res = await origFetch(API_BASE + \'/api/keys-blob\', {headers: deviceHeaders(), cache: \'no-store\'});\n  if(!res.ok) throw new Error(\'keys-\' + res.status);\n  return res.json();\n}\nasync function e2eEnsure(){\n  const u = me();\n  if(!E2E.cfg.on || !state.mk || !u) return false;\n  if(e2eReady()) return true;\n  E2E.error = \'\';\n  for(let attempt = 0; attempt < 2; attempt++){\n    const srv = await e2eMine();\n    let local = null; try{ local = await kvGet(\'ident\'); }catch{}\n    if(srv.enc_pub){\n      let id = null;\n      if(local && local.encPub === srv.enc_pub && local.sigPub === srv.sig_pub) id = local;\n      else{\n        let bundle;\n        try{ bundle = JSON.parse(dec.decode(await open(state.mk, JSON.parse(srv.blob), \'ident\'))); }\n        catch{ E2E.error = \'blob\'; return false; }\n        id = await e2eImport(bundle);\n        try{ await kvPut(\'ident\', id); }catch{}\n      }\n      E2E.id = id; E2E.uid = u.id; E2E.self = null; E2E.ready = true; return true;\n    }\n    // на сервере ключей ещё нет — создаём и записываем (кто первый, тот и записал)\n    const bundle = await e2eGenerate();\n    const blob = JSON.stringify(await seal(state.mk, enc.encode(JSON.stringify(bundle)), \'ident\'));\n    const res = await origFetch(API_BASE + \'/api/keys\', {method: \'POST\', headers: deviceHeaders({\'Content-Type\': \'application/json\'}), body: JSON.stringify({enc_pub: bundle.enc.pub, sig_pub: bundle.sig.pub, blob})});\n    if(res.status === 409) continue;                       // другое устройство успело раньше — заберём его ключи\n    if(!res.ok) throw new Error(\'keys-register-\' + res.status);\n    const id = await e2eImport(bundle);\n    try{ await kvPut(\'ident\', id); }catch{}\n    E2E.id = id; E2E.uid = u.id; E2E.self = null; E2E.ready = true; return true;\n  }\n  return false;\n}\nfunction e2eBoot(){\n  if(!E2E.cfg.on || !state.mk || e2eReady()) return Promise.resolve(e2eReady());\n  if(!E2E.booting) E2E.booting = e2eEnsure().catch(e => { E2E.error = String(e && e.message || e); return false; }).then(ok => { E2E.booting = null; return ok; });\n  return E2E.booting;\n}\nasync function e2eServerReset(){\n  try{ await origFetch(API_BASE + \'/api/keys/reset\', {method: \'POST\', headers: deviceHeaders({\'Content-Type\': \'application/json\'}), body: \'{}\'}); }catch{}\n  try{ await idb(\'kv\', \'readwrite\', st => { st.delete(\'ident\'); }); }catch{}\n  e2eForget();\n}\n\n// ---- ключи собеседника и общий секрет пары\nasync function e2ePeer(id){\n  const hit = E2E.peers.get(id);\n  if(hit && Date.now() - hit.at < 120000) return hit;\n  const res = await origFetch(API_BASE + \'/api/keys/\' + encodeURIComponent(id), {cache: \'no-store\'});\n  if(!res.ok) throw new Error(\'peer-keys-\' + res.status);\n  const k = await res.json();\n  if(!k.enc_pub || !k.sig_pub){ const e = new Error(\'peer-no-keys\'); e.code = \'nokeys\'; throw e; }\n  const entry = {enc: k.enc_pub, sig: k.sig_pub, sigKey: await subtle().importKey(\'raw\', fromB64(k.sig_pub), E2E_SIG, false, [\'verify\']), at: Date.now()};\n  E2E.peers.set(id, entry);\n  return entry;\n}\nasync function e2eKeysOf(id){\n  const u = me();\n  if(E2E.id && u && id === u.id){\n    if(!E2E.self) E2E.self = {enc: E2E.id.encPub, sig: E2E.id.sigPub, sigKey: await subtle().importKey(\'raw\', fromB64(E2E.id.sigPub), E2E_SIG, false, [\'verify\']), at: Infinity};\n    return E2E.self;\n  }\n  return e2ePeer(id);\n}\nasync function e2ePair(id){\n  const k = await e2eKeysOf(id);\n  const hit = E2E.pairs.get(id);\n  if(hit && hit.enc === k.enc) return hit.base;\n  const pub = await subtle().importKey(\'raw\', fromB64(k.enc), E2E_ENC, false, []);\n  const bits = await subtle().deriveBits({name: \'ECDH\', public: pub}, E2E.id.encPriv, 256);\n  const base = await subtle().importKey(\'raw\', bits, \'HKDF\', false, [\'deriveKey\']);\n  E2E.pairs.set(id, {enc: k.enc, base});\n  return base;\n}\nfunction e2eMsgKey(base, salt, peerId){\n  const mine = me().id;\n  return subtle().deriveKey({name: \'HKDF\', hash: \'SHA-256\', salt, info: enc.encode(\'mijer-e2e-v1|\' + [mine, peerId].sort().join(\'|\'))}, base, {name: \'AES-GCM\', length: 256}, false, [\'encrypt\', \'decrypt\']);\n}\n\n// ---- отправка: запираем и подписываем\nasync function e2eEncryptOutgoing(body, uid){\n  if(!e2eReady()) throw new Error(E2E.error === \'blob\' ? e2eT(\'blob\') : e2eT(\'notready\'));\n  const to = String(body.to_user || \'\').trim();\n  const type = String(body.type || \'text\').trim() || \'text\';\n  let base;\n  try{ base = await e2ePair(to); }\n  catch(e){ throw new Error(e && e.code === \'nokeys\' ? e2eT(\'nokeys\') : e2eT(\'peerfail\')); }\n  const text = String(body.text || \'\');\n  const ts = Date.now();\n  let bytes = null, mime = null, hash = \'\';\n  if(body.audio_data){ const p = e2eSplit(body.audio_data); bytes = p.bytes; mime = p.mime; hash = await e2eHash(bytes); }\n  const sig = toB64(await subtle().sign({name: \'ECDSA\', hash: \'SHA-256\'}, E2E.id.sigPriv, enc.encode(e2eSigText(uid, to, ts, type, hash, text))));\n  const meta = {t: text, w: body.waveform || null, r: body.reply_to || null, f: body.forwarded_from || null, ts, g: sig};\n  if(mime) meta.mm = mime;\n  const salt = rand(16), iv = rand(12), key = await e2eMsgKey(base, salt, to);\n  const ct = await subtle().encrypt({name: \'AES-GCM\', iv, additionalData: e2eAad(uid, to, type, \'m\')}, key, enc.encode(JSON.stringify(meta)));\n  let data = null;\n  if(bytes){\n    const iv2 = rand(12);\n    const ct2 = new Uint8Array(await subtle().encrypt({name: \'AES-GCM\', iv: iv2, additionalData: e2eAad(uid, to, type, \'d\')}, key, bytes));\n    const joined = new Uint8Array(12 + ct2.length); joined.set(iv2, 0); joined.set(ct2, 12);\n    data = \'e2e1:\' + toB64(joined);\n  }\n  return {\n    wire: {from_user: uid, to_user: to, type, text: JSON.stringify({e2e: 1, s: toB64(salt), i: toB64(iv), c: toB64(ct)}), audio_data: data},\n    local: {text, audio_data: body.audio_data || null, waveform: body.waveform || null, reply_to: body.reply_to || null,\n            forwarded_from: body.forwarded_from || null, e2e: 1, sig, sig_ts: ts, sig_ok: true}\n  };\n}\n\n// ---- получение: открываем и проверяем подпись\n// Ответ: {plain:true} — сообщение не зашифровано; null — сейчас открыть нельзя (попробуем позже); {bad:true} — не открывается совсем.\nasync function e2eOpenIncoming(m, uid){\n  let env = null;\n  try{ env = JSON.parse(m.text); }catch{}\n  if(!env || env.e2e !== 1) return {plain: true};\n  if(!e2eReady()) return null;\n  const from = m.from_user, to = m.to_user, type = m.type || \'text\', peer = from === uid ? to : from;\n  let base;\n  try{ base = await e2ePair(peer); }\n  catch(e){ return (e && e.code === \'nokeys\') ? {bad: true} : null; }\n  try{\n    const key = await e2eMsgKey(base, fromB64(env.s), peer);\n    const meta = JSON.parse(dec.decode(await subtle().decrypt({name: \'AES-GCM\', iv: fromB64(env.i), additionalData: e2eAad(from, to, type, \'m\')}, key, fromB64(env.c))));\n    let data = null, hash = \'\';\n    if(typeof m.audio_data === \'string\' && m.audio_data.startsWith(\'e2e1:\')){\n      const joined = fromB64(m.audio_data.slice(5));\n      const raw = new Uint8Array(await subtle().decrypt({name: \'AES-GCM\', iv: joined.subarray(0, 12), additionalData: e2eAad(from, to, type, \'d\')}, key, joined.subarray(12)));\n      hash = await e2eHash(raw);\n      data = \'data:\' + (meta.mm || \'application/octet-stream\') + \';base64,\' + toB64(raw);\n    }\n    let ok = false;\n    try{\n      const k = await e2eKeysOf(from);\n      ok = await subtle().verify({name: \'ECDSA\', hash: \'SHA-256\'}, k.sigKey, fromB64(meta.g), enc.encode(e2eSigText(from, to, meta.ts, type, hash, String(meta.t || \'\'))));\n    }catch{}\n    return {rec: Object.assign({}, m, {text: String(meta.t || \'\'), audio_data: data, waveform: meta.w || null, reply_to: meta.r || null,\n            forwarded_from: meta.f || null, e2e: 1, sig: meta.g, sig_ts: meta.ts, sig_ok: ok})};\n  }catch(e){\n    E2E.peers.delete(peer); E2E.pairs.delete(peer);       // вдруг у собеседника обновились ключи\n    return {bad: true};\n  }\n}\nfunction e2eStatusHtml(){\n  if(!E2E.cfg.on) return \'\';\n  const ok = e2eReady();\n  let h = \'<p class="section-note" id="bk-e2e">\\uD83D\\uDD12 \' + esc(e2eT(\'status\')) + \': \' + esc(ok ? e2eT(\'on\') : e2eT(\'off\'))\n    + (!ok && E2E.error ? \' (\' + esc(E2E.error === \'blob\' ? e2eT(\'blob\') : E2E.error) + \')\' : \'\') + \'</p>\';\n  if(!ok && E2E.error === \'blob\') h += \'<div class="backup-row"><button class="backup-btn backup-danger" data-act="e2eReset">\' + esc(e2eT(\'reset\')) + \'</button></div>\';\n  return h;\n}\n\n'

INGEST_WRAPPER = r'''// Сообщения приходят с сервера запертыми: здесь открываем их, дальше всё работает как раньше.
async function ingestMessage(m, uid, opts){
  if(!E2E.cfg.on || (opts && opts.sent)) return ingestMessagePlain(m, uid, opts);
  if(await rget('msgs', m.id)) return ingestMessagePlain(m, uid, opts);      // уже есть (например, пришло через Drive)
  const r = await e2eOpenIncoming(m, uid);
  if(r === null) return false;                                                // пока открыть нельзя: не подтверждаем, заберём позже
  if(r.plain){
    // без шифра принимаем только записи о звонках и старые сообщения (из времени до включения шифрования)
    if(m.type === 'call' || (E2E.cfg.since && (m.created_at || '') < E2E.cfg.since)) return ingestMessagePlain(m, uid, opts);
    return false;
  }
  if(r.bad) return ingestMessagePlain(Object.assign({}, m, {text: e2eT('lost'), audio_data: null, waveform: null, reply_to: null, forwarded_from: null, type: 'text', e2e_fail: 1}), uid, opts);
  return ingestMessagePlain(r.rec, uid, opts);
}
'''

SEND_NEW = '''    let wire = null, res;
    if(path === '/api/messages' && E2E.cfg.on){
      try{ wire = await e2eEncryptOutgoing(body, uid); }
      catch(e){ return jsonResp({error: String(e && e.message || e)}, 400); }
      res = await origFetch(input, Object.assign({}, init, {body: JSON.stringify(wire.wire)}));
    }else{
      res = await origFetch(input, init);
    }
'''

EVIDENCE_NEW = '''        for(const x of prior){
          const it = {from: await nameOf(x), text: label(x), at: x.created_at};
          if(x.sig && x.sig_ts && (x.type || 'text') === 'text'){ it.uid = x.from_user; it.sg = {to: x.to_user, ts: x.sig_ts, ty: 'text', t: String(x.text || ''), s: x.sig}; }
          out.evidence.push(it);
        }
'''


def e2ee_core(s):
    """Главное: модуль шифрования, приём, отправка, жалобы."""
    s = once(s, '// ---------- запуск / остановка ----------', E2E_BLOCK + '// ---------- запуск / остановка ----------', 'e2ee: модуль')
    s = once(s, 'async function ingestMessage(m, uid, {sent} = {}){',
             INGEST_WRAPPER + 'async function ingestMessagePlain(m, uid, {sent} = {}){', 'e2ee: приём сообщений')
    s = once(s, '    const res = await origFetch(input, init);\n', SEND_NEW, 'e2ee: отправка')
    s = once(s, '        const m = await res.clone().json();\n',
             '        const m = await res.clone().json();\n        if(wire) Object.assign(m, wire.local);\n', 'e2ee: своё сообщение')
    s = once(s, '        for(const x of prior) out.evidence.push({from: await nameOf(x), text: label(x), at: x.created_at});\n',
             EVIDENCE_NEW, 'e2ee: жалобы')
    return s


LATER_OLD = '''<button class="backup-btn" data-ob="later"' + dis + '>' + esc(t.obLater) + '</button>'''
LATER_NEW = '''' + (E2E.cfg.on ? '' : '<button class="backup-btn" data-ob="later"' + dis + '>' + esc(t.obLater) + '</button>') + \''''


def e2ee_boot(s):
    """Запуск, обязательная резервная копия, сброс, состояние в настройках."""
    s = once(s, 'RELAY.cfg = !!cfg.relay_mode; RELAY_ONLY = RELAY.cfg; render();',
             "RELAY.cfg = !!cfg.relay_mode; RELAY_ONLY = RELAY.cfg; E2E.cfg = {on: !!cfg.e2ee, since: String(cfg.e2ee_since || '')}; render();", 'e2ee: настройки')
    s = once(s, '    RELAY.on = true;\n    await relayPull();\n',
             '    RELAY.on = true;\n    try{ await e2eBoot(); }catch{}\n    await relayPull();\n', 'e2ee: запуск до первого забора')
    s = once(s, 'if(RELAY.pulling){ RELAY.again = true; return; }',
             "if(!RELAY.pulling && E2E.cfg.on && state.mk && !e2eReady()){ try{ await e2eBoot(); }catch{} }\n  if(RELAY.pulling){ RELAY.again = true; return; }", 'e2ee: повтор запуска')
    s = once(s, 'try{ await relayInit(); if(RELAY.on){ await relayRestore(); await relayPull(); scheduleFlush(); } }catch(e){ console.error(e); }',
             'try{ await relayInit(); if(RELAY.on){ try{ await e2eBoot(); }catch{} await relayRestore(); await relayPull(); scheduleFlush(); } }catch(e){ console.error(e); }',
             'e2ee: после ключа')
    s = once(s, 'const uid = userId || (me() || {}).id;', 'try{ e2eForget(); }catch{}\n  const uid = userId || (me() || {}).id;', 'e2ee: выход')
    s = once(s, 'function snoozed(){ try{ return Number(localStorage.getItem(snoozeKey()) || 0) > Date.now(); }catch{ return false; } }',
             'function snoozed(){ if(E2E.cfg.on) return false; try{ return Number(localStorage.getItem(snoozeKey()) || 0) > Date.now(); }catch{ return false; } }',
             'e2ee: копия обязательна')
    s = times(s, LATER_OLD, LATER_NEW, 2, 'e2ee: убрать «Позже»')
    s = once(s, "await driveWrite(prefix() + 'keyfile.json', JSON.stringify(ob.pending.keyfile), kf && kf.id);",
             "await driveWrite(prefix() + 'keyfile.json', JSON.stringify(ob.pending.keyfile), kf && kf.id); try{ await e2eServerReset(); }catch{}", 'e2ee: новая копия (окно)')
    s = once(s, "await driveWrite(prefix() + 'keyfile.json', JSON.stringify(ui.pendingKeyfile), kf && kf.id);",
             "await driveWrite(prefix() + 'keyfile.json', JSON.stringify(ui.pendingKeyfile), kf && kf.id); try{ await e2eServerReset(); }catch{}", 'e2ee: новая копия (настройки)')
    s = once(s, '''body += '<p class="section-note" id="bk-diag">''', '''body += e2eStatusHtml(); body += '<p class="section-note" id="bk-diag">''', 'e2ee: строка состояния')
    s = once(s, 'copy: async () => { try{ await navigator.clipboard.writeText(ui.code); ui.ok = T().recCopied; }catch{} render(); }',
             "copy: async () => { try{ await navigator.clipboard.writeText(ui.code); ui.ok = T().recCopied; }catch{} render(); },\n"
             "  e2eReset: () => guarded(async () => { if(!confirm(e2eT('resetAsk'))) return; setBusy(T().working); await e2eServerReset(); await e2eEnsure(); await relayPull(); })",
             'e2ee: кнопка сброса')
    s = once(s, 'render(); maybePrompt(); return relayInit(); })',
             'render(); maybePrompt(); return relayInit(); }).then(() => { try{ maybePrompt(); }catch{} })', 'e2ee: окно после настроек')
    return s


def e2ee_ui(s):
    """Админ-панель: отметка проверки подписи; версия страницы."""
    s = once(s, '<div><b>${escapeHtml(e.from)}:</b> ${escapeHtml(e.text)}</div>',
             '<div><b>${escapeHtml(e.from)}:</b> ${escapeHtml(e.text)}${e.verified === true ? \' <span title="Подпись отправителя проверена">✅</span>\' : e.verified === false ? \' <span title="Подпись не сошлась">⚠️</span>\' : \'\'}</div>',
             'e2ee: админ-панель')
    s = once(s, "const CLIENT_VERSION = 'v16-nogroupcall';", "const CLIENT_VERSION = 'v19-e2ee';", 'e2ee: версия страницы')
    return s


HIDE_GROUPS = '<style id="no-groups">[data-space-kind="group"],.chat-tab[data-filter="groups"]{display:none!important}</style>\n'

def main():
    p = 'frontend/index.html'
    with open(p, 'rb') as f:
        raw = f.read().decode('utf-8')
    crlf = '\r\n' in raw
    s = raw.replace('\r\n', '\n')
    if 'e2eEncryptOutgoing' in s:
        print('Патч уже применён.'); sys.exit(1)
    s = e2ee_core(s)
    s = e2ee_boot(s)
    s = e2ee_ui(s)
    s = once(s, '<style id="v6-fixed-css">', HIDE_GROUPS + '<style id="v6-fixed-css">', 'группы: скрыть')
    if problems:
        print('НИЧЕГО НЕ ИЗМЕНЕНО. Не нашёл:')
        for x in problems: print(' -', x)
        sys.exit(1)
    if crlf: s = s.replace('\n', '\r\n')
    shutil.copyfile(p, p + '.bak')
    with open(p, 'wb') as f: f.write(s.encode('utf-8'))
    print('Готово. Теперь: git add . ; git commit -m "e2ee client" ; git push')

main()