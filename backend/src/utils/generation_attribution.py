"""Input origin is independent of the rendering pipeline and composer mode."""
INPUT_TYPES = frozenset({'text', 'image', 'glb', 'obj', 'ldraw', 'unknown'})
ENTRY_PAGES = frozenset({'/', '/image-to-lego', '/photo-to-lego', '/glb-to-lego', '/obj-to-lego',
                         '/lego-instruction-generator', '/use-ai-to-edit-ldraw', '/generated-model',
                         '/image-to-3d', '/image-to-glb', '/image-to-obj'})


def infer_input_type(endpoint: str) -> str:
    return {'textToBricks': 'text', 'imageToBricks': 'image',
            'glbToBricks': 'glb', 'objToBricks': 'obj', 'uploadLdraw': 'ldraw'}.get(endpoint, 'unknown')


def normalize_entry_page(value: str | None) -> str | None:
    # Store a known pathname only, never query strings, tokens, or arbitrary URLs.
    return value if value in ENTRY_PAGES else None
