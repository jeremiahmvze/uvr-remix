"""Remix's bridge to the UVR 6 engine (uvr6/, kept as upstream ships it).

- environment(): UVR 6 paths, model registry and settings, rooted in ~/Library/Application Support/UVR Remix
  (models/ is the same folder v1 uses, so models are shared). The first run migrates a v1 install's settings,
  presets, ensembles and skin choice once.
- separate(): one UVR 6 SeparationJob per input file, written to <export>/<Artist - Title>/<model>/ and renamed
  <Artist - Title>_(Stem).ext, reporting through emit(log=|progress=|error=) like v1's runner.
"""
import os
import re
import shutil
from argparse import Namespace
from pathlib import Path

os.environ.setdefault('PYTORCH_ENABLE_MPS_FALLBACK', '1')  # ops the Apple GPU lacks run on the CPU

HOME = Path(os.environ.get('UVR_USER_DATA_DIR') or Path.home() / 'Library' / 'Application Support' / 'UVR Remix')
V1_APP = Path('/Applications/UVR Remix.app/Contents/Resources/app')
METHODS = {'vr': 'VR Architecture', 'mdx': 'MDX-Net', 'mdx-net': 'MDX-Net', 'mdx23c': 'MDX-Net', 'roformer': 'MDX-Net',
           'demucs': 'Demucs', 'ensemble': 'Ensemble Mode'}
SETTING = {'VR Architecture': 'vr_model', 'MDX-Net': 'mdx_net_model', 'Demucs': 'demucs_model'}
ARCH = {'VR Architecture': 'VR Arc', 'MDX-Net': 'MDX-Net', 'Demucs': 'Demucs'}

_env = None


def environment():
    """(paths, registry, metadata, store), built once per process."""
    global _env
    if _env is None:
        from uvr6.cli import make_environment
        _env = make_environment(Namespace(models_dir=os.environ.get('UVR_MODELS_DIR') or str(HOME / 'models'),
                                          user_data_dir=str(HOME)))
        migrate_v1(_env[0], _env[3])
    return _env


def migrate_v1(paths, store, v1=V1_APP):
    """Once, when there is no settings.json yet: bring over v1's processing settings, presets, saved ensembles and
    web prefs. v1 is only read. Nothing already in v2 is replaced."""
    if paths.settings_file.exists():
        return
    from uvr6.settings import Settings
    from uvr6.settings.uvr5_import import apply_settings, read_settings
    settings = Settings()
    if (v1 / 'data.pkl').is_file():
        try:
            apply_settings(settings, read_settings(v1 / 'data.pkl'))
        except Exception as e:  # a damaged data.pkl never stops the app: start from defaults
            print('v1 settings not migrated:', e)
        for src, dst in ((v1 / 'gui_data' / 'saved_settings', paths.saved_settings_dir),
                         (v1 / 'gui_data' / 'saved_ensembles', paths.saved_ensembles_dir),
                         (v1 / 'gui_data' / 'web_prefs.json', HOME / 'web_prefs.json')):
            for f in (src.glob('*.json') if src.is_dir() else [src] if src.is_file() else []):
                target = dst / f.name if src.is_dir() else dst
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, target)
    settings.input_paths = []
    store.save(settings)


def load_settings():
    return environment()[3].load()


def save_settings(values):
    """Save a dict of settings (unknown keys, e.g. from an old preset, are dropped)."""
    from uvr6.settings import Settings
    store = environment()[3]
    s = store.load()
    for k, v in values.items():
        if k in Settings.KEYS:
            s[k] = v
    store.save(s)


def resolve(settings, model):
    """Apply an 'ARCH:NAME' choice to settings. Returns (method, EnsembleSelection or None) or raises ValueError."""
    from uvr6.cli import _resolve_models
    from uvr6.inference.context import EnsembleSelection
    from uvr6.settings.presets import PresetStore
    paths, registry = environment()[:2]
    if model:
        arch, _, name = model.partition(':')
        method = METHODS.get(arch.strip().lower())
        if not method:
            raise ValueError(f'Unknown architecture {arch!r}: use VR, MDX-Net, Demucs or Ensemble')
        settings.chosen_process_method = method
        if method != 'Ensemble Mode':
            found, problem = _resolve_models(registry, method, [name.strip()])
            if problem:
                raise ValueError(problem)
            settings[SETTING[method]] = found[0]
    method = settings.chosen_process_method
    if method != 'Ensemble Mode':
        if method not in SETTING or settings[SETTING[method]] in ('Choose Model', 'No Model Selected', ''):
            raise ValueError('Choose a model first')
        return method, None
    name = model.partition(':')[2].strip() if model else ''
    saved = PresetStore(paths).load_ensemble(name) if name else None
    if saved is None:
        raise ValueError(f'Saved ensemble not found: {name or "(none chosen)"}')
    return method, EnsembleSelection(main_stem=saved.ensemble_main_stem, algorithm=saved.ensemble_type, name=name,
                                     selected_models=list(saved.selected_models), weights=dict(saved.model_weights))


def model_folder(settings, method, ensemble):
    """v1's <model> folder name: the model's file name without extension, or 'Ensemble - <name>'."""
    from remix.song_id import safe
    if ensemble is not None:
        return safe(f'Ensemble - {ensemble.name or "Custom"}')
    registry = environment()[1]
    m = registry.find(ARCH[method], settings[SETTING[method]])
    return safe(m.basename if m else str(settings[SETTING[method]]))


def _rename(path, source, song):
    """1_<source name>[_30_second_sample]_(Stem).wav -> <song>_(Stem).wav, beside it. Anything else is left alone."""
    d, name = os.path.split(path)
    prefix = '1_' + os.path.splitext(os.path.basename(source))[0]
    if not name.startswith(prefix):
        return path
    rest = re.sub(r'^_\d+_second_sample', '', name[len(prefix):])
    new = os.path.join(d, song + rest)
    os.replace(path, new)
    return new


def separate(inputs, model=None, export=None, overrides=None, save=False, emit=print):
    """Run UVR 6 on each input. Returns the written files. Raises ValueError for a bad request before anything runs."""
    from uvr6.cli import _setting_value
    from uvr6.inference.pipeline import SeparationJob, run_separation, validate_job
    from uvr6.inference.progress import ProgressReporter
    from uvr6.settings import Settings
    from remix.song_id import song_name

    paths, registry, metadata, store = environment()
    s = store.load()
    for k, raw in (overrides or {}).items():
        if k not in Settings.KEYS:
            raise ValueError(f'unknown setting: {k}')
        value, problem = _setting_value(k, raw) if isinstance(raw, str) else (raw, '')
        if problem:
            raise ValueError(problem)
        s[k] = value
    if export:
        s.export_path = os.path.abspath(export)
    method, ensemble = resolve(s, model)
    if save:
        store.save(s)
    root = s.export_path or str(Path.home() / 'Music' / 'UVR Remix')
    label = model_folder(s, method, ensemble)
    s.is_create_model_folder = False
    s.is_save_to_input_path = False

    class Reporter(ProgressReporter):
        def __init__(self, i, n):
            super().__init__()
            self.i, self.n, self.last = i, n, None

        def on_console(self, text):
            for line in text.splitlines():
                if line.strip():
                    emit(log=line.strip())

        def on_progress(self, value):
            p = round((self.i + value / 100) / self.n * 100, 1)
            if p != self.last:
                self.last = p
                emit(progress=p)

    outputs = []
    for i, src in enumerate(inputs):
        song = song_name(src)
        emit(log=f'Song: {song}')
        s.export_path = os.path.join(root, song, label)
        os.makedirs(s.export_path, exist_ok=True)
        from uvr6.inference.context import EnsembleSelection
        job = SeparationJob(settings=s, input_paths=[src], process_method=method, ensemble=ensemble or EnsembleSelection())
        problem = validate_job(job)
        if problem:
            raise ValueError(problem)
        result = run_separation(job, paths, registry, metadata, Reporter(i, len(inputs)))
        registry.save_cache()
        if result.error:
            raise RuntimeError(result.error)
        outputs += [_rename(f, src, song) for f in result.written_files if os.path.isfile(f)]
    return outputs
