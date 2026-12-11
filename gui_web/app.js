// UVR web front end. Talks to uvr_web.Api through window.pywebview.api; Python calls back via window.UVR.*
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const api = () => window.pywebview.api;
const LS = { get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d } catch { return d } }, set: (k, v) => localStorage.setItem(k, JSON.stringify(v)) };
const base = p => p.split('/').pop(), dir = p => p.split('/').slice(0, -1).join('/');

const STEMS = ['vocals', 'instrumental', 'drums', 'bass', 'other'];
const LABEL = { vocals: 'Vocals', instrumental: 'Instrumental', drums: 'Drums', bass: 'Bass', other: 'Other' };
const ABBR = { vocals: 'Vox', instrumental: 'Inst', drums: 'Drums', bass: 'Bass', other: 'Other' };
const SKIN_NAMES = { tomato: 'Paper & Tomato', sage: 'Sage', periwinkle: 'Periwinkle', midnight: 'Midnight · dark', ableton: 'Ableton Live' };
const color = s => { s = s.toLowerCase(); return s.includes('voc') ? 'var(--vox)' : s.includes('inst') ? 'var(--inst)' : s.includes('drum') ? 'var(--drm)' : s.includes('bass') ? 'var(--bass)' : 'var(--oth)' };

let S = null, sel = null, running = false, fileInfo = '', lastError = null;
let best = {}, ranks = {}, cards = {}, dl = {};
const F = LS.get('filters', { show: { installed: true, download: true }, kind: { separation: true, utility: true }, arch: {}, stem: {} });
let rankStem = LS.get('rank', 'vocals'), query = '', sortBy = LS.get('sort', { k: 'rank', d: 1 });
// column sorts: each key ascends in its natural order (best / A-Z / installed first); d = -1 reverses
const rankOf = m => { const i = ranks[rankStem].indexOf(m.id); return i < 0 ? 1e9 : i };
const SORTS = { rank: rankOf, name: m => m.name.toLowerCase(), kind: m => m.kind === 'utility' ? '1' + m.purpose : '0',
  stems: m => -m.stems.length, score: rankOf, status: m => m.id === S.current ? 0 : m.installed ? 1 : 2 };
const NAT = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' }).compare;  // 1_HP before 10_SP
const cmp = (x, y) => typeof x === 'string' ? NAT(x, y) : x - y;

window.UVR = { reload, onRun, onDownload, setInputs: l => { S.inputs = l; renderInputs() } };
window.addEventListener('pywebviewready', reload);

async function reload() {
  S = await api().state();
  running = S.running;
  applySkin(S.skin);
  renderAll();
}
function applySkin(name, bust) { $('#skin').href = `skins/${name}.css${bust ? '?' + Date.now() : ''}` }
const cur = () => S.models.find(m => m.id === S.current);
const status = (t, bad) => { const s = $('#status'); s.textContent = t; s.className = bad ? 'err' : '' };
const setBar = p => $('#bar').style.width = Math.max(0, Math.min(100, p)) + '%';

function renderAll() {
  best = {}; ranks = {};
  for (const k of STEMS) {
    const l = S.models.filter(m => m.scores[k] != null).sort((a, b) => b.scores[k] - a.scores[k] || a.name.localeCompare(b.name));
    ranks[k] = l.map(m => m.id); best[k] = l.length ? l[0].scores[k] : 1;
  }
  renderPresets(); renderInputs(); renderOutput(); renderModelCard(); renderStems(); renderToggles(); renderRun();
  renderModels(); renderSettings();
  $('#meta').textContent = `${S.models.filter(m => m.installed).length} models installed · ${S.models.length} known`;
}

// ---------- tabs ----------
$('#tabs').onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  document.querySelectorAll('#tabs button').forEach(x => x.classList.toggle('on', x === b));
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('on', v.id === 'v-' + b.dataset.v));
};
const goTab = v => $(`#tabs [data-v="${v}"]`).click();

// ---------- presets ----------
function renderPresets() {
  const a = S.active_preset;
  $('#presets').innerHTML = S.presets.length
    ? S.presets.map(p => `<button class="chip ${p === a ? 'on' : ''}" data-p="${esc(p)}">${esc(p)}${p === a && S.modified ? '<span class="mod">• modified</span>' : ''}</button>`).join('')
    : '<small>No presets yet. Set things up, then “Save as…”.</small>';
  const ow = $('#overwrite');
  ow.disabled = !a || !S.presets.includes(a);
  ow.textContent = a ? `↻ Overwrite “${a}”` : '↻ Overwrite';
}
$('#presets').onclick = async e => {
  const b = e.target.closest('[data-p]'); if (!b) return;
  S = await api().apply_preset(b.dataset.p); renderAll(); status(`Preset “${b.dataset.p}” applied`);
};
const saveBox = show => { $('#save-as-box').style.display = show ? 'flex' : 'none'; $('#save-as').style.display = show ? 'none' : ''; if (show) $('#preset-name').focus() };
$('#save-as').onclick = () => saveBox(true);
$('#preset-cancel').onclick = () => saveBox(false);
$('#preset-save').onclick = async () => { const n = $('#preset-name').value.trim(); if (!n) return; S = await api().save_preset(n); $('#preset-name').value = ''; saveBox(false); renderAll() };
$('#preset-name').onkeydown = e => { if (e.key === 'Enter') $('#preset-save').click(); if (e.key === 'Escape') saveBox(false) };
$('#overwrite').onclick = async () => { S = await api().save_preset(S.active_preset); renderAll(); status(`Preset “${S.active_preset}” updated`) };
async function setKey(k, v) { S.settings[k] = v; S.modified = await api().set(k, v); renderPresets() }

// ---------- input / output ----------
const info = {}, pending = new Set();  // display-only song details from tags / Shazam; files are never modified
async function lookup(p) {
  if (pending.has(p)) return;
  pending.add(p);
  info[p] = await api().song_info(p).catch(() => ({}));
  pending.delete(p);
  renderInputs();
}
function renderInputs() {
  const n = S.inputs.length;
  $('#in-title').textContent = `Input · ${n} file${n === 1 ? '' : 's'}`;
  $('#drop').innerHTML = n
    ? S.inputs.map((p, i) => {
        const s = info[p];  // undefined = still identifying; blank fields = not found
        if (s === undefined) lookup(p);
        const sub = s ? [s.artist, s.album, s.year].filter(Boolean).join(' · ') : 'Identifying…';
        return `<div class="file inner" title="${esc(p)}">${s?.art ? `<img class="art" src="${esc(s.art)}" alt="">` : '<span class="art"></span>'}
          <div class="nm"><b>${esc(s?.title || base(p))}</b><br><small>${esc(sub)}</small></div><button class="x" data-i="${i}" title="Remove">×</button></div>`;
      }).join('')
    : '<div class="empty">Drop audio files here<br><small>or use ＋ Add files</small></div>';
}
$('#drop').onclick = async e => { const x = e.target.closest('[data-i]'); if (!x) return; S.inputs.splice(+x.dataset.i, 1); S.inputs = await api().set_inputs(S.inputs); renderInputs() };
$('#add').onclick = async () => { S.inputs = await api().add_files(); renderInputs() };
$('#clear').onclick = async () => { S.inputs = await api().set_inputs([]); renderInputs() };
document.addEventListener('dragover', e => { e.preventDefault(); $('#drop').classList.add('over') });
document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('#drop').classList.remove('over') });
document.addEventListener('drop', () => $('#drop').classList.remove('over'));

function renderOutput() {
  const p = S.settings.export_path || '';
  $('#export').textContent = '\u200E' + p; $('#export').title = p;
  $('#fmt').innerHTML = ['WAV', 'FLAC', 'MP3'].map(f => `<button data-f="${f}" class="${S.settings.save_format === f ? 'on' : ''}">${f}</button>`).join('');
}
$('#export-btn').onclick = async () => { S.settings.export_path = await api().choose_export(); renderOutput() };
$('#fmt').onclick = e => { const b = e.target.closest('[data-f]'); if (b) setKey('save_format', b.dataset.f).then(renderOutput) };

// ---------- model card / stems / toggles ----------
const badges = m => `<span class="badge">${esc(m.arch)}</span> ${m.kind === 'utility' ? `<span class="badge a">${esc(m.purpose)}</span>` : '<span class="badge a">Separation</span>'}`;
function scoreBars(m) {
  const ks = STEMS.filter(k => m.scores[k] != null);
  return ks.length ? `<div class="bars">${ks.map(k => `<div class="bar">${LABEL[k]}<span class="track"><em style="width:${m.scores[k] / best[k] * 100}%;background:${color(k)}"></em></span><b>${m.scores[k]}</b></div>`).join('')}</div>`
    : '<small>No public benchmark</small>';
}
function renderModelCard() {
  const m = cur();
  const usable = S.models.filter(x => x.installed && x.setting);
  const group = (k, t) => `<optgroup label="${t}">${usable.filter(x => x.kind === k).map(x => `<option value="${esc(x.id)}" ${x.id === S.current ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</optgroup>`;
  $('#model').innerHTML = `<div style="flex:1;min-width:0">
      ${m ? badges(m) : S.settings.chosen_process_method ? `<span class="badge warn">${esc(S.settings.chosen_process_method)}</span>` : ""}
      <div class="mname">${m ? esc(m.name) : 'No model chosen'}</div>
      <div class="row" style="gap:8px;margin-top:6px"><select id="model-sel">${m ? '' : '<option>Choose a model…</option>'}${group('separation', 'Separation')}${group('utility', 'Utility')}</select><a id="browse">Browse all models ›</a></div>
    </div>${m ? scoreBars(m) : ''}`;
  $('#model-sel').onchange = e => useModel(e.target.value);
  $('#browse').onclick = () => goTab('models');
}
async function useModel(id) { S = await api().choose_model(id); renderAll(); status(`Model: ${cur()?.name}`) }

function renderStems() {
  const m = cur(), el = $('#stems');
  if (!m) { el.innerHTML = '<button class="on">—</button>'; return }
  if (m.arch === 'Demucs') {
    let on = LS.get('demucsStems', 'All stems'); const opts = ['All stems', ...m.stems]; if (!opts.includes(on)) on = 'All stems';
    el.innerHTML = opts.map(o => `<button data-d="${o}" class="${o === on ? 'on' : ''}">${o === 'All stems' ? 'All stems' : o + ' + rest'}</button>`).join('');
  } else if (m.primary) {
    const [p, s] = m.primary, st = S.settings, on = st.is_primary_stem_only ? 1 : st.is_secondary_stem_only ? 2 : 0;
    el.innerHTML = ['Both', `${p} only`, `${s} only`].map((o, i) => `<button data-s="${i}" class="${i === on ? 'on' : ''}">${esc(o)}</button>`).join('');
  } else el.innerHTML = `<button class="on">${esc(m.stems.join(' + '))}</button>`;
}
$('#stems').onclick = async e => {
  const d = e.target.closest('[data-d]'), s = e.target.closest('[data-s]');
  if (d) LS.set('demucsStems', d.dataset.d);
  if (s) { await setKey('is_primary_stem_only', s.dataset.s === '1'); await setKey('is_secondary_stem_only', s.dataset.s === '2') }
  renderStems();
};
function renderToggles() {
  document.querySelectorAll('[data-key]').forEach(t => t.querySelector('.sw').classList.toggle('on', !!S.settings[t.dataset.key]));
  document.querySelectorAll('[data-pref]').forEach(t => t.querySelector('.sw').classList.toggle('on', !!LS.get(t.dataset.pref, false)));
  $('#sample-len').textContent = `(${S.settings.model_sample_mode_duration}s)`;
}
document.querySelectorAll('[data-key]').forEach(t => t.onclick = () => setKey(t.dataset.key, !S.settings[t.dataset.key]).then(renderToggles));
document.querySelectorAll('[data-pref]').forEach(t => t.onclick = () => { LS.set(t.dataset.pref, !LS.get(t.dataset.pref, false)); renderToggles() });

// ---------- run ----------
function renderRun() { const b = $('#start'); b.textContent = running ? '■ STOP' : '▶ START'; b.classList.toggle('stop', running); b.classList.toggle('btn-accent', !running) }
$('#start').onclick = async () => {
  if (running) { api().stop(); return }
  if (!S.inputs.length) return status('Add some audio files first', true);
  const m = cur();
  if (!m && S.settings.chosen_process_method !== 'Ensemble Mode') return status('Choose a model first', true);
  const ds = m && m.arch === 'Demucs' ? LS.get('demucsStems', 'All stems') : 'All stems';
  $('#results').innerHTML = ''; setBar(0); fileInfo = ''; lastError = null;
  if (await api().run(ds === 'All stems' ? null : ds)) { running = true; renderRun(); status('Starting…') }
};
function onRun(e) {
  if ('progress' in e) setBar(e.progress);
  if (e.log && !e.log.startsWith('New Update') && !/^Done!?$/.test(e.log)) {
    const f = e.log.match(/File (\d+)\/(\d+)/); if (f) fileInfo = `${f[1]} / ${f[2]}`;
    status((fileInfo ? fileInfo + ' · ' : '') + e.log.split('\n')[0].replace(/^File \d+\/\d+ /, ''));
  }
  if (e.error) { lastError = e.error; status('⚠ ' + e.error, true) }
  if (e.done) {
    const folders = [...new Set(e.outputs.map(dir))];
    $('#results').innerHTML = folders.map(f => `<div class="file inner"><span class="dot">✓</span><div class="nm" title="${esc(f)}"><b>${esc(f.split('/').slice(-2).join(' / '))}</b></div><button class="chip small" data-reveal="${esc(f)}">Show in Finder</button></div>`).join('');
    if (LS.get('openWhenDone', false) && folders.length) api().reveal(folders[0]);
  }
  if ('exit' in e) {
    running = false; renderRun();
    if (e.exit === 0) { setBar(100); status(`Done ✓ ${fileInfo ? fileInfo.split(' / ')[1] + ' file(s)' : ''}`) }
    else if (e.exit < 0) status('Stopped');
    else if (!lastError) status(`Failed (exit ${e.exit})`, true);
    api().state().then(s => { S = s; renderPresets() });
  }
}
$('#results').onclick = e => { const b = e.target.closest('[data-reveal]'); if (b) api().reveal(b.dataset.reveal) };

// ---------- models page ----------
const GROUPS = [
  ['show', 'Show', [['installed', 'Installed'], ['download', 'Not installed']]],
  ['kind', 'Kind', [['separation', 'Separation'], ['utility', 'Utility']]],
  ['arch', 'Architecture', ['BS-Roformer', 'Mel-Roformer', 'Roformer', 'SubRoformer', 'SCNet', 'Bandit', 'DBS-BSRNN', 'MDX23C', 'MDX-Net', 'Demucs', 'VR', 'Apollo', 'UniverSR', 'AudioSR', 'MedleyVox', 'Historical Denoiser'].map(a => [a, a])],
  ['stem', 'Has stem', STEMS.map(k => [k, LABEL[k]])],
];
const isOn = (g, k) => g === 'stem' ? !!F.stem[k] : F[g][k] !== false;
function visible() {
  const stems = STEMS.filter(k => F.stem[k]);
  return S.models.filter(m => {
    if (!isOn('show', m.installed ? 'installed' : 'download') || !isOn('kind', m.kind) || !isOn('arch', m.arch)) return false;
    const hay = (m.stems.join(' ') + ' ' + Object.keys(m.scores).join(' ')).toLowerCase();
    if (stems.length && !stems.some(k => hay.includes(k.slice(0, 4)))) return false;
    return !query || `${m.name} ${m.purpose} ${m.arch}`.toLowerCase().includes(query);
  }).sort((a, b) => sortBy.d * cmp(SORTS[sortBy.k](a), SORTS[sortBy.k](b)) || rankOf(a) - rankOf(b) || a.name.localeCompare(b.name));
}
function statusCell(m) {
  if (m.installed) return m.id === S.current ? '<span class="ok">● in use</span>' : '<span class="ok">✓ installed</span>';
  if (dl[m.id] != null) return `<span class="ok">${typeof dl[m.id] === 'number' ? dl[m.id] + ' %' : '⚠ failed'}</span>`;
  return `<button class="dl" data-dl="${esc(m.id)}">↓ Get</button>`;
}
function renderModels() {
  $('#filters').innerHTML = GROUPS.map(([g, t, items]) => `<div><h4>${t}</h4>${items.map(([k, l]) => `<label class="${isOn(g, k) ? 'on' : ''}" data-g="${g}" data-k="${k}"><i></i>${l}</label>`).join('')}</div>`).join('')
    + '<small>Scores: median SDR (dB) on MUSDB18-HQ from python-audio-separator. Higher is better.</small>';
  $('#rank').innerHTML = '<span class="lbl">RANK BY</span>' + STEMS.map(k => `<button class="chip ${k === rankStem ? 'on' : ''}" data-r="${k}">${LABEL[k]}</button>`).join('');
  const top = ranks[rankStem].slice(0, 3).map(id => S.models.find(m => m.id === id));
  $('#winner').innerHTML = top.length
    ? `<span>🏆 Current #1 · ${LABEL[rankStem]}</span><span class="top" data-pick="${esc(top[0].id)}">${esc(top[0].name)} · ${top[0].scores[rankStem]} dB</span>${statusCell(top[0])}
       ${top.slice(1).map((m, i) => `<span class="runner" data-pick="${esc(m.id)}">#${i + 2} ${esc(m.name)} · ${m.scores[rankStem]}</span>`).join('')}`
    : `<small>No benchmarked models for ${LABEL[rankStem]} yet.</small>`;
  const rows = visible();
  const th = (k, t) => `<th data-s="${k}" class="${sortBy.k === k ? 'on' : ''}">${t}${sortBy.k === k ? (sortBy.d > 0 ? ' ▾' : ' ▴') : ''}</th>`;
  $('#table').innerHTML = `<tr>${th('rank', '#')}${th('name', 'Model')}${th('kind', 'Kind')}${th('stems', 'Stems')}${th('score', LABEL[rankStem] + ' SDR')}<th>Other scores</th>${th('status', 'Status')}</tr>` +
    rows.map(m => {
      const v = m.scores[rankStem], r = ranks[rankStem].indexOf(m.id);
      const other = STEMS.filter(k => k !== rankStem && m.scores[k] != null).map(k => `${ABBR[k]} ${m.scores[k]}`).join(' · ');
      return `<tr data-id="${esc(m.id)}" class="${m.id === sel ? 'sel' : ''}"><td class="n">${r >= 0 ? r + 1 : '–'}</td>
        <td><b>${esc(m.name)}</b><br><span class="badge">${esc(m.arch)}</span></td>
        <td>${m.kind === 'utility' ? `<span class="badge a">${esc(m.purpose)}</span>` : 'Separation'}</td>
        <td>${m.stems.map(s => `<span class="stem">${esc(s)}</span>`).join('')}</td>
        <td>${v != null ? `<span class="track mini"><em style="width:${v / best[rankStem] * 100}%;background:${color(rankStem)}"></em></span>${v}` : '<small>—</small>'}</td>
        <td><small>${other || (m.kind === 'utility' ? 'no public benchmark' : '')}</small></td><td>${statusCell(m)}</td></tr>`;
    }).join('') + (rows.length ? '' : '<tr><td colspan="7"><small>No models match these filters.</small></td></tr>');
  if (!sel || !rows.some(m => m.id === sel)) sel = rows.find(m => m.id === S.current)?.id || rows[0]?.id;
  renderDetail();
}
$('#filters').onclick = e => {
  const l = e.target.closest('label'); if (!l) return;
  const { g, k } = l.dataset; F[g][k] = !isOn(g, k); LS.set('filters', F); renderModels();
};
$('#rank').onclick = e => { const b = e.target.closest('[data-r]'); if (b) { rankStem = b.dataset.r; LS.set('rank', rankStem); renderModels() } };
$('#winner').onclick = e => {
  const d = e.target.closest('[data-dl]'); if (d) { download(d.dataset.dl); return }
  const p = e.target.closest('[data-pick]'); if (p) { sel = p.dataset.pick; renderModels() }
};
$('#search').oninput = e => { query = e.target.value.trim().toLowerCase(); renderModels() };
$('#table').onclick = e => {
  const h = e.target.closest('th[data-s]');
  if (h) { const k = h.dataset.s; sortBy = { k, d: sortBy.k === k ? -sortBy.d : 1 }; LS.set('sort', sortBy); renderModels(); return }
  const d = e.target.closest('[data-dl]'); if (d) { e.stopPropagation(); download(d.dataset.dl); return }
  const r = e.target.closest('[data-id]'); if (r) { sel = r.dataset.id; renderModels() }
};
$('#table').ondblclick = e => { const r = e.target.closest('[data-id]'); const m = r && S.models.find(x => x.id === r.dataset.id); if (m?.installed) useModel(m.id) };
$('#hf-go').onclick = () => { const u = $('#hf-url').value.trim(); if (!u) return; $('#hf-status').textContent = 'Installing… 0 %'; $('#hf-go').disabled = true; api().install_hf(u) };
function download(id) { dl[id] = 0; api().download(id); renderModels() }
function onDownload(id, p) {
  if (id === 'hf') { const t = typeof p === 'number' ? `Installing… ${p} %` : p === 'done' ? 'Installed ✓' : p; $('#hf-status').textContent = t; $('#hf-go').disabled = typeof p === 'number'; if (typeof p === 'string' && p !== 'done') status(t, true); return }
  if (p === 'done') { delete dl[id]; reload(); return }
  dl[id] = typeof p === 'number' ? p : p; if (typeof p === 'string') status(`Download failed: ${p}`, true);
  renderModels();
}

function renderDetail() {
  const m = S.models.find(x => x.id === sel), el = $('#detail');
  if (!m) { el.innerHTML = '<small>Pick a model to see details.</small>'; return }
  const metrics = STEMS.filter(k => m.scores[k] != null).map(k => `<div class="inner"><strong>${m.scores[k]}</strong>${ABBR[k]} · #${ranks[k].indexOf(m.id) + 1}</div>`).join('');
  const c = cards[m.id];
  if (!c) api().card(m.id).then(x => { cards[m.id] = x; if (sel === m.id) renderDetail() });
  const action = m.installed ? (!m.setting ? '<button class="use inner" disabled>Used by the audio tools</button>' : m.id === S.current ? '<button class="use inner" disabled>✓ In use</button>' : `<button class="use btn-accent" data-use="${esc(m.id)}">Use this model</button>`)
      : dl[m.id] != null ? `<button class="use inner" disabled>Downloading… ${typeof dl[m.id] === 'number' ? dl[m.id] + ' %' : ''}</button>` : `<button class="use btn-accent" data-get="${esc(m.id)}">↓ Download</button>`;
  el.innerHTML = `<div>${badges(m)}</div><h2>${esc(m.name)}</h2>
    <div class="kv"><b>Stems</b><span>${esc(m.stems.join(', '))}</span>${m.purpose ? `<b>Use</b><span>${esc(m.purpose)}</span>` : ''}
      <b>Files</b><span>${esc(m.files.join(', '))}</span><b>Status</b><span>${m.installed ? 'Installed' : 'Not installed'}</span></div>
    <h4 style="margin:4px 0 0">Benchmark · median SDR (dB) · rank</h4>
    ${metrics ? `<div class="metrics">${metrics}</div>` : '<small>No public benchmark for this model.</small>'}
    <div class="src inner"><p>${esc(m.blurb)}</p>${c ? (c.lines.length ? `<p><b>From the source page:</b></p>${c.lines.map(l => `<p>· ${esc(l)}</p>`).join('')}` : '') : '<p><small>Loading model card…</small></p>'}
      <a data-url="${esc(m.source)}">Open source page ↗</a></div>${action}`;
}
$('#detail').onclick = e => {
  const u = e.target.closest('[data-url]'); if (u) api().open_url(u.dataset.url);
  const a = e.target.closest('[data-use]'); if (a) useModel(a.dataset.use);
  const g = e.target.closest('[data-get]'); if (g) download(g.dataset.get);
};

// ---------- settings ----------
function renderSettings() {
  const skins = [...new Set([...S.skins.filter(s => s !== 'ableton'), ...(S.live_themes.length ? ['ableton'] : [])])];
  $('#skins').innerHTML = skins.map(s => `<button class="inner ${s === S.skin ? 'on' : ''}" data-skin="${s}">${esc(SKIN_NAMES[s] || s)}</button>`).join('');
  $('#live-theme').innerHTML = S.live_themes.map(t => `<option ${t === S.live_theme ? 'selected' : ''}>${esc(t)}</option>`).join('') || '<option>Ableton Live not found</option>';
  $('#preset-list').innerHTML = S.presets.map(p => `<div class="inner"><span>${esc(p)}</span><button class="chip small ghost" data-del="${esc(p)}">Delete</button></div>`).join('') || '<small>No presets saved yet.</small>';
}
$('#skins').onclick = async e => { const b = e.target.closest('[data-skin]'); if (!b) return; S.skin = await api().set_skin(b.dataset.skin); applySkin(S.skin, true); renderSettings() };
$('#live-theme').onchange = async e => { S.live_theme = e.target.value; S.skin = await api().set_skin('ableton', e.target.value); applySkin('ableton', true); renderSettings() };
$('#preset-list').onclick = async e => {
  const b = e.target.closest('[data-del]'); if (!b) return;
  if (b.dataset.armed) { S = await api().delete_preset(b.dataset.del); renderAll() } else { b.dataset.armed = 1; b.textContent = 'Confirm delete' }
};
