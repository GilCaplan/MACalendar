// Draws one system from window.SYSTEM, in three levels: the idea, each step, in the code.
// The content is the page's own; this file knows no system.
(() => {
  const S = window.SYSTEM, $ = id => document.getElementById(id);
  const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
  const list = a => a && a.length ? `<ul>${a.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';
  const files = a => `<table><tbody>${a.map(([f, w]) => `<tr><td><code>${esc(f)}</code></td><td>${esc(w)}</td></tr>`).join('')}</tbody></table>`;
  const plan = a => (a || []).map(x => `<div class="plan"><b>Planned.</b> ${esc(x)}</div>`).join('');
  const PAGES = [['index.html', 'explorer.html', 'Calendar engine'], ['mactranslate.html', '', 'MACTranslate'], ['machat.html', '', 'MAChat'], ['macphotos.html', '', 'MACPhotos']];
  const LEVELS = ['1 · The idea', '2 · Each step', '3 · In the code'];
  const REPO = 'https://github.com/GilCaplan/MACalendar';
  let level = 1, at = null, ex = null, pos = 0;

  const here = location.pathname.split('/').pop();
  const local = location.protocol === 'file:';           // in the repository the engine's page is explorer.html
  document.body.innerHTML = `<header><nav aria-label="Systems">${PAGES.map(([p, l, n]) =>
    `<a href="${local && l || p}"${p === here ? ' aria-current="page"' : ''}>${n}</a>`).join('')}</nav>
    <h1>${esc(S.name)}</h1><p class="lede">${esc(S.lede)}</p></header>
    <main><div class="row" role="group" aria-label="How deep">${LEVELS.map((l, i) => `<button type="button" data-l="${i + 1}">${l}</button>`).join('')}</div>
    <div class="row" role="group" aria-label="Examples"><span>Play an example:</span>${S.examples.map((x, i) => `<button type="button" data-e="${i}">${esc(x.title)}</button>`).join('')}</div>
    <ol id="flow"></ol><section class="panel" id="panel" aria-live="polite"></section>
    <footer>Purple is the language model (${esc(S.model)}). Everything else is ordinary code. ${esc(S.checked)}<br>
    Checked against the code at commit <a href="${REPO}/commit/${esc(S.commit)}">${esc(S.commit)}</a>, ${esc(S.date)}. <a href="${REPO}/compare/${esc(S.commit)}...dev">What has changed since</a>.</footer></main>`;

  function stepText(s) {
    if (level === 1) return `<p>${esc(s.idea)}</p>`;
    if (level === 2) return `<div class="two"><div><h3>Goes in</h3><p>${esc(s.in)}</p></div><div><h3>Comes out</h3><p>${esc(s.out)}</p></div></div>
      <h3>What happens</h3>${list(s.does)}<h3>When it goes wrong</h3><p>${esc(s.wrong)}</p>`;
    return `<h3>Files</h3>${files(s.files)}<h3>Limits and choices</h3>${list(s.limits)}${plan(s.planned)}`;
  }
  function overview() {
    if (level === 1) return `<h2>In one minute</h2>${S.idea.map(p => `<p>${esc(p)}</p>`).join('')}<p class="lede">Click a step to open it, or play an example.</p>`;
    if (level === 2) return `<h2>The rules it keeps</h2>${list(S.rules)}${plan(S.planned)}<p class="lede">Click a step to see what goes in, what comes out, and what happens when it fails.</p>`;
    return `<h2>Around the steps</h2>${files(S.around)}<h3>Where its data lives</h3>${list(S.data)}${plan(S.planned)}`;
  }
  function draw() {
    document.querySelectorAll('[data-l]').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.l === level)));
    document.querySelectorAll('[data-e]').forEach(b => b.setAttribute('aria-pressed', String(+b.dataset.e === ex)));
    $('flow').innerHTML = S.steps.map((s, i) => `<li><button type="button" class="step ${s.model ? 'model' : ''} ${ex !== null && i < pos ? 'done' : ''}" data-s="${i}" aria-pressed="${i === at}">
      <span class="tag">${s.model ? 'model' : 'code'}</span><b>${esc(s.name)}</b><small>${esc(level === 3 ? s.files.map(f => f[0].split('/').pop()).join(', ') : level === 2 ? s.out : s.short)}</small></button></li>`).join('');
    if (ex !== null) {
      const x = S.examples[ex], s = S.steps[pos];
      $('panel').innerHTML = `<h2>${esc(x.title)}: ${esc(s.name)}</h2><div class="said" dir="auto">${esc(x.at[pos])}</div>${stepText(s)}
        <div class="row"><button type="button" data-go="-1" ${pos ? '' : 'disabled'}>Back</button><button type="button" data-go="1" ${pos < S.steps.length - 1 ? '' : 'disabled'}>Next step</button><button type="button" data-go="0">Close example</button><span>${pos + 1} of ${S.steps.length}. Written by hand to show the steps, not a recording.</span></div>`;
    } else if (at !== null) {
      $('panel').innerHTML = `<h2>${esc(S.steps[at].name)}</h2>${stepText(S.steps[at])}<div class="row">${level < 3 ? '<button type="button" data-deeper>Go deeper</button>' : ''}<button type="button" data-all>Whole system</button></div>`;
    } else $('panel').innerHTML = overview();
  }
  function hash() { history.replaceState(null, '', '#' + ['idea', 'steps', 'code'][level - 1] + (at === null ? '' : '-' + S.steps[at].id)); }
  function fromHash() {
    const [l, id] = location.hash.slice(1).split('-'), n = ['idea', 'steps', 'code'].indexOf(l);
    if (n >= 0) level = n + 1;
    const i = S.steps.findIndex(s => s.id === id);
    at = i < 0 ? null : i;
  }
  document.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const d = b.dataset;
    if (d.l) level = +d.l;
    else if (d.e) { ex = ex === +d.e ? null : +d.e; pos = 0; at = ex === null ? null : 0; }
    else if (d.s) { if (ex !== null) { pos = +d.s; at = pos; } else at = at === +d.s ? null : +d.s; }
    else if (d.go === '0') { ex = null; at = null; }
    else if (d.go) { pos += +d.go; at = pos; }
    else if ('deeper' in d) level += 1;
    else if ('all' in d) at = null;
    else return;
    draw(); hash();
    const again = d.go && d.go !== '0' && document.querySelector(`[data-go="${d.go}"]:not(:disabled)`)
      || d.s && document.querySelector(`[data-s="${d.s}"]`);
    if (again) again.focus();                        // the buttons are drawn again: keep the keyboard's place
  });
  addEventListener('hashchange', () => { fromHash(); draw(); });
  fromHash(); draw();
})();
