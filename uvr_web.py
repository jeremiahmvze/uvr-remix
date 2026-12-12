"""UVR Remix: web front end (pywebview window over HTML/CSS in gui_web/) on the UVR 6 engine.
Settings are UVR 6's settings.json in ~/Library/Application Support/UVR Remix (remix/engine.py); separations run in
a subprocess via uvr_cli.py. Launch: ~/.uvr6-venv/bin/python -W ignore uvr_web.py   (or double-click run_uvr.command)"""
import atexit, copy, glob, hashlib, json, mimetypes, os, re, secrets, shutil, subprocess, sys, threading, webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import xml.etree.ElementTree as ET
import numpy as np
import soundfile as sf
import webview
from remix import catalog, engine, skins, tool_specs
from remix.song_id import song_info
import uvr6.constants as c
from uvr6.settings.presets import PresetStore, SavedEnsemble

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)
WEB = os.path.join(BASE, 'gui_web')
SKINS = os.path.join(WEB, 'skins')
PATHS = engine.environment()[0]
PRESETS = str(PATHS.saved_settings_dir)
PREFS = str(engine.HOME / 'web_prefs.json')
LIVE_THEMES = '/Applications/Ableton Live*.app/Contents/App-Resources/Themes/*.ask'
NOT_IN_PRESETS = {'input_paths', 'lastDir', 'DualBatch_inputPaths', 'user_code', 'export_path', 'help_hints_var'}
METHOD = {'VR': 'VR Architecture', 'Demucs': 'Demucs', **dict.fromkeys(
    ('MDX-Net', 'MDX23C', 'BS-Roformer', 'Mel-Roformer', 'Roformer', 'SubRoformer', 'SCNet', 'Bandit', 'DBS-BSRNN'), 'MDX-Net')}
AUDIO = ('wav', 'mp3', 'm4a', 'flac', 'aiff', 'aif', 'ogg', 'opus', 'wma', 'aac', 'alac', 'mp4')


def ableton_css(ask_path):
    """Turn an Ableton Live theme (.ask XML) into a skin: Live's own surface, text and accent colours."""
    c = {el.tag: el.get('Value', '')[:7] for el in ET.parse(ask_path).getroot().find('Theme') if el.get('Value', '').startswith('#')}
    g = lambda k, d: c.get(k, d)
    bg = g('Desktop', '#2a2a2a')
    dark = sum(int(bg[i:i + 2], 16) for i in (1, 3, 5)) < 384
    edge = 'rgba(255,255,255,.10)' if dark else 'rgba(255,255,255,.7)'
    return f"""/* generated from {os.path.basename(ask_path)} */
:root{{color-scheme:{'dark' if dark else 'light'};
--bg:{bg};--w1:{g('ChosenDefault', '#ffad56')};--w2:{g('RangeDefault', '#03c3d5')};--w3:{g('ChosenPreListen', '#3c6ab6')};--wash:{'.16' if dark else '.28'};
--glass:color-mix(in srgb,{g('SurfaceBackground', '#363636')} 72%,transparent);--glass2:color-mix(in srgb,{g('ControlBackground', '#1e1e1e')} 70%,transparent);
--edge:{edge};--hi:{'rgba(255,255,255,.06)' if dark else 'rgba(255,255,255,.9)'};--line:{g('SurfaceHighlight', '#464646')};
--ink:{g('ControlForeground', '#b5b5b5')};--mute:{g('TextDisabled', '#757575')};
--accent:{g('ChosenDefault', '#ffad56')};--on-accent:{g('ControlOnForeground', '#070707')};
--vox:{g('ChosenDefault', '#ffad56')};--inst:{g('RangeDefault', '#03c3d5')};--drm:{g('ChosenPlay', '#00d38d')};--bass:{g('ChosenPreListen', '#3c6ab6')};--oth:{g('ChosenAlert', '#e76942')};
--shadow:rgba(0,0,0,{'.35' if dark else '.08'});--radius:8px;}}
"""


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    files = {}  # token -> path: the only files this server will ever hand out

    def handle_error(self, request, client_address):
        pass  # the page closed a connection early


class _Stems(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.server.files.get(self.path[3:]) if self.path.startswith('/s/') else None
        if not (path and os.path.isfile(path)):
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(path)[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(os.path.getsize(path)))
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        with open(path, 'rb') as f:
            shutil.copyfileobj(f, self.wfile)

    def log_message(self, *a):
        pass


def stem_label(path):
    """'<Artist - Title>_(Vocals).wav' -> 'Vocals' (the last (...) group, else the file name)."""
    name = os.path.splitext(os.path.basename(path))[0]
    return (re.findall(r'_\(([^)]*)\)', name) or [name])[-1]


def probe(path):
    """(sample rate, frames) of an audio file."""
    try:
        i = sf.info(path)
        return i.samplerate, i.frames
    except Exception:
        from uvr6.audio import load_audio
        y, sr = load_audio(path, sr=None, mono=False)
        return int(sr), y.shape[-1]


class Api:
    def __init__(self):
        self._window = None
        self._proc = None
        self._srv = None
        self._results = {}  # result folder -> its stem files (set when a run reports done)
        self._keys = {}  # (folder, semitones) -> {stem path: rendered path}, for the session
        self._pk = {}  # folder -> id of the newest practice request (older renders cancel)
        self._tmp = None
        self._ps = PresetStore(PATHS)
        self._s = self._load()
        self._s['input_paths'] = []  # every launch starts with an empty input list; all other settings carry over
        if not os.path.isdir(os.path.dirname(self._s.get('export_path') or '/nonexistent/x')):
            self._s['export_path'] = os.path.expanduser('~/Music/UVR Remix')  # fresh install, or a path from another Mac
        os.makedirs(self._s['export_path'], exist_ok=True)
        self._save()
        self._p = catalog._json(PREFS, {}) or {'skin': 'tomato'}
        self._models = catalog.build()
        threading.Thread(target=self._refresh_lists, daemon=True).start()

    # ---- plumbing ----
    def _load(self):
        return engine.load_settings().to_dict()

    def _save(self):
        engine.save_settings(self._s)

    def _js(self, fn, *args):
        if self._window:
            self._window.evaluate_js(f'{fn}({",".join(json.dumps(a) for a in args)})')

    def _refresh_lists(self):
        catalog.refresh()
        self._models = catalog.build()
        self._js('UVR.reload')

    def _model(self, mid):
        return next(m for m in self._models if m['id'] == mid)

    # ---- state ----
    def state(self):
        s = self._s
        method = s.get('chosen_process_method')
        key = {'VR Architecture': 'vr_model', 'MDX-Net': 'mdx_net_model', 'Demucs': 'demucs_model'}.get(method)
        current = next((m['id'] for m in self._models if key and m['setting'] == key and m['value'] == s.get(key)), None)
        themes = sorted(glob.glob(LIVE_THEMES))
        return {
            'settings': {k: s.get(k) for k in ('export_path', 'save_format', 'is_gpu_conversion', 'model_sample_mode', 'model_sample_mode_duration',
                                               'is_primary_stem_only', 'is_secondary_stem_only', 'chosen_process_method', 'mp3_bit_set', 'wav_type_set')},
            'inputs': [p for p in (s.get('input_paths') or ()) if os.path.isfile(p)],
            'current': current, 'models': self._models, 'ens': self._ens_state(),
            'presets': self._presets(), 'active_preset': self._p.get('preset'), 'modified': self._modified(),
            'skins': sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(SKINS, '*.css'))),
            'skin': self._skin(), 'user_skins': skins.user_skins(),
            'skin_vars': {os.path.basename(p)[:-4]: skins.parse(open(p).read())[1] for p in glob.glob(os.path.join(SKINS, '*.css'))},
            'live_themes': [os.path.basename(t)[:-4] for t in themes],
            'live_theme': self._p.get('live_theme', 'Default Dark Neutral Medium'), 'running': bool(self._proc and self._proc.poll() is None),
        }

    def set(self, key, value):
        self._s[key] = value
        self._save()
        return self._modified()

    def choose_model(self, mid):
        m = self._model(mid)
        self._s['chosen_process_method'] = METHOD[m['arch']]
        self._s[m['setting']] = m['value']
        self._s['is_primary_stem_only'] = self._s['is_secondary_stem_only'] = False
        self._save()
        return self.state()

    # ---- ensembles (UVR 6 saved ensembles, same files as UVR 6's own window) ----
    def _ens_state(self):
        from uvr6.audio import ensemble_algorithms as EA
        from uvr6.cli import STEM_PAIRS
        saved = {}
        for n in self._ps.list_ensembles():
            e = self._ps.load_ensemble(n)
            if e:
                saved[n] = {'pair': e.ensemble_main_stem, 'algo': e.ensemble_type, 'models': e.selected_models, 'weights': e.model_weights}
        return {'saved': saved, 'pairs': list(STEM_PAIRS), 'single': [c.FOUR_STEM_ENSEMBLE, c.MULTI_STEM_ENSEMBLE],
                'algos': [[a, EA.label(a)] for a in EA.ALGORITHMS], 'combos': [[p, EA.pair_label(p)] for p in EA.PAIRS],
                'weighted': [x for x in (*EA.ALGORITHMS, *EA.PAIRS) if EA.uses_weights(x)], 'weight': [EA.MIN_WEIGHT, EA.MAX_WEIGHT]}

    def set_mode(self, ensemble):
        method = self._s.get('chosen_process_method')
        if ensemble and method != 'Ensemble Mode':
            self._prefs(single_method=method)
        self._s['chosen_process_method'] = 'Ensemble Mode' if ensemble else (self._p.get('single_method') or 'MDX-Net')
        self._save()
        return self.state()

    def _save_ensemble(self, e):
        """Validate and store the working ensemble {name, pair, algo, models, weights}. Returns an error text or ''."""
        from uvr6.audio import ensemble_algorithms as EA
        from uvr6.cli import STEM_PAIRS
        name, pair, algo = (e.get('name') or '').strip(), e.get('pair'), e.get('algo')
        models = list(dict.fromkeys(e.get('models') or ()))
        if not name:
            return 'Name the ensemble first'
        if pair not in STEM_PAIRS:
            return f'Unknown stem pair: {pair}'
        if algo not in (EA.ALGORITHMS if pair in (c.FOUR_STEM_ENSEMBLE, c.MULTI_STEM_ENSEMBLE) else EA.PAIRS):
            return f'Unknown algorithm: {algo}'
        if len(models) < 2:
            return 'Tick at least two models for an ensemble'
        weights = EA.clean_weights(e.get('weights') or {}) if EA.uses_weights(algo) else {}
        self._ps.save_ensemble(SavedEnsemble(name, pair, algo, models, weights))
        return ''

    def ensemble_save(self, e):
        err = self._save_ensemble(e)
        return {'error': err} if err else self.state()

    def ensemble_delete(self, name):
        self._ps.delete_ensemble(name)
        return self.state()

    def song_info(self, path):
        return song_info(path) if os.path.isfile(path) else {}

    def set_inputs(self, paths):
        self._s['input_paths'] = [p for p in paths if os.path.isfile(p)]
        self._save()
        return list(self._s['input_paths'])

    # ---- presets (same files as the classic UI's "Save Current Settings") ----
    def _presets(self):
        return sorted(os.path.basename(p)[:-5].replace('_', ' ') for p in glob.glob(os.path.join(PRESETS, '*.json')))

    def _preset_path(self, name):
        return os.path.join(PRESETS, re.sub(r'[^\w\- ]', '', name).strip().replace(' ', '_') + '.json')

    def _modified(self):
        p = self._p.get('preset')
        data = catalog._json(self._preset_path(p), None) if p else None
        return bool(data) and any(self._s.get(k) != v for k, v in data.items() if k not in NOT_IN_PRESETS)

    def apply_preset(self, name):
        data = catalog._json(self._preset_path(name), {})
        self._s.update({k: v for k, v in data.items() if k not in NOT_IN_PRESETS and k in self._s})
        self._save()
        self._prefs(preset=name)
        return self.state()

    def save_preset(self, name):
        name = name.strip()
        if not name:
            return self.state()
        with open(self._preset_path(name), 'w') as f:
            json.dump({k: v for k, v in self._s.items() if k not in NOT_IN_PRESETS}, f, indent=4, default=list)
        self._prefs(preset=name)
        return self.state()

    def delete_preset(self, name):
        os.remove(self._preset_path(name))
        if self._p.get('preset') == name:
            self._prefs(preset=None)
        return self.state()

    # ---- skins ----
    def _prefs(self, **kw):
        self._p.update(kw)
        with open(PREFS, 'w') as f:
            json.dump(self._p, f, indent=1)

    def _skin(self):
        """The saved skin, or the default when it was a user skin that is gone."""
        k = self._p.get('skin', 'tomato')
        return k if not k.startswith('u:') or k in skins.user_skins() else 'tomato'

    def save_skin(self, name, values, old_id=None):
        """Save the skin maker's result as a user skin and switch to it. {'id'} or {'error'}."""
        try:
            sid = skins.save(name, values, old_id)
        except ValueError as e:
            return {'error': str(e)}
        if old_id and self._p.get('skin') == old_id:
            self._prefs(skin=sid)
        return {'id': self.set_skin(sid)}

    def delete_skin(self, skin_id):
        skins.delete(skin_id)
        if self._p.get('skin') == skin_id:
            self._prefs(skin='tomato')
        return self._skin()

    def import_skin(self):
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=('Skin (*.css)', 'All files (*.*)'))
        if not r:
            return None
        try:
            sid, name = skins.import_file(r[0])
        except (ValueError, OSError) as e:
            return {'error': str(e)}
        return {'id': sid, 'name': name}

    def export_skin(self, name, values):
        r = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=skins.slug(name) + '.css')
        if not r:
            return None
        path = r if isinstance(r, str) else r[0]
        with open(path, 'w') as f:
            f.write(skins.to_css(name, values))
        return {'path': path}

    def set_skin(self, skin, live_theme=None):
        if skin.startswith('u:') and skin not in skins.user_skins():
            skin = 'tomato'
        if skin == 'ableton':
            live_theme = live_theme or self._p.get('live_theme', 'Default Dark Neutral Medium')
            ask = next((t for t in glob.glob(LIVE_THEMES) if os.path.basename(t)[:-4] == live_theme), None)
            if ask:
                with open(os.path.join(SKINS, 'ableton.css'), 'w') as f:
                    f.write(ableton_css(ask))
            self._prefs(live_theme=live_theme)
        self._prefs(skin=skin)
        return skin

    # ---- files ----
    def add_files(self):
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True,
                                           file_types=('Audio (' + ';'.join('*.' + e for e in AUDIO) + ')', 'All files (*.*)'))
        return self.set_inputs(list(self._s.get('input_paths') or ()) + list(r or []))

    def choose_export(self):
        r = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=self._s.get('export_path') or '')
        if r:
            self.set('export_path', r[0])
        return self._s.get('export_path')

    def reveal(self, path):
        subprocess.Popen(['open', '-R', path] if os.path.isfile(path) else ['open', path])

    def open_url(self, url):
        webbrowser.open(url)

    # ---- separation ----
    def run(self, demucs_stems=None, ensemble=None):
        """Start a separation. True = started, False = one is already running, text = what to fix first."""
        if self._proc and self._proc.poll() is None:
            return False
        args = [sys.executable, '-W', 'ignore', os.path.join(BASE, 'uvr_cli.py'), *self._s.get('input_paths', ()), '--json']
        if ensemble:
            err = self._save_ensemble(ensemble)
            if err:
                return err
            self.set('chosen_process_method', 'Ensemble Mode')
            args += ['--model', 'Ensemble:' + ensemble['name'].strip()]
        elif self._s.get('chosen_process_method') == 'Ensemble Mode':
            return 'Build an ensemble first'
        elif self._s.get('chosen_process_method') == 'Demucs':
            self.set('demucs_stems', demucs_stems or 'All Stems')
        return self._spawn(args)

    def _spawn(self, args):
        """Run uvr_cli.py with args, streaming its JSON lines to the page (UVR.onRun). Shared by separation and the Tools tab."""
        self._proc = subprocess.Popen(args, cwd=BASE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)

        def pump(proc=self._proc):
            for line in proc.stdout:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue  # library noise on stdout
                if isinstance(ev, dict):
                    if ev.get('done'):
                        self._register(ev)
                    self._js('UVR.onRun', ev)
            code = proc.wait()
            self._js('UVR.onRun', {'exit': code})
        threading.Thread(target=pump, daemon=True).start()
        return True

    # ---- audio tools (remix/tool_specs.py) ----
    def tools(self):
        """The 14 Audio Tools in picker order: {name, inputs, labels, options:[{key, label, type, ..., value}]}. Model pickers list the
        installed models of their architecture; value is the saved setting."""
        reg = engine.environment()[1]
        reg.refresh()
        out = copy.deepcopy(list(tool_specs.TOOLS.values()))
        for t in out:
            for opt in t['options']:
                if opt.get('arch'):
                    opt['choices'] = reg.display_names(opt['arch'])
                v = self._s.get(opt['key'])
                opt['value'] = '' if v in (c.CHOOSE_MODEL, c.NO_MODEL) or (opt.get('arch') and v not in opt['choices']) else v
        return out

    def pick_files(self, multiple=True, models=False):
        """A file dialog for the Tools tab (its inputs are separate from the Separate tab's). Returns the chosen paths."""
        types = ('Model (*.ckpt;*.pth;*.pt;*.safetensors;*.onnx)', 'All files (*.*)') if models else \
            ('Audio (' + ';'.join('*.' + e for e in AUDIO) + ')', 'All files (*.*)')
        r = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=multiple, file_types=types)
        return [p for p in (r or ()) if os.path.isfile(p)]

    def run_tool(self, tool, inputs, options):
        """Start an Audio Tool. True = started, False = a run is already going, text = what to fix first."""
        if self._proc and self._proc.poll() is None:
            return False
        spec = tool_specs.TOOLS.get(tool)
        if not spec:
            return f'Unknown tool: {tool}'
        inputs = [p for p in inputs if p and os.path.isfile(p)]
        need = 2 if spec['inputs'] == 'pair' else 1
        if len(inputs) < need or (spec['inputs'] == 'pair' and len(inputs) % 2):
            return f'{tool}: choose {"both files (A and B)" if need == 2 else "an audio file"} first'
        if tool == 'Manual Ensemble' and len(inputs) < 2:
            return 'Manual Ensemble needs at least two files'
        if tool == 'AutoMashup' and len(inputs) < 2:
            return 'AutoMashup needs a main song and at least one more'
        keys = {o['key'] for o in spec['options']}
        opts = {k: v for k, v in (options or {}).items() if k in keys and v not in (None, '')}
        for k, v in opts.items():  # remember the values: they are the settings the tool reads
            self._s[k] = v
        self._save()
        args = [sys.executable, '-W', 'ignore', os.path.join(BASE, 'uvr_cli.py'), *inputs, '--tool', tool, '--json']
        for k, v in opts.items():
            args += ['--set', f'{k}={str(v).lower() if isinstance(v, bool) else v}']
        return self._spawn(args)

    def stop(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    # ---- finished results: stem server, practice keys, export mix ----
    def _url(self, path):
        if not self._srv:
            self._srv = _Server(('127.0.0.1', 0), _Stems)
            threading.Thread(target=self._srv.serve_forever, daemon=True).start()
        files = self._srv.files
        tok = next((t for t, p in files.items() if p == path), None) or secrets.token_urlsafe(16)
        files[tok] = path
        return f'http://127.0.0.1:{self._srv.server_address[1]}/s/{tok}'

    def _register(self, ev):
        """A run is done: remember each result folder's stems and give the page a URL for each."""
        ev['stems'], ev['files'] = [], []
        for p in ev.get('outputs', ()):
            if os.path.isfile(p) and p.rsplit('.', 1)[-1].lower() not in AUDIO:
                ev['files'].append(p)  # e.g. Audio to MIDI's .mid: listed, not played
            elif os.path.isfile(p) and not re.search(r'_Outputs_\d+$', os.path.dirname(p)):  # an ensemble's per-model files are not a result
                self._results.setdefault(os.path.dirname(p), []).append(p)
                ev['stems'].append({'path': p, 'name': stem_label(p), 'url': self._url(p)})

    def _key_files(self, folder, st, cancel=None, progress=None):
        """{stem path: rendered file} for one key of one result folder (drums are never moved). Cached per session."""
        from uvr6.ui.player import practice as P
        if (folder, st) not in self._keys:
            if not self._tmp:
                self._tmp = P.session_folder()
                atexit.register(shutil.rmtree, self._tmp, True)
            out = os.path.join(self._tmp, hashlib.md5(folder.encode()).hexdigest()[:8], str(st))
            os.makedirs(out, exist_ok=True)
            stems = [p for p in self._results[folder] if not P.is_drum_stem(stem_label(p))]
            part, lock = [0.0] * len(stems), threading.Lock()

            def one(i, p):
                def report(f):
                    with lock:
                        part[i] = f
                        progress and progress(sum(part) / len(part))
                sr, n = probe(p)
                return p, P.render_stem(p, os.path.join(out, os.path.splitext(os.path.basename(p))[0] + '.wav'), sr, n, st,
                                        P.is_vocal_stem(stem_label(p)), cancel, report)
            with ThreadPoolExecutor(P.workers_for(max([probe(p)[1] for p in stems] or [1]), len(stems))) as ex:
                self._keys[folder, st] = dict(ex.map(lambda a: one(*a), enumerate(stems)))
        return self._keys[folder, st]

    def practice_key(self, folder, semitones):
        """Render the non-drum stems of a result folder in another key; the page hears back through UVR.onPractice(folder, st, pct, urls)."""
        from uvr6.ui.player import practice as P
        st = P.clamp_semitones(semitones)
        if folder not in self._results or not st:
            return False
        mine = self._pk[folder] = self._pk.get(folder, 0) + 1  # a newer request cancels this render

        def cancel():
            if self._pk.get(folder) != mine:
                raise P.RenderCancelled()

        def work():
            last = [-1]

            def progress(f):
                if round(f * 99) != last[0]:
                    last[0] = round(f * 99)
                    self._js('UVR.onPractice', folder, st, last[0])
            try:
                files = self._key_files(folder, st, cancel, progress)
                self._js('UVR.onPractice', folder, st, 100, {src: self._url(f) for src, f in files.items()})
            except P.RenderCancelled:
                pass
            except Exception as e:
                self._js('UVR.onPractice', folder, st, -1, str(e))
        threading.Thread(target=work, daemon=True).start()
        return True

    def export_mix(self, folder, mix):
        """Sum the stems as the page plays them ({stems: [{path, gain, pan, mute, solo}], semitones}) into
        <song>_(Mix).wav beside them. Returns {'path'} or {'error'}."""
        from uvr6.ui.player import practice as P
        from uvr6.ui.player.export import unique_path
        from uvr6.ui.player.mixer import pan_gains
        try:
            st = P.clamp_semitones(mix.get('semitones', 0))
            rows = [r for r in mix.get('stems', ()) if r.get('path') in self._results.get(folder, ())]
            solo = any(r.get('solo') for r in rows)
            rows = [r for r in rows if (r.get('solo') if solo else not r.get('mute'))]
            if not rows:
                return {'error': 'Nothing is audible: un-mute a stem first'}
            files = self._key_files(folder, st) if st else {}
            sr = probe(files.get(rows[0]['path'], rows[0]['path']))[0]
            parts = []
            for r in rows:
                p = files.get(r['path'], r['path'])
                y = P._read_stem(p, sr, probe(p)[1])
                left, right = pan_gains(float(r.get('pan', 0)), False)
                parts.append(y * (np.array([left, right], dtype=np.float32) * np.float32(r.get('gain', 1))))
            out = np.zeros((max(len(y) for y in parts), 2), dtype=np.float32)
            for y in parts:
                out[:len(y)] += y
            song = re.sub(r'_\([^)]*\)$', '', os.path.splitext(os.path.basename(rows[0]['path']))[0])
            name = f'{song}_(Mix).wav' if not st else P.transposed_mix_name(os.path.join(folder, song), 'WAV', st)
            path = unique_path(os.path.join(folder, name))
            sf.write(path, out, sr, subtype='FLOAT', format='WAV')  # float: a hot mix never clips
            return {'path': path}
        except Exception as e:
            return {'error': str(e)}

    # ---- models ----
    def download(self, mid):
        m = self._model(mid)

        def work():
            try:
                catalog.download(m, lambda p: self._js('UVR.onDownload', mid, round(p)))
                self._models = catalog.build()
                self._js('UVR.onDownload', mid, 'done')
            except Exception as e:
                self._js('UVR.onDownload', mid, 'error: ' + str(e))
        threading.Thread(target=work, daemon=True).start()

    def install_hf(self, url):
        """Install a model from a Hugging Face page link (UVR 6's uvr.json card flow)."""
        def work():
            try:
                catalog.install_hf(url.strip(), lambda p: self._js('UVR.onDownload', 'hf', round(p)))
                self._models = catalog.build()
                self._js('UVR.onDownload', 'hf', 'done')
                self._js('UVR.reload')
            except Exception as e:
                self._js('UVR.onDownload', 'hf', 'error: ' + str(e))
        threading.Thread(target=work, daemon=True).start()

    def card(self, mid):
        return catalog.card(self._model(mid))



def on_drop(e):
    files = [f.get('pywebviewFullPath') for f in e.get('dataTransfer', {}).get('files', [])]
    files = [f for f in files if f]
    if files:
        api._js('UVR.setInputs', api.set_inputs(list(api._s.get('input_paths') or ()) + files))


def on_loaded(window):
    from webview.dom import DOMEventHandler
    window.dom.document.events.drop += DOMEventHandler(on_drop, True, True)


if __name__ == '__main__':
    api = Api()
    if api._p.get('skin') == 'ableton':
        api.set_skin('ableton')
    api._window = webview.create_window('UVR Remix', os.path.join(WEB, 'index.html'), js_api=api,
                                       width=1240, height=860, min_size=(1000, 680), background_color='#EDEDED')
    webview.start(on_loaded, api._window)
