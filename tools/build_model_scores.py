"""Refresh remix/data/model_scores.json (median SDR per stem) from python-audio-separator's benchmark data.
Usage: python tools/build_model_scores.py path/to/models-scores.json
Source: https://github.com/nomadkaraoke/python-audio-separator/blob/main/audio_separator/models-scores.json"""
import json, os, sys

src = json.load(open(sys.argv[1]))
out = {os.path.splitext(f)[0]: {s: round(v['SDR'], 1) for s, v in d['median_scores'].items() if isinstance(v, dict) and v.get('SDR') is not None}
       for f, d in src.items() if d.get('median_scores')}
out = {k: v for k, v in out.items() if v}
dst = os.path.join(os.path.dirname(__file__), '..', 'remix', 'data', 'model_scores.json')
json.dump(out, open(dst, 'w'), indent=1, sort_keys=True)
print(len(out), 'models ->', dst)
