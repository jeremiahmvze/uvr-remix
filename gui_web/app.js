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

let S = null, sel = null, running = false, toolRun = false, fileInfo = '', lastError = null;
let best = {}, ranks = {}, cards = {}, dl = {};
const F = LS.get('filters', { show: { installed: true, download: true }, kind: { separation: true, utility: true }, arch: {}, stem: {} });
let rankStem = LS.get('rank', 'vocals'), query = '', sortBy = LS.get('sort', { k: 'rank', d: 1 });
// column sorts: each key ascends in its natural order (best / A-Z / installed first); d = -1 reverses
const rankOf = m => { const i = ranks[rankStem].indexOf(m.id); return i < 0 ? 1e9 : i };
const SORTS = { rank: rankOf, name: m => m.name.toLowerCase(), kind: m => m.kind === 'utility' ? '1' + m.purpose : '0',
  stems: m => -m.stems.length, score: rankOf, status: m => m.id === S.current ? 0 : m.installed ? 1 : 2 };
const NAT = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' }).compare;  // 1_HP before 10_SP
const cmp = (x, y) => typeof x === 'string' ? NAT(x, y) : x - y;

window.UVR = { reload, onRun, onDownload, onPractice, setInputs: l => { S.inputs = l; renderInputs() } };
window.addEventListener('pywebviewready', reload);

async function reload() {
  S = await api().state();
  running = S.running;
  if (!K) applySkin(S.skin);  // an open skin editor is previewing its own colours
  renderAll();
  loadTools();
}
// Built-in skins swap the <link>; user skins set every variable inline, which overrides the linked file.
function applySkin(name, bust) {
  if (!name.startsWith('u:')) $('#skin').href = `skins/${name}.css${bust ? '?' + Date.now() : ''}`;
  setSkinVars(name.startsWith('u:') ? S.user_skins[name]?.vars : null);
}
function setSkinVars(v) {
  const st = document.documentElement.style;
  for (const k of SKIN_KEYS) { const p = k === 'color-scheme' ? k : '--' + k; v?.[k] ? st.setProperty(p, v[k]) : st.removeProperty(p) }
}
const cur = () => S.models.find(m => m.id === S.current);
const status = (t, bad) => { const s = $(toolRun ? '#t-status' : '#status'); s.textContent = t; s.className = bad ? 'err' : '' };
const setBar = p => $(toolRun ? '#t-bar' : '#bar').style.width = Math.max(0, Math.min(100, p)) + '%';

function renderAll() {
  best = {}; ranks = {};
  for (const k of STEMS) {
    const l = S.models.filter(m => m.scores[k] != null).sort((a, b) => b.scores[k] - a.scores[k] || a.name.localeCompare(b.name));
    ranks[k] = l.map(m => m.id); best[k] = l.length ? l[0].scores[k] : 1;
  }
  renderPresets(); renderInputs(); renderOutput(); renderMode(); renderModelCard(); renderStems(); renderToggles(); renderRun();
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
  $('#model').classList.toggle('ens', isEns());
  if (isEns()) return renderEnsemble();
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

// ---------- ensemble builder ----------
const E = { name: 'Remix Ensemble', pair: 'Vocals/Instrumental', algo: 'Average Spec/Average Spec', models: [], w: {}, ...LS.get('ens', {}) };  // models: ticked tags, w: tag -> weight
const isEns = () => S.settings.chosen_process_method === 'Ensemble Mode';
const TAG = { vr_model: 'VR Arc', mdx_net_model: 'MDX-Net', demucs_model: 'Demucs' };
const tagOf = m => `${TAG[m.setting]}: ${m.value}`;
const usable = () => S.models.filter(m => m.installed && m.setting && m.kind === 'separation');
const algoOpts = () => S.ens.single.includes(E.pair) ? S.ens.algos : S.ens.combos;
const saveE = () => LS.set('ens', E);
const ensPayload = () => {
  const have = usable().map(tagOf), models = E.models.filter(t => have.includes(t));
  return { name: E.name, pair: E.pair, algo: E.algo, models, weights: Object.fromEntries(models.map(t => [t, E.w[t] || 1])) };
};
function renderMode() {
  $('#mode').innerHTML = ['Single', 'Ensemble'].map((t, i) => `<button data-m="${i}" class="${i === +isEns() ? 'on' : ''}">${t}</button>`).join('');
}
$('#mode').onclick = async e => {
  const b = e.target.closest('[data-m]'); if (!b || +b.dataset.m === +isEns()) return;
  S = await api().set_mode(b.dataset.m === '1'); renderAll();
};
function renderEnsemble() {
  const en = S.ens, opts = algoOpts(), names = Object.keys(en.saved), wOn = en.weighted.includes(E.algo);
  if (!opts.some(o => o[0] === E.algo)) E.algo = opts[0][0];
  const sel = (id, list, v) => `<select id="${id}">${list.map(([k, l]) => `<option value="${esc(k)}" ${k === v ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
  $('#model').innerHTML = `
    <div class="row wrap">${names.length ? names.map(n => `<button class="chip small ${n === E.name ? 'on' : ''}" data-load="${esc(n)}">${esc(n)}</button>`).join('') : '<small>No saved ensembles yet.</small>'}</div>
    <div class="row"><input class="txt" id="ens-name" value="${esc(E.name)}" placeholder="Ensemble name" style="flex:1;width:auto">
      <button class="chip small" data-ens="save">Save as</button><button class="chip small ghost" data-ens="del" ${names.includes(E.name) ? '' : 'disabled'}>Delete</button></div>
    <div class="row">${sel('ens-pair', en.pairs.map(p => [p, p]), E.pair)}${sel('ens-algo', opts, E.algo)}</div>
    <div class="ens-models">${usable().map(m => { const t = tagOf(m), on = E.models.includes(t);
      return `<div class="m ${on ? 'on' : ''}" data-tag="${esc(t)}"><i></i><span title="${esc(m.name)}">${esc(m.name)}</span><span class="badge">${esc(m.arch)}</span>
        <input class="wt" type="number" min="${en.weight[0]}" max="${en.weight[1]}" value="${E.w[t] || 1}" ${wOn ? '' : 'disabled'} title="Weight (Average algorithms only)"></div>` }).join('') || '<small>No separation models installed.</small>'}</div>
    <small>Tick two or more models. Weights count a model several times in an Average algorithm.</small>`;
}
$('#model').onclick = async e => {
  const l = e.target.closest('[data-load]'), b = e.target.closest('[data-ens]'), m = e.target.closest('[data-tag]');
  if (l) { const x = S.ens.saved[l.dataset.load]; Object.assign(E, { name: l.dataset.load, pair: x.pair, algo: x.algo, models: [...x.models], w: { ...x.weights } }); saveE(); renderModelCard(); renderStems() }
  else if (b && b.dataset.ens === 'save') {
    const r = await api().ensemble_save(ensPayload());
    if (r.error) return status(r.error, true);
    S = r; renderAll(); status(`Ensemble “${E.name}” saved`);
  } else if (b) {
    if (b.dataset.armed) { S = await api().ensemble_delete(E.name); renderAll() } else { b.dataset.armed = 1; b.textContent = 'Confirm delete' }
  } else if (m && !e.target.closest('input')) {
    const t = m.dataset.tag; E.models = E.models.includes(t) ? E.models.filter(x => x !== t) : [...E.models, t]; saveE(); m.classList.toggle('on');
  }
};
$('#model').onchange = e => {
  const t = e.target;
  if (t.id === 'ens-pair') { E.pair = t.value; saveE(); renderModelCard(); renderStems() }
  else if (t.id === 'ens-algo') { E.algo = t.value; saveE(); renderModelCard() }
  else if (t.classList.contains('wt')) { E.w[t.closest('[data-tag]').dataset.tag] = Math.max(S.ens.weight[0], Math.min(S.ens.weight[1], +t.value || 1)); saveE() }
};
$('#model').oninput = e => { if (e.target.id === 'ens-name') { E.name = e.target.value; saveE(); const d = $('#model [data-ens=del]'); d.disabled = !(E.name in S.ens.saved); d.textContent = 'Delete'; delete d.dataset.armed } };

function renderStems() {
  const m = cur(), el = $('#stems');
  if (isEns()) { el.innerHTML = `<button class="on">${esc(E.pair)}</button>`; return }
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
function renderRun() {
  for (const [id, mine] of [['#start', !toolRun], ['#t-start', toolRun]]) {
    const b = $(id), on = running && mine;
    b.textContent = on ? '■ STOP' : '▶ START'; b.classList.toggle('stop', on); b.classList.toggle('btn-accent', !on); b.disabled = running && !mine;
  }
}
$('#start').onclick = async () => {
  if (running) { api().stop(); return }
  if (!S.inputs.length) return status('Add some audio files first', true);
  const m = cur(), ens = isEns(), ep = ens ? ensPayload() : null;
  if (!m && !ens) return status('Choose a model first', true);
  if (ens && ep.models.length < 2) return status('Tick at least two models for an ensemble', true);
  const ds = m && m.arch === 'Demucs' ? LS.get('demucsStems', 'All stems') : 'All stems';
  toolRun = false; plStopAll(); $('#results').innerHTML = ''; setBar(0); fileInfo = ''; lastError = null;
  const r = await api().run(ds === 'All stems' ? null : ds, ep);
  if (typeof r === 'string') return status(r, true);
  if (r) { running = true; renderRun(); status('Starting…') }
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
    renderPlayers(e.stems || [], e.files || []);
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
  const skins = [...new Set([...S.skins.filter(s => s !== 'ableton'), ...(S.live_themes.length ? ['ableton'] : [])]), ...Object.keys(S.user_skins)];
  $('#skins').innerHTML = skins.map(s => `<button class="inner ${s === S.skin ? 'on' : ''}" data-skin="${esc(s)}">${esc(skinName(s))}</button>`).join('');
  const mine = S.skin.startsWith('u:');
  $('#skin-actions').innerHTML = [['new', 'New skin'], ['copy', 'Edit a copy'], ['edit', 'Edit', !mine], ['del', 'Delete', !mine], ['imp', 'Import .css'], ['exp', 'Export .css']]
    .map(([a, t, off]) => `<button class="chip small" data-sa="${a}" ${off ? 'disabled' : ''}>${t}</button>`).join('');
  $('#skins').style.display = $('#skin-actions').style.display = K ? 'none' : '';
  $('#skin-ed').hidden = !K;
  $('#live-theme').innerHTML = S.live_themes.map(t => `<option ${t === S.live_theme ? 'selected' : ''}>${esc(t)}</option>`).join('') || '<option>Ableton Live not found</option>';
  $('#preset-list').innerHTML = S.presets.map(p => `<div class="inner"><span>${esc(p)}</span><button class="chip small ghost" data-del="${esc(p)}">Delete</button></div>`).join('') || '<small>No presets saved yet.</small>';
}
$('#skins').onclick = async e => { const b = e.target.closest('[data-skin]'); if (!b) return; S.skin = await api().set_skin(b.dataset.skin); applySkin(S.skin, true); renderSettings() };
$('#live-theme').onchange = async e => { S.live_theme = e.target.value; S.skin = await api().set_skin('ableton', e.target.value); applySkin('ableton', true); renderSettings() };
// ---------- skin maker ----------
let K = null;  // the open editor: { id (user skin being edited, or null), name, mode: 'quick' | 'adv', seeds, v (all variables) }
const skinVars = id => id.startsWith('u:') ? S.user_skins[id]?.vars : S.skin_vars[id];
const skinName = id => id.startsWith('u:') ? S.user_skins[id]?.name || id : SKIN_NAMES[id] || id;
const skinSlug = n => n.replace(/[^A-Za-z0-9 ._()&+-]/g, '').trim().slice(0, 40).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');  // mirrors remix/skins.py
const seedsOf = v => ({ bg: v.bg, ink: v.ink, accent: v.accent, scheme: v['color-scheme'] });
const SEEDS = [['bg', 'Background'], ['ink', 'Text'], ['accent', 'Accent']];
const SKIN_LABEL = { 'on-accent': 'Text on accent', w1: 'Wave 1', w2: 'Wave 2', w3: 'Wave 3', vox: 'Vocals', inst: 'Instrumental', drm: 'Drums', bass: 'Bass', oth: 'Other',
  glass: 'Glass', glass2: 'Glass 2', edge: 'Edge', hi: 'Highlight', line: 'Lines', shadow: 'Shadow', bg: 'Background', ink: 'Text', mute: 'Muted text', accent: 'Accent' };

async function refreshSkins() { S = await api().state(); running = S.running; applySkin(S.skin); renderAll() }
function openEditor(vars, id, name) {
  const base = vars ? normalize(vars) : null;
  const seeds = base ? seedsOf(base) : { bg: '#edf2ef', ink: '#1d2622', accent: '#2e8b6e', scheme: 'light' };
  K = { id, name: name || 'My skin', mode: 'quick', seeds, v: { ...derive(seeds), ...base } };  // derive() fills anything a skin lacks
  renderEditor(); renderSettings(); setSkinVars(K.v);
}
function renderEditor() {
  const v = K.v, quick = K.mode === 'quick', chip = (on, a, val, t) => `<button class="chip small ${on ? 'on' : ''}" data-${a}="${val}">${t}</button>`;
  const col = (k, t, hex) => `<label><span>${t}</span><input type="color" data-k="${k}" value="${hex}"></label>`;
  const adv = [...SKIN_SOLID, ...SKIN_GLASS].map(k => {
    const p = parseCol(v[k]), t = SKIN_LABEL[k] || k;
    return SKIN_GLASS.includes(k)
      ? `<label class="wide"><span style="flex:0 0 80px">${t}</span><input type="color" data-k="${k}" value="${rgbHex(p.c)}"><input type="range" data-a="${k}" min="0" max="1" step=".01" value="${p.a}"><output>${Math.round(p.a * 100)}%</output></label>`
      : col(k, t, rgbHex(p.c));
  }).join('') + `<label class="wide"><span style="flex:0 0 80px">Wash</span><input type="range" data-n="wash" min="0" max="1" step=".01" value="${parseFloat(v.wash)}"><output>${parseFloat(v.wash)}</output></label>
    <label class="wide"><span style="flex:0 0 80px">Corners</span><input type="range" data-n="radius" min="0" max="24" step="1" value="${parseInt(v.radius)}"><output>${parseInt(v.radius)}px</output></label>`;
  $('#skin-ed').innerHTML = `
    <div class="row"><input class="txt" id="ed-name" maxlength="40" placeholder="Skin name" value="${esc(K.name)}">
      ${chip(quick, 'mode', 'quick', 'Quick')}${chip(!quick, 'mode', 'adv', 'Advanced')}</div>
    <div class="row">${chip(v['color-scheme'] !== 'dark', 'scheme', 'light', 'Light')}${chip(v['color-scheme'] === 'dark', 'scheme', 'dark', 'Dark')}</div>
    <div class="vars">${quick ? SEEDS.map(([k, t]) => `<label><span>${t}</span><input type="color" data-seed="${k}" value="${rgbHex(parseCol(K.seeds[k]).c)}"></label>`).join('') : adv}</div>
    ${quick ? '<small>Everything else is worked out from these three colours. Use Advanced to fine-tune.</small>' : ''}
    <div class="row"><button class="chip btn-accent" data-ed="save">Save</button><button class="chip" data-ed="cancel">Cancel</button></div>`;
}
$('#skin-ed').oninput = e => {
  const t = e.target, row = t.closest('label');
  if (t.dataset.seed) { K.seeds[t.dataset.seed] = t.value; K.v = derive(K.seeds) }
  else if (t.dataset.k || t.dataset.a) {
    const k = t.dataset.k || t.dataset.a;
    if (!SKIN_GLASS.includes(k)) K.v[k] = t.value;
    else { const a = +row.querySelector('[type=range]').value; K.v[k] = rgbaStr(hexRgb(row.querySelector('[type=color]').value), a); row.querySelector('output').textContent = Math.round(a * 100) + '%' }
  } else if (t.dataset.n) {
    K.v[t.dataset.n] = t.dataset.n === 'wash' ? String(+t.value) : t.value + 'px';
    row.querySelector('output').textContent = t.dataset.n === 'wash' ? +t.value : t.value + 'px';
  } else return;
  setSkinVars(K.v);
};
$('#skin-ed').onclick = async e => {
  const b = e.target.closest('button'); if (!b) return;
  K.name = $('#ed-name').value;
  if (b.dataset.mode) { K.mode = b.dataset.mode; K.seeds = seedsOf(K.v); renderEditor() }  // switching keeps the colours as they are
  else if (b.dataset.scheme) {
    K.v['color-scheme'] = b.dataset.scheme;
    if (K.mode === 'quick' && K.seeds.scheme !== b.dataset.scheme) {  // a light skin flipped to dark swaps background and text
      K.seeds = { ...K.seeds, bg: K.seeds.ink, ink: K.seeds.bg, scheme: b.dataset.scheme }; K.v = derive(K.seeds);
    }
    renderEditor(); setSkinVars(K.v);
  } else if (b.dataset.ed === 'cancel') { K = null; applySkin(S.skin); renderSettings() }
  else if (b.dataset.ed === 'save') {
    const name = K.name.trim(), slug = skinSlug(name) || 'skin';
    if (!K.id && S.user_skins['u:' + slug]) return status(`A skin called “${name}” already exists`, true);
    const r = await api().save_skin(name, K.v, K.id);
    if (r.error) return status(r.error, true);
    K = null; await refreshSkins(); status(`Skin “${skinName(r.id)}” saved`);
  }
};
$('#skin-actions').onclick = async e => {
  const b = e.target.closest('[data-sa]'); if (!b) return;
  const a = b.dataset.sa, vars = skinVars(S.skin), name = skinName(S.skin);
  if (a === 'new') openEditor();
  else if (a === 'imp') {
    const r = await api().import_skin(); if (!r) return;
    if (r.error) return status(r.error, true);
    await api().set_skin(r.id); await refreshSkins(); status(`Imported “${r.name}”`);
  } else if (!vars) status('This skin has no colours to read yet', true);
  else if (a === 'copy') openEditor(vars, null, name + ' copy');
  else if (a === 'edit') openEditor(vars, S.skin, name);
  else if (a === 'exp') { const r = await api().export_skin(name, vars); if (r) status(`Exported to ${r.path}`) }
  else if (a === 'del') {
    if (b.dataset.armed) { await api().delete_skin(S.skin); await refreshSkins(); status(`Skin “${name}” deleted`) }
    else { b.dataset.armed = 1; b.textContent = 'Confirm delete' }
  }
};
$('#preset-list').onclick = async e => {
  const b = e.target.closest('[data-del]'); if (!b) return;
  if (b.dataset.armed) { S = await api().delete_preset(b.dataset.del); renderAll() } else { b.dataset.armed = 1; b.textContent = 'Confirm delete' }
};

// ---------- finished results player (Web Audio) ----------
// Per stem: source -> gain -> split -> left/right gain -> merge -> out. The left/right gains are UVR 6's balance law
// (uvr6/ui/player/mixer.py pan_gains), so Export Mix sums exactly what is heard. Every source starts at one ctx time.
let ctx = null, ticking = false;
const PL = {};  // result folder -> player
const AC = () => ctx ||= new (window.AudioContext || window.webkitAudioContext)();
const fmt = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
const panGains = p => { const f = Math.cos(Math.abs(p) * Math.PI / 2); return p > 0 ? [f, 1] : [1, f] };
const fetchBuf = async url => AC().decodeAudioData(await (await fetch(url)).arrayBuffer());
const lp = P => P.a == null && P.b == null ? null : [P.a ?? 0, Math.min(P.dur, Math.max(P.b ?? P.dur, (P.a ?? 0) + .25))];
const q = (P, sel) => P.el.querySelector(sel);

function renderPlayers(stems, files = []) {
  plStopAll();
  const by = {};
  for (const s of stems) (by[dir(s.path)] ||= []).push(s);
  $(toolRun ? '#t-results' : '#results').innerHTML = Object.entries(by).map(([f, l]) => `<div class="pl inner" data-f="${esc(f)}">
    <div class="row"><b class="nm" title="${esc(f)}">${esc(f.split('/').slice(-2).join(' / '))}</b><span class="sp"></span><button class="chip small" data-reveal="${esc(f)}">Show in Finder</button></div>
    <div class="row tp"><button class="chip small" data-a="play" disabled>▶</button><span class="tm cur">0:00</span><input type="range" class="seek" min="0" max="1000" value="0" disabled><span class="tm len">–</span></div>
    ${l.map((s, i) => `<div class="st" data-i="${i}"><b style="color:${color(s.name)}">${esc(s.name)}</b>
      <div class="wv"><canvas style="color:${color(s.name)}"></canvas><i class="ph"></i></div>
      <button class="chip small ghost" data-a="mute" title="Mute">M</button><button class="chip small ghost" data-a="solo" title="Solo">S</button>
      <input type="range" data-a="vol" min="0" max="150" value="100" title="Volume"><input type="range" data-a="pan" min="-100" max="100" value="0" title="Pan (double-click to centre)"></div>`).join('')}
    <div class="row pr"><small>Loop</small><button class="chip small ghost" data-a="la">A</button><button class="chip small ghost" data-a="lb">B</button><button class="chip small ghost" data-a="lc">Clear</button><small class="lt"></small>
      <span class="sp"></span><small>Key</small><button class="chip small ghost" data-a="k-">−</button><b class="kv">0</b><button class="chip small ghost" data-a="k+">+</button><small class="ks"></small>
      <button class="chip small" data-a="export">Export Mix</button></div>
    <div class="ex"></div></div>`).join('');
  $(toolRun ? '#t-results' : '#results').insertAdjacentHTML('beforeend', files.map(p => `<div class="pl inner"><div class="row"><b class="nm" title="${esc(p)}">${esc(base(p))}</b><span class="sp"></span><button class="chip small" data-reveal="${esc(p)}">Show in Finder</button></div></div>`).join(''));
  for (const [f, l] of Object.entries(by)) plLoad(f, l);
}
function plLoad(f, l) {
  const P = PL[f] = { f, el: document.querySelector(`.pl[data-f="${CSS.escape(f)}"]`), a: null, b: null, key: 0, want: 0, keys: {}, pos: 0, t0: 0, dur: 0, playing: false,
    stems: l.map(s => ({ ...s, vol: 1, pan: 0, mute: false, solo: false })) };
  Promise.all(l.map(s => fetchBuf(s.url))).then(bufs => {
    P.dur = Math.max(...bufs.map(b => b.duration));
    bufs.forEach((b, i) => { const s = P.stems[i]; s.buf = s.orig = b; plNodes(s); plWave(P, i) });
    plMix(P); q(P, '[data-a=play]').disabled = q(P, '.seek').disabled = false; q(P, '.len').textContent = fmt(P.dur);
  }).catch(err => q(P, '.ex').innerHTML = `<span class="err">⚠ Could not load the stems: ${esc(err.message || err)}</span>`);
}
function plNodes(s) {
  const c = AC(), sp = c.createChannelSplitter(2), mg = c.createChannelMerger(2);
  s.g = c.createGain(); s.gl = c.createGain(); s.gr = c.createGain();
  s.g.channelCount = 2; s.g.channelCountMode = 'explicit';  // a mono file is spread to both sides
  s.g.connect(sp); sp.connect(s.gl, 0); sp.connect(s.gr, 1); s.gl.connect(mg, 0, 0); s.gr.connect(mg, 0, 1); mg.connect(c.destination);
}
function plWave(P, i) {
  const s = P.stems[i], cv = P.el.querySelectorAll('canvas')[i], W = cv.width = 800, H = cv.height = 40, x = cv.getContext('2d');
  const d = s.buf.getChannelData(0), n = Math.ceil(P.dur * s.buf.sampleRate / W), pk = [];
  for (let k = 0; k < W; k++) { let m = 0; for (let j = k * n; j < (k + 1) * n && j < d.length; j += 4) m = Math.max(m, Math.abs(d[j])); pk.push(m) }
  const top = Math.max(...pk, 1e-6);
  x.fillStyle = getComputedStyle(cv).color;
  pk.forEach((m, k) => { const h = Math.max(1, m / top * H); x.fillRect(k, (H - h) / 2, 1, h) });
}
function plMix(P) {
  const any = P.stems.some(s => s.solo), t = AC().currentTime;
  P.stems.forEach((s, i) => {
    if (!s.g) return;
    s.g.gain.setTargetAtTime((any ? s.solo : !s.mute) ? s.vol : 0, t, .01);
    [s.gl.gain.value, s.gr.gain.value] = panGains(s.pan);
    const r = P.el.querySelectorAll('.st')[i];
    r.querySelector('[data-a=mute]').classList.toggle('on', s.mute); r.querySelector('[data-a=solo]').classList.toggle('on', s.solo);
  });
}
function plPos(P) {
  if (!P.playing) return P.pos;
  let t = Math.max(0, ctx.currentTime - P.t0); const l = lp(P);
  if (l && t >= l[1]) t = l[0] + (t - l[0]) % (l[1] - l[0]);
  return Math.min(t, P.dur);
}
function plHalt(P) {
  for (const s of P.stems) { try { s.src?.stop() } catch { } s.src?.disconnect(); s.src = null }
}
function plPlay(P, off = P.pos) {
  plHalt(P);
  const l = lp(P), c = AC(); c.resume();
  if (l && off >= l[1]) off = l[0];
  if (off >= P.dur - .02) off = 0;
  const when = c.currentTime + .06;
  for (const s of P.stems) {
    const n = c.createBufferSource(); n.buffer = s.buf;
    if (l) { n.loop = true; n.loopStart = l[0]; n.loopEnd = l[1] }
    n.connect(s.g); n.start(when, off); s.src = n;
  }
  P.t0 = when - off; P.playing = true;
  if (!ticking) { ticking = true; requestAnimationFrame(tick) }
}
function plPause(P) { P.pos = plPos(P); plHalt(P); P.playing = false; plUi(P) }
function plSeek(P, t) { P.pos = t; if (P.playing) plPlay(P, t); plUi(P) }
function plStopAll() { for (const k in PL) { plHalt(PL[k]); delete PL[k] } }
function plUi(P) {
  const t = plPos(P);
  q(P, '[data-a=play]').textContent = P.playing ? '❚❚' : '▶';
  q(P, '.cur').textContent = fmt(t);
  if (!P.drag && P.dur) q(P, '.seek').value = t / P.dur * 1000;
  P.el.querySelectorAll('.ph').forEach(i => i.style.left = (P.dur ? t / P.dur * 100 : 0) + '%');
}
function tick() {
  let any = false;
  for (const P of Object.values(PL)) {
    if (P.playing && !lp(P) && ctx.currentTime - P.t0 >= P.dur) { plHalt(P); P.playing = false; P.pos = 0 }
    any ||= P.playing; plUi(P);
  }
  if (any) requestAnimationFrame(tick); else ticking = false;
}
function plLoopUi(P) {
  if (P.a != null && P.b != null && P.a > P.b) [P.a, P.b] = [P.b, P.a];
  q(P, '.lt').textContent = lp(P) ? `${fmt(lp(P)[0])} – ${fmt(lp(P)[1])}` : '';
  q(P, '[data-a=la]').classList.toggle('on', P.a != null); q(P, '[data-a=lb]').classList.toggle('on', P.b != null);
  if (P.playing) plPlay(P, plPos(P));
}
// key: Python renders the non-drum stems (Rubber Band); the page swaps every buffer at the current position
function plKey(P, st) {
  P.want = Math.max(-12, Math.min(12, st));
  q(P, '.kv').textContent = (P.want > 0 ? '+' : '') + P.want;
  if (!P.want || P.keys[P.want]) return plSwap(P, P.want);
  q(P, '.ks').textContent = 'Rendering…'; api().practice_key(P.f, P.want);
}
function plSwap(P, st) {
  P.key = st; P.stems.forEach((s, i) => s.buf = st ? P.keys[st][i] : s.orig);
  q(P, '.ks').textContent = '';
  if (P.playing) plPlay(P, plPos(P));
}
async function onPractice(f, st, pct, urls) {
  const P = PL[f]; if (!P || st !== P.want) return;
  const ks = q(P, '.ks');
  if (pct < 0) { ks.textContent = '⚠ ' + urls; return }
  if (pct < 100) { ks.textContent = `Rendering ${pct}%`; return }
  ks.textContent = 'Loading…';
  try {
    const bufs = await Promise.all(P.stems.map(s => urls[s.path] ? fetchBuf(urls[s.path]) : s.orig));
    if (st === P.want) { P.keys[st] = bufs; plSwap(P, st) }
  } catch (err) { ks.textContent = '⚠ ' + (err.message || err) }
}
function bindRes(ev, fn) { document.querySelectorAll('.results').forEach(r => r[ev] = fn) }
bindRes('onclick', async e => {
  const r = e.target.closest('[data-reveal]'); if (r) return api().reveal(r.dataset.reveal);
  const b = e.target.closest('button[data-a]'), el = e.target.closest('.pl'); if (!b || !el) return;
  const P = PL[el.dataset.f], s = P.stems[+b.closest('.st')?.dataset.i], pos = plPos(P);
  switch (b.dataset.a) {
    case 'play': if (P.playing) plPause(P); else { Object.values(PL).forEach(o => o.playing && plPause(o)); plPlay(P) } plUi(P); break;
    case 'mute': s.mute = !s.mute; plMix(P); break;
    case 'solo': s.solo = !s.solo; plMix(P); break;
    case 'la': P.a = pos; plLoopUi(P); break;
    case 'lb': P.b = pos; plLoopUi(P); break;
    case 'lc': P.a = P.b = null; plLoopUi(P); break;
    case 'k-': plKey(P, P.want - 1); break;
    case 'k+': plKey(P, P.want + 1); break;
    case 'export': {
      const ex = q(P, '.ex'); b.disabled = true; ex.textContent = 'Exporting…';
      const m = await api().export_mix(P.f, { semitones: P.key, stems: P.stems.map(x => ({ path: x.path, gain: x.vol, pan: x.pan, mute: x.mute, solo: x.solo })) });
      b.disabled = false;
      ex.innerHTML = m.error ? `<span class="err">⚠ ${esc(m.error)}</span>` : `<div class="row"><small>✓ ${esc(base(m.path))}</small><button class="chip small" data-reveal="${esc(m.path)}">Show in Finder</button></div>`;
    }
  }
});
bindRes('oninput', e => {
  const t = e.target, el = t.closest('.pl'); if (!el) return;
  const P = PL[el.dataset.f];
  if (t.classList.contains('seek')) { P.drag = true; q(P, '.cur').textContent = fmt(t.value / 1000 * P.dur); return }
  const s = P.stems[+t.closest('.st')?.dataset.i];
  if (t.dataset.a === 'vol') s.vol = t.value / 100; else if (t.dataset.a === 'pan') s.pan = t.value / 100; else return;
  plMix(P);
});
bindRes('onchange', e => { const t = e.target, el = t.closest('.pl'); if (el && t.classList.contains('seek')) { const P = PL[el.dataset.f]; P.drag = false; plSeek(P, t.value / 1000 * P.dur) } });
bindRes('ondblclick', e => { const t = e.target; if (t.dataset.a === 'pan') { t.value = 0; t.dispatchEvent(new Event('input', { bubbles: true })) } });

// ---------- tools tab (specs come from remix/tool_specs.py via Api.tools) ----------
let TL = [], tool = LS.get('tool', 'Change Pitch'), TF = {};  // TF[tool] = { files: [], a: '', b: '' }
const tspec = () => TL.find(t => t.name === tool) || TL[0];
const tf = () => TF[tool] ||= { files: [], a: '', b: '' };
const OPTV = {};  // option key -> value as edited (sent on Start)
async function loadTools() {
  TL = await api().tools();
  for (const t of TL) for (const o of t.options) OPTV[o.key] ??= o.value;  // keep edits not yet sent
  $('#t-pick').innerHTML = TL.map(t => `<option value="${esc(t.name)}" ${t.name === tool ? 'selected' : ''}>${esc(t.name)}${t.experimental ? ' (Experimental on Mac)' : ''}</option>`).join('');
  renderTool();
}
$('#t-pick').onchange = e => { tool = e.target.value; LS.set('tool', tool); renderTool() };
const HINT = { single: 'One file at a time; add several to run them in turn.', pair: 'Takes two files: choose A and B.', many: 'Takes all the files together; add two or more.' };
function renderTool() {
  const t = tspec(); if (!t) return;
  $('#t-note').textContent = HINT[t.inputs] + (t.name === 'AutoMashup' ? ' The first file is the main song.' : '') + (t.note ? ' ⚠️ ' + t.note : '');
  renderToolInputs(t);
  $('#t-opts').innerHTML = t.options.map((o, i) => {
    const v = OPTV[o.key], pair = c => Array.isArray(c) ? c : [c, c];
    if (o.type === 'bool') return `<div class="tg inner" data-o="${i}">${esc(o.label)}<span class="sw ${v ? 'on' : ''}"></span></div>`;
    let ctl;
    if (o.type === 'number') ctl = `<input type="number" data-o="${i}" min="${o.min}" max="${o.max}" step="${o.step}" value="${esc(v)}">`;
    else if (o.type === 'file') ctl = `<div class="pathbox" data-o="${i}"><span title="${esc(v)}">${v ? '‎' + esc(v) : 'No file chosen'}</span><button class="chip small" data-pick>Choose…</button></div>`;
    else if (o.type === 'choice' && o.arch && !o.choices.length) ctl = `<select disabled><option>No model installed</option></select><small>Get one on the Models tab (${esc(o.arch)})</small>`;
    else if (o.type === 'choice') ctl = `<select data-o="${i}">${o.arch && !v ? '<option value="">Choose model…</option>' : ''}${o.choices.map(pair).map(([val, lab]) => `<option value="${esc(val)}" ${val === v ? 'selected' : ''}>${esc(lab)}</option>`).join('')}</select>`;
    else ctl = `<input class="txt" style="width:100%" data-o="${i}" value="${esc(v)}">`;
    return `<label class="${o.type === 'file' ? 'wide' : ''}">${esc(o.label)}${ctl}</label>`;
  }).join('') || '<small>No options.</small>';
}
function renderToolInputs(t) {
  const f = tf(), nm = p => `<span title="${esc(p)}">${esc(base(p))}</span>`;
  if (t.inputs === 'pair') {
    $('#t-in-title').textContent = 'Input · 2 files';
    $('#t-add').style.display = $('#t-clear').style.display = 'none';
    $('#t-drop').innerHTML = [['a', t.labels[0]], ['b', t.labels[1]]].map(([k, lab]) =>
      `<div class="slot inner"><b>${esc(lab)}</b>${f[k] ? nm(f[k]) : '<span class="empty" style="margin:0;text-align:left">Not chosen</span>'}<button class="chip small" data-slot="${k}">Choose…</button></div>`).join('');
    return;
  }
  $('#t-add').style.display = $('#t-clear').style.display = '';
  const n = f.files.length;
  $('#t-in-title').textContent = `Input · ${n} file${n === 1 ? '' : 's'}`;
  $('#t-drop').innerHTML = n ? f.files.map((p, i) => `<div class="file inner" title="${esc(p)}"><div class="nm"><b>${esc(base(p))}</b><br><small>${esc(dir(p))}</small></div><button class="x" data-i="${i}" title="Remove">×</button></div>`).join('')
    : '<div class="empty">Add audio files<br><small>with ＋ Add files</small></div>';
}
$('#t-drop').onclick = async e => {
  const f = tf(), x = e.target.closest('[data-i]'), sl = e.target.closest('[data-slot]');
  if (x) f.files.splice(+x.dataset.i, 1);
  else if (sl) { const r = await api().pick_files(false); if (r.length) f[sl.dataset.slot] = r[0] }
  else return;
  renderToolInputs(tspec());
};
$('#t-add').onclick = async () => { const f = tf(); f.files = [...new Set([...f.files, ...await api().pick_files(true)])]; renderToolInputs(tspec()) };
$('#t-clear').onclick = () => { tf().files = []; renderToolInputs(tspec()) };
const optOf = el => tspec().options[+el.closest('[data-o]').dataset.o];
$('#t-opts').onclick = async e => {
  const t = e.target.closest('.tg[data-o]'), p = e.target.closest('[data-pick]');
  if (t) { const o = optOf(t); OPTV[o.key] = !OPTV[o.key]; t.querySelector('.sw').classList.toggle('on', OPTV[o.key]) }
  if (p) { const o = optOf(p), r = await api().pick_files(false, true); if (r.length) { OPTV[o.key] = r[0]; renderTool() } }
};
$('#t-opts').onchange = e => {
  const el = e.target.closest('input[data-o],select[data-o]'); if (!el) return;
  const o = optOf(el);
  const n = parseFloat(el.value);
  OPTV[o.key] = o.type === 'number' ? Math.min(o.max, Math.max(o.min, Number.isFinite(n) ? n : o.min)) : el.value;
  if (o.type === 'number') el.value = OPTV[o.key];
};
$('#t-start').onclick = async () => {
  if (running) { api().stop(); return }
  const t = tspec(), f = tf(), inputs = t.inputs === 'pair' ? [f.a, f.b].filter(Boolean) : f.files;
  const opts = Object.fromEntries(t.options.map(o => [o.key, OPTV[o.key]]));
  toolRun = true; plStopAll(); $('#t-results').innerHTML = ''; setBar(0); fileInfo = ''; lastError = null;
  const r = await api().run_tool(t.name, inputs, opts);
  if (typeof r === 'string') return status(r, true);
  if (r) { running = true; renderRun(); status('Starting…') }
};
