"""Unified model catalog for the web UI, built on UVR 6: its Download Center list (download_checks + model catalog
metadata, uvr6.models.catalog) joined to the installed models (uvr6.models.registry), with kind, stems, benchmark SDR
(remix/data/model_scores.json), source link and a short card. Downloads go through uvr6.models.download, and
Hugging Face links through uvr6.models.hf_install. No Tk/Qt here; runs in the web UI process."""
import html, json, os, re, threading, urllib.request

from remix import engine
from remix.engine import HOME
from uvr6.models.registry import ARCH_FOLDERS
GUI = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data')  # model_scores.json
UA = {'User-Agent': 'UVR-fork-model-catalog'}
SETTING = {'VR Arc': 'vr_model', 'MDX-Net': 'mdx_net_model', 'Demucs': 'demucs_model'}  # registry arch -> setting
# registry archs that are not separation models (used by audio tools later)
TOOL_ARCHS = ('Apollo', 'MedleyVox', 'UniverSR', 'AudioSR', 'Historical Denoiser', 'MIDI')

SOURCES = {  # display family -> raw text the card is pulled from (others: the model catalog's own text)
    'MDX23C': 'https://raw.githubusercontent.com/ZFTurbo/Music-Source-Separation-Training/main/docs/pretrained_models.md',
    'Demucs': 'https://raw.githubusercontent.com/facebookresearch/demucs/main/README.md',
}
BLURB = {
    'VR': "UVR's original VR-architecture models: spectrogram CNNs. Light and quick; the go-to family for utility jobs (de-echo, de-noise, karaoke, backing vocals).",
    'MDX-Net': 'MDX-Net models trained by the UVR team from the Music Demixing Challenge architecture. Strong two-stem vocal / instrumental splits.',
    'MDX23C': "MDX23C: ZFTurbo's newer full-band TFC-TDF network. Higher quality than classic MDX-Net, slower and heavier.",
    'Demucs': "Demucs by Meta AI. v4 is a hybrid transformer that splits a mix into vocals, drums, bass and other (6-stem adds guitar and piano).",
    'BS-Roformer': 'Band-Split RoPE Transformer: the current top family for vocal / instrumental and multi-stem separation. Heavy, very clean.',
    'Mel-Roformer': 'Mel-Band RoPE Transformer: band-split on the mel scale; the other top family for vocals and instrumentals.',
    'Roformer': 'Roformer-family transformer separation model.',
    'SCNet': 'SCNet: sparse-compression network for 4-stem (vocals, drums, bass, other) separation.',
    'Bandit': 'Bandit: band-split RNN for cinematic dialog / music / effects separation.',
    'Apollo': 'Apollo: audio restoration (repairs lossy / band-limited audio). Used by the audio tools, not for separation.',
}
# (pattern, purpose, stems). First match wins on the model name.
UTILITY = [(r'de-?noise|noise', 'De-noise', ['Clean', 'Noise']), (r'crowd', 'Crowd removal', ['No crowd', 'Crowd']),
           (r'echo', 'De-echo / de-reverb', ['Dry', 'Echo']), (r'reverb', 'De-reverb', ['Dry', 'Reverb']),
           (r'kara', 'Karaoke: lead vs backing', ['Lead vocals', 'Backing + inst']), (r'bve', 'Backing vocals', ['Lead vocals', 'Backing vocals']),
           (r'drumsep', 'Drum split', ['Kick', 'Snare', 'Toms', 'Hi-hat', 'Cymbals']), (r'bleed', 'De-bleed', ['Clean', 'Bleed'])]
SINGLE_STEM = [(r'_(vocals)$', 'Vocals'), (r'_(other)$', 'Other'), (r'_(bass)$', 'Bass'), (r'_(drums)$', 'Drums'), (r'wind', 'Wind inst')]
TYPE_STEMS = {'Vocals': ['Vocals', 'Instrumental'], 'Instrumental': ['Instrumental', 'Vocals'], 'Vocals / Instrumental': ['Vocals', 'Instrumental'],
              'Instrumental / Vocals': ['Instrumental', 'Vocals'], 'Multi-Stem': ['Vocals', 'Drums', 'Bass', 'Other'],
              'Cinematic': ['Speech', 'Music', 'Effects']}  # any other model_type X (Drums, Guitar, ...) -> [X, 'Rest']
UTILITY_TYPES = {'Karaoke': 'Karaoke: lead vs backing', 'Dereverb': 'De-reverb', 'Denoise': 'De-noise', 'Specialty': 'Specialty'}
TOOL_PURPOSE = {'Apollo': 'Audio restoration', 'UniverSR': 'Super-resolution (upscale)', 'AudioSR': 'Super-resolution (upscale)',
                'MedleyVox': 'Split overlapping singers', 'Historical Denoiser': 'Restore old recordings', 'MIDI': 'Transcription'}
PAIR = {'Vocals': 'Instrumental', 'Instrumental': 'Vocals', 'Lead Vocals': 'Backing Vocals', 'Backing Vocals': 'Lead Vocals'}

_catalog = None   # uvr6 Catalog of the last build(); entries by id for download() and card()
_by_key = {}
_lock = threading.Lock()


def _json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _get(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def refresh():
    """Refetch UVR 6's download lists + model catalog from the network (cache/bundled copy when offline)."""
    global _catalog
    from uvr6.models.catalog import load_catalog
    with _lock:
        _catalog = load_catalog(engine.environment()[0], prefer_cache_seconds=0)[0]
    return _catalog


def _family(entry, metadata):
    """Display family of a catalog entry: VR, MDX-Net, MDX23C, Demucs, BS-Roformer, Mel-Roformer, SCNet, Bandit, ..."""
    from uvr6.models.families import catalog_family
    n = catalog_family(entry, metadata).name
    if n.startswith('Demucs'):
        return 'Demucs'
    if n.startswith('Bandit'):
        return 'Bandit'
    return {'Mel-Band Roformer': 'Mel-Roformer'}.get(n, n)


def _classify(arch, entry_type, name):
    low = name.lower()
    if arch in TOOL_PURPOSE:
        return 'utility', TOOL_PURPOSE[arch], []
    for pat, purpose, stems in UTILITY:
        if re.search(pat, low):
            return 'utility', purpose, stems
    if arch == 'Demucs':
        return 'separation', '', ['Vocals', 'Drums', 'Bass', 'Other'] + (['Guitar', 'Piano'] if '6s' in low else [])
    if entry_type in UTILITY_TYPES:
        return 'utility', UTILITY_TYPES[entry_type], ['Vocals', 'Instrumental']
    for pat, stem in SINGLE_STEM:
        if re.search(pat, low):
            return 'separation', '', [stem, 'Rest']
    return 'separation', '', TYPE_STEMS.get(entry_type) or ([entry_type, 'Rest'] if entry_type else ['Vocals', 'Instrumental'])


def _primary(registry, metadata, mf):
    """[primary, secondary] stem of an installed VR / MDX model, from UVR's model tables (None when it has none)."""
    if mf.arch not in ('VR Arc', 'MDX-Net'):
        return None
    try:
        p = (metadata.lookup(mf.arch, registry.hash_of(mf.path)) or {}).get('primary_stem')
    except Exception:
        return None
    return [p, PAIR.get(p, p[3:] if p.startswith('No ') else 'No ' + p)] if p else None


def _blurb(e, fam):
    text = e.meta.short or BLURB.get(fam, '')
    by = ' · '.join(x for x in (f'by {e.author}' if e.author else '', e.license_name and f'License: {e.license_name}') if x)
    return f'{text} ({by})' if by and text else text or by


def build():
    """Every model as a dict; `value` is what UVR's model setting expects (None if not installed/runnable)."""
    global _catalog
    from uvr6.models.catalog import load_catalog
    paths, registry, metadata, _ = engine.environment()
    with _lock:
        if _catalog is None:
            _catalog = load_catalog(paths)[0]
        cat = _catalog
    registry.refresh()
    by_path = {str(m.path): m for a in ARCH_FOLDERS for m in registry.models(a)}
    scores = _json(os.path.join(GUI, 'model_scores.json'), {})
    out, seen = [], set()
    _by_key.clear()

    def stem_scores(*names):  # scores are keyed by the model file's stem
        return next((scores[n] for n in names if n in scores), {})

    for e in cat.entries:
        tool = e.arch in TOOL_PURPOSE
        fam = e.arch if tool else _family(e, metadata)
        dests = [str(f.dest_for(paths)) for f in e.files]
        mf = next((by_path[d] for d in dests if d in by_path), None)
        installed = mf is not None and e.is_installed(paths)
        seen.update(dests)
        kind, purpose, stems = _classify(e.arch if tool else fam, e.meta.model_type,
                                         e.display_name + ' ' + ' '.join(f.name for f in e.files))
        primary = _primary(registry, metadata, mf) if installed else None
        files = [f.name for f in e.files]
        key = e.model_id or e.key
        out.append(dict(id=key, arch=fam, name=e.display_name, kind=kind, purpose=purpose, stems=primary or stems, primary=primary,
                        scores=stem_scores(*(os.path.splitext(n)[0] for n in files if not n.endswith(('.yaml', '.yml', '.json'))), e.display_name),
                        installed=installed, value=mf.display_name if installed else None, setting=None if tool else SETTING.get(e.arch),
                        files=files, download={'key': e.key},
                        source=e.source_url or e.repository_url or 'https://github.com/TRvlvr/model_repo', blurb=_blurb(e, fam)))
        _by_key[key] = e
    # Installed files UVR's lists don't know about (custom models, Hugging Face installs, older files).
    for arch in ARCH_FOLDERS:
        for mf in registry.models(arch):
            if str(mf.path) in seen:
                continue
            tool = arch in TOOL_ARCHS
            fam = arch if tool else 'VR' if arch == 'VR Arc' else 'Demucs' if arch == 'Demucs' else \
                ('Roformer' if (metadata.lookup(arch, registry.hash_of(mf.path)) or {}).get('is_roformer') else
                 'MDX23C' if mf.path.suffix == '.ckpt' else 'MDX-Net')
            kind, purpose, stems = _classify(arch if tool else fam, '', mf.display_name)
            primary = _primary(registry, metadata, mf)
            out.append(dict(id=f'{arch}:{mf.display_name}', arch=fam, name=mf.display_name, kind=kind, purpose=purpose,
                            stems=primary or stems, primary=primary, scores=stem_scores(mf.basename, mf.model_name), installed=True,
                            value=mf.display_name, setting=None if tool else SETTING.get(arch), files=[mf.path.name], download=None,
                            source='https://github.com/TRvlvr/model_repo', blurb=BLURB.get(fam, "Installed model not in UVR's download list.")))
    return out


# ---------- downloads ----------
def download(model, progress):
    """Fetch a model's files (weights + yaml configs, all or nothing, resumable, verified) into UVR 6's model folders,
    then refresh its model tables the way the Download Center does. progress gets 0-100."""
    from uvr6.models.catalog import refresh_model_tables
    from uvr6.models.download import ModelDownloader
    paths, registry, metadata, _ = engine.environment()
    e = _by_key.get(model['id'])
    if e is None:
        raise ValueError('Not a downloadable model')
    progress(0)
    ModelDownloader().download(e, progress=lambda p: progress(min(100, p.overall_fraction * 100)))
    refresh_model_tables(paths, metadata)  # tables + settings for models newer than UVR's bundled ones; never raises
    registry.reload_name_mappers()
    registry.refresh()
    progress(100)


def install_hf(url, progress):
    """Install a model from its Hugging Face page (a uvr.json card), the way UVR 6's Install tab does.
    Returns the installed file name; raises ValueError with a plain sentence."""
    from uvr6.models import hf_install as H, installer as I
    paths, registry, metadata, _ = engine.environment()
    try:
        fetched = H.fetch_card(url)
        model = fetched.chosen() or fetched.card.models[0]
        H.check_model(fetched, model, paths)
        downloaded = H.download_model(fetched, model, paths, progress=lambda p: progress(min(99, p.overall_fraction * 100)))
        try:
            prepared = H.prepare(downloaded, registry, metadata, paths)
        except BaseException:
            H.discard(downloaded)
            raise
        if prepared.existing.status == 'installed':
            H.discard(downloaded)
            raise ValueError(prepared.existing.message)
        target = None
        if prepared.existing.status == 'collision':
            target = I.numbered_name(I.target_folder(paths, prepared.arch, prepared.kind, prepared.info.probe), prepared.name)
        result = H.install_prepared(prepared, registry, metadata, paths, target_name=target)
    except Exception as e:
        raise ValueError(getattr(e, 'message', None) or str(e) or type(e).__name__) from e
    if not result.ok:
        raise ValueError(result.reason)
    registry.reload_name_mappers()
    registry.refresh()
    progress(100)
    return result.name


# ---------- model cards ----------
_text_cache = {}


def card(model):
    """Short text about the model: the model catalog's own description, plus lines from its source page that mention it."""
    e = _by_key.get(model['id'])
    lines = []
    if e is not None:
        m = e.meta
        lines += [t for t in (m.best_for, m.details, m.technical, *m.strengths) if t]
    raw_url = SOURCES.get(model['arch'])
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
        except Exception as ex:
            print('card fetch failed:', ex)
    return {'blurb': model['blurb'], 'lines': lines[:6], 'source': model['source']}


if __name__ == '__main__':  # self-check: catalog covers UVR 6's list, known names resolve, every installed value resolves
    from uvr6.cli import _resolve_models
    registry = engine.environment()[1]
    cat = build()
    assert len({m['id'] for m in cat}) == len(cat), 'duplicate ids'
    listed = _json(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'uvr6', 'data', 'model_catalog.json'))['models']
    assert len(cat) >= len([m for m in listed if m.get('download')]) and len(cat) >= len(listed), (len(cat), len(listed))
    METHOD = {'vr_model': 'VR Architecture', 'mdx_net_model': 'MDX-Net', 'demucs_model': 'Demucs'}
    for name, setting in (('UVR-MDX-NET Inst HQ 5', 'mdx_net_model'), ('v4 | htdemucs_ft', 'demucs_model')):
        m = next(m for m in cat if m['value'] == name)
        assert m['setting'] == setting and m['installed'], m
        assert not _resolve_models(registry, METHOD[setting], [name])[1]
    bs = next(m for m in cat if m['arch'] == 'BS-Roformer')
    assert bs['setting'] == 'mdx_net_model' and bs['download'], bs
    for fam in ('Mel-Roformer', 'SCNet', 'Bandit'):
        assert any(m['arch'] == fam for m in cat), fam
    for m in cat:
        if m['installed'] and m['setting']:
            assert not _resolve_models(registry, METHOD[m['setting']], [m['value']])[1], m['id']
    arches = {}
    for m in cat:
        arches[m['arch']] = arches.get(m['arch'], 0) + 1
    print(len(cat), 'models;', sum(m['installed'] for m in cat), 'installed;', arches, '; ok')
