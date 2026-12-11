"""Unified model catalog for the web UI: every UVR model (installed + downloadable) in one list, with kind,
stems, benchmark SDR (gui_data/model_scores.json), source link and a short card, plus model downloads.
Only models this app can download or already has are listed. No Tk here; runs in the web UI process."""
import html, json, os, re, threading, time, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
GUI = os.path.join(BASE, 'gui_data')
CACHE = os.path.join(GUI, 'web_cache')
MODELS = os.environ.get('UVR_MODELS_DIR') or os.path.join(BASE, 'models')  # same rule as UVR.py
VR_DIR = os.path.join(MODELS, 'VR_Models')
MDX_DIR = os.path.join(MODELS, 'MDX_Net_Models')
MDX_C_CONFIGS = os.path.join(MDX_DIR, 'model_data', 'mdx_c_configs')
DEMUCS_DIR = os.path.join(MODELS, 'Demucs_Models')
DEMUCS_NEW_DIR = os.path.join(DEMUCS_DIR, 'v3_v4_repo')
DOWNLOAD_CHECKS = 'https://raw.githubusercontent.com/TRvlvr/application_data/main/filelists/download_checks.json'
NORMAL_REPO = 'https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/'
MDX23_CONFIGS = 'https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/mdx_c_configs/'
UA = {'User-Agent': 'UVR-fork-model-catalog'}
os.makedirs(CACHE, exist_ok=True)

SOURCES = {  # arch -> (page people open, raw text we pull the card from)
    'VR': ('https://github.com/TRvlvr/model_repo/releases/tag/all_public_uvr_models', None),
    'MDX-Net': ('https://github.com/TRvlvr/model_repo/releases/tag/all_public_uvr_models', None),
    'MDX23C': ('https://github.com/ZFTurbo/Music-Source-Separation-Training',
               'https://raw.githubusercontent.com/ZFTurbo/Music-Source-Separation-Training/main/docs/pretrained_models.md'),
    'Demucs': ('https://github.com/facebookresearch/demucs',
               'https://raw.githubusercontent.com/facebookresearch/demucs/main/README.md'),
}
BLURB = {
    'VR': "UVR's original VR-architecture models: spectrogram CNNs. Light and quick; the go-to family for utility jobs (de-echo, de-noise, karaoke, backing vocals).",
    'MDX-Net': 'MDX-Net models trained by the UVR team from the Music Demixing Challenge architecture. Strong two-stem vocal / instrumental splits.',
    'MDX23C': "MDX23C: ZFTurbo's newer full-band TFC-TDF network. Higher quality than classic MDX-Net, slower and heavier.",
    'Demucs': "Demucs by Meta AI. v4 is a hybrid transformer that splits a mix into vocals, drums, bass and other (6-stem adds guitar and piano).",
}
# (pattern, purpose, stems). First match wins; anything else is a vocal/instrumental separation model.
UTILITY = [(r'de-?noise|noise', 'De-noise', ['Clean', 'Noise']), (r'crowd', 'Crowd removal', ['No crowd', 'Crowd']),
           (r'echo', 'De-echo / de-reverb', ['Dry', 'Echo']), (r'reverb', 'De-reverb', ['Dry', 'Reverb']),
           (r'kara', 'Karaoke: lead vs backing', ['Lead vocals', 'Backing + inst']), (r'bve', 'Backing vocals', ['Lead vocals', 'Backing vocals']),
           (r'drumsep', 'Drum split', ['Kick', 'Snare', 'Toms', 'Hi-hat', 'Cymbals']), (r'bleed', 'De-bleed', ['Clean', 'Bleed'])]
SINGLE_STEM = [(r'_(vocals)$', 'Vocals'), (r'_(other)$', 'Other'), (r'_(bass)$', 'Bass'), (r'_(drums)$', 'Drums'), (r'wind', 'Wind inst')]


def _json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _get(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def download_checks(refresh=False):
    path = os.path.join(CACHE, 'download_checks.json')
    if refresh or not os.path.isfile(path):
        try:
            data = json.loads(_get(DOWNLOAD_CHECKS))
            with open(path, 'w') as f:
                json.dump(data, f)
        except Exception as e:
            print('download list refresh failed:', e)
    return _json(path, {})


def fix_name(name, mapper):  # same rule as UVR.update_available_models
    return next((new for old, new in mapper.items() if name in old), name)


def classify(arch, name):
    low = name.lower()
    for pat, purpose, stems in UTILITY:
        if re.search(pat, low):
            return 'utility', purpose, stems
    if arch == 'Demucs':
        return 'separation', '', ['Vocals', 'Drums', 'Bass', 'Other'] + (['Guitar', 'Piano'] if '6s' in low else [])
    for pat, stem in SINGLE_STEM:
        if re.search(pat, low):
            return 'separation', '', [stem, 'Rest']
    return 'separation', '', ['Vocals', 'Instrumental']


PAIR = {'Vocals': 'Instrumental', 'Instrumental': 'Vocals', 'Lead Vocals': 'Backing Vocals', 'Backing Vocals': 'Lead Vocals'}
_hash_tables = {}


def primary_stem(path, table_path):
    """UVR identifies a model by the md5 of its last 10 MB and looks its stems up in model_data.json."""
    try:
        with open(path, 'rb') as f:
            try:
                f.seek(-10000 * 1024, 2)
            except OSError:
                f.seek(0)
            h = __import__('hashlib').md5(f.read()).hexdigest()
    except OSError:
        return None
    if table_path not in _hash_tables:
        _hash_tables[table_path] = _json(table_path, {})
    p = _hash_tables[table_path].get(h, {}).get('primary_stem')
    return [p, PAIR.get(p, p[3:] if p.startswith('No ') else 'No ' + p)] if p else None


def build():
    """Every model as a dict; `value` is what UVR's model setting expects (None if not installed/runnable)."""
    dc = download_checks()
    scores = _json(os.path.join(GUI, 'model_scores.json'), {})
    mdx_map = _json(os.path.join(MDX_DIR, 'model_data', 'model_name_mapper.json'), {})
    dem_map = _json(os.path.join(DEMUCS_DIR, 'model_data', 'model_name_mapper.json'), {})
    out, seen = [], set()

    def add(arch, label, files, installed, value, score_key, setting, dl):
        name = label.split(': ', 1)[-1]
        kind, purpose, stems = classify(arch, name + ' ' + score_key)
        sc = scores.get(score_key, {})
        primary = None
        if installed and arch in ('VR', 'MDX-Net'):
            d = VR_DIR if arch == 'VR' else MDX_DIR
            primary = primary_stem(os.path.join(d, files[0]), os.path.join(d, 'model_data', 'model_data.json'))
            stems = primary or stems
        out.append(dict(id=f'{arch}:{name}', arch=arch, name=name, kind=kind, purpose=purpose, stems=stems, primary=primary,
                        scores=sc, installed=installed, value=value if installed else None,
                        setting=setting, files=files, download=dl, source=SOURCES[arch][0], blurb=BLURB[arch]))
        seen.update(files)

    for label, f in dc.get('vr_download_list', {}).items():
        add('VR', label, [f], os.path.exists(os.path.join(VR_DIR, f)), os.path.splitext(f)[0], os.path.splitext(f)[0], 'vr_model', {'vr': f})
    mdx = {**dc.get('mdx_download_list', {}), **dc.get('mdx23c_download_list', {})}
    for label, f in mdx.items():
        cfg = None
        if isinstance(f, dict):
            f, cfg = next(iter(f.items()))
        raw = f if f.endswith('.ckpt') else os.path.splitext(f)[0]
        arch = 'MDX23C' if f.endswith('.ckpt') else 'MDX-Net'
        add(arch, label, [f], os.path.exists(os.path.join(MDX_DIR, f)), fix_name(raw, mdx_map), os.path.splitext(f)[0],
            'mdx_net_model', {'mdx': f, 'config': cfg})
    for label, files in dc.get('demucs_download_list', {}).items():
        newer = ' v3' in label or ' v4' in label
        d = DEMUCS_NEW_DIR if newer else DEMUCS_DIR
        main = next((k for k in files if k.endswith('.yaml')), next(iter(files)))
        raw = os.path.splitext(main)[0]
        add('Demucs', label, list(files), all(os.path.exists(os.path.join(d, k)) for k in files), fix_name(raw, dem_map), raw,
            'demucs_model', {'demucs': files, 'dir': d})

    # Installed files UVR's online list doesn't know about (custom/older models).
    for d, arch, exts, setting in [(VR_DIR, 'VR', ('.pth',), 'vr_model'), (MDX_DIR, 'MDX-Net', ('.onnx', '.ckpt'), 'mdx_net_model')]:
        for f in sorted(os.listdir(d)):
            if f.endswith(exts) and f not in seen:
                raw = f if f.endswith('.ckpt') else os.path.splitext(f)[0]
                add('MDX23C' if f.endswith('.ckpt') else arch, raw, [f], True,
                    fix_name(raw, mdx_map) if setting == 'mdx_net_model' else raw, os.path.splitext(f)[0], setting, None)
    return out


# ---------- downloads ----------
def download(model, progress):
    """Fetch a model's files into the fork's own models folders (never into the /Applications app)."""
    dl = model['download']
    jobs = []
    if 'vr' in dl:
        jobs = [(NORMAL_REPO + dl['vr'], os.path.join(VR_DIR, dl['vr']))]
    elif 'mdx' in dl:
        jobs = [(NORMAL_REPO + dl['mdx'], os.path.join(MDX_DIR, dl['mdx']))]
        if dl.get('config'):
            jobs.insert(0, (MDX23_CONFIGS + dl['config'], os.path.join(MDX_C_CONFIGS, dl['config'])))
    elif 'demucs' in dl:
        jobs = [(url, os.path.join(dl['dir'], k)) for k, url in dl['demucs'].items()]
    for n, (url, dst) in enumerate(jobs):
        if os.path.exists(dst):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + '.part'

        def hook(blocks, bs, total, n=n):
            if total > 0:
                progress(min(100, (n + blocks * bs / total) * 100 / len(jobs)))
        try:
            urllib.request.urlretrieve(url, tmp, hook)
            os.replace(tmp, dst)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    progress(100)


# ---------- model cards ----------
_text_cache = {}


def card(model):
    """Short text pulled from the model's source page: lines that mention the model, else the family blurb."""
    raw_url = SOURCES[model['arch']][1]
    lines = []
    if raw_url:
        try:
            if raw_url not in _text_cache:
                _text_cache[raw_url] = _get(raw_url, 20).decode('utf-8', 'ignore')
            keys = {k.lower() for k in [model['name'], *(os.path.splitext(f)[0] for f in model['files'])] if len(k) > 3}
            for ln in _text_cache[raw_url].splitlines():
                if any(k in ln.lower() for k in keys):
                    ln = re.sub(r'!\[[^\]]*\]\([^)]*\)|\[([^\]]*)\]\([^)]*\)|[*`#|>]', r'\1', ln).strip()
                    if ln and ln not in lines:
                        lines.append(html.unescape(ln))
        except Exception as e:
            print('card fetch failed:', e)
    return {'blurb': model['blurb'], 'lines': lines[:6], 'source': model['source']}


if __name__ == '__main__':  # self-check: catalog builds, values match UVR naming, no non-downloadable models
    cat = build()
    ids = {m['id']: m for m in cat}
    assert ids['MDX-Net:UVR-MDX-NET Inst HQ 4']['value'] == 'UVR-MDX-NET Inst HQ 4', ids['MDX-Net:UVR-MDX-NET Inst HQ 4']
    assert ids['Demucs:htdemucs_ft']['installed'] and ids['Demucs:htdemucs_ft']['value'] == 'v4 | htdemucs_ft'
    assert ids['MDX-Net:UVR-MDX-NET Crowd HQ 1 By Aufr33']['kind'] == 'utility'
    assert all(m['arch'] != 'Roformer' for m in cat)
    print(len(cat), 'models;', sum(m['installed'] for m in cat), 'installed; ok')
