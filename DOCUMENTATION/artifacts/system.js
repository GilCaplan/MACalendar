// Plays one system from window.SYSTEM: what travels through its steps, and as much
// detail as the reader asked for (one switch, kept between pages).
// The content is the page's own; this file knows no system.
(() => {
  const S = window.SYSTEM, $ = id => document.getElementById(id);
  const REPO = 'https://github.com/GilCaplan/MACalendar';
  const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  // *marked*, and ~~~~ is a word in another language: drawn, since these pages are in English
  // $0 is a line in the language you chose to get, #0 the same line before it was translated.
  let out = 0;
  const put = s => S.outs ? String(s).replace(/([$#])(\w)/g, (_, k, i) => { const o = S.outs[out]; return k === '$' ? o.to[i] : (out ? S.outs[0].to : o.from)[i]; }) : s;
  const rich = s => esc(put(s)).replace(/\*(.+?)\*/g, '<mark>$1</mark>').replace(/~+/g, w => `<i class="word" style="width:${w.length * 0.75}em"></i>`);
  const each = (a, f) => (a || []).map((x, i) => f(x, `style="--i:${i}"`, i)).join('');
  const ICON = { file: 'M6 2h8l4 4v16H6zM14 2v4h4', cut: 'M6 6l12 12M18 6L6 18M4 4h3v3H4zM17 4h3v3h-3z', globe: 'M12 3a9 9 0 100 18 9 9 0 000-18M3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18',
    check: 'M4 12l5 6L20 6', stack: 'M3 8l9-5 9 5-9 5zM3 13l9 5 9-5', flag: 'M5 22V3h13l-3 5 3 5H5', chat: 'M4 4h16v12H10l-5 5v-5H4z', find: 'M10 3a7 7 0 100 14 7 7 0 000-14M15 15l6 6',
    data: 'M4 6c0-4 16-4 16 0v12c0 4-16 4-16 0zM4 6c0 4 16 4 16 0M4 12c0 4 16 4 16 0', pen: 'M4 20l1-5L16 4l4 4L9 19z', tap: 'M9 11V4a2 2 0 014 0v7l6 2-2 8H9l-4-6z', form: 'M5 3h14v18H5zM9 8h6M9 12h6M9 16h3', phone: 'M7 2h10v20H7zM11 19h2', pc: 'M3 4h18v12H3zM8 20h8M12 16v4', laptop: 'M5 5h14v10H5zM2 19h20', chip: 'M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4',
    star: 'M12 3l3 6 6 1-4 5 1 6-6-3-6 3 1-6-4-5 6-1z', image: 'M3 5h18v14H3zM3 16l6-6 5 5 3-3 4 4' };
  const icon = n => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON[n]}"/></svg>`;

  // ---------------------------------------------------------------- scenes
  const PLACE = { beach: ['#7DD3FC', '<rect y="58" width="100" height="22" fill="#0EA5E9"/><rect y="78" width="100" height="32" fill="#FDE68A"/><circle cx="76" cy="26" r="11" fill="#FEF08A"/>'],
    city: ['#94A3B8', '<path d="M6 110V50h20v60M32 110V28h22v82M60 110V60h16v50M80 110V40h14v70" fill="#334155"/>'], forest: ['#BBF7D0', '<path d="M0 110l24-66 24 66M36 110l22-78 24 78M66 110l18-54 18 54" fill="#15803D"/>'], cake: ['#FBCFE8', '<path d="M20 100V64h60v36z" fill="#BE185D"/><path d="M20 72h60" stroke="#fff" stroke-width="7"/><path d="M50 60V42" stroke="#F59E0B" stroke-width="5"/>'] };
  const SHOTS = [['Ada', 'Jan', 'city'], ['Ada', 'Jul', 'forest'], ['Ben', 'Jul', 'beach'], ['', 'Aug', 'beach'], ['Ada', 'Jul', 'beach'], ['Ben', 'Dec', 'cake'], ['Ada', 'Aug', 'beach'], ['', 'Mar', 'forest'], ['Ada', 'Dec', 'cake'], ['Ben', 'Jun', 'city'], ['Ada', 'Jun', 'city'], ['', 'Jan', 'beach']];
  const SUMMER = ['Jun', 'Jul', 'Aug'];
  let want = null;                                          // the photo filter, yours once you touch it
  const DRAW = {
    doc: f => `<div class="doc in" ${(f.page === 'to' ? out && S.outs[out].rtl : f.page === 'from' && !out) ? 'dir="rtl"' : ''}>${each(f.lines, l => l === '-' ? '<div class="bar"></div>' : `<p class="${l[0] === '!' ? 'flag' : ''}">${rich(l.replace(/^!/, ''))}</p>`)}</div>`,
    cards: f => `<div class="stack">${each(f.items, (x, s) => `<div class="card" dir="auto" ${s}>${rich(x)}</div>`)}</div>`,
    flip: f => `<div class="stack">${each(f.items, ([a, b], s) => `<div class="card flip" ${s}><span dir="auto">${rich(a)}</span><span dir="auto">${rich(b)}</span></div>`)}</div>`,
    checks: f => `<div class="stack">${each(f.items, ([t, ok], s) => `<div class="card ${ok ? 'ok' : 'bad no'}" ${s}>${rich(t)}</div>`)}</div>`,
    form: f => `<div class="form">${each(Object.entries(f.fields), ([k, v], s) => `<span ${s}>${esc(k)}</span><div class="card" ${s}><b ${s}>${esc(v)}</b></div>`)}</div>`,
    chat: f => `<div class="stack">${each(f.items, ([me, t], s) => `<div class="bubble ${me ? 'me' : ''} ${t === '…' ? 'wait' : ''}" ${s}>${t === '…' ? '•••' : rich(t)}</div>`)}</div>`,
    week: f => `<div><div class="week">${['Mon', 'Tue', 'Wed'].map((d, i) => `<span style="left:${i * 33.3}%">${d}</span><i></i>`).join('')}${each(f.events, ([t, day, from, len, kind]) => `<div class="ev ${kind || ''}" data-ev="${esc(t)}" style="left:calc(${day * 33.3}% + 7px);top:${34 + (from - 12) * 28}px;height:${len * 28 - 5}px">${esc(t)}</div>`)}</div>${f.offer ? `<div class="row"><button type="button" class="do" data-do="${esc(f.offer)}">Do it</button></div>` : ''}</div>`,
    big: f => `<div class="big">${icon(f.icon)}<p>${esc(f.text)}</p></div>`,
    devices: f => `<div><div class="devs">${each(DEVICES, ([k, i, n, m]) => { const [state, text] = f.now[k]; return `<div class="dev ${state}">${icon(i)}<b>${n}</b><span>its own engine</span><span class="m">${m}</span><em>${esc(text)}</em></div>`; })}</div>${f.yours ? `<div class="pick">${switches()}</div>` : ''}</div>`,
    card: f => { if (f.card) card = structuredClone(f.card); return `<div>${bar()}${f.yours ? `<div class="pick">${GPU.map(([k, t]) => `<button type="button" data-g="${k}">${k === 'game' && card.game ? 'Stop the game' : t}</button>`).join('')}</div>` : ''}</div>`; },
    grade: f => { if (f.card) study = { ...f.card }; return `<div class="stack" style="max-width:480px"><div class="card" style="text-align:center">Capital of France?<br><b>Paris</b></div>${bars()}${f.yours ? `<div class="pick">${['Again', 'Hard', 'Good', 'Easy'].map((t, i) => `<button type="button" data-r="${i + 1}">${t}<br><small class="dim">${wait(i + 1)}</small></button>`).join('')}</div>` : ''}</div>`; },
    table: f => { if (f.by) by = [...f.by]; return `<div><div class="wall rows">${ROWS.map((r, i) => `<div class="rowx" data-i="${i}"><b>${r[0]}</b><span>€${r[1]}</span><span>${r[2]} h</span><span>${r[3]} g</span><strong></strong></div>`).join('')}</div>${f.yours ? `<div class="pick">${COLS.map(([k, t]) => `<button type="button" data-c="${k}">${t}</button>`).join('')}</div>` : ''}</div>`; },
    photos: () => `<div class="photos"><div class="wall">${SHOTS.map(([who, m, what], i) => `<div class="ph" data-i="${i}"><svg viewBox="0 0 100 110" preserveAspectRatio="xMidYMid slice"><rect width="100" height="110" fill="${PLACE[what][0]}"/>${PLACE[what][1]}${who ? `<circle cx="38" cy="62" r="9" fill="${who === 'Ada' ? '#7C3AED' : '#C2410C'}"/><path d="M22 100c0-32 32-32 32 0z" fill="${who === 'Ada' ? '#7C3AED' : '#C2410C'}"/>` : ''}</svg><small>${who ? who + ' · ' : ''}${m}</small></div>`).join('')}</div><div class="pick"></div></div>`,
  };
  // Which engine answers: as assistant/client_route.py and the phone's VoiceButton decide it.
  const DEVICES = [['phone', 'phone', 'iPhone', 'Apple’s small model'], ['main', 'pc', 'Main computer', 'Llama 3.1 8B'], ['mac', 'laptop', 'Mac', 'its own Llama 3.1 8B']];
  const you = { at: 'phone', main: 'on' };
  const switches = () => [['at', 'phone', 'Talk to the iPhone'], ['at', 'mac', 'Talk to the Mac'], ['main', 'on', 'Main computer on'], ['main', 'off', 'Main computer off']]
    .map(([k, v, t]) => `<button type="button" data-y="${k}" data-v="${v}" aria-pressed="${you[k] === v}">${t}</button>`).join('');
  const ANSWERS = {
    'phone on': { say: 'The iPhone answers. The main computer checks.', phone: ['go', 'Answers at once'], main: ['go', 'Reads it again. Its reading stays'], mac: ['', 'Gets the result'] },
    'phone off': { say: 'The iPhone manages alone for now.', phone: ['go', 'Books new things. Changes wait'], main: ['off', 'Reads it again when it is back'], mac: ['', 'Gets the result later'] },
    'mac on': { say: 'The Mac passes it on: one brain.', phone: ['', 'Gets the result'], main: ['go', 'Reads it and does it'], mac: ['', 'Its own engine rests'] },
    'mac off': { say: 'The Mac’s own engine takes over.', phone: ['', 'Gets the result later'], main: ['off', 'Catches up when it is back'], mac: ['go', 'Reads it and does it, on its own copy'] },
  };
  // One example card, in GB. The order is assistant/gpu/protocol.py's: what is loaded stays, else let go of the
  // longest unused, the command model last. A card with a game keeps more free.
  const GPU = [['Commands', 'Give a command'], ['Chat', 'Ask MAChat'], ['Translate', 'Translate a file'], ['game', 'Start a game'], ['later', '10 minutes pass']];
  const NEEDS = { Commands: 6, Chat: 11, Translate: 9 }, CARD = 24, GAME = 10;
  let card = { held: ['Commands'], game: false, waits: [] };                  // held: the longest unused first
  const keep = () => card.game ? 4.5 : 2.5, room = held => CARD - (card.game ? GAME : 0) - keep() - held.reduce((n, m) => n + NEEDS[m], 0);
  const bar = () => {
    const w = n => `style="width:${n / CARD * 100}%"`, on = m => card.held.includes(m);
    return `<div class="gb" role="img" aria-label="A ${CARD} GB card. On it: ${card.held.join(', ') || 'no model'}${card.game ? ', a game' : ''}.">${Object.keys(NEEDS).map(m => `<div class="k" ${w(on(m) ? NEEDS[m] : 0)}>${on(m) ? `${m}<br>${NEEDS[m]} GB` : ''}</div>`).join('')}<div class="f">free</div><div class="g" ${w(card.game ? GAME : 0)}>${card.game ? 'Game' : ''}</div><div class="r" ${w(keep())}>kept<br>free</div></div><p class="dim" style="text-align:center;margin-top:8px">${card.waits.length ? `Waiting: ${card.waits.join(', ')}` : `An example card, ${CARD} GB`}</p>`;
  };
  function load(m) {
    if (card.held.includes(m)) { card.held = [...card.held.filter(x => x !== m), m]; return `${m}: already there.`; }
    const order = [...card.held].sort((a, b) => (a === 'Commands') - (b === 'Commands')), gone = [], left = () => card.held.filter(x => !gone.includes(x));
    while (room(left()) < NEEDS[m]) {
      if (!order.length) {
        if (m === 'Commands') return 'No room. Clear commands still work: rules need no model.';
        if (!card.waits.includes(m)) card.waits.push(m);
        return `No room, even alone. ${m} waits.`;
      }
      gone.push(order.shift());
    }
    for (const g of [...gone]) if (room([...left(), g]) >= NEEDS[m]) gone.splice(gone.indexOf(g), 1);   // one that need not go stays
    card.held = [...left(), m]; card.waits = card.waits.filter(x => x !== m);
    return gone.length ? `${gone.join(' and ')} left, to make room for ${m}.` : `${m} fits beside the rest.`;
  }
  function press(k) {
    if (k in NEEDS) return load(k);
    if (k === 'later') { const n = card.held.length; card.held = card.held.filter(m => m === 'Commands'); return n > card.held.length ? 'Models nobody used have left.' : 'Nothing to let go.'; }
    card.game = !card.game;
    let say = card.game ? 'Room for the game. Nothing moves.' : 'The game is over.';
    if (card.game && room(card.held) < 0) { card.held = []; say = 'The game comes first: models leave.'; }
    if (!card.held.includes('Commands') && room(card.held) >= NEEDS.Commands) { card.held.unshift('Commands'); say += ' Commands is back.'; }
    if (!card.game) for (const m of [...card.waits]) say += ` ${load(m)}`;
    return say;
  }
  // When a card comes back: the same formula and weights as assistant/features/flashcards/fsrs.py.
  const W = [0.4872, 1.4003, 3.7145, 13.8206, 5.1618, 1.2298, 0.8975, 0.031, 1.6474, 0.1367, 1.0461, 2.1072, 0.0793, 0.3246, 1.587, 0.2272, 2.8755];
  let study = { s: null, d: null, past: [] };
  const hold = d => Math.min(10, Math.max(1, d)), first = g => hold(W[4] - (g - 3) * W[5]), days = s => Math.min(36500, Math.max(1, Math.round(s)));
  function after({ s, d }, g) {                                                // reviewed on the day it was due
    if (s === null) return [W[g - 1], first(g)];
    const r = (1 + (19 / 81) * days(s) / s) ** -0.5, nd = hold(W[7] * first(4) + (1 - W[7]) * (d - W[6] * (g - 3)));
    if (g === 1) return [Math.max(0.1, Math.min(s, W[11] * d ** -W[12] * ((s + 1) ** W[13] - 1) * Math.exp(W[14] * (1 - r)))), nd];
    return [Math.max(0.1, s * (1 + Math.exp(W[8]) * (11 - d) * s ** -W[9] * (Math.exp(W[10] * (1 - r)) - 1) * (g === 2 ? W[15] : 1) * (g === 4 ? W[16] : 1))), nd];
  }
  const span = n => n < 60 ? `${n} day${n > 1 ? 's' : ''}` : n < 730 ? `${Math.round(n / 30)} months` : `${Math.round(n / 365)} years`;
  const wait = g => g === 1 || (study.s === null && g < 4) ? '10 min' : span(days(after(study, g)[0]));
  const bars = () => `<div class="gaps">${study.past.length ? study.past.slice(-5).map(([t, n]) => `<div><i style="width:${Math.min(100, 6 + Math.log(n + 1) * 14)}%"></i>${t}</div>`).join('') : '<p class="dim">Never seen before</p>'}</div>`;
  // A table ranked as assistant/features/ranker/rank.py does: each column's share of the others beaten, averaged.
  const COLS = [['1', 'Cheaper'], ['2', 'Longer battery'], ['3', 'Lighter']];
  const ROWS = [['Phone A', 300, 23, 190], ['Phone B', 450, 22, 210], ['Phone C', 700, 26, 235], ['Phone D', 250, 11, 205], ['Phone E', 520, 21, 170]];
  let by = [];
  function sortRows() {
    const beat = (k, r) => { const o = ROWS.filter(x => x !== r), up = k === '2'; return 100 * o.reduce((n, x) => n + (x[k] === r[k] ? 0.5 : (up ? x[k] < r[k] : x[k] > r[k]) ? 1 : 0), 0) / o.length; };
    const score = r => by.length ? by.reduce((n, k) => n + beat(k, r), 0) / by.length : 0;
    ROWS.map((r, i) => i).sort((a, b) => score(ROWS[b]) - score(ROWS[a]) || a - b).forEach((i, at) => {
      const el = document.querySelector(`.rowx[data-i="${i}"]`);
      el.style.top = `${at * 47}px`; el.classList.toggle('top', by.length > 0 && at === 0); el.lastElementChild.textContent = by.length ? Math.round(score(ROWS[i])) : '';
      [...el.querySelectorAll('span')].forEach((x, n) => x.classList.toggle('on', by.includes(String(n + 1))));
    });
    document.querySelectorAll('[data-c]').forEach(b => b.setAttribute('aria-pressed', String(by.includes(b.dataset.c))));
  }
  function sortPhotos(f) {
    const q = want || f.want || {}, cols = innerWidth <= 640 ? 4 : 6, h = innerWidth <= 640 ? 96 : 118;
    const fits = ([who, m]) => (!q.who || who === q.who) && (!q.when || SUMMER.includes(m) === (q.when === 'summer'));
    const like = s => q.what && s[2] === q.what;
    const order = SHOTS.map((s, i) => i).sort((a, b) => (f.rank || want ? fits(SHOTS[b]) - fits(SHOTS[a]) || like(SHOTS[b]) - like(SHOTS[a]) : 0) || a - b);
    order.forEach((i, at) => {
      const el = document.querySelector(`.ph[data-i="${i}"]`);
      el.style.left = `${(at % cols) * 100 / cols}%`; el.style.top = `${Math.floor(at / cols) * h}px`;
      el.classList.toggle('out', !fits(SHOTS[i])); el.classList.toggle('top', !!((f.rank || want) && fits(SHOTS[i]) && like(SHOTS[i])));
    });
    document.querySelector('.pick').innerHTML = [['who', 'Ada'], ['who', 'Ben'], ['when', 'summer'], ['when', 'winter'], ['what', 'beach'], ['what', 'city'], ['what', 'cake']]
      .map(([k, v]) => `<button type="button" data-k="${k}" data-v="${v}" aria-pressed="${q[k] === v}">${v}</button>`).join('');
  }

  // ---------------------------------------------------------------- the page
  const PAGES = [['engine.html', 'Calendar engine'], ['mactranslate.html', 'MACTranslate'], ['machat.html', 'MAChat'], ['macphotos.html', 'MACPhotos'], ['tabs.html', 'Other tabs']];
  const here = location.pathname.split('/').pop(), local = location.protocol === 'file:';
  const still = matchMedia('(prefers-reduced-motion:reduce)').matches;
  const LEVELS = ['simple', 'more', 'technical'];
  const kept = { get: () => { try { return localStorage.getItem('system.detail'); } catch { return null; } }, set: v => { try { localStorage.setItem('system.detail', v); } catch { /* a private window */ } } };
  let depth = 1 + Math.max(0, LEVELS.indexOf(kept.get())), play = 0, at = 0, timer = null, shown = null;
  document.body.innerHTML = `<main><nav aria-label="Systems">${PAGES.map(([p, n]) => `<a href="${p}"${p === here ? ' aria-current="page"' : ''}>${n}</a>`).join('')}</nav>
    <h1>${esc(S.name)}</h1><p class="dim">${esc(S.lede)}</p>
    <div id="level" role="group" aria-label="How much detail">${['What it does', 'How it works', 'In the code'].map((l, i) => `<button type="button" data-l="${i + 1}">${l}</button>`).join('')}</div>
    <div style="position:relative"><ol id="track"></ol><span id="fill"></span><span id="dot"></span></div>
    <p id="say" aria-live="polite"></p><div id="inside"></div><div id="scene"></div><div id="outs" class="pick"></div>
    <div class="row"><button type="button" data-go="-1" aria-label="Back">◀</button><button type="button" id="play"></button><button type="button" data-go="1" aria-label="Next">▶</button>${S.examples.length > 1 ? S.examples.map((x, i) => `<button type="button" data-e="${i}">${esc(x.title)}</button>`).join('') : ''}</div>
    <div id="deep"></div><ul id="kit"></ul><div id="around"></div>
    <footer><span style="color:var(--model)">●</span> ${esc(S.model)} &nbsp; ● plain code<br>True at commit <a href="${REPO}/commit/${esc(S.commit)}">${esc(S.commit)}</a>, ${esc(S.date)} · <a href="${REPO}/compare/${esc(S.commit)}...dev">changed since</a>${S.more ? `<br><a href="${local ? S.more[1] : S.more[2]}">${esc(S.more[0])}</a>` : ''}</footer></main>`;

  // An example may travel through steps of its own (the devices, the graphics card).
  const steps = () => S.examples[play].steps || S.steps, frames = () => S.examples[play].frames;
  const chip = (t, st, c = '') => `<span class="chip ${c}" ${st}>${t}</span>`, chips = (a, f) => a && a.length ? `<div class="chips">${each(a, f)}</div>` : '';
  const file = ([f, w], st) => chip(`<code>${esc(f.replace('MACalendar-iOS/MACalendar-iOS/', 'iPhone: '))}</code> ${esc(w)}`, st), plan = (t, st) => chip('Planned: ' + esc(t), st, 'p');
  function track() {
    $('track').innerHTML = steps().map((s, i) => `<li><button type="button" class="node ${s.model ? 'model' : ''}" data-s="${i}"><i>${icon(s.icon)}</i>${esc(s.name)}</button></li>`).join('');
    $('track').dataset.of = play; tab = 0; kit(); inside();
  }
  function detail(s) {
    if (depth === 1) return '';
    if (depth === 2) return `<div class="chips">${each(s.does, (t, st) => chip(esc(t), st))}${chip('✕ ' + esc(s.fail), 'style="--i:3"', 'f')}</div>${chips(s.planned, plan)}`;
    return `<p class="dim" style="text-align:center">${esc(s.name)}, in the code</p>${chips(s.files, file)}${chips(s.limits, (t, st) => chip(esc(t), st))}`;
  }
  // Each system's own picture of itself, one for How it works and one for In the code, in place of the film. It is the page's own HTML.
  let tab = 0;
  function inside() {
    const all = S.examples[play].inside || S.inside, p = depth > 1 && all && all[depth - 2];
    $('inside').innerHTML = p ? `<h2>${esc(p.title)}</h2>${p.pick ? `<div class="pick">${p.pick.map(([n], i) => `<button type="button" data-t="${i}" aria-pressed="${i === tab}">${esc(n)}</button>`).join('')}</div>` : ''}<div class="scroll">${p.pick ? p.pick[tab][1] : p.html}</div>` : '';
    light();
  }
  // the part of it that the step is about
  const light = () => { const id = steps()[frames()[at].s].id; document.querySelectorAll('[data-on]').forEach(x => x.classList.toggle('lit', x.dataset.on.split(' ').includes(id))); };
  const speak = () => { $('outs').innerHTML = S.outs ? `<span class="dim">${esc(S.into)}</span>${S.outs.map((o, i) => `<button type="button" data-o="${i}" aria-pressed="${i === out}">${esc(o.name)}</button>`).join('')}` : ''; };
  // What it runs on, its models, its files, its languages.
  function kit() {
    const list = a => a && a.length ? `<ul>${a.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '';
    $('kit').innerHTML = (S.examples[play].kit || S.kit).map(k => `<li>${icon(k.icon)}<b>${esc(k.name)}</b><p>${esc(k.short)}</p>${depth > 1 ? list(k.more) : ''}${depth > 2 ? list(k.tech) : ''}</li>`).join('');
    $('around').innerHTML = depth > 1 ? chips(S.planned, plan) + (depth > 2 ? chips(S.around, file) : '') : '';
  }
  const levels = () => { document.body.dataset.depth = depth; document.querySelectorAll('[data-l]').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.l === depth))); };
  const mark = () => history.replaceState(null, '', `#${LEVELS[depth - 1]}-${steps()[frames()[at].s].id}`);
  function draw() {
    if ($('track').dataset.of !== String(play)) track();
    const f = frames()[at], s = steps()[f.s], photos = f.v === 'photos';
    document.querySelectorAll('[data-s]').forEach((b, i) => { b.setAttribute('aria-pressed', String(i === f.s)); b.classList.toggle('past', i < f.s); b.classList.toggle('oops', i === f.s && !!f.bad); });
    document.querySelectorAll('[data-e]').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.e === play)));
    $('fill').style.width = `${f.s * 16.67}%`; $('dot').style.left = `${8.33 + f.s * 16.67}%`; $('dot').style.opacity = 1;
    $('say').textContent = put(depth > 1 && !f.bad ? s.say : f.say || s.say);      // "your turn" belongs to the film
    if (!(photos && shown === 'photos') && !(f.v === 'table' && shown === 'table' && !f.yours === !document.querySelector('[data-c]') && (by = [...f.by]))) $('scene').innerHTML = DRAW[f.v](f);      // the wall stays, so its photos can travel
    shown = f.v;
    if (f.v === 'table') requestAnimationFrame(sortRows);
    if (photos) requestAnimationFrame(() => sortPhotos(f));
    $('deep').innerHTML = detail(s);
    $('play').textContent = timer ? 'Pause' : 'Play'; $('play').setAttribute('aria-pressed', String(!!timer));
    mark(); light();
  }
  function run(on) {
    clearInterval(timer); if (on && at === frames().length - 1) at = 0;
    // it stops on the last one, which is often yours to touch
    timer = on ? setInterval(() => { at++; want = null; if (at >= frames().length - 1) run(false); draw(); }, 2900) : null;
  }
  document.addEventListener('click', e => {
    const b = e.target.closest('button') || (e.target.closest('#scene') && document.querySelector('[data-go="1"]'));      // a tap on the picture is Next
    if (!b) return;
    const paused = () => { run(false); $('play').textContent = 'Play'; $('play').setAttribute('aria-pressed', 'false'); };
    const d = b.dataset, was = b.id === 'play' && !timer;
    if (d.k) {                                                   // your own photo filter
      paused(); const q = { ...(want || frames()[at].want || {}) };
      if (q[d.k] === d.v) delete q[d.k]; else q[d.k] = d.v;
      want = q; $('say').textContent = 'Your filter. The best move first.'; sortPhotos(frames()[at]);
      document.querySelector(`[data-k="${d.k}"][data-v="${d.v}"]`).focus(); return;
    }
    if (d.y) {                                                   // your own devices
      paused(); you[d.y] = d.v; const now = ANSWERS[`${you.at} ${you.main}`];
      $('scene').innerHTML = DRAW.devices({ now, yours: 1 }); $('say').textContent = now.say;
      document.querySelector(`[data-y="${d.y}"][data-v="${d.v}"]`).focus(); return;
    }
    if (d.t) { tab = +d.t; inside(); document.querySelector(`[data-t="${tab}"]`).focus(); return; }
    if (d.o) { paused(); out = +d.o; at = frames().findIndex(f => f.out); shown = null; speak(); draw(); document.querySelector(`[data-o="${out}"]`).focus(); return; }
    if (d.r) {                                                   // your own grade
      paused(); const g = +d.r, w = wait(g), n = w === '10 min' ? 0 : days(after(study, g)[0]), [s, dd] = after(study, g);
      study = { s, d: dd, past: [...study.past, [w, n]] };
      $('say').textContent = g === 1 ? 'Forgotten: back in 10 minutes.' : `You will see it again in ${w}.`; $('scene').innerHTML = DRAW.grade({ yours: 1 });
      document.querySelector(`[data-r="${g}"]`).focus(); return;
    }
    if (d.c) {                                                   // your own ranking
      paused(); by = by.includes(d.c) ? by.filter(k => k !== d.c) : [...by, d.c]; sortRows(); $('say').textContent = by.length ? 'Best for you, on top.' : 'Nothing to rank by.'; return;
    }
    if (d.g) {                                                   // your own graphics card
      paused(); const widths = () => [...document.querySelectorAll('.gb>div')].map(x => x.style.width), old = widths();
      $('say').textContent = press(d.g); $('scene').innerHTML = DRAW.card({ yours: 1 });
      const now = widths(), parts = [...document.querySelectorAll('.gb>div')], set = w => parts.forEach((x, i) => { x.style.width = w[i]; });
      set(old); parts[0].getBoundingClientRect(); set(now);
      document.querySelector(`[data-g="${d.g}"]`).focus(); return;
    }
    if (d.l) { depth = +d.l; kept.set(LEVELS[depth - 1]); tab = 0; kit(); inside(); levels(); draw(); return; }
    if (d.do) {                                                  // the engine moves it, because you pressed
      paused(); const ev = document.querySelector(`[data-ev="${d.do}"]`); ev.style.left = 'calc(33.3% + 7px)'; b.textContent = 'Done ✓'; b.disabled = true;
      $('say').textContent = 'You pressed. The calendar engine moved it.'; return;
    }
    run(false); want = null;
    if (b.id === 'play') run(was);
    else if (d.e) { play = +d.e; at = 0; run(!still); }
    else if (d.s) at = frames().findIndex(f => f.s === +d.s);
    else if (d.go) at = (at + +d.go + frames().length) % frames().length;
    draw();
  });
  addEventListener('keydown', e => { const go = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (go) document.querySelector(`[data-go="${go}"]`).click(); });
  addEventListener('resize', () => shown === 'photos' && sortPhotos(frames()[at]));
  const [l, id] = location.hash.slice(1).split('-'), of = S.examples.findIndex(x => (x.steps || S.steps).some(s => s.id === id));
  if (LEVELS.includes(l)) depth = 1 + LEVELS.indexOf(l);
  if (of >= 0) { play = of; at = Math.max(0, frames().findIndex(f => steps()[f.s].id === id)); }
  kit(); inside(); speak(); levels(); run(!still && of < 0); draw();
})();
