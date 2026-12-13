"""Catalog-only GUI planning; no remote or local installation authority."""


def build_preview(tools, models, *, mode, voice):
    if mode not in ('cpu', 'cuda') or voice not in ('jarvis-high', 'jarvis-medium'):
        raise ValueError('Unknown voice selection')
    ids = {'voice-piper', 'voice-wake'}
    if mode == 'cuda':
        ids.add('voice-piper-cuda-addon')
    selected = [p for p in tools if p['id'] in ids]
    if len(selected) != len(ids) or {p['id'] for p in selected} != ids:
        raise ValueError('Incomplete runtime catalog')
    expected = {'jarvis-high', 'jarvis-medium', 'hey-jarvis', 'wake-feature-models'}
    if len(models) != len(expected) or {p['id'] for p in models} != expected:
        raise ValueError('Incomplete model catalog')
    return {'mode': mode, 'voice': voice, 'runtime_packages': selected, 'model_packages': models,
            'package_bytes': sum(p['package_bytes'] for p in selected),
            'model_bytes': sum(p['bytes'] for p in models),
            'prerequisites': ['python-runtime'], 'installation_enabled': False,
            'removal_enabled': False, 'individual_model_install': False}
