"""Work out "Artist - Title" for an input file: tags, then the filename, then Shazam (only for junk filenames -
Shazam can confidently return the wrong song)."""
import asyncio
import base64
import io
import os
import re
import threading

_cache = {}
_loop = asyncio.new_event_loop()  # kept open: closing it mid-teardown makes aiohttp spew SSL errors


def _from_tags(path):
    try:
        import mutagen
        f = mutagen.File(path, easy=True)
        artist, title = (f.get('artist') or [''])[0], (f.get('title') or [''])[0]
        if title:
            return f"{artist} - {title}" if artist else title
    except Exception:
        pass


def _from_shazam(path):
    try:
        from shazamio import Shazam
        out = _loop.run_until_complete(asyncio.wait_for(Shazam().recognize(path), timeout=20))
        track = out.get('track') or {}
        if track.get('title'):
            return f"{track.get('subtitle', '')} - {track['title']}".strip(' -')
    except Exception:
        pass


def _from_filename(path):
    name = os.path.splitext(os.path.basename(path))[0]
    return re.sub(r'^(\d+[-_])?\d+\s+', '', name) or name  # drop "1-01 " / "01 " track numbers


_JUNK = re.compile(r'^(audio|track|untitled|recording|new recording|output|sample|stem|mix|bounce|[\W\d_]*)[\W\d_]*$', re.I)


def safe(name):
    return re.sub(r'[/\\:*?"<>|]', '_', name).strip(' .') or 'Untitled'


def song_name(path):
    if path not in _cache:
        name = _from_filename(path)
        _cache[path] = safe(_from_tags(path) or (not _JUNK.match(name) and name) or _from_shazam(path) or name)
    return _cache[path]


_info_cache, _shazam_lock = {}, threading.Lock()


def _tag_art(f):
    """Embedded cover art bytes (m4a covr / mp3 APIC / flac+ogg pictures), or None. Read-only."""
    tags = getattr(f, 'tags', None) or {}
    if 'covr' in tags and tags['covr']:
        return bytes(tags['covr'][0])
    for k in getattr(tags, 'keys', lambda: [])():
        if k.startswith('APIC'):
            return tags[k].data
    pics = getattr(f, 'pictures', None)
    return pics[0].data if pics else None


def _thumb(data, size=96):
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert('RGB')
    im.thumbnail((size, size))
    buf = io.BytesIO()
    im.save(buf, 'JPEG', quality=85)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()


def song_info(path):
    """Display-only details for the input list: {title, artist, album, year, art}. Tags first, then Shazam for
    untagged files; anything not found is ''. Never writes to the file."""
    key = (path, os.path.getmtime(path))
    if key in _info_cache:
        return _info_cache[key]
    info = dict.fromkeys(('title', 'artist', 'album', 'year', 'art'), '')
    try:
        import mutagen
        easy = mutagen.File(path, easy=True)
        g = lambda k: ((easy.get(k) or [''])[0] if easy else '') or ''
        info.update(title=g('title'), artist=g('artist') or g('albumartist'), album=g('album'), year=g('date')[:4])
        art = _tag_art(mutagen.File(path))
        if art:
            info['art'] = _thumb(art)
    except Exception:
        pass
    if not info['title']:
        try:
            from shazamio import Shazam
            with _shazam_lock:  # one shared event loop
                out = _loop.run_until_complete(asyncio.wait_for(Shazam().recognize(path), timeout=20))
            t = out.get('track') or {}
            meta = {m.get('title'): m.get('text') for s in t.get('sections', []) for m in (s.get('metadata') or [])}
            if t.get('title'):
                info.update(title=t['title'], artist=t.get('subtitle', ''), album=meta.get('Album') or '',
                            year=meta.get('Released') or '', art=(t.get('images') or {}).get('coverart') or '')
        except Exception:
            pass
    _info_cache[key] = info
    return info


if __name__ == '__main__':
    assert _from_filename('/x/1-01 Fire Burning.m4a') == 'Fire Burning'
    assert _from_filename('/x/03 Dracula.mp3') == 'Dracula'
    assert _from_filename('/x/Dracula.wav') == 'Dracula'
    assert _from_filename('/x/01 4 Raws.m4a') == '4 Raws'
    assert _JUNK.match('audio_01') and _JUNK.match('Recording 3') and _JUNK.match('12345')
    assert not _JUNK.match('System') and not _JUNK.match('4 Raws')
    assert safe('AC/DC - T.N.T.') == 'AC_DC - T.N.T'
    import tempfile, shutil
    d = tempfile.mkdtemp()
    blank = os.path.join(d, 'x.wav')
    import soundfile, numpy
    soundfile.write(blank, numpy.zeros((4410, 2)), 44100)
    _loop.run_until_complete = None  # no network in the self-check: silence must stay blank
    i = song_info(blank)
    assert set(i) == {'title', 'artist', 'album', 'year', 'art'} and not any(i.values()), i
    shutil.rmtree(d)
    print('ok')
