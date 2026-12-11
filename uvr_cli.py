"""Headless UVR Remix runner on the UVR 6 engine: separate files with the saved settings, optionally overridden.

  python uvr_cli.py song.m4a [more files...] [--model "MDX-Net:UVR-MDX-NET Inst HQ 5"] [--export DIR]
                    [--set key=value ...] [--save] [--json]
  python uvr_cli.py a.wav [b.wav ...] --tool "Change Pitch" [--set pitch_rate=2] [--export DIR] [--json]

--model takes ARCH:NAME where ARCH is VR, MDX-Net (also Roformer/MDX23C/SCNet models), Demucs or Ensemble (a saved
ensemble name). NAME is the name UVR shows (e.g. "v4 | htdemucs_ft", "UVR-DeNoise-Lite") or the model's file name.
Overrides are not written to the settings unless --save is given, so scripted runs (VocalSeek) never change
the app's last-used settings. Outputs land in <export>/<Artist - Title>/<model>/.
--json prints one JSON object per line: {"log"}, {"progress"}, {"error"}, then {"done", "outputs"}.
--tool runs one of UVR 6's Audio Tools instead (two-file tools take the inputs as A B pairs), into
<export>/<Artist - Title>/<tool>/.
Exit code 0 = success.
"""
import argparse, json, logging, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--model')
    ap.add_argument('--tool')
    ap.add_argument('--export')
    ap.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    ap.add_argument('--save', action='store_true', help='persist overrides to the settings')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)

    def emit(**k):
        print(json.dumps(k) if a.json else (k.get('log') or k.get('error') or k), flush=True)

    logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(name)s: %(message)s')
    from remix import engine
    try:
        overrides = dict(kv.partition('=')[::2] for kv in a.set)
        inputs = [os.path.abspath(p) for p in a.inputs]
        outs = (engine.run_tool(a.tool, inputs, a.export, overrides, emit) if a.tool
                else engine.separate(inputs, a.model, a.export, overrides, a.save, emit))
    except Exception as e:
        emit(error=str(e) if isinstance(e, (ValueError, RuntimeError)) else f'{type(e).__name__}: {e}')
        sys.stdout.flush()
        os._exit(1)
    emit(done=True, outputs=sorted(outs))
    sys.stdout.flush()
    os._exit(0)  # skip torch / aiohttp teardown


if __name__ == '__main__':
    main()
