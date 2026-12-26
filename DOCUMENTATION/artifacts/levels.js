// What the system pages draw beyond the first film. show(): each system's own scenes, one for
// "Closer" and one to try "In the code". walk(): the real functions in the order they run, their
// lines copied from the source by scripts/system_pages.py --code. parts(): the architecture, its
// wires, and one thing followed along them. system.js chooses which.
window.LEVELS = (() => {
  let T, box, turn = 0;                                      // tools from system.js, where to draw, which scene is on
  const $ = s => box.querySelector(s), $$ = s => [...box.querySelectorAll(s)];
  const narrow = () => innerWidth <= 640;
  // A scene that was left stops at its next pause.
  const sleep = (ms, me = turn) => new Promise((ok, no) => setTimeout(() => (me === turn ? ok() : no('left')), ms));
  const go = f => { turn++; f().catch(e => { if (e !== 'left') throw e; }); };
  const cap = t => { $('.cap').innerHTML = t; };
  const buttons = (items, on, key = 'p') => `<div class="pick">${items.map((t, i) => `<button type="button" data-${key}="${i}" aria-pressed="${i === on}">${t}</button>`).join('')}</div>`;
  const frame = (title, body, picks = '') => { box.innerHTML = `<h2>${title}</h2>${picks}<div class="stage">${body}</div><p class="cap" aria-live="polite"></p>`; };
  // the picks above a scene: play one, light it
  const choose = f => { const set = i => { $$('[data-p]').forEach((b, n) => b.setAttribute('aria-pressed', String(n === i))); go(() => f(i)); }; $$('[data-p]').forEach((b, i) => { b.onclick = () => set(i); }); set(0); };
  const slider = (k, t, min, max, v, step = 1, why = '') => `<label class="sl"><span${why ? T.tip(why) : ''}>${t}</span><input type="range" data-k="${k}" min="${min}" max="${max}" step="${step}" value="${v}"><output></output></label>`;
  const read = () => Object.fromEntries($$('[data-k]').map(x => [x.dataset.k, x.type === 'checkbox' ? x.checked : +x.value]));
  const live = f => { turn++; $$('[data-k]').forEach(x => { x.oninput = () => f(read()); }); f(read()); };
  const said = (k, t) => { $(`[data-k="${k}"]`).parentNode.querySelector('output').textContent = t; };
  // send a copy of some words from one thing to another
  async function fly(words, from, to, cls = '') {
    const s = $('.stage'), o = s.getBoundingClientRect(), at = el => { const r = el.getBoundingClientRect(); return [r.left - o.left + r.width / 2, r.top - o.top + r.height / 2]; };
    const p = document.createElement('span'); p.className = `pill ${cls}`; p.innerHTML = words; s.append(p);
    const [x, y] = at(from), [u, v] = at(to), w = p.offsetWidth / 2 + 2, fit = n => Math.max(w, Math.min(o.width - w, n));
    p.style.left = `${fit(x)}px`; p.style.top = `${y}px`; p.getBoundingClientRect(); p.style.left = `${fit(u)}px`; p.style.top = `${v}px`;
    try { await sleep(T.still ? 250 : 800); } finally { p.remove(); }
  }

  // ------------------------------------------------ a way through boxes: [column, row], turned on a phone
  function road({ title, cols, rows, boxes, lines, via = {}, runs }) {
    const at = ([c, r]) => narrow() ? [(r + 0.5) / rows * 100, (c + 0.5) / cols * 100] : [(c + 0.5) / cols * 100, (r + 0.5) / rows * 100];
    const way = l => { const [a, b] = l.split(/[>!]/); return [boxes[a], ...(via[l] || []), boxes[b]].map(at); };
    frame(title, `<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${lines.map(l => `<polyline data-l="${l}" class="${l.includes('!') ? 'x' : ''}" points="${way(l).map(p => p.join()).join(' ')}"/>`).join('')}</svg>
      ${Object.entries(boxes).map(([k, b]) => { const [x, y] = at(b); return `<button type="button" class="bx ${b[4] || ''}" data-b="${k}"${T.tip(b[5], T.file(k))} style="left:${x}%;top:${y}%">${T.icon(b[3])}<span>${b[2]}</span></button>`; }).join('')}<span class="pill ride"></span>`, buttons(runs.map(r => r.name), 0));
    const s = $('.stage'), pill = $('.ride');
    s.classList.add('road'); s.style.setProperty('--w', narrow() ? `calc(${100 / rows}% - 8px)` : `calc(${100 / cols}% - 16px)`);
    s.style.height = `${narrow() ? cols * 96 : rows * 124}px`;
    const put = ([x, y], quick) => { const w = pill.offsetWidth / 2 + 2, W = s.clientWidth; pill.style.transition = quick ? 'none' : ''; pill.style.left = `${Math.max(w, Math.min(W - w, x * W / 100))}px`; pill.style.top = `${y * s.clientHeight / 100 + 38}px`; };
    $$('.bx').forEach(b => { b.onclick = () => { turn++; $$('.bx').forEach(x => x.classList.toggle('on', x === b)); pill.classList.add('gone'); cap(boxes[b.dataset.b][5]); }; });
    choose(async i => {
      $$('.bx').forEach(x => x.classList.remove('on', 'past', 'oops')); $$('polyline').forEach(x => x.classList.remove('lit'));
      let was = null; pill.classList.remove('gone');
      for (const [k, words, say, how] of runs[i].path) {
        const back = `${was}!${k}`, l = via[back] || lines.includes(back) ? back : `${was}>${k}`;
        if (was) {
          const line = $(`[data-l="${l}"]`) || $(`[data-l="${k}>${was}"]`); if (line) line.classList.add('lit');
          for (const p of way(l).slice(1)) { put(p); await sleep(T.still ? 60 : 560); }
          $(`[data-b="${was}"]`).classList.remove('on', 'oops');
        }
        const b = $(`[data-b="${k}"]`); b.classList.add('on', 'past'); b.classList.toggle('oops', how === 'bad');
        pill.innerHTML = words; pill.className = `pill ride ${how || ''}`; put(at(boxes[k]), !was); cap(say); was = k;
        await sleep(1500);
      }
    });
  }

  // ------------------------------------------------ where a model goes: assistant/gpu/protocol.py plan(), in MiB.
  // tests/unit/test_system_pages.py runs both on the same setups. w: {cards, floor, games, held, need, command}
  function place(w, model) {
    const need = w.need[model], sum = l => l.reduce((n, x) => n + x, 0), nv = w.cards.filter(c => c.kind === 'nvidia');
    const free = Object.fromEntries(w.cards.map(c => [c.id, c.free])), floor = i => w.floor[i] || 0, let_go = (f, h) => { const o = { ...f }; h.parts.forEach(([i, m]) => { if (i in o) o[i] += m; }); return o; };
    const risky = h => h.parts.some(([i]) => w.games[i] && w.cards.find(c => c.id === i).free < floor(i));
    const fit = (f, held) => {
      const home = model === w.command ? [] : held.filter(h => h.model === w.command).map(h => h.where);
      const key = c => [!!w.games[c.id], home.includes(c.id), !!c.display, floor(c.id) - f[c.id]].map(Number);
      const less = (a, b) => { const i = a.findIndex((x, n) => x !== b[n]); return i >= 0 && a[i] < b[i]; };
      const one = w.cards.filter(c => !c.base && f[c.id] - need >= floor(c.id)).reduce((a, c) => (!a || less(key(c), key(a)) ? c : a), null);
      if (one) return { where: one.id, parts: [[one.id, need]] };
      const total = sum(nv.map(c => Math.max(0, f[c.id])));
      if (nv.length < 2 || !total) return null;
      const parts = nv.map(c => [c.id, Math.floor(need * Math.max(0, f[c.id]) / total)]);
      return parts.every(([i, m]) => f[i] - m >= floor(i)) ? { where: 'all', parts } : null;
    };
    let now = free, held = [...w.held]; const leaving = [], mine = held.find(h => h.model === model);
    if (mine) {
      if (!risky(mine)) return { where: mine.where, parts: mine.parts, evict: [], stays: true };
      leaving.push(mine); held = held.filter(h => h !== mine); now = let_go(now, mine);
    }
    const others = [...held].sort((a, b) => (a.model === w.command) - (b.model === w.command) || a.last - b.last);
    for (let n = 0; n <= others.length; n++) {
      if (n) { now = let_go(now, others[n - 1]); held = held.filter(h => h !== others[n - 1]); }
      const got = fit(now, held);
      if (!got) continue;
      let gone = others.slice(0, n);                         // only those that had to leave
      others.slice(0, n).forEach(h => { const rest = gone.filter(x => x !== h); if (fit([...leaving, ...rest].reduce(let_go, free), held)) gone = rest; });
      return { ...got, evict: [...leaving, ...gone].map(h => h.model) };
    }
    const mac = w.cards.find(c => c.base);
    return mac ? { where: mac.id, parts: [[mac.id, need]], evict: leaving.map(h => h.model) } : { where: 'none', parts: [], evict: [] };
  }

  // ------------------------------------------------ a whole setup by those rules: {devs, main, on, off}. No drawing here.
  const MODEL = { cmd: ['Llama 3.1 8B', 5.7], tr: ['Gemma 4 12B', 8.8], big: ['Qwen 3.6 27B', 19.7], mid: ['Qwen 3 14B', 11.1] };                 // GB to run, rounded
  const NEED = Object.fromEntries(Object.entries(MODEL).map(([k, m]) => [k, Math.round(m[1] * 1024)])), isHost = d => d.kind === 'pc' || d.kind === 'mac';
  // MiB a card keeps free (guard.floor_mib): more under the screen (the first card), more beside a big program
  const plays = c => c.used * 1024 >= 768, reserve = (c, i) => 1024 + (i ? 0 : 1536) + (plays(c) ? 2048 : 0);
  function world(d, held = []) {
    if (d.kind === 'mac') return { cards: [{ id: '0', kind: 'apple', base: true, free: 0 }], held, need: NEED, command: 'cmd', games: {}, floor: {} };
    const on = i => held.flatMap(h => h.parts).filter(p => p[0] === String(i)).reduce((n, p) => n + p[1], 0), by = f => Object.fromEntries(d.cards.map((c, i) => [String(i), f(c, i)]).filter(x => x[1]));
    return { cards: d.cards.map((c, i) => ({ id: String(i), kind: c.kind, display: !i, free: Math.max(0, Math.round((c.gb - c.used) * 1024) - on(i)) })), held, need: NEED, command: 'cmd', games: by(plays), floor: by(reserve) };
  }
  const use = (S, held, d, m) => {
    const got = place(world(d, held[d.id]), m); if (got.where === 'none') return held;
    const last = 1 + Math.max(0, ...Object.values(held).flat().map(h => h.last));
    return { ...held, [d.id]: [...(held[d.id] || []).filter(h => h.model !== m && !got.evict.includes(h.model)), { model: m, where: got.where, parts: got.parts, last }] };
  };
  function settle(S) {
    const hosts = S.devs.filter(isHost), main = S.off ? null : hosts.find(d => d.id === S.main), rest = hosts.filter(d => d.id !== S.main), phones = S.devs.filter(d => d.kind === 'iphone' || d.kind === 'ipad').length, out = {}, by = {};
    const missing = { state: 'no', why: hosts.length ? 'off' : S.devs.length && S.devs.every(d => d.kind === 'android') ? 'app' : 'none' };
    let held = {};
    const fits = (d, m) => place(world(d, held[d.id]), m).where !== 'none', load = d => (held[d.id] || []).reduce((n, h) => n + NEED[h.model], 0);
    const run = (k, m, where) => {
      const d = where.find(x => fits(x, m)); if (!d) { out[k] = { state: 'no', why: 'room', m }; return false; }
      const before = held[d.id] || []; held = use(S, held, d, m); const mine = held[d.id].find(h => h.model === m), gone = before.filter(h => !held[d.id].some(x => x.model === h.model)).map(h => by[`${d.id} ${h.model}`]).filter(x => x && x !== k);
      out[k] = { state: 'ok', at: d.id, where: mine.where, m, ...(main && d !== main ? { why: 'helps' } : {}) }; by[`${d.id} ${m}`] = by[`${d.id} ${m}`] || k;
      gone.forEach(g => [[k, g], [g, k]].forEach(([a, b]) => { if ('ok turns small'.includes(out[a].state)) out[a] = { ...out[a], state: 'turns', why: 'turns', with: [...new Set([...(out[a].with || []), b])] }; }));
      return true;
    };
    const pick = d => d.kind === 'mac' ? ['big', 'mid'].find(m => NEED[m] <= d.mem * 768) || 'cmd' : ['big', 'mid'].find(m => fits(d, m)) || 'cmd';      // ask/chat.py choose_model; on a Mac, one that leaves a quarter of its memory
    if (S.on.cmd) {
      if (main) { if (!run('cmd', 'cmd', [main, ...rest])) out.cmd = { state: 'rules', at: main.id, where: 'rules', why: 'rules' }; }
      else if (phones) out.cmd = { state: 'ok', phones, why: 'phone' };
      else if (rest.length) { if (!run('cmd', 'cmd', rest)) out.cmd = { state: 'rules', at: rest[0].id, where: 'rules', why: 'rules' }; }
      else out.cmd = missing;
    }
    if (S.on.tr) { if (main) run('tr', 'tr', [main, ...rest]); else out.tr = missing; }
    if (S.on.chat) {
      const d = main || rest[0];
      if (!d) out.chat = missing; else { const m = pick(d); if (run('chat', m, main ? [main, ...rest] : rest) && m === 'cmd' && out.chat.state === 'ok') out.chat = { ...out.chat, state: 'small', why: 'borrow' }; }
    }
    if (S.on.jude) { if (main) run('jude', 'cmd', [main]); else out.jude = missing; }
    if (S.on.photo) out.photo = main ? { state: 'ok', at: main.id, where: 'cpu' } : missing;
    Object.values(out).forEach(r => { const d = r.at && r.m && S.devs.find(x => x.id === r.at); if (d && d.kind === 'mac' && load(d) > d.mem * 1024) Object.assign(r, { state: 'tight', why: 'tight' }); });
    return { held, out };
  }
  // the least change that helps: another main computer, more on a card, one card more, a PC
  const rank = r => ({ ok: 0, small: 3, turns: 10, tight: 20, rules: 60, no: 100 })[r.state] + (r.m === 'mid' ? 1 : 0) + (r.why === 'helps' ? 2 : 0);
  function better(S) {
    const score = s => Object.values(settle(s).out).reduce((n, r) => n + rank(r), 0), now = score(S), copy = () => ({ ...S, devs: S.devs.map(d => ({ ...d, cards: d.cards.map(c => ({ ...c })) })) }), hosts = S.devs.filter(isHost), m = hosts.find(d => d.id === S.main), tries = [];
    const add = (what, f) => { const next = copy(); f(next, next.devs.find(d => d.id === S.main)); tries.push({ what, next }); };
    if (!now) return null;
    if (!m) { if (S.devs.length) [6, 8, 12, 16, 24].forEach(gb => add({ kind: 'pc', gb }, s => { const id = 1 + Math.max(...s.devs.map(d => d.id)); s.devs.unshift({ id, kind: 'pc', name: '', mem: 16, cards: [{ name: 'Custom', gb, kind: 'nvidia', used: 0 }] }); s.main = id; })); return tries.find(t => Object.values(settle(t.next).out).every(r => r.state !== 'no')) || null; }
    hosts.filter(d => d !== m).forEach(d => add({ kind: 'main', dev: d.id }, s => { s.main = d.id; }));
    if (m.kind === 'mac') [16, 24, 32, 48, 64, 96, 128].filter(gb => gb > m.mem).forEach(gb => add({ kind: 'mem', gb, dev: m.id }, (s, d) => { d.mem = gb; }));
    else {
      for (let gb = 1; gb <= 32; gb++) m.cards.forEach((c, i) => add({ kind: 'more', gb, card: i, dev: m.id }, (s, d) => { Object.assign(d.cards[i], { name: 'Custom', gb: c.gb + gb }); }));
      if (m.cards.length < 4) [6, 8, 12, 16, 24, 32].forEach(gb => add({ kind: 'card', gb, card: m.cards.length, dev: m.id }, (s, d) => { d.cards.push({ name: 'Custom', gb, kind: 'nvidia', used: 0 }); }));
    }
    const was = settle(S).out;
    return tries.find(t => { const then = settle(t.next).out; const wins = Object.keys(was).some(k => rank(was[k]) >= 60 && rank(then[k]) < 60);      // taking turns is a fair price for something that did not run, a smaller model is not
      return score(t.next) < now && Object.keys(was).every(k => (rank(then[k]) <= rank(was[k]) || (wins && rank(then[k]) < 20)) && NEED[then[k].m || 'cmd'] >= NEED[was[k].m || 'cmd']); }) || null;
  }

  // ------------------------------------------------ the parts of a system, and the wires between them
  function parts(P, depth) {
    const seen = x => x.lo <= depth && depth <= x.hi, all = P.rows.flatMap(r => r.boxes).filter(seen), has = k => all.some(b => b.id === k);
    const wires = P.wires.filter(([a, b, , lo, hi]) => lo <= depth && depth <= hi && has(a) && has(b));
    const trips = (P.trips || []).filter(t => t.lo <= depth && depth <= (t.hi || 3));
    frame(depth === 1 ? 'What it is made of' : depth === 2 ? 'The parts, and who talks to whom' : 'The same parts, as files', `<svg class="wires" aria-hidden="true"></svg>${P.rows.filter(r => r.boxes.some(seen)).map(r => `<section><h3>${r.name}</h3><div>${r.boxes.filter(seen).map(b => `<button type="button" class="part ${b.m ? 'm' : ''}" data-b="${b.id}"${T.tip(b.t, depth > 1 ? b.f || '' : '')}>${T.icon(b.i)}<span>${T.esc(b.n)}</span>${depth === 3 && b.f ? `<small>${T.esc(b.f.replace(/\/$/, '').split('/').pop())}</small>` : ''}</button>`).join('')}</div></section>`).join('')}<span class="pill ride gone"></span>`, trips.length ? `<div class="pick"><span class="dim">Follow</span>${trips.map((t, i) => `<button type="button" data-trip="${i}">${t.n}</button>`).join('')}</div>` : '');
    const s = $('.stage'), pill = $('.ride'), svg = $('.wires'), el = k => $(`[data-b="${k}"]`); s.classList.add('map');
    const draw = () => {
      if (!svg.isConnected) return removeEventListener('resize', draw);
      const o = s.getBoundingClientRect(); svg.setAttribute('viewBox', `0 0 ${o.width} ${o.height}`);
      const told = new Set(), words = [];
      const say = (t, w, x, y, side = '') => { const n = t.length * 7; if (side === 'start' && x + n > o.width) [x, side] = [o.width - 2, 'end']; if (side === 'end' && x < n) [x, side] = [2, 'start']; while (words.some(([p, q, n]) => Math.abs(p - x) < (n + t.length) * 3.9 && Math.abs(q - y) < 13)) y += 13; words.push([x, y, t.length]); return `<text data-w="${w}" x="${x}" y="${y}" text-anchor="${side || 'middle'}">${t}</text>`; };
      let labels = '';
      svg.innerHTML = wires.map(([a, b, t], n) => {
        if (told.has(`${b} ${t}`)) t = ''; else told.add(`${b} ${t}`);
        const p = el(a).getBoundingClientRect(), q = el(b).getBoundingClientRect(), x = p.left + p.width / 2 - o.left, u = q.left + q.width / 2 - o.left, flat = Math.abs(p.top - q.top) < 20, down = q.top > p.top;
        const beside = flat && Math.abs(x - u) < (p.width + q.width) / 2 + 40, y = flat ? p.bottom - o.top : (down ? p.bottom : p.top) - o.top, v = flat ? y : (down ? q.top : q.bottom) - o.top, m = (y + v) / 2;
        // a wire that passes a row goes round it, on the nearer side
        const lo = Math.min(p.bottom, q.bottom), hi = Math.max(p.top, q.top), mid = flat ? [] : $$('.part').map(e => e.getBoundingClientRect()).filter(r => r.top > lo - 4 && r.bottom < hi + 4);
        if (mid.length) {
          const R = Math.max(...mid.map(r => r.right)) - o.left + 16 + n % 5 * 7, L = Math.min(...mid.map(r => r.left)) - o.left - 16 - n % 5 * 7, right = Math.abs(R - x) + Math.abs(R - u) <= Math.abs(L - x) + Math.abs(L - u) || L < 4, g = right ? Math.min(R, o.width - 4) : L;
          const dy = down ? 1 : -1, a1 = y + dy * 24, b1 = v - dy * 24, round = `M${x} ${y}C${x} ${a1} ${g} ${y + dy * 8} ${g} ${a1 + dy * 14}L${g} ${b1 - dy * 14}C${g} ${v - dy * 8} ${u} ${b1} ${u} ${v}`;
          if (t) labels += say(t, `${a} ${b}`, g + (right ? 6 : -6), (a1 + b1) / 2, right ? 'start' : 'end');
          return `<g data-w="${a} ${b}"><path d="${round}"/><path class="run" d="${round}"/></g>`;
        }
        const d = beside ? `M${x < u ? p.right - o.left : p.left - o.left} ${p.top + p.height / 2 - o.top}H${x < u ? q.left - o.left : q.right - o.left}` : flat ? `M${x} ${y}C${x} ${y + 26} ${u} ${y + 26} ${u} ${y}` : `M${x} ${y}C${x} ${m} ${u} ${m} ${u} ${v}`;
        if (t && !flat) labels += say(t, `${a} ${b}`, x + (u - x) * 0.3, y + (v - y) * 0.42);
        return `<g data-w="${a} ${b}"><path d="${d}"/><path class="run" d="${d}"/></g>`;
      }).join('') + labels;
    };
    const rest = 'Point at a part, or tap it, to see what it talks to'; let held = null;
    const look = k => {
      const near = new Set(k ? wires.filter(w => w[0] === k || w[1] === k).flatMap(w => w.slice(0, 2)).concat(k) : []);
      s.classList.toggle('far', !!k); $$('.part').forEach(b => { b.classList.toggle('near', near.has(b.dataset.b)); b.classList.toggle('on', b.dataset.b === k); });
      $$('.wires [data-w]').forEach(g => g.classList.toggle('near', !!k && g.dataset.w.split(' ').includes(k)));
      const b = all.find(x => x.id === k); cap(b ? `<b>${T.esc(b.n)}</b> ${T.esc(b.t)}` : rest);
    };
    $$('.part').forEach(b => { const free = e => e.pointerType === 'mouse' && pill.classList.contains('gone'); b.onpointerenter = e => free(e) && look(b.dataset.b); b.onpointerleave = e => free(e) && look(held); b.onclick = () => { turn++; pill.classList.add('gone'); $$('.part').forEach(x => x.classList.remove('past')); held = held === b.dataset.b ? null : b.dataset.b; look(held); }; });
    // one thing, followed from part to part along the wires
    const follow = async i => {
      const ids = trips[i].path.filter(has); $$('[data-trip]').forEach((b, n) => b.setAttribute('aria-pressed', String(n === i))); held = null; look(null); $$('.part').forEach(b => b.classList.remove('past'));
      pill.innerHTML = T.esc(trips[i].what); pill.className = 'pill ride'; pill.style.transition = 'none';
      const put = (x, y) => { const w = pill.offsetWidth / 2; pill.style.left = `${Math.max(w, Math.min(s.clientWidth - w, x))}px`; pill.style.top = `${y}px`; };
      const r0 = el(ids[0]).getBoundingClientRect(), o0 = s.getBoundingClientRect(); put(r0.left + r0.width / 2 - o0.left, r0.bottom - o0.top);
      for (const [n, k] of ids.entries()) {
        const line = n && ($(`[data-w="${ids[n - 1]} ${k}"] path`) || $(`[data-w="${k} ${ids[n - 1]}"] path`));
        if (line) { const back = line.parentNode.dataset.w.startsWith(`${k} `), len = line.getTotalLength(), steps = T.still ? 1 : Math.max(10, Math.round(Math.min(len, 420) / 9)); for (let q = 0; q <= steps; q++) { const e = q / steps, pt = line.getPointAtLength(len * (back ? 1 - e : e)); put(pt.x, pt.y); await sleep(16); } }
        $$('.part').forEach(b => b.classList.toggle('on', b.dataset.b === k)); el(k).classList.add('past');
        const b = all.find(x => x.id === k); cap(`<b>${T.esc(b.n)}</b> ${T.esc(b.t)}`); await sleep(1050);
      }
      pill.classList.add('gone'); await sleep(900); $$('.part').forEach(b => b.classList.remove('on', 'past')); look(null);
    };
    $$('[data-trip]').forEach((b, i) => { b.onclick = () => go(() => follow(i)); });
    draw(); addEventListener('resize', draw); if (document.fonts) document.fonts.ready.then(draw); look(null); if (trips.length && !T.still) go(async () => { await sleep(1200); await follow(0); });
  }

  // ------------------------------------------------ the code itself, function by function
  const PY = /(#.*$)|('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")|\b(def|for|in|if|else|elif|return|not|and|or|with|as|lambda|None|True|False|is|raise|continue|break)\b|\b([A-Za-z_]\w*)(?=\()/g;
  const paint = l => { let out = '', at = 0; for (const m of l.matchAll(PY)) { out += T.esc(l.slice(at, m.index)) + `<i class="${m[1] ? 'co' : m[2] ? 'st' : m[3] ? 'kw' : 'fn'}">${T.esc(m[0])}</i>`; at = m.index + m[0].length; } return out + T.esc(l.slice(at)); };
  function walk(W, lab, commit) {
    const names = [...W.map(w => w.n), 'Try it yourself'];
    const open = i => { if (i === W.length) { turn++; SCENES[lab](); const h = $('h2'); h.insertAdjacentHTML('afterend', tabs(i)); } else run(i); wire(); };
    const tabs = i => `<div class="pick" id="ways">${names.map((n, k) => `<button type="button" data-way="${k}" aria-pressed="${k === i}">${n}</button>`).join('')}</div>`;
    const wire = () => $$('[data-way]').forEach(b => { b.onclick = () => { open(+b.dataset.way); $(`[data-way="${b.dataset.way}"]`).focus(); }; });
    const run = i => {
      const steps = W[i].steps;
      frame('The code that runs, in order', `<div class="ide"><ol class="calls">${steps.map((s, k) => `<li style="--d:${s.d}"><button type="button" data-step="${k}"${T.tip(s.say, s.f)}>${T.esc(s.fn)}</button></li>`).join('')}</ol><div class="pane"><div class="tab"></div><pre></pre><p class="ret"></p></div></div><div class="pick"><button type="button" class="again">Run again</button></div>`, tabs(i));
      const see = async (k, play) => {
        const s = steps[k]; $$('.calls button').forEach((b, n) => { b.classList.toggle('on', n === k); b.classList.toggle('past', n < k); b.classList.toggle('now', n === k); });
        $('.tab').innerHTML = `<a href="${T.repo}/blob/${commit}/${T.esc(s.f)}#L${s.line}" target="_blank" rel="noopener">${T.esc(s.f)}<span>:${s.line}</span></a>`;
        $('.pane pre').innerHTML = s.code.map((l, n) => `<span style="--i:${n}"><b>${s.line + n}</b>${paint(l) || ' '}</span>`).join(''); $('.ret').innerHTML = ''; cap(s.say);
        if (!play) { $('.ret').innerHTML = s.out ? `→ ${T.esc(s.out)}` : ''; return; }
        for (const l of $$('.pane pre span')) { $$('.pane pre span').forEach(x => x.classList.toggle('hot', x === l)); await sleep(s.code.length > 8 ? 230 : 420); }
        $$('.pane pre span').forEach(x => x.classList.remove('hot')); if (s.out) $('.ret').innerHTML = `<span class="new">→ ${T.esc(s.out)}</span>`; await sleep(1500);
      };
      const all = async () => { for (let k = 0; k < steps.length; k++) await see(k, true); $$('.calls button').forEach(b => { b.classList.remove('now'); b.classList.add('past'); }); cap('Tap a function to read it. Its name opens the file'); };
      $$('[data-step]').forEach(b => { b.onclick = () => { turn++; see(+b.dataset.step, false); }; }); $('.again').onclick = () => go(all);
      if (T.still) see(0, false); else go(all);
    };
    open(0);
  }

  const SCENES = {
    // ================================================================ the engine
    // One sentence, followed to the calendar. Both prompts are real runs, held by a test. A step: [station, what happens to which card, caption]
    prompts: () => {
      const LINE = [['repair', 'Repair', 'pen', 'Fillers out, names put right'], ['clear', 'One ask?', 'tap', 'Can the rules answer it alone?'], ['split', 'Split', 'cut', 'One card for each thing, and its dates'], ['read', 'Read', 'find', 'Rules first. The model only for what they leave'], ['check', 'Check', 'check', 'Did you really say that?'], ['save', 'Save', 'data', 'The one place that writes']];
      const RUNS = [
        { name: 'A simple prompt', say: [['x', 'um, '], ['', 'book '], ['a', 'lunch with Ada on Tuesday at 1pm']], old: '',
          cards: [{ k: 'a', kind: 'Event', icon: 'data', title: 'Lunch with Ada', when: 'Tuesday, 13:00–14:00', by: 'rules', label: 'Social', day: 1, put: '13:00 Lunch with Ada' }],
          steps: [['', 'say', 'You say it, or type it'], ['repair', 'clean', '“um” goes. Names you taught it are put right'], ['clear', 'build a', 'One clear ask. The rules are sure: <b>1.00</b>, and 0.80 is enough. No model'], ['save', 'put a', 'In your calendar at once'], ['check', 'ok a', 'Checked right behind: every word was yours']] },
        { name: 'A complex prompt', say: [['x', 'um, '], ['a', 'book piano every Tuesday at 5pm until the end of January'], ['', ', '], ['b', 'remind me to buy milk on Monday'], ['', ', and '], ['c', 'cancel the gym on Thursday']], old: '18:00 Gym',
          cards: [{ k: 'a', kind: 'Repeating event', icon: 'data', title: 'Piano', when: 'Tuesdays, 17:00–18:00, to 31 January', by: 'rules', label: 'Personal', day: 1, put: '17:00 Piano ↻' }, { k: 'b', kind: 'To-do', icon: 'check', title: 'Buy milk', when: 'Monday', by: 'rules', label: 'Groceries', day: 0, put: '☐ Buy milk' }, { k: 'c', kind: 'Cancel', icon: 'cut', title: 'Gym', when: 'Thursday', by: 'model', label: '', day: 3, put: '' }],
          steps: [['', 'say', 'Three things in one breath'], ['repair', 'clean', '“um” goes. The rest is yours'], ['clear', 'count', 'More than one ask: the longer road'], ['split', 'split', 'One card for each'], ['split', 'dates', 'Days, hours and repeats: worked out by code'], ['read', 'build a b', 'The rules build two'], ['save', 'put a b', 'Those two are saved now. Nobody waits for the model'], ['read', 'build c', 'The model reads the one the rules left'], ['check', 'ok a b c', 'Every field is held against your words'], ['save', 'put c', 'Three changes, one sentence']] }];
      frame('One sentence, all the way to your calendar', `<div class="told"></div><div class="rail">${LINE.map(([k, n, i, t]) => `<button type="button" data-st="${k}" class="${k === 'read' ? 'm' : ''}"${T.tip(t, T.file(k))}><i>${T.icon(i)}</i>${n}</button>`).join('')}</div><div class="asks"></div><div class="days">${['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(d => `<div><b>${d}</b></div>`).join('')}</div>`, buttons(RUNS.map(r => r.name), 0));
      let run = RUNS[0], now = 0; const card = k => $(`.ask[data-k="${k}"]`), seg = k => $(`.told [data-k="${k}"]`), one = k => run.cards.find(c => c.k === k);
      const lay = () => {
        $('.told').className = 'told'; $('.told').innerHTML = run.say.map(([k, t]) => k === 'x' ? `<s>${t}</s>` : k ? `<span data-k="${k}">${t}</span>` : `<em>${t}</em>`).join('');
        $('.asks').innerHTML = run.cards.map(c => `<div class="ask ${c.by === 'model' ? 'm' : ''}" data-k="${c.k}"><small>${T.icon(c.icon)}${c.kind}</small><b>${c.title}</b><span class="when">${c.when}</span><span class="by"${T.tip(c.by === 'model' ? 'Its answer must fit a form, and your words' : 'No model needed')}>${c.by}</span><span class="tick">✓ you said it</span>${c.label ? `<span class="tag">${c.label}</span>` : ''}</div>`).join('');
        $$('.days>div').forEach((d, i) => { d.querySelectorAll('span').forEach(x => x.remove()); if (run.old && i === 3) d.insertAdjacentHTML('beforeend', `<span class="was">${run.old}</span>`); });
      };
      // what a step leaves behind; with `move`, how it gets there
      const step = async (n, move) => {
        const [at, what, words] = run.steps[n], [verb, ...ks] = what.split(' '), t = $('.told'), seen = run.steps.slice(0, n + 1).map(x => x[0]);
        $$('.rail button').forEach(b => { b.classList.toggle('on', b.dataset.st === at); b.classList.toggle('past', seen.includes(b.dataset.st)); }); cap(words);
        if (verb === 'clean') t.classList.add('clean');
        if (verb === 'count' || verb === 'build') t.classList.add('split');
        if (verb === 'dates') $$('.ask').forEach(c => c.classList.add('dated'));
        for (const k of verb === 'split' ? run.cards.map(c => c.k) : ks) {
          const c = card(k), it = one(k), d = $$('.days>div')[it.day];
          if (verb === 'split' || verb === 'build') { if (move && !c.classList.contains('in')) await fly(it.title, seg(k), c); c.classList.add('in'); }
          if (verb === 'build') { if (move && it.by === 'model') { c.classList.add('think'); await sleep(1400); c.classList.remove('think'); } c.classList.add('dated', 'built'); if (move) await sleep(300); }
          if (verb === 'ok') { c.classList.add('sure'); if (move) await sleep(350); }
          if (verb === 'put') { if (move) await fly(it.put || 'cancel', c, d, it.put ? 'ok' : 'bad'); c.classList.add('filed'); if (it.put) d.insertAdjacentHTML('beforeend', `<span class="new ${k}">${it.put}</span>`); else d.querySelector('.was').classList.add('gone'); }
        }
      };
      const show = n => { now = n; lay(); for (let k = 0; k <= n; k++) step(k); };
      const play = async () => { show(0); await sleep(1900); while (now < run.steps.length - 1) { now++; await step(now, true); await sleep(1700); } };
      $$('[data-st]').forEach(b => { b.onclick = () => { const hit = x => x[0] === b.dataset.st, on = run.steps.findIndex((x, i) => i > now && hit(x)), n = on < 0 ? run.steps.findIndex(hit) : on; turn++; if (n < 0) cap('Not needed: the rules were sure'); else show(n); }; });
      choose(async i => { run = RUNS[i]; if (T.still) show(run.steps.length - 1); else await play(); });
    },
    roads: () => road({ title: 'Two roads to your calendar. Pick a command.', cols: 6, rows: 3,
      boxes: { repair: [0, 0, 'Repair', 'pen', '', 'Fixes misheard words, and names you taught it'], clear: [1, 0, 'Rules', 'tap', '', 'One clear ask? Then no model is needed'], split: [2, 1, 'Split', 'cut', '', 'One piece for each thing you asked'],
        read: [3, 1, 'Read', 'find', 'm', 'Rules first. The model only for what is left'], check: [4, 1, 'Check', 'check', '', 'Every field is held against your words'], save: [5, 0, 'Save', 'data', '', 'One place writes to the calendar'] },
      lines: ['repair>clear', 'clear>save', 'clear>split', 'split>read', 'read>check', 'check>save', 'check!split'], via: { 'clear>split': [[1, 1]], 'check>save': [[5, 1]], 'save>check': [[5, 1]], 'check!split': [[4, 2], [2, 2]] },
      runs: [
        { name: 'Dentist tomorrow at 4', path: [['repair', 'dentist tomorrow at 4', 'Nothing to repair'], ['clear', 'one clear ask', 'The fast road: no model'], ['save', 'dentist, 16:00 ✓', 'You see it at once'], ['check', 'was it right?', 'Checked behind your back', 'ok']] },
        { name: 'Gym at 6 and buy milk', path: [['repair', 'gym at 6 and buy milk', 'Nothing to repair'], ['clear', 'two asks', 'Not one clear ask: the long road'], ['split', 'gym at 6 ┊ buy milk', 'Two pieces, read one by one'], ['read', 'event ┊ to-do', 'The rules read both. The model rests'], ['check', 'you said both ✓', 'Nothing made up'], ['save', 'gym 18:00 ┊ milk ✓', 'Two things, one sentence', 'ok']] },
        { name: 'A check fails', path: [['repair', 'gym, and then buy milk', 'Say it was split badly'], ['clear', 'more than one', 'The long road'], ['split', 'only one piece', 'A miss'], ['read', '“gym and then buy milk”', 'One event with a strange name'], ['check', 'two asks in one name!', 'Caught', 'bad'], ['split', 'gym ┊ buy milk', 'Reworded, and tried again. Three times at most'], ['read', 'event ┊ to-do', 'Now it reads well'], ['check', 'you said both ✓', 'Passed'], ['save', 'gym ┊ milk ✓', 'Right in the end', 'ok']] }] }),
    trace: () => {
      const files = ['ingest', 'fastrule', 'segmentation', 'decompose_validate', 'llmjudge', 'label'];
      const RUNS = [['book the dentist tomorrow at 4pm', [[0, 'text', 'book the dentist tomorrow at 4pm'], [1, 'rule_confidence', '1.00: handled'], [1, 'intent', 'create_event · dentist · 2026-09-10 · 16:00'], [5, 'labels', 'Health'], [5, 'messages', 'Created event dentist, Thursday, 4 PM to 5 PM'], [4, 'findings', 'none, looked at after you were answered']]],
        ['book the gym at 6 and remind me to buy milk', [[0, 'text', 'book the gym at 6 and remind me to buy milk'], [1, 'rule_confidence', '0.63: deferred, clause-coordination'], [2, 'items[0]', 'event · book the gym · today at 6'], [2, 'items[1]', 'task · remind me to buy milk · today'], [3, 'items[0].slots', '2026-09-09 · 18:00'], [1, 'items[0].intent', 'create_event · gym'], [1, 'items[1].intent', 'create_todo · buy milk'], [4, 'findings', 'none'], [5, 'items[1].labels', 'Groceries'], [5, 'messages', 'gym, 6 PM to 7 PM ┊ buy milk, added']]]];
      frame('One object walks through the folders. Two real recordings.', `<div class="two"><div class="files">${files.map((f, i) => `<span${T.tip(['Repairs the words', 'Reads one clear ask by rule', 'Splits a sentence into asks', 'Settles dates and times, blocks what may not be', 'Holds every field against your words', 'Colour and tags'][i], `assistant/engine/${f}/`)}>${f}/</span>`).join('')}</div><div class="state"><b${T.tip('The one object every stage reads and adds to', 'assistant/engine/state.py')}>EngineState</b><div></div></div></div>`, buttons(RUNS.map(r => r[0]), 0));
      choose(async i => {
        const out = $('.state>div'); out.innerHTML = ''; cap('assistant/engine/');
        for (const [f, k, v] of RUNS[i][1]) {
          const tab = $$('.files span')[f]; $$('.files span').forEach(x => x.classList.toggle('on', x === tab));
          await fly(k, tab, out); out.insertAdjacentHTML('beforeend', `<p class="new"><u>${k}</u> <span class="type">${v}</span></p>`); await sleep(750);
        }
      });
    },
    verdicts: () => {
      const V = [['same', 'Lunch with Ada · 13:00', 'Lunch with Ada · 13:00', 'The phone swaps its copy for the real one'], ['changed', 'Lunch · 13:00', 'Lunch with Ada · 13:00', 'You are told it was read differently'], ['pending', 'Lunch with Ada · 13:00', '', 'Its model is busy. The phone keeps its own and asks later'], ['deferred', '', 'Lunch with Ada · 13:00', 'The phone could not read it. It waited']];
      frame('The main computer’s verdict. Send each one.', `<div class="two"><div class="state" id="ph"><b>Phone</b><div></div></div><div class="state" id="mn"><b>Main computer</b><div></div></div></div>`, buttons(V.map(v => v[0]), 0));
      choose(async i => {
        const [k, mine, its, say] = V[i], ph = $('#ph>div'), mn = $('#mn>div'), row = (t, c = '') => `<p class="card new ${c}">${t}</p>`;
        ph.innerHTML = mine ? row(`${mine}<br><small class="dim">its own copy</small>`, 'draft') : row('not sure', 'no'); mn.innerHTML = ''; cap('assistant/offline/'); await sleep(900);
        await fly('{ text, items }', ph, mn); mn.innerHTML = its ? row(its) : row('model busy', 'no'); await sleep(900);
        await fly(`{ verdict: <b>${k}</b> }`, mn, ph, k === 'same' ? 'ok' : k === 'changed' ? 'bad' : '');
        cap(say); if (its) ph.innerHTML = row(`${its} ✓`);
        if (k === 'pending') { await sleep(2200); mn.innerHTML = row(mine); await fly('done now', mn, ph, 'ok'); ph.innerHTML = row(`${mine} ✓`); cap('It has run: swapped'); }
      });
    },
    ladder: () => road({ title: 'A model needs a place. How full is the computer?', cols: 6, rows: 1,
      boxes: { there: [0, 0, 'Already there?', 'check', '', 'Nothing to load: it answers'], one: [1, 0, 'One card?', 'chip', '', 'The one with the most room'], split: [2, 0, 'Shared?', 'cut', '', 'With more than one card, and only when no single one holds it'], room: [3, 0, 'Make room', 'tap', '', 'The longest unused leaves. The command model last'], lend: [4, 0, 'Another computer?', 'laptop', '', 'Any you allow to lend its model'], wait: [5, 0, 'Wait', 'flag', '', 'And it says why. Never the processor'] },
      lines: ['there>one', 'one>split', 'split>room', 'room>lend', 'lend>wait'],
      runs: [['Just used', 1], ['Plenty of room', 2], ['A big model', 3], ['Full of old models', 4], ['Full, but lent one', 5], ['Another program is on', 6]].map(([name, n]) => ({ name, path: ['there', 'one', 'split', 'room', 'lend', 'wait'].slice(0, n).map((k, i) => i === n - 1 ? [k, n === 6 ? 'waiting…' : 'here ✓', ['It answers right away', 'It fits on one card', 'Shared, if you have more than one card', 'An old one left, this one moved in', 'It runs over there', 'Clear commands still work: rules need no model'][i], n === 6 ? 'bad' : 'ok'] : [k, 'no', ['Not loaded', 'No card holds it alone', 'Not even together', 'Nothing may leave', 'Nobody lends one'][i]]) })) }),
    setup: () => {
      const KIND = { pc: ['PC', 'pc'], mac: ['Mac', 'laptop'], iphone: ['iPhone', 'phone'], ipad: ['iPad', 'phone'], android: ['Android', 'phone'] };
      const CARDS = [['RTX 4060', 8], ['RTX 3060', 12], ['RTX 4070', 12], ['RTX 4080', 16], ['RTX 3090', 24], ['RTX 4090', 24], ['RTX 5090', 32], ['Radeon 7900 XTX', 24, 'amd']], MEM = [8, 16, 24, 32, 48, 64, 96, 128];
      const ROWS = [['cmd', 'Commands', 'chat'], ['tr', 'Translate', 'globe'], ['chat', 'Chat', 'stack'], ['jude', 'Jude', 'file'], ['photo', 'Photo search', 'find']];
      const card = n => { const c = CARDS.find(x => x[0] === n); return { name: n, gb: c[1], kind: c[2] || 'nvidia', used: 0 }; };
      const START = [['PC + iPhone', () => [dev('pc', [card('RTX 4070')]), dev('iphone')]], ['iPhone + iPad only', () => [dev('iphone'), dev('ipad')]], ['2 PCs + Mac + iPhone', () => [dev('pc', [card('RTX 3090')]), dev('pc', [card('RTX 4060')]), dev('mac'), dev('iphone')]]];
      let ids = 0, S, held, fresh = 0, todo = [1, 2, 3], began = 0;
      const dev = (kind, cards = []) => ({ id: ++ids, kind, cards, mem: 16, name: '' });
      const name = d => T.esc(d.name || (S.devs.filter(x => x.kind === d.kind).length > 1 ? `${KIND[d.kind][0]} ${S.devs.filter(x => x.kind === d.kind).indexOf(d) + 1}` : KIND[d.kind][0]));
      const pcs = () => S.devs.filter(isHost), main = () => S.devs.find(d => d.id === S.main), phones = () => S.devs.filter(d => d.kind === 'iphone' || d.kind === 'ipad');
      const load = i => { S = { devs: START[i][1](), on: S ? S.on : { cmd: true, tr: true, chat: true, jude: false, photo: false }, off: false }; S.main = (pcs()[0] || {}).id; };
      load(0);
      frame('Build your own setup', '<div class="rigs"></div>', `<ol class="guide"></ol><div class="pick starts"><span class="dim">Start from</span>${START.map((s, i) => `<button type="button" data-start="${i}">${s[0]}</button>`).join('')}</div><div class="pick steps"></div>`);
      $('.cap').insertAdjacentHTML('afterend', '<div class="gets"></div><p class="better"></p><p class="dim small">Model sizes are rounded. Another computer lends its model only if you allow it.</p>');
      const done = n => { todo = todo.filter(x => x !== n); guide(); };
      const guide = () => {
        if (!pcs().length) todo = todo.filter(x => x !== 2);
        const say = { 1: 'Pick a start, or add devices', 2: 'Set your card, or its memory', 3: 'Press ▶ and watch it run' };
        $('.guide').innerHTML = todo.map((n, i) => `<li class="${i ? '' : 'now'}"><b>${n}</b> ${say[n]}</li>`).join(''); box.dataset.step = todo[0] || 0;
      };

      const spot = (d, w) => d.kind === 'mac' ? 'shared memory' : w === 'all' ? `shared over ${d.cards.length} cards` : d.cards.length > 1 ? `card ${+w + 1}` : 'graphics card';
      const LOOK = { ok: '✓', turns: '⇄', small: '✓', rules: '◐', tight: '!', no: '✕' };
      // one result in words: where, and why it is not simply fine
      function words(k, r) {
        const at = r.at && S.devs.find(d => d.id === r.at), where = r.phones ? phones().map(name).join(', ') + (r.phones > 1 ? ', each by itself' : '') : at ? `${name(at)}, ${r.where === 'cpu' ? 'its processor' : r.where === 'rules' ? 'by rules' : spot(at, r.where)}` : '';
        const why = { none: 'Add a computer: it needs a bigger model than a phone has', off: 'Waits for the main computer', room: `No card has ${r.m ? MODEL[r.m][1] : 0} GB to spare, and a processor is never used`, turns: `Takes turns with ${(r.with || []).map(x => ROWS.find(y => y[0] === x)[1]).join(', ').replace(/, ([^,]*)$/, ' and $1')}`, borrow: 'No room for a larger model: uses the one for commands', tight: 'More than this Mac holds at once', rules: 'Clear ones only: no room for the model', phone: r.phones > 1 ? 'Not kept in step: that takes a computer' : '', app: 'There is no Android app yet', helps: 'No room on the main computer, so this one helps' }[r.why] || '';
        return { where, why };
      }
      const model = (k, r) => k === 'photo' ? 'small models' : k === 'cmd' && r.phones ? 'rules, and Apple’s own model' : r.m ? `${MODEL[r.m][0]} · ${MODEL[r.m][1]} GB` : k === 'chat' ? 'up to 19.7 GB' : `${MODEL[k === 'tr' ? 'tr' : 'cmd'][1]} GB`;
      const cell = (k, r) => { const { where, why } = words(k, r); return `<i class="st s-${r.state}">${LOOK[r.state]}</i><span>${where || (r.state === 'no' ? 'Does not run' : '')}${why ? `<small>${why}</small>` : ''}</span>`; };

      function paint() {
        S.devs.filter(isHost).forEach(d => (d.kind === 'mac' ? [{ gb: d.mem, used: 0 }] : d.cards).forEach((c, i) => {
          const el = $(`[data-fill="${d.id}.${i}"]`), keep = d.kind === 'mac' ? 0 : reserve(c, i) / 1024, put = (q, m, t) => { const e = el.querySelector(q); e.style.width = `${Math.min(100, m / c.gb * 100)}%`; e.textContent = m >= 1 ? t || +m.toFixed(1) : ''; return m; };
          let used = put('.game', c.used); Object.keys(MODEL).forEach(m => { used += put(`.${m}`, (held[d.id] || []).filter(h => h.model === m).flatMap(h => h.parts).filter(p => p[0] === String(i)).reduce((n, p) => n + p[1] / 1024, 0)); });
          put('.keep', Math.min(keep, Math.max(0, c.gb - used)), ' '); el.classList.toggle('full', used > c.gb); el.setAttribute('aria-label', `${Math.round(used)} of ${c.gb} GB in use`);
        }));
        $$('.rig').forEach(r => r.classList.toggle('out', S.off && +r.dataset.rig === S.main));
      }
      function result() {
        const now = settle(S), off = pcs().length ? settle({ ...S, off: true }) : null; held = now.held;
        $('.gets').innerHTML = `<div class="get head"><span>What you get</span><span>${S.off ? 'Main computer off' : 'Now'}</span>${off ? `<span>${S.off ? '' : `If ${name(main())} is off `}<button type="button" data-off aria-pressed="${S.off}">${S.off ? 'Switch on' : 'Switch off'}</button></span>` : '<span></span>'}<span></span></div>${ROWS.map(([k, t, i]) => {
          const r = now.out[k];
          return `<div class="get ${r ? '' : 'idle'}"><label><input type="checkbox" data-on="${k}"${r ? ' checked' : ''}>${T.icon(i)}<span><b class="c-${k}">${t}</b><small>${r ? model(k, r) : 'off'}</small></span></label><div class="where">${r ? cell(k, r) : ''}</div><div class="where offs">${r && off && !S.off ? cell(k, off.out[k]) : ''}</div><button type="button" data-go="${k}"${r ? '' : ' disabled'} aria-label="Watch ${t}">▶</button></div>`; }).join('')}`;
        const b = S.off ? null : better(S); $('.better').innerHTML = b ? `${advice(b, now)} <button type="button" data-try>Try it</button>` : S.off ? '' : Object.values(now.out).some(r => 'no tight rules turns'.includes(r.state)) ? '' : 'Nothing waits: this setup runs all you turned on.';
        $$('[data-on]').forEach(x => { x.onchange = () => { S.on[x.dataset.on] = x.checked; change(); $(`[data-on="${x.dataset.on}"]`).focus(); }; });
        $$('[data-go]').forEach(x => { x.onclick = () => { done(3); go(() => watch(x.dataset.go)); }; });
        if ($('[data-off]')) $('[data-off]').onclick = () => { S.off = !S.off; change(); cap(S.off ? `${name(main())} is off. Press ▶ to see what still works` : 'Back on. What waited is read now, and every device agrees'); $('[data-off]').focus(); };
        if (b) $('[data-try]').onclick = () => { S = b.next; build(); };
      }
      function advice({ next, what }, now) {
        const then = settle(next).out, k = Object.keys(now.out).sort((a, c) => (rank(then[a]) - rank(now.out[a])) - (rank(then[c]) - rank(now.out[c])))[0], t = ROWS.find(x => x[0] === k)[1], d = S.devs.find(x => x.id === what.dev);
        const how = { more: `${what.gb} GB more on ${d && name(main())}${d && d.cards.length > 1 ? `, card ${what.card + 1}` : ''}`, card: `A ${what.gb} GB card${what.card ? ' more' : ''} in ${main() ? name(main()) : 'it'}`, mem: `${what.gb} GB of memory in ${main() ? name(main()) : 'it'}`, main: `Make ${d && name(d)} the main computer`, pc: `Add a PC with a ${what.gb} GB card` }[what.kind];
        return `<b>What would help:</b> ${how}, and ${t} ${then[k].state === 'ok' && now.out[k].state === 'turns' ? 'no longer takes turns' : now.out[k].state === 'small' || (k === 'chat' && now.out[k].m === 'mid') ? 'gets a larger model' : 'runs'}.`;
      }
      const change = () => { turn++; $$('.pill').forEach(p => p.remove()); cap(''); result(); paint(); };

      const cards = d => d.kind === 'mac' ? `<div class="slot"><label>Memory <select data-mem="${d.id}">${MEM.map(n => `<option value="${n}"${n === d.mem ? ' selected' : ''}>${n} GB</option>`).join('')}</select></label>${fill(d.id, 0)}</div>`
        : `${d.cards.map((c, i) => `<div class="slot"><div class="set"><label><span class="vh">Graphics card ${i + 1}</span><select data-card="${d.id}.${i}">${CARDS.map(x => `<option${x[0] === c.name ? ' selected' : ''} value="${x[0]}">${x[0]} · ${x[1]} GB</option>`).join('')}<option value="Custom"${c.name === 'Custom' ? ' selected' : ''}>Custom…</option></select></label>${c.name === 'Custom' ? `<label><input type="number" inputmode="decimal" min="1" max="200" step="any" value="${c.gb}" data-gb="${d.id}.${i}" aria-label="Memory in GB"> GB</label>` : ''}<button type="button" class="bye" data-less="${d.id}.${i}" aria-label="Take this card out">✕</button></div>${fill(d.id, i)}<label${T.tip('A game, a video editor. A big one makes the card keep 2 GB more free')}>Other programs use <input type="number" inputmode="decimal" min="0" max="200" step="any" value="${c.used}" data-used="${d.id}.${i}"> GB</label></div>`).join('')}${d.cards.length < 4 ? `<button type="button" class="more" data-more="${d.id}">+ Add a graphics card</button>` : ''}`;
      const fill = (d, i) => `<div class="fill" role="img" data-fill="${d}.${i}">${['game', ...Object.keys(MODEL)].map(k => `<div class="${k}" style="width:0"></div>`).join('')}<div class="keep" style="width:0"${T.tip(i ? 'Kept free: 1 GB' : 'Kept free: 1 GB, and 1.5 more for your screen')}></div></div>`;
      function build() {
        ids = Math.max(ids, ...S.devs.map(d => d.id));
        if (!main()) { S.main = (pcs()[0] || {}).id; S.off = false; }
        $('.steps').innerHTML = Object.entries(KIND).map(([k, [t]]) => { const n = S.devs.filter(d => d.kind === k).length; return `<span class="step"><button type="button" data-minus="${k}" aria-label="One ${t} fewer"${n ? '' : ' disabled'}>−</button><span>${t} <b>${n}</b></span><button type="button" data-plus="${k}" aria-label="One ${t} more"${S.devs.length > 7 ? ' disabled' : ''}>+</button></span>`; }).join('');
        $('.rigs').innerHTML = S.devs.map(d => `<div class="rig ${d.kind}${d.id === S.main ? ' main' : ''}${d.id > fresh ? ' new' : ''}" data-rig="${d.id}"><header>${T.icon(KIND[d.kind][1])}<input class="nm" data-name="${d.id}" value="${name(d)}" maxlength="14" aria-label="Name"><button type="button" class="bye" data-bye="${d.id}" aria-label="Take ${name(d)} away">✕</button></header>${isHost(d) ? `${d.id === S.main ? '<small class="tag">Main computer</small>' : `<button type="button" class="more" data-main="${d.id}">Make it the main one</button>`}${cards(d)}` : d.kind === 'android' ? '<p>No app for it yet</p>' : '<p>Reads and does commands itself</p>'}</div>`).join('') || '<p class="dim">Add a device to begin.</p>';
        fresh = ids;
        const on = (k, ev, f) => $$(`[data-${k}]`).forEach(x => { x[ev] = () => { const [a, i] = x.dataset[k].split('.'); f(x, S.devs.find(d => d.id === +a), +i, a); }; }), num = (x, lo) => Math.min(200, Math.max(lo, +x.value || lo));
        const redo = (n, f) => (...a) => { const at = document.activeElement, key = at && [...at.attributes].find(t => t.name.startsWith('data-')); f(...a); if (n) done(n); build(); const e = key && $(`[${key.name}="${key.value}"]`); if (e) e.focus(); };
        on('plus', 'onclick', redo(1, (x, d, i, k) => S.devs.push(dev(k, k === 'pc' ? [card('RTX 4060')] : [])))); on('minus', 'onclick', redo(1, (x, d, i, k) => S.devs.splice(S.devs.findLastIndex(q => q.kind === k), 1)));
        on('bye', 'onclick', redo(1, (x, d) => S.devs.splice(S.devs.indexOf(d), 1))); on('main', 'onclick', redo(0, (x, d) => { S.main = d.id; S.off = false; }));
        on('more', 'onclick', redo(2, (x, d) => d.cards.push(card('RTX 4060')))); on('less', 'onclick', redo(2, (x, d, i) => d.cards.splice(i, 1)));
        on('card', 'onchange', redo(2, (x, d, i) => { const was = d.cards[i]; d.cards[i] = x.value === 'Custom' ? { ...was, name: 'Custom', kind: 'nvidia' } : { ...card(x.value), used: was.used }; }));
        on('mem', 'onchange', redo(2, (x, d) => { d.mem = +x.value; }));
        on('gb', 'oninput', (x, d, i) => { d.cards[i].gb = num(x, 1); done(2); change(); }); on('used', 'oninput', (x, d, i) => { d.cards[i].used = num(x, 0); done(2); change(); });
        on('name', 'oninput', (x, d) => { d.name = x.value.trim(); change(); });
        change(); guide();
      }

      // one thing, through this setup
      async function watch(k) {
        const now = settle(S), r = now.out[k], ph = phones()[0], live = S.off ? pcs().filter(d => d.id !== S.main) : pcs(), from = ph || live.find(d => d.id !== S.main) || live[0], rig = d => $(`[data-rig="${d.id}"]`), hub = !S.off && main();
        const what = { cmd: '“lunch at 1”', tr: 'a document', chat: '“Free on Friday?”', jude: 'a question', photo: '“beach”' }[k], pulse = async d => { rig(d).classList.add('busy'); try { await sleep(1300); } finally { rig(d).classList.remove('busy'); } };
        $$('.busy').forEach(x => x.classList.remove('busy')); held = now.held; paint();
        if (!from) { cap(S.devs.length ? 'There is no Android app yet' : 'Add a device first'); return; }
        const at = r.at && S.devs.find(d => d.id === r.at), end = words(k, r);
        if (k === 'cmd' && ph) {
          cap(`${name(ph)} reads it and does it at once`); await fly(what, $(`[data-go="cmd"]`), rig(ph)); await pulse(ph);
          if (!hub) { cap(S.off ? 'Done there. Your words wait, and are read again when the main computer is back' : phones().length > 1 ? `Done, on ${name(ph)} only. A computer would pass it to the others` : 'Done. No computer needed'); return; }
          cap(`${name(hub)} reads it again: its reading stays`); await fly(what, rig(ph), rig(hub)); if (at && r.m) { held = use(S, now.held, at, 'cmd'); paint(); } await pulse(at || hub);
          await fly('lunch, 13:00 ✓', rig(hub), rig(ph), 'ok'); cap(r.state === 'rules' ? 'Rules read it. A harder one waits: no room for the model' : 'The same on every device'); return;
        }
        if (r.state === 'no') { await fly(what, $(`[data-go="${k}"]`), rig(from)); await fly('waits', rig(from), rig(from), 'bad'); cap(end.why); return; }
        const via = hub || at;
        if (from !== via) { cap(`${name(from)} sends it on`); await fly(what, rig(from), rig(via)); } else await fly(what, $(`[data-go="${k}"]`), rig(via));
        if (at !== via) { cap(`No room there, so ${name(at)} helps`); await fly(what, rig(via), rig(at)); }
        const was = (held[at.id] || []).map(h => h.model); if (r.m) { held = use(S, held, at, r.m); paint(); }
        const left = was.filter(m => !(held[at.id] || []).some(h => h.model === m)).map(m => ({ cmd: 'the model for commands', tr: 'the one for Translate' }[m] || 'the one for Chat'));
        cap(left.length ? `To make room, ${left.join(' and ')} leaves. It comes back when asked` : k === 'jude' ? 'It borrows the model for commands, and waits behind them' : r.where === 'rules' ? 'Rules read it, without a model' : `It runs on ${end.where}`); await pulse(at);
        await fly('done ✓', rig(at), rig(from), 'ok'); if (r.state === 'tight') cap('It would be slow: more than this Mac’s memory');
      }
      $$('[data-start]').forEach(b => { b.onclick = () => { load(+b.dataset.start); $$('[data-start]').forEach(x => x.setAttribute('aria-pressed', String(x === b))); done(1); build(); }; });
      $('[data-start]').setAttribute('aria-pressed', 'true'); fresh = ids; build();
    },
    // ================================================================ MACTranslate
    page: () => {
      const w = n => `<i class="word" style="width:${n}em"></i>`;
      const KINDS = [['PDF', 'doc', [['w', 9, 'Weekly plan'], ['k', '▧ picture', 'Pictures stay where they are'], ['w', 14, 'Meet at 10:30 in room 4'], ['w', 12, 'Bring your notes']], 'Shrunk to fit its old box, if longer'], ['Word', 'doc', [['w', 8, 'Weekly plan'], ['w', 14, 'Meet in <b>room 4</b>', 'Bold stays bold'], ['k', '¹', 'Footnote marks stay'], ['k', '▧ picture', 'Pictures stay']], 'Bold words and links are carried along'],
        ['Excel', 'sheet', [['w', 4, 'Rent'], ['k', '1,200', 'Numbers stay'], ['w', 5, 'Food'], ['k', '450', 'Numbers stay'], ['w', 4, 'Total'], ['k', '=SUM(B1:B2)', 'Formulas stay']], 'Only cells with words'], ['PowerPoint', 'slide', [['w', 8, 'Our plan'], ['k', '▧ design', 'The template stays'], ['w', 10, 'Three steps'], ['w', 12, 'Speaker notes too']], 'Slides, notes and charts'],
        ['Photo', 'doc scan', [['w', 10, 'Opening hours'], ['w', 12, 'Monday to Friday'], ['k', '✍︎ signature', 'Signatures, stamps and logos stay'], ['k', w(7) + ' ?', 'Not sure of it? Left as it was']], 'Tesseract reads it first']];
      frame('What moves, and what stays. Pick a file.', '<div class="two"><div class="sheetx"></div><div class="mill"></div></div>', buttons(KINDS.map(k => k[0]), 0));
      $('.mill').innerHTML = `${T.icon('globe')}<span>Gemma 4 12B</span>`;
      choose(async i => {
        const [, cls, parts, end] = KINDS[i], el = $('.sheetx'); el.className = `sheetx ${cls}`; cap('Words lift out. Tap anything that stays.');
        el.innerHTML = parts.map(([k, a, b]) => k === 'w' ? `<p data-w="${b}">${w(a)}</p>` : `<button type="button" class="kept" data-why="${T.esc(b)}">${a}</button>`).join('');
        $$('.kept').forEach(b => { b.onclick = () => { cap(b.dataset.why); b.classList.remove('nod'); b.getBoundingClientRect(); b.classList.add('nod'); }; });
        await sleep(800);
        for (const p of $$('[data-w]')) {
          p.classList.add('hole'); await fly(p.innerHTML, p, $('.mill')); $('.mill').classList.add('on'); await sleep(450); $('.mill').classList.remove('on');
          await fly(p.dataset.w, $('.mill'), p, 'ok'); p.classList.remove('hole'); p.innerHTML = p.dataset.w; p.classList.add('new');
        }
        cap(end);
      });
    },
    marks: () => {
      const good = 'Meet at <s>&lt;1&gt;</s>10:30<s>&lt;/1&gt;</s> in room 4 <s>&lt;x2/&gt;</s>', CHECKS = { marks: 'Every mark back, once', script: 'The right alphabet', repeats: 'The same words five times over', untranslated: 'A word nobody translated', numbers: 'Every number still there', length: 'Not far too short or long' }, order = Object.keys(CHECKS);
      const ways = [['Good', good], ['Lose 10:30', good.replace('10:30', '10'), 'numbers'], ['Lose a mark', good.replace(' <s>&lt;x2/&gt;</s>', ''), 'marks'], ['Leave it as it was', good.replace('Meet at', '~~~~').replace('in room', '~~~').replace(/~+/g, w => `<i class="word" style="width:${w.length}em"></i>`), 'script'], ['Get stuck', good.replace('room', 'room room room room room'), 'repeats']];
      frame('Break the model’s answer. Does the code notice?', `<p class="line"></p><div class="lamps">${order.map(c => `<span${T.tip(CHECKS[c], 'assistant/features/translate/checks.py')}>${c}</span>`).join('')}</div>`, buttons(ways.map(w => w[0]), 0));
      choose(async i => {
        const [, text, bad] = ways[i], line = $('.line'), lamps = $$('.lamps span'), clear = () => lamps.forEach(l => { l.className = ''; });
        const test = async wrong => { clear(); for (const l of lamps) { await sleep(280); l.className = l.textContent === wrong ? 'no' : 'yes'; } };
        line.innerHTML = text; line.className = `line new ${bad ? 'hurt' : ''}`; cap('<b>&lt;1&gt;</b> bold, a link &nbsp; <b>&lt;x2/&gt;</b> a picture, a footnote'); await test(bad);
        if (!bad) { cap('checks.py: no problem, no second opinion'); return; }
        cap(`problems() → "${bad}". Asked once more, told what was wrong`); await sleep(1500); await fly(`“${bad}”`, lamps[order.indexOf(bad)], line, 'bad');
        line.innerHTML = good; line.className = 'line new'; await test(); cap('Better the second time: kept. Still wrong? You are told');
      });
    },
    // ================================================================ MAChat
    windows: () => {
      const W = [['Events', 'What is on Tuesday?', 'Swim 08:00, lunch 13:00'], ['Free time', 'Free on Friday?', '12:00 to 14:00'], ['Totals', 'Hours of meetings?', '6 hours'], ['Find', 'Next dentist visit?', '12 January, 10:00'], ['Clashes', 'Does anything overlap?', 'Swim and the call, 30 min'], ['Holidays', 'When does Shabbat start?', 'Candles at 16:10'], ['Repeating', 'What repeats?', 'Swim, every Tuesday'], ['To-dos', 'What is overdue?', 'Two things'], ['Workouts', 'How often did I train?', '9 times'], ['Tracked time', 'How long on the garden?', '3 h 20 min'], ['Assignments', 'What is due?', 'An essay, on Sunday']];
      frame('Eleven windows on your week. Tap one.', `<p class="bubble me ask"></p><div class="wins">${W.map((x, i) => `<button type="button" data-p="${i}"${T.tip(`From ${i < 7 ? 'Calendar' : ['Tasks', 'Workout', 'Timer', 'Coursework'][i - 7]}, if you allow that tab`)}>${x[0]}</button>`).join('')}</div><p class="bubble ans"></p>`);
      choose(async i => {
        const [, q, a] = W[i], ans = $('.ans'); $$('.wins button').forEach(b => b.classList.remove('open')); $('.ask').textContent = q; ans.textContent = '•••'; ans.className = 'bubble ans wait'; cap('The model picks the window');
        await sleep(700); await fly(T.icon('find'), $('.ask'), $$('.wins button')[i]); $$('.wins button')[i].classList.add('open'); cap('Code looks, and does the sums'); await sleep(800);
        await fly(a, $$('.wins button')[i], ans, 'ok'); ans.className = 'bubble ans new'; ans.textContent = a; cap('The model only says it. It can look, never touch');
      });
    },
    loop: () => {
      const start = [['you', 'Free on Monday afternoon?'], ['model', 'free_time(day_start=12:00, day_end=18:00)'], ['code', '13:00–14:00 ┊ 15:00–18:00']];
      const R = [['It is right', [...start, ['model', 'From 13:00 to 14:00, and from 15:00.'], ['code', '13:00 ✓ 14:00 ✓ 15:00 ✓', 'ok']], 'Every time in it was in the rows'], ['It invents a time', [...start, ['model', 'From 13:00, and again at 16:30.'], ['code', '16:30 is in none of the data. Look again.', 'bad'], ['model', 'From 13:00 to 14:00, and from 15:00.'], ['code', '13:00 ✓ 14:00 ✓ 15:00 ✓', 'ok']], 'Asked to check, before you see it'],
        ['Another language', [...start, ['model', 'From 13:00 to 14:00, and from 15:00.'], ['code', 'From [#1] to [#2], and from [#3].'], ['model', '~~~ [#1] ~~ [#2] ~~~~ [#3].'], ['code', '~~~ 13:00 ~~ 14:00 ~~~~ 15:00.', 'ok']], 'Times are locked away while it translates'],
        ['In character', [...start, ['model', 'From 13:00 to 14:00, and from 15:00.'], ['code', '13:00 ✓ 14:00 ✓ 15:00 ✓', 'ok'], ['model', 'Look at all that room!'], ['code', 'No name, day or number in it: added after the answer', 'ok']], 'Plain answer first, then one line of its own']];
      frame('The talk behind the answer', '<div class="lanes"><b>code</b><b>model</b></div>', buttons(R.map(r => r[0]), 0));
      choose(async i => {
        const l = $('.lanes'); l.innerHTML = '<b>code</b><b>model</b>'; cap('chat.py: four rounds at most');
        for (const [who, t, how] of R[i][1]) { l.insertAdjacentHTML('beforeend', `<p class="${who} ${how || ''} new">${T.rich(t)}</p>`); await sleep(1250); }
        cap(R[i][2]);
      });
    },
    // ================================================================ MACPhotos
    funnel: () => {
      const DOTS = Array.from({ length: 72 }, (_, i) => ({ mine: i % 9 !== 4, ada: i % 3 === 0 || i % 7 === 0, summer: i % 4 < 2, beach: (i * 37 % 100) / 100 }));
      const on = [true, true, true], NAMES = ['with Ada', 'last summer', 'looks like a beach'];
      frame('Every dot is a photo. Switch the filters.', `<div class="dots">${DOTS.map(d => `<i class="${d.mine ? '' : 'shut'}"></i>`).join('')}</div>`, `<div class="pick">${NAMES.map((n, i) => `<button type="button" data-f="${i}" aria-pressed="true">${n}</button>`).join('')}</div>`);
      const dots = $$('.dots i');
      const play = async () => {
        const field = $('.dots'), W = field.clientWidth, H = field.clientHeight, cols = narrow() ? 12 : 18; let left = DOTS.map((d, i) => i);
        dots.forEach((d, i) => { d.className = DOTS[i].mine ? '' : 'shut'; d.style.left = `${(i % cols + 0.5) * W / cols}px`; d.style.top = `${(Math.floor(i / cols) + 0.5) * 30}px`; d.style.scale = 1; });
        cap(`${DOTS.length} photos`); await sleep(900);
        const drop = async (keep, say) => { const out = left.filter(i => !keep(DOTS[i])); left = left.filter(i => keep(DOTS[i])); out.forEach((i, n) => { dots[i].classList.add('out'); dots[i].style.top = `${H - 12 - n % 3 * 7}px`; }); cap(say(left.length)); await sleep(1200); };
        await drop(d => d.mine, n => `Folders you did not allow are never opened: ${n} left`);
        if (on[0]) await drop(d => d.ada, n => `Faces: ${n} with Ada`);
        if (on[1]) await drop(d => d.summer, n => `Dates: ${n} from last summer`);
        const order = [...left].sort((a, b) => on[2] ? DOTS[b].beach - DOTS[a].beach : a - b), step = Math.min(34, W / Math.min(order.length, cols + 2));
        order.forEach((i, n) => { const per = Math.max(1, Math.floor(W / step)); dots[i].style.left = `${(n % per + 0.6) * step}px`; dots[i].style.top = `${H / 2 - 20 + Math.floor(n / per) * 26}px`; if (on[2]) { dots[i].style.scale = 0.6 + 1.1 * DOTS[i].beach; dots[i].classList.toggle('best', n < 5); } });
        cap(on[2] ? 'CLIP lines them up: most like a beach first' : 'Newest first');
      };
      $$('[data-f]').forEach((b, i) => { b.onclick = () => { on[i] = !on[i]; b.setAttribute('aria-pressed', String(on[i])); go(play); }; }); go(play);
    },
    query: () => {
      const P = [['with Ada', '"people": ["Ada"]', 'p.id IN (SELECT photo_id FROM faces WHERE person_id = ?)', 'Ada'], ['last summer', '"date_from": "2026-06-01"', 'p.taken_at >= ?', '2026-06-01'], ['in Rome', '"places": ["Rome"]', '(p.place LIKE ? OR …)', '%Rome%']], on = [true, false, false];
      frame('Your words become a fixed search. Add some.', `<div class="two"><div class="state" id="form"><b${T.tip('Llama 3.1 8B fills it in. Kept only if you said it', 'assistant/photos/query.py')}>the form (model)</b><div></div></div><div class="state" id="sql"><b${T.tip('Joined from fixed pieces. Your words are only values', 'assistant/photos/query.py')}>the search (code)</b><div></div></div></div><div class="gb score"></div>${slider('w', 'Words found in its tags', 0, 3, 1)}${slider('l', 'Looks like it (CLIP)', 0, 1, 0.3, 0.05, 'A model that compares a picture with words')}`, `<div class="pick">${P.map((p, i) => `<button type="button" data-f="${i}" aria-pressed="${on[i]}">${p[0]}</button>`).join('')}</div>`);
      const score = ({ w, l }) => { const who = on[0] ? 0.1 : 0, all = 1 + w + who + 2 * l; said('w', w); said('l', l.toFixed(2)); $('.score').innerHTML = [[1, '1'], [w, `+${w}`], [who, ''], [2 * l, `+${(2 * l).toFixed(1)}`]].map(([n, t], i) => `<div class="s${i}" style="width:${n / 6.1 * 100}%">${n > 0.25 ? t : ''}</div>`).join('') + `<div class="f">score ${all.toFixed(1)}</div>`; };
      const show = async i => {
        $('#form>div').innerHTML = P.filter((p, n) => on[n]).map(p => `<p>${p[1]}</p>`).join('') || '<p class="dim">empty</p>';
        $('#sql>div').innerHTML = '<p>SELECT … FROM photos p</p>' + P.filter((p, n) => on[n]).map((p, n) => `<p class="${p === P[i] ? 'new' : ''}">${n ? 'AND' : 'WHERE'} ${T.esc(p[2]).replace('?', `<b class="q" data-q="${p[3]}">?</b>`)}</p>`).join('');
        score(read()); cap('The model never writes the search: your words only fill the ?');
        const q = P[i] && on[i] && $(`[data-q="${P[i][3]}"]`); if (q) { await sleep(300); await fly(P[i][3], $('#form>div'), q, 'ok'); q.classList.add('full'); }
      };
      $$('[data-f]').forEach((b, i) => { b.onclick = () => { on[i] = !on[i]; b.setAttribute('aria-pressed', String(on[i])); go(() => show(i)); }; });
      $$('[data-k]').forEach(x => { x.oninput = () => score(read()); }); go(() => show(0));
    },
    // ================================================================ Flashcards
    curve: () => {
      const R = [['Always “Good”', [3, 3, 3, 3]], ['Forgot once', [3, 3, 1, 3, 3]], ['“Hard” each time', [2, 2, 2, 2]], ['“Easy”', [4, 4]]];
      frame('Memory fades. Each “I knew it” makes it fade slower.', '<svg class="chart" viewBox="0 0 700 230" role="img" aria-label="Memory falls after each review, slower each time it was known"></svg>', buttons(R.map(r => r[0]), 0));
      choose(async i => {
        let s = null, d = null, day = 0; const seen = [];
        for (const g of R[i][1]) { [s, d] = T.after({ s, d }, g); if (g > 1) { seen.push([day, T.days(s), s]); day += T.days(s); } else seen.push([day, 0, s]); }
        const svg = $('.chart'), X = n => 20 + n / day * 660; svg.innerHTML = '<path class="due" d="M20 170H680"/><text x="20" y="194">9 in 10: time to see it again</text>'; cap('Seen for the first time');
        for (const [from, len, st] of seen) {
          if (!len) { svg.insertAdjacentHTML('beforeend', `<text class="bad" x="${X(from)}" y="22" text-anchor="middle">forgot</text>`); cap('Forgotten: back in 10 minutes, and the wait shrinks'); await sleep(1300); continue; }
          const y = n => 40 + (1 - (1 + 19 / 81 * n / st) ** -0.5) * 1300, pts = Array.from({ length: 25 }, (_, k) => `${X(from + len * k / 24).toFixed(1)} ${Math.min(172, y(len * k / 24)).toFixed(1)}`).join('L');
          svg.insertAdjacentHTML('beforeend', `<path class="mem" pathLength="1" d="M${pts}"/>${len / day < 0.09 ? '' : `<text x="${X(from + len / 2)}" y="32" text-anchor="middle">${T.span(len)}</text>`}`); await sleep(1300); cap(`Next time: after ${T.span(len)}`);
          svg.insertAdjacentHTML('beforeend', `<circle cx="${X(from + len)}" cy="170" r="7"/>`); await sleep(500);
        }
      });
    },
    formula: () => {
      frame('How likely is it that you still know it?', `<div class="fade card">Capital of France?<b>Paris</b></div><p class="eq"></p>${slider('n', 'Days since you saw it', 0, 120, 4)}${slider('s', 'Stability', 1, 60, 4, 1, 'Days until the chance is 90%. Each “Good” makes it grow')}`);
      live(({ n, s }) => { const r = (1 + 19 / 81 * n / s) ** -0.5; said('n', T.span(Math.max(1, n)).replace(/^1 day$/, n ? '1 day' : 'today')); said('s', `${s} days`); $('.fade b').style.cssText = `filter:blur(${((1 - r) * 14).toFixed(1)}px);opacity:${r.toFixed(2)}`; $('.eq').innerHTML = `(1 + 19/81 × ${n} / ${s})<sup>−0.5</sup> = <b class="${n < s ? 'yes' : 'nope'}">${Math.round(r * 100)}%</b>`; cap(n < s ? `Due in ${T.span(s - n)}, when it falls to 90%` : 'Due: show it now'); });
    },
    // ================================================================ Ranker
    race: () => {
      const C = [['1', 'Price', v => `€${v}`], ['2', 'Battery', v => `${v} h`], ['3', 'Weight', v => `${v} g`]]; let c = 0;
      frame('How many of the others does it beat? Tap a phone.', '<div class="line5"></div>', buttons(C.map(x => x[1]), 0));
      const draw = () => {
        const [k, , f] = C[c], up = k === '2', v = T.ROWS.map(r => r[k]), lo = Math.min(...v), hi = Math.max(...v);
        $('.line5').innerHTML = `<i></i>${T.ROWS.map((r, i) => `<button type="button" data-i="${i}" style="left:${8 + (up ? r[k] - lo : hi - r[k]) / (hi - lo) * 84}%">${r[0].slice(-1)}<small>${f(r[k])}</small></button>`).join('')}<em style="left:0">worst</em><em style="right:0">best</em>`;
        $$('.line5 button').forEach(b => { b.onclick = () => go(() => beat(+b.dataset.i)); });
      };
      const beat = async i => {
        const me = $(`.line5 [data-i="${i}"]`), row = T.ROWS[i], k = C[c][0], lost = T.ROWS.map((r, n) => n).filter(n => n !== i && (k === '2' ? T.ROWS[n][k] < row[k] : T.ROWS[n][k] > row[k]));
        $$('.line5 button').forEach(b => b.classList.remove('on', 'down')); me.classList.add('on'); cap(`${row[0]}…`);
        for (const n of lost) { await fly('beats', me, $(`.line5 [data-i="${n}"]`)); $(`.line5 [data-i="${n}"]`).classList.add('down'); }
        cap(`${row[0]} beats ${lost.length} of ${T.ROWS.length - 1}: <b>${T.beat(k, row)} points</b>`);
      };
      choose(async i => { c = i; draw(); await sleep(600); await beat(0); });
    },
    weights: () => {
      frame('What matters to you? The code’s own average.', `<div class="bars"></div>${T.COLS.map(([k, t], i) => slider(k, t, 0, 3, [1, 1, 0][i])).join('')}`);
      $('.bars').innerHTML = T.ROWS.map(r => `<div><span>${r[0]}</span><i></i><i></i><i></i><b></b></div>`).join('');
      live(q => {
        const all = q[1] + q[2] + q[3], score = r => all ? [1, 2, 3].reduce((n, k) => n + q[k] * T.beat(String(k), r), 0) / all : 0, order = T.ROWS.map((r, i) => i).sort((a, b) => score(T.ROWS[b]) - score(T.ROWS[a]) || a - b);
        [1, 2, 3].forEach(k => said(k, `× ${q[k]}`));
        $$('.bars>div').forEach((d, i) => { d.style.top = `${order.indexOf(i) * 40}px`; d.classList.toggle('top', all > 0 && !order.indexOf(i)); [1, 2, 3].forEach((k, n) => { d.querySelectorAll('i')[n].style.width = `${all ? q[k] * T.beat(String(k), T.ROWS[i]) / all * 0.6 : 0}%`; }); d.lastChild.textContent = all ? Math.round(score(T.ROWS[i])) : ''; });
        cap(all ? 'score = Σ weight × points ÷ Σ weight. No model, no guess' : 'Nothing chosen: no score');
      });
    },
    // ================================================================ MACTeach
    school: () => road({ title: 'Your tap goes to school. How does it end?', cols: 5, rows: 2,
      boxes: { ask: [0, 0, 'A hard title', 'find', '', 'Asked only where the rules and the model disagree'], tap: [1, 0, 'Your tap', 'tap', '', 'Skipping is not a yes'], learn: [2, 0, 'Learn', 'stack', '', 'Fitted again, with your answers added'], exam: [3, 0, 'Exam', 'check', '', 'Old against new, on titles kept aside'], use: [4, 0, 'In use', 'star', '', 'The rules answer first. It fills the blanks'], old: [4, 1, 'The old one', 'flag', '', 'Nothing changes for you'] },
      lines: ['ask>tap', 'tap>learn', 'learn>exam', 'exam>use', 'exam>old'], via: { 'exam>old': [[3, 1]] },
      runs: [['It got better', 0], ['Worse on your titles', 1], ['Forgot plain English', 2]].map(([name, n]) => ({ name, path: [['ask', 'Dinner at Ada’s?', 'Family or friends? It is not sure'], ['tap', 'friends', 'One tap'], ['learn', 'friends × 25', 'Each answer counts as 25 examples'], ['exam', ['better ✓', 'worse on yours', 'worse on others'][n], ['Better on yours, as good on others', 'It lost on your own titles', 'It lost more than 2 points on general titles'][n], n ? 'bad' : ''], n ? ['old', 'stays', 'So the old one stays', 'ok'] : ['use', 'Lunch at Ada’s: friends', 'A title it never saw', 'ok']] })) }),
    gate: () => {
      frame('Set the exam results. Does the new one get in?', `<div class="door"><span></span></div>${slider('a', 'Your answers so far', 0, 80, 40)}${slider('y', 'On your titles, new − old', -10, 10, 3)}${slider('o', 'On general titles, new − old', -10, 10, -1)}`);
      live(({ a, y, o }) => {
        const judged = a >= 10, why = o < -2 ? 'It is forgetting plain English' : judged && y < 0 ? 'Worse on your own titles' : '';
        said('a', a); said('y', `${y > 0 ? '+' : ''}${y} points`); said('o', `${o > 0 ? '+' : ''}${o} points`); $('.door').classList.toggle('open', !why); $('.door span').textContent = why ? 'old one stays' : 'new one in';
        cap(why || (!judged ? 'Fewer than 10 answers cannot judge: only general titles count' : a < 60 ? 'Fewer than 60: your answers take turns being the exam' : 'Your newest quarter is the exam: it never studied them'));
      });
    },
  };
  return { names: Object.keys(SCENES), place, settle, better, show: (el, name, tools) => { box = el; T = tools; turn++; box.dataset.scene = name; SCENES[name](); }, stop: () => { turn++; }, walk: (el, W, lab, commit, tools) => { box = el; T = tools; turn++; box.dataset.scene = 'walk'; walk(W, lab, commit); }, parts: (el, P, depth, tools) => { box = el; T = tools; turn++; box.dataset.scene = 'parts'; parts(P, depth); } };
})();
