"""Draw the UVR Remix logo: one waveform splitting into three stems. Writes gui_web/logo.png and gui_data/img/UVR-Remix.icns."""
import math, os, subprocess, tempfile
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 2048                                    # draw at 2x, downsample for smooth edges
INK, BG = (34, 33, 31), (246, 243, 237)
STEMS = [(228, 87, 46), (76, 122, 158), (201, 162, 74)]   # vocals / instruments / drums (Tomato skin)


def squircle_mask(size, r=0.225):
    m = Image.new('L', (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size - 1, size - 1), radius=int(size * r), fill=255)
    return m


def wave(x0, x1, yc, amp, freq, phase, spread=0.0, n=220):
    pts = []
    for i in range(n + 1):
        t = i / n
        x = x0 + (x1 - x0) * t
        pts.append((x, yc + spread * t * t + amp * math.sin(phase + freq * t * 2 * math.pi)))
    return pts


def stroke(d, pts, w, fill):
    """Round-brush stroke: stamp discs every ~1px (PIL's wide line() frays on curves)."""
    r = w / 2
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, int(math.hypot(x1 - x0, y1 - y0)))
        for i in range(n):
            x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
            d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def draw(size=1024):
    k = S / 1024
    pad = int(100 * k)                      # macOS icon grid: art sits inside ~824px of 1024
    tile = S - 2 * pad
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    base = Image.new('RGBA', (tile, tile), BG + (255,))
    wash = Image.new('RGBA', (tile, tile), (0, 0, 0, 0))
    d = ImageDraw.Draw(wash)
    for (cx, cy, r), c in zip([(0.12, 0.10, 0.55), (0.95, 0.55, 0.45), (0.45, 1.05, 0.5)], STEMS):
        d.ellipse(((cx - r) * tile, (cy - r) * tile, (cx + r) * tile, (cy + r) * tile), fill=c + (70,))
    base = Image.alpha_composite(base, wash.filter(ImageFilter.GaussianBlur(tile * 0.12)))
    d = ImageDraw.Draw(base)
    w, mid, split = int(34 * k), tile * 0.5, tile * 0.46
    left, right = tile * 0.13, tile * 0.87
    # the mix: one dense waveform into the split point
    env = []
    for i in range(600):
        t = i / 599                                   # swell in, taper to the split point
        a = math.sin(math.pi * t) ** 1.5 * tile * 0.13
        env.append((left + (split - left) * t, mid + a * math.sin(t * 3.5 * 2 * math.pi)))
    stroke(d, env, w * 0.8, INK)
    # the stems: three cleaner waves fanning out
    for (spread, amp, freq, ph), c in zip([(-tile * 0.26, 0.045, 1.6, 0.4), (0, 0.035, 2.4, 1.2), (tile * 0.26, 0.05, 1.1, 2.2)], STEMS):
        pts = wave(split, right, mid, 0, 1, 0, spread=spread)
        pts = [(x, y + tile * amp * math.sin(ph + freq * 2 * math.pi * (x - split) / (right - split)) * ((x - split) / (right - split)))
               for x, y in pts]
        stroke(d, pts, w, c + (255,))
    d.ellipse((split - w * 0.85, mid - w * 0.85, split + w * 0.85, mid + w * 0.85), fill=INK)
    sh = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    sh.paste((0, 0, 0, 60), (pad, pad + int(12 * k)), squircle_mask(tile))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(18 * k)))
    img.paste(base, (pad, pad), squircle_mask(tile))
    return img.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == '__main__':
    big = draw(1024)
    big.save(os.path.join(HERE, 'gui_web', 'logo.png'))
    with tempfile.TemporaryDirectory() as t:
        iconset = os.path.join(t, 'UVR-Remix.iconset')
        os.mkdir(iconset)
        for s in (16, 32, 128, 256, 512):
            big.resize((s, s), Image.Resampling.LANCZOS).save(f'{iconset}/icon_{s}x{s}.png')
            big.resize((s * 2, s * 2), Image.Resampling.LANCZOS).save(f'{iconset}/icon_{s}x{s}@2x.png')
        out = os.path.join(HERE, 'gui_data', 'img', 'UVR-Remix.icns')
        subprocess.run(['iconutil', '-c', 'icns', iconset, '-o', out], check=True)
    assert os.path.getsize(out) > 10_000
    print('ok', out)
