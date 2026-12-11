"""The 14 UVR 6 Audio Tools as data, for the web UI's Tools tab (uvr_web.Api.tools / run_tool).

TOOLS maps a tool name to {inputs: 'single'|'pair'|'many', labels: [...pair file names], options: [...]}.
An option is {key, label, type: number|choice|bool|text|file, min, max, step, choices, arch}. Keys are UVR settings keys;
type, ranges and choices come from uvr6/settings/schema.py (NUMBER_RANGES, TEXT_NUMBER_RANGES, CHOICES, DEFAULT_DATA),
labels follow the Qt panel (uvr6/ui/panels/audio_tools.py). `arch` marks a model picker: Api.tools() fills its choices
with the installed models of that registry architecture. Run `python -m remix.tool_specs` for the self-check."""
from uvr6 import constants as c
from uvr6.audio.ensemble_algorithms import LABELS as _ALGO
from uvr6.settings.schema import CHOICES, DEFAULT_DATA, NUMBER_RANGES, TEXT_NUMBER_RANGES, Settings


def o(key, label, **kw):
    """One option: the type and its range / choices come from the schema, kw overrides (step, type, choices, arch, hint)."""
    d = {'key': key, 'label': label}
    default = DEFAULT_DATA.get(key)
    if key in NUMBER_RANGES or key in TEXT_NUMBER_RANGES:
        lo, hi = (NUMBER_RANGES.get(key) or TEXT_NUMBER_RANGES[key][:2])
        d.update(type='number', min=lo, max=hi, step=1 if isinstance(default, int) or key in TEXT_NUMBER_RANGES else .1)
    elif key in CHOICES:
        d.update(type='choice', choices=list(CHOICES[key]))
    elif isinstance(default, bool):
        d['type'] = 'bool'
    else:
        d['type'] = 'text'
    d.update(kw)
    return d


def model(key, label, arch):
    return o(key, label, type='choice', choices=[], arch=arch)


_BARS = [[b, f'{b} bars'] for b in ('4', '8', '16')]
_ENSEMBLE = [[k, label] for k, label in _ALGO.items() if k in c.MANUAL_ENSEMBLE_OPTIONS_ALL]

TOOLS = {
    'Change Pitch': dict(inputs='single', options=[
        o('pitch_rate', 'Semitones', step=.5),
        o('pitch_quality', 'Quality', type='choice', choices=['Faster', 'Finer', 'Stem-aware']),
        o('is_time_correction', 'Keep length (off = resample)'),
        o('pitch_formant', 'Preserve formants')]),
    'Time Stretch': dict(inputs='single', options=[
        o('time_stretch_rate', 'Rate', step=.05),
        o('time_stretch_quality', 'Quality')]),
    'Key & Tempo Match': dict(inputs='pair', labels=['Track A', 'Track B'], options=[
        o('keytempo_match_key', 'Match key to Track B'),
        o('keytempo_match_tempo', 'Match tempo to Track B'),
        o('keytempo_quality', 'Render quality'),
        o('keytempo_formant', 'Preserve formants')]),
    'Audio to MIDI': dict(inputs='single', options=[
        model('midi_model', 'Model', 'MIDI'),
        o('midi_instruments', 'Instruments'),
        o('midi_stem_aware', 'Stem-aware'),
        o('midi_detect_tempo', 'Detect tempo')]),
    'Matchering': dict(inputs='pair', labels=['Target audio', 'Reference audio'], options=[
        o('matchering_what', 'What to match'),
        o('matchering_tone_amount', 'Tone match amount', step=5),
        o('matchering_ceiling', 'Output ceiling'),
        o('matchering_keep_width', 'Keep stereo width'),
        o('matchering_limiter', 'Use limiter'),
        o('matchering_normalize', 'Normalize')]),
    'Apollo Restore': dict(inputs='single', options=[
        o('apollo_model', 'Apollo model file (.ckpt / .pth)', type='file'),
        o('apollo_chunk_size', 'Chunk size'),
        o('apollo_overlap', 'Overlap'),
        o('is_tta', 'TTA')]),
    'Denoise Recording (Historical)': dict(inputs='single', options=[
        model('historical_denoiser_model', 'Model', 'Historical Denoiser')]),
    'Upscale Audio (UniverSR)': dict(inputs='single', options=[
        model('universr_model', 'Model', 'UniverSR'),
        o('universr_bandwidth', 'Input bandwidth'),
        o('universr_ode_steps', 'ODE steps'),
        o('universr_ode_method', 'ODE method'),
        o('universr_guidance', 'Guidance scale'),
        o('universr_seed', 'Seed')]),
    'Upscale Audio (AudioSR)': dict(inputs='single', options=[
        model('audiosr_model', 'Model', 'AudioSR'),
        o('audiosr_mode', 'Processing'),
        o('audiosr_cutoff', 'Cutoff'),
        o('audiosr_channels', 'Stereo'),
        o('audiosr_steps', 'DDIM steps'),
        o('audiosr_guidance', 'Guidance scale'),
        o('audiosr_seed', 'Seed')]),
    'Align Inputs': dict(inputs='pair', labels=['Track A', 'Track B'], options=[
        o('align_mode', 'Alignment mode'),
        o('align_global_method', 'Offset search'),
        o('align_max_offset', 'Max offset (s)', step=1),
        o('align_local_timing', 'Local timing correction'),
        o('align_interpolation', 'Interpolation'),
        o('align_polarity', 'Polarity'),
        o('align_level', 'Level matching'),
        o('align_eq_match', 'EQ matching'),
        o('align_subsample', 'Sub-sample refinement'),
        o('align_drift', 'Clock drift correction'),
        o('align_strict', 'Strict mode')]),
    'AutoMashup': dict(inputs='many', options=[
        o('automashup_amount', 'Remix amount'),
        o('automashup_verses', 'Remix verses'),
        o('automashup_section_bars', 'Section length', type='choice', choices=_BARS),
        o('automashup_chorus_layers', 'Layers in choruses'),
        o('automashup_match_key', 'Match key')]),
    'Phase Swapper': dict(inputs='pair', labels=['Target audio', 'Reference audio'], options=[
        o('phase_low_cutoff', 'Low cutoff (Hz)', step=50),
        o('phase_high_cutoff', 'High cutoff (Hz)', step=50)]),
    'Separate Voices (MedleyVox)': dict(inputs='single', options=[
        model('medleyvox_model', 'Model', 'MedleyVox'),
        o('medleyvox_mode', 'Processing')]),
    'Manual Ensemble': dict(inputs='many', options=[
        o('choose_algorithm', 'Algorithm', type='choice', choices=_ENSEMBLE + [[c.COMBINE_INPUTS, c.COMBINE_INPUTS]]),
        o('ensemble_trim_shortest', 'Trim to the shortest file')]),
}
_EXP = 'Experimental on Mac: '
NOTES = {
    'Upscale Audio (UniverSR)': _EXP + 'can run out of Apple GPU memory, and on the CPU it is very slow.',
    'Upscale Audio (AudioSR)': _EXP + 'a 6 GB model download, untested on Apple Silicon.',
    'Apollo Restore': 'Needs your own Apollo model file (or one installed from Hugging Face on the Models tab).',
    'Audio to MIDI': 'Needs a MIDI model installed from Hugging Face on the Models tab.',
}
for _n, _t in TOOLS.items():
    _t.setdefault('labels', [])
    _t['note'] = NOTES.get(_n, '')
    _t['experimental'] = _t['note'].startswith(_EXP)
    if any(op['key'].endswith('_model') for op in _t['options']):  # MedleyVox / UniverSR can run out of Apple GPU memory
        _t['options'].append(o('is_gpu_conversion', 'Use Apple GPU'))
    _t['name'] = _n


if __name__ == '__main__':
    from uvr6.tools import ALL_AUDIO_TOOLS, DUAL_TOOLS, SINGLE_FILE_TOOLS
    ORDER = ['Change Pitch', 'Time Stretch', 'Key & Tempo Match', 'Audio to MIDI', 'Matchering', 'Apollo Restore',
             'Denoise Recording (Historical)', 'Upscale Audio (UniverSR)', 'Upscale Audio (AudioSR)', 'Align Inputs',
             'AutoMashup', 'Phase Swapper', 'Separate Voices (MedleyVox)', 'Manual Ensemble']
    assert list(TOOLS) == ORDER and set(ORDER) == set(ALL_AUDIO_TOOLS), 'order / coverage'
    for n, t in TOOLS.items():
        assert t['inputs'] == ('pair' if n in DUAL_TOOLS else 'single' if n in SINGLE_FILE_TOOLS else 'many'), n
        for opt in t['options']:
            assert opt['key'] in Settings.KEYS, (n, opt['key'])
            assert opt['type'] in ('number', 'choice', 'bool', 'text', 'file'), opt
            if opt['type'] == 'number':
                assert opt['min'] < opt['max'], opt
            if opt['type'] == 'choice' and not opt.get('arch'):
                assert opt['choices'], opt
    print(len(TOOLS), 'tools,', sum(len(t['options']) for t in TOOLS.values()), 'options; ok')
