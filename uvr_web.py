"""UVR Remix: web front end (pywebview window over HTML/CSS in gui_web/) on the UVR 6 engine.
Settings are UVR 6's settings.json in ~/Library/Application Support/UVR Remix (remix/engine.py); separations run in
a subprocess via uvr_cli.py. Launch: ~/.uvr6-venv/bin/python -W ignore uvr_web.py   (or double-click run_uvr.command)"""
import glob, json, os, re, subprocess, sys, threading, webbrowser
import xml.etree.ElementTree as ET
import webview
from remix import catalog, engine
from remix.song_id import song_info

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


class Api:
    def __init__(self):
        self._window = None
        self._proc = None
        self._s = self._load()
        self._s['input_paths'] = []  # every launch starts with an empty input list; all other settings carry over
        if self._s.get('chosen_process_method') == 'Ensemble Mode':
            # ponytail: the web UI can't build ensembles, so a saved one would just error on Start; keep it if that changes
            self._s['chosen_process_method'] = ''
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
            'current': current, 'models': self._models,
            'presets': self._presets(), 'active_preset': self._p.get('preset'), 'modified': self._modified(),
            'skins': sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(SKINS, '*.css'))),
            'skin': self._p.get('skin', 'tomato'), 'live_themes': [os.path.basename(t)[:-4] for t in themes],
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

    def set_skin(self, skin, live_theme=None):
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
    def run(self, demucs_stems=None):
        if self._proc and self._proc.poll() is None:
            return False
        args = [sys.executable, '-W', 'ignore', os.path.join(BASE, 'uvr_cli.py'), *self._s.get('input_paths', ()), '--json']
        if self._s.get('chosen_process_method') == 'Demucs':
            self.set('demucs_stems', demucs_stems or 'All Stems')
        self._proc = subprocess.Popen(args, cwd=BASE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)

        def pump(proc=self._proc):
            for line in proc.stdout:
                try:
                    self._js('UVR.onRun', json.loads(line))
                except ValueError:
                    pass  # library noise on stdout
            code = proc.wait()
            self._js('UVR.onRun', {'exit': code})
        threading.Thread(target=pump, daemon=True).start()
        return True

    def stop(self):
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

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
