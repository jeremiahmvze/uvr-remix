# UVR Remix 2: port onto the UVR 6 engine

**Goal:** keep Remix's own window (web UI, skins, Ableton theme matching, Artist - Title folders) and run it on
UVR 6's engine, the `uvr6` package. Then reach feature parity with UVR 6, one stage at a time.
v1.0.0 (5.6) stays downloadable until v2 ships.

**Branching:** cut `remix-6` from the fork's `master`, which already has upstream UVR 6. Add Remix's files on top of
it. Leave `uvr6/` as close to upstream as possible so future upstream updates merge cleanly. Remix code
lives beside it (`uvr_web.py`, `gui_web/`, `remix/`), not inside it. `remix` (v1) stays as it is.

**Each stage ends with:** the app working end to end, a test run on real songs, and a commit. Nothing is
published until stage 5.

## Stage 0: spike (small)
- Fresh Python 3.11 env (`requirements/base.txt` + `requirements/macos.txt`), kept outside iCloud like `~/.uvr-venv`.
  Check free disk first.
- Run `uvr6-cli separate` on Apple Silicon (MPS) with one model per architecture: VR, MDX-Net, Demucs, and one
  Roformer. Note speed, MPS fallbacks and errors.
- Decide how Remix drives the engine: in-process (`uvr6.inference` job/pipeline with progress callbacks) or as a
  `uvr6-cli` subprocess. Write down the API Remix will call.
- **Exit:** a short findings note, and a go/no-go on the Mac build.

## Stage 1: engine swap at parity with v1 (medium)
- Replace `uvr_cli.py`'s Tk-driving runner with a thin wrapper over UVR 6. Keep its JSON lines
  (`log` / `progress` / `error` / `done`) so the web UI barely changes.
- Settings bridge: `data.pkl` → UVR 6's `settings.json` names. Migrate a v1 user's settings once.
- Re-add the fork's behaviour: `<export>/<Artist - Title>/<model>/` folders (via `song_id.py`), the MPS fallback,
  and models stored in `~/Library/Application Support/UVR Remix`.
- **Exit:** everything v1 does works on UVR 6: separate, ensemble, presets and skins.

## Stage 2: models (medium)
- Rebuild `catalog.py` on UVR 6's model registry and Download Center data, so the new architectures
  (BS/Mel-Roformer, SCNet, Bandit, Apollo, MDX23C) appear and download.
- Carry over the SDR scores (refresh from python-audio-separator benchmarks) and add Install from Hugging Face.
- **Exit:** every model UVR 6 lists can be found, downloaded and run from Remix.

## Stage 3: UVR 6 workflow features (medium)
- Ensemble model weights (1 to 10).
- Finished Results: play the stems, mute/solo and mix before saving. Practice mode (loop + key change).
- **Exit:** feature parity with UVR 6's Separation and Ensemble workflows.

## Stage 4: Audio Tools (large; split by tool)
- Order: Change Pitch, Time Stretch, Key & Tempo Match, Audio to MIDI, Matchering, Apollo Restore, denoise,
  upscale, then the rest (Align Inputs, AutoMashup, Phase Swapper, Separate Voices, Manual Ensemble).
- Each tool is its own commit. Call `uvr6/tools` and don't rewrite them.
- **Exit:** all 14 tools reachable from Remix.

## Stage 5: package and release v2.0.0 (small)
- Re-point `tools/package_app.sh` and `tools/make_release.sh` at the new env (Python 3.11, torch 2.9+, no PySide6
  needed unless used). Re-run the prefix scrub and a full leak scan. Run first-launch tests with a fake HOME.
- Release notes: what's new, models download on first use, Open Anyway / xattr, credit to UVR 6 (MIT).
- **Exit:** v2.0.0 public. v1.0.0 stays for 5.6 users.

## Notes
- Licence: UVR 6 code is MIT (the preamble says models and libraries keep their own licences). Keep
  `THIRD_PARTY_NOTICES.md`.
- If upstream ships an official Mac build mid-port, compare and re-scope stages 3 and 4.

---
# Stage notes

## Stage 0 result (2026-12-11): GO on Apple Silicon
- Env: `~/.uvr6-venv`, Python 3.11 (Homebrew) + `requirements/base.txt` + `macos.txt` + `remix.txt`, `uv pip install -e .`.
  torch 2.15.0, MPS available; `uvr6-cli devices` → "MPS (Apple Silicon) | CPU fallback for float64".
- Spike: `uvr6-cli separate`, 30 s sample of a real song, `PYTORCH_ENABLE_MPS_FALLBACK=1`, M-series Mac, wall time incl. model load:

  | Arch | Model | Time | Notes |
  |---|---|---|---|
  | VR | 1_HP-UVR | 33 s | ok |
  | MDX-Net (onnx) | UVR-MDX-NET Inst HQ 5 | 16 s | ok |
  | Roformer | BS-Roformer-Viperx-1297 | 60 s | ok; torch stft "no window" warning only |
  | Demucs | v4 htdemucs | 13 s | ok, 4 stems |

  No errors and no MPS fallback messages. Only noise: "peaked at 1.x, clipped" warnings for WAV PCM_16, same as 5.6.
- The v1 models folder (`~/Library/Application Support/UVR Remix/models`, UVR5 layout) works unchanged, as upstream promises.

### Decision: how Remix drives the engine
In-process `uvr6` API, inside a short-lived runner subprocess:
- `uvr_cli.py` stays the runner, and its arguments and JSON lines (`log` / `progress` / `error` / `done`) are unchanged, so
  the web UI and scripted callers (VocalSeek) don't change. Inside, it builds `uvr6.inference.pipeline.SeparationJob`s and calls
  `run_separation(job, paths, registry, metadata, reporter)` with a `ProgressReporter` subclass that emits JSON lines
  (`on_console` → log, `on_progress` → progress).
- It runs one job per input file with `export_path=<export>/<Artist - Title>/<model>` (or `/Ensemble - <name>`) and
  `is_create_model_folder=False`, then renames `1_<file>_(Stem).ext` to `<Artist - Title>_(Stem).ext`. This gives v1's folder
  layout with no patch inside `uvr6/`.
- Why a subprocess and not in the web process: torch/MPS memory is freed after each run, Stop is still `terminate()`, and
  a crash can't take the window down.
- Paths: `AppPaths(user_data_dir=~/Library/Application Support/UVR Remix, models_dir=<that>/models)`. UVR6's
  `settings.json`, presets, ensembles and caches live beside the shared models folder. v1 keeps its own `data.pkl` inside its app.

## Stage 1 result: engine swap at v1 parity
- `remix/engine.py` is the bridge: `environment()` (UVR 6 `AppPaths`/registry/settings rooted at
  `~/Library/Application Support/UVR Remix`, models shared with v1; both overridable with `UVR_USER_DATA_DIR` /
  `UVR_MODELS_DIR`), `migrate_v1()` and `separate()`.
- Settings bridge: UVR 6 kept UVR5's key names, so v1's `data.pkl` maps 1:1. Migration runs once (no `settings.json` yet)
  with upstream's `uvr5_import.read_settings/apply_settings` from `/Applications/UVR Remix.app/.../data.pkl`, and copies
  v1 presets, saved ensembles and `web_prefs.json` (skin) without overwriting. v1 is only read.
- `uvr_cli.py`: same arguments and JSON lines as v1; `--model Ensemble:<saved name>` runs a saved UVR 6 ensemble, weights included.
- `uvr_web.py`: settings via `engine.load_settings()/save_settings()` (unknown keys from old presets dropped); presets in
  `<user data>/saved_settings`, prefs in `<user data>/web_prefs.json`. The JS is unchanged.
- Tested on real songs (30 s sample mode): MDX-Net, VR, BS-Roformer (by file name), Demucs with `demucs_stems=Vocals`,
  and a weighted 2-model Average Spec ensemble. All write `<export>/<Artist - Title>/<model>/<Artist - Title>_(Stem).wav`
  (ensembles in `Ensemble - <name>/`, with per-model outputs in a `<name>_Outputs_<time>` subfolder). The web API ran
  choose model → preset save/delete → run → done; the pywebview window starts clean.
- Known: UVR 6 writes stems with mode 600 (its atomic temp files). Harmless for one user.

## Stage 3 design: ensemble weights, Finished Results, Practice
UVR 6's player (`uvr6/ui/player`) is Qt. Remix keeps its own web UI, so it reuses UVR 6's Qt-free pieces and plays audio
with Web Audio in the page:
- **Stem serving:** `uvr_web.py` starts a `ThreadingHTTPServer` on 127.0.0.1 (random port) that serves only files
  registered after a run (`/s/<token>`, `Access-Control-Allow-Origin: *`). The page `fetch`es and `decodeAudioData`s
  each stem. No base64 over the pywebview bridge.
- **Mixer (JS):** one `AudioBufferSourceNode → GainNode → StereoPannerNode → master` per stem. All sources start at the
  same `ctx.currentTime` offset. Mute, solo, volume and pan are node parameters. Seeking restarts every source at the new
  offset. The per-stem waveform is drawn on a canvas from the buffer's peaks.
- **Practice:** loop A/B uses `source.loop/loopStart/loopEnd` on every source. Key change (−12…+12) never happens in real
  time, as in UVR 6: Python renders each non-drum stem with `uvr6.ui.player.practice.render_stem` (Rubber Band R2;
  vocals keep formants, drums are never transposed) into a per-session temp folder, then the page swaps every buffer at
  the current position. Renders are cached per (folder, semitones) for the session.
- **Export Mix:** Python sums the stems as heard (gain, pan with UVR 6's equal-power law, mute/solo, current key) with
  numpy and writes `<Artist - Title>_(Mix).<fmt>`, or `practice.transposed_mix_name` when the key is moved, beside the stems.
  Stems on disk are never changed.
- **Ensemble builder (model card):** a Single / Ensemble switch. Ensemble mode offers the stem pair (`uvr6.cli.STEM_PAIRS`),
  the algorithm (`ensemble_algorithms.PAIRS`, or `ALGORITHMS` for 4-stem/multi-stem), the installed models with a tick
  and a 1–10 weight (enabled only when `ensemble_algorithms.uses_weights(algorithm)`), and saved-ensemble chips
  (`PresetStore.list/load/save/delete_ensemble`). Start saves the working ensemble and runs `--model Ensemble:<name>`.

## Stage 2 result: models
- `remix/catalog.py` rebuilt on `uvr6.models.catalog.load_catalog` (online → cache → bundled) joined to the registry;
  downloads via UVR 6's `ModelDownloader` (weights + yaml, resumable, verified). 158 models: VR 33, MDX-Net 30, MDX23C 3,
  BS-Roformer 21, Mel-Roformer 14, Roformer 12, SubRoformer 2, SCNet 8, Bandit 2, DBS-BSRNN 1, Demucs 25, plus
  MedleyVox / AudioSR / UniverSR / Historical Denoiser (tool models, `setting=None`, "Used by the audio tools").
- Scores re-pulled from python-audio-separator's models-scores.json (87 models, no change from v1's file); matched by file stem (62 hit).
- Install from Hugging Face (field above the Models table) via `uvr6.models.hf_install`. Only error paths were tested;
  no public repo with a `uvr.json` card was found to test a real install.
- Tested by download + run on a real song: 4S-SCNet-Starrytong (42 MB, 10 s), Cinematic-Bandit-Plus (149 MB, 76 s),
  Mel-Roformer voc_fv7 (490 MB, 43 s).
- Apollo: UVR 6 ships no Apollo download list (only the source repo link), so Apollo models arrive via HF card / manual install.
- Done by: Sonnet subagent (default effort; spawned before the effort guidance arrived).

### Stage 3 result (Sonnet, high effort)
- Finished Results player: a 127.0.0.1 token stem server (only registered files; 404 for anything else) feeds a Web Audio mixer. Panning uses UVR 6's `pan_gains` balance law (splitter, gains, merger) instead of StereoPannerNode, so Export Mix sums exactly what you hear.
- Practice: an A/B loop plus key ±12 via `practice.render_stem`. Vocals keep their formants, drums are never rendered, and renders are cached per session.
- Export Mix is a numpy float32 WAV written beside the stems as `<song>_(Mix).wav`, or `<song> (UVR Mix +N).wav` when the key is moved. A clash gets `_2`. All stems muted is an error.
- Ensemble builder: a Single/Ensemble switch, stem pair, algorithm, and models with weights 1–10 (only when the algorithm uses weights). It saves "Remix Ensemble" and runs `--model Ensemble:<name>`. UVR 6 doesn't store weights of 1. The per-model `*_Outputs_<time>` folders are kept on disk but not shown in the player.
- Checks passed: an ensemble run with weights 3 and 1; an htdemucs run; stem server 200/404 (including `../`); key +3 leaves the drums md5 unchanged; the mix length equals the stem length; a real WKWebView window plays, swaps the key and exports, with no JS errors.

### Stage 4 result (Sonnet, medium effort; GPU toggle and review by Opus)
- The new Tools tab reaches all 14 UVR 6 Audio Tools. It is data-driven from `remix/tool_specs.py`, which takes ranges and choices from uvr6's schema and labels from the Qt panels; `python -m remix.tool_specs` self-checks it. `Api.run_tool` runs `uvr_cli.py --tool` through the same `_spawn()` progress pump as separation. Audio outputs go to a player; .mid files are listed with "Show in Finder".
- Ran on a real 30 s clip with exit 0 and output present: Change Pitch, Time Stretch, Key & Tempo Match, Matchering, Denoise (Historical), Align Inputs, AutoMashup, Phase Swapper, MedleyVox (GPU off) and Manual Ensemble.
- Not run:
  - Audio to MIDI and Apollo: these need a user-supplied or HF model; when it is missing they give a clear message.
  - AudioSR: a 6.18 GB download.
  - UniverSR: ran out of Apple GPU memory, and on CPU it was too slow to finish within 10 minutes.
- Model-based tools now have a "Use Apple GPU" switch. It is the shared `is_gpu_conversion` setting, as in UVR 6.
- Upstream quirk: AutoMashup reads its songs from `automashup_tracks`, not the job inputs, so the engine fills that setting (the first file is the main track).
- Known gaps: dropping files onto the window still feeds the Separate tab; Apollo with an unregistered file needs UVR 6's config dialog, which isn't in the web UI.

### Stage 5 result (packaging by Sonnet, medium effort; release by Opus)
- `tools/package_app.sh` builds `dist/build/UVR Remix.app` (1.7 GB), never touching /Applications. Contents:
  - Python: a uv python-build-standalone cpython 3.11.15, with deps from `tools/bundle-requirements.txt` (a pinned freeze of ~/.uvr6-venv: torch 2.15.0, pyside6-essentials).
  - `Resources/bin`: ffmpeg (from imageio-ffmpeg) and the Homebrew rubberband, relinked to `Resources/lib` (libsamplerate, plus the soundfile wheel's libsndfile) and ad-hoc re-signed.
  - The launcher sets PATH, PYTORCH_ENABLE_MPS_FALLBACK and SSL_CERT_FILE.
- `tools/make_release.sh` scrubs the build prefixes in the bundled Python (same length; Mach-O files re-signed). It runs the full leak scan on both the staged app and the unpacked zip, then builds the zip (513 MB) and dmg (558 MB).
- Checks: from a fake HOME with PATH=/usr/bin:/bin, a Demucs run and Change Pitch both exit 0, and a 12 s GUI launch shows no traceback. MPS is available in the bundled Python, and both leak scans are clean.
- Quirks:
  - uvr6.platform searches /opt/homebrew/bin before PATH, so on Macs with Homebrew rubberband that copy wins (harmless).
  - The scrubbed console scripts in python/bin don't run (as in v1); python3.11 itself is fine.
- Released as v2.0.0 (tag on remix-6), with v1.0.0 kept.
