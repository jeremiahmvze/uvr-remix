"""User skins: ~/Library/Application Support/UVR Remix/skins/<slug>.css, in the built-in skins' one-line format
(/* Skin: Name */ then :root{...}). Imported files are untrusted, so parse() keeps only known variables whose values
are plain colours or numbers; anything else (url(), expressions, extra rules) is dropped.

python -m remix.skins runs the sanitizer self-check.
"""
import re
from pathlib import Path

COLORS = ('bg', 'ink', 'mute', 'accent', 'on-accent', 'w1', 'w2', 'w3', 'vox', 'inst', 'drm', 'bass', 'oth',
          'glass', 'glass2', 'edge', 'hi', 'line', 'shadow')
VARS = COLORS + ('wash', 'radius')  # plus color-scheme (light | dark)

_N = r'(?:\d{1,3}(?:\.\d+)?|\.\d+)'
_HEX = r'#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})'
_COLOR = re.compile(rf'{_HEX}|rgba?\(\s*{_N}\s*,\s*{_N}\s*,\s*{_N}\s*(?:,\s*{_N}\s*)?\)'
                    rf'|color-mix\(in srgb,\s*{_HEX}\s+{_N}%,\s*transparent\)')  # the form the Ableton skin writes
_NAME = re.compile(r'[^A-Za-z0-9 ._()&+-]')


def _dir():
    from remix.engine import HOME
    d = Path(HOME) / 'skins'
    d.mkdir(parents=True, exist_ok=True)
    return d


def clean_value(key, value):
    """The value if it is safe for this variable, else None."""
    v = str(value).strip()
    if key == 'color-scheme':
        return v if v in ('light', 'dark') else None
    if key == 'wash':
        return v if re.fullmatch(_N, v) and float(v) <= 1 else None
    if key == 'radius':
        m = re.fullmatch(r'(\d{1,2})(?:px)?', v)
        return f'{m[1]}px' if m and int(m[1]) <= 40 else None
    if key in COLORS:
        return v if len(v) <= 64 and _COLOR.fullmatch(v) else None
    return None


def clean(values):
    """Keep only known keys with safe values, in a stable order."""
    out = {}
    for k in ('color-scheme',) + VARS:
        raw = values.get(k, values.get('--' + k))
        v = None if raw is None else clean_value(k, raw)
        if v is not None:
            out[k] = v
    return out


def clean_name(name):
    name = _NAME.sub('', str(name or '')).strip()[:40]
    return name or 'My skin'


def slug(name):
    return re.sub(r'[^a-z0-9]+', '-', clean_name(name).lower()).strip('-') or 'skin'


def parse(css):
    """(name or '', vars) from a skin file's text. Only the first :root{...} block is read, and only safe values kept."""
    css = css[:20000]
    title = re.search(r'/\*\s*Skin:\s*([^(.*]{1,80})', css)  # name ends at '(', '.' or '*/'
    root = re.search(r':root\s*\{([^{}]*)\}', css)
    pairs = {}
    for decl in (root[1] if root else '').split(';'):
        k, sep, v = decl.partition(':')
        if sep:
            pairs[k.strip().removeprefix('--')] = v.strip()
    return (clean_name(title[1]) if title else ''), clean(pairs)


def to_css(name, values):
    v = clean(values)
    body = ''.join(f'{k}:{x};' if k == 'color-scheme' else f'--{k}:{x};' for k, x in v.items())
    return f'/* Skin: {clean_name(name)} */\n:root{{{body}}}\n'


def complete(values):
    """True when every variable is present, so a skin can be applied on its own."""
    v = clean(values)
    return all(k in v for k in VARS + ('color-scheme',))


def user_skins():
    """{'u:<slug>': {'name', 'vars'}} for every readable user skin."""
    out = {}
    for f in sorted(_dir().glob('*.css')):
        name, v = parse(f.read_text(errors='replace'))
        if v:
            out['u:' + f.stem] = {'name': name or f.stem, 'vars': v}
    return out


def save(name, values, old_id=None):
    """Write a user skin, return its id. Renaming (a new name for old_id) moves the file. Raises ValueError."""
    if not complete(values):
        raise ValueError('Every colour and number needs a valid value')
    new = slug(name)
    if old_id != 'u:' + new and (_dir() / f'{new}.css').exists():  # never overwrite another skin
        raise ValueError(f'A skin called “{clean_name(name)}” already exists')
    (_dir() / f'{new}.css').write_text(to_css(name, values))
    if old_id and old_id.startswith('u:') and old_id[2:] != new:
        (_dir() / f'{old_id[2:]}.css').unlink(missing_ok=True)
    return 'u:' + new


def delete(skin_id):
    if skin_id.startswith('u:'):
        (_dir() / f'{slug(skin_id[2:])}.css').unlink(missing_ok=True)


def import_file(path):
    """Read an untrusted .css. Returns (id, name) of the saved user skin or raises ValueError."""
    p = Path(path)
    if p.stat().st_size > 20000:
        raise ValueError('That file is too big to be a skin')
    name, v = parse(p.read_text(errors='replace'))
    if not complete(v):
        missing = [k for k in ('color-scheme',) + VARS if k not in v]
        raise ValueError('Not a usable skin: missing or unsafe ' + ', '.join(missing[:6]) + ('…' if len(missing) > 6 else ''))
    name = name or p.stem
    base, n = clean_name(name), 2
    while (_dir() / f'{slug(name)}.css').exists():
        name = f'{base} {n}'
        n += 1
    return save(name, v), clean_name(name)


if __name__ == '__main__':
    import tempfile, os
    good = Path(__file__).resolve().parents[1] / 'gui_web' / 'skins' / 'sage.css'
    name, v = parse(good.read_text())
    assert name == 'Sage' and complete(v) and v['radius'] == '14px' and v['glass'] == 'rgba(255,255,255,.46)', (name, v)
    assert parse(to_css(name, v)) == (name, v)  # round trip
    evil = ('/* Skin: <img src=x onerror=alert(1)> */ :root{color-scheme:light;--bg:url(http://x/y);'
            '--ink:#123456;--mute:red;--accent:#fff}body{display:none}--wash:2;--radius:999px;'
            '--hi:expression(alert(1));--edge:rgba(1,2,3,.5);x;--line:#12345;--glass:#1234;--oth:#11223344}')
    name, v = parse(evil)
    assert '<' not in name and '>' not in name and '=' not in name, name
    assert v == {'color-scheme': 'light', 'ink': '#123456', 'accent': '#fff'}, v  # rule after } is never read
    assert clean({'bg': '#000;} body{x', 'radius': '8', 'wash': '.3', 'w1': 'rgb(1, 2, 3)',
                  'glass': 'color-mix(in srgb,#363636 72%,transparent)', 'nope': '#fff'}) == \
        {'w1': 'rgb(1, 2, 3)', 'glass': 'color-mix(in srgb,#363636 72%,transparent)', 'wash': '.3', 'radius': '8px'}
    assert slug('../../etc/passwd') == 'etcpasswd' and clean_name('a/b\\c:"d"') == 'abcd'
    with tempfile.TemporaryDirectory() as d:
        os.environ['UVR_USER_DATA_DIR'] = d
        import remix.engine as e
        e.HOME = Path(d)
        sid = save('My Sage', parse(good.read_text())[1])
        assert sid == 'u:my-sage' and user_skins()[sid]['name'] == 'My Sage'
        try:
            save('My Sage', user_skins()[sid]['vars'])
            raise AssertionError('new skin overwrote an existing one')
        except ValueError:
            pass
        assert save('My Sage', user_skins()[sid]['vars'], sid) == sid  # re-saving itself is fine
        sid2 = save('Renamed', user_skins()[sid]['vars'], sid)
        assert list(user_skins()) == ['u:renamed']
        f = Path(d) / 'in.css'
        f.write_text(good.read_text())
        assert import_file(f) == ('u:sage', 'Sage') and import_file(f) == ('u:sage-2', 'Sage 2')
        f.write_text(evil)
        try:
            import_file(f)
            raise AssertionError('incomplete skin imported')
        except ValueError:
            pass
        delete(sid2)
        assert 'u:renamed' not in user_skins()
    import json, shutil, subprocess
    if shutil.which('node'):  # the skin maker's derive() output must be clean and complete
        js = Path(__file__).resolve().parents[1] / 'gui_web' / 'skinmaker.js'
        for out in json.loads(subprocess.run(['node', str(js), '--json'], capture_output=True, text=True, check=True).stdout):
            assert complete(out) and clean(out) == out, out
    print('skins self-check ok')
