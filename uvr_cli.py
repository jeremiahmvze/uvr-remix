"""Headless UVR runner: separate files with the saved settings (data.pkl), optionally overridden.

  python uvr_cli.py song.m4a [more files...] [--model "MDX-Net:UVR-MDX-NET Inst HQ 4"] [--export DIR]
                    [--set key=value ...] [--save] [--json]

--model takes ARCH:NAME where ARCH is VR, MDX-Net, Demucs or Ensemble (a saved ensemble name). NAME is the
value the classic UI shows in its dropdown (e.g. "v4 | htdemucs_ft", "UVR-DeNoise-Lite").
Overrides are not written to data.pkl unless --save is given, so scripted runs (VocalSeek) never change
the app's last-used settings. Outputs land in <export>/<Artist - Title>/<model>/ as usual.
--json prints one JSON object per line: {"log"}, {"progress"}, {"error"}, then {"done", "outputs"}.
Exit code 0 = success.
"""
import argparse, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ARCH = {'vr': ('VR_ARCH_PM', 'vr_model'), 'mdx-net': ('MDX_ARCH_TYPE', 'mdx_net_model'), 'mdx': ('MDX_ARCH_TYPE', 'mdx_net_model'),
        'demucs': ('DEMUCS_ARCH_TYPE', 'demucs_model'), 'ensemble': ('ENSEMBLE_MODE', None)}


def _no_dock():
    """Headless runs still build UVR's hidden Tk window, and Tk asks macOS to make the process a regular (Dock) app
    several times while starting. Route every such request to 'prohibited' so the helper never shows in the Dock or
    app switcher. Must run before Tk loads; it only patches the method, it does not create NSApp."""
    try:
        import objc
        from AppKit import NSApplication
        imp = NSApplication.instanceMethodForSelector_(b'setActivationPolicy:')
        objc.classAddMethods(NSApplication, [objc.selector(lambda self, policy: imp(self, 2),  # 2 = Prohibited
                                                           selector=b'setActivationPolicy:', signature=b'Z@:q')])
    except Exception:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--model')
    ap.add_argument('--export')
    ap.add_argument('--set', action='append', default=[], metavar='KEY=VALUE')
    ap.add_argument('--save', action='store_true', help='persist overrides to data.pkl')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    inputs = [os.path.abspath(p) for p in a.inputs]

    def emit(**k):
        print(json.dumps(k) if a.json else (k.get('log') or k.get('error') or k), flush=True)

    sys.path.insert(0, HERE)
    os.chdir(HERE)
    _no_dock()
    import UVR
    root = UVR.root = UVR.MainWindow()
    root.withdraw()
    root.update_checkbox_text()
    root.is_root_defined_var.set(True)

    def fail(msg):
        emit(error=msg)
        root.after(0, lambda: finish(1))

    # Headless: no dialogs; send errors and console text to stdout.
    UVR.messagebox.askyesno = lambda *x, **k: False
    root.error_dialoge = lambda m: fail(' '.join(m) if isinstance(m, (tuple, list)) else str(m))
    write = root.command_Text.write
    root.command_Text.write = lambda line: (emit(log=str(line).strip()) if str(line).strip() else None, write(line))
    pv = root.progress_bar_main_var
    pv.trace_add('write', lambda *_: emit(progress=round(pv.get(), 1)))
    end = root.process_end
    errors = []
    root.process_end = lambda error=None: (errors.append(error) if error else None, end(error))

    # Overrides
    if a.model:
        arch, _, name = a.model.partition(':')
        const, key = ARCH[arch.strip().lower()]
        root.chosen_process_method_var.set(getattr(UVR, const))
        if key:
            getattr(root, f'{key}_var').set(name.strip())
        else:
            root.chosen_ensemble_var.set(name.strip())
            root.selection_action_chosen_ensemble(name.strip())
    if a.export:
        os.makedirs(a.export, exist_ok=True)
        root.export_path_var.set(os.path.abspath(a.export))
    for kv in a.set:
        k, _, v = kv.partition('=')
        try:
            v = json.loads(v)
        except ValueError:
            pass
        getattr(root, f'{k}_var').set(v)
    if (a.model or a.export or a.set) and not a.save:
        root.auto_save = lambda *x, **k: None

    root.inputPaths = tuple(inputs)
    export = root.export_path_var.get()
    start = time.time()

    def finish(code):
        outs = []
        for d, _, files in os.walk(export):
            outs += [os.path.join(d, f) for f in files if os.path.getmtime(os.path.join(d, f)) >= start - 1]
        if code == 0:
            emit(done=True, outputs=sorted(outs))
        sys.stdout.flush()
        os._exit(code)  # skip Tk teardown and UVR's background threads

    def poll():
        t = root.active_processing_thread
        if t is None:
            return fail('Nothing started: check the model and input files.')
        if t.is_alive():
            return root.after(300, poll)
        if errors:
            emit(error=f'{type(errors[0]).__name__}: {errors[0]}')
            return finish(1)
        finish(0)

    def go():
        root.process_initialize()
        root.after(500, poll)

    root.after(0, go)
    root.mainloop()


if __name__ == '__main__':
    main()
