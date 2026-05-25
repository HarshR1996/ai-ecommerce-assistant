"""
Prompt template loader for the AI e-commerce assistant.

Usage:
    from prompts.loader import render

    # Static prompt (no placeholders)
    prompt = render("image_analysis", "analysis")

    # Prompt with placeholders
    prompt = render("product_analysis", "analysis", category="Chronograph Watches")
"""

from pathlib import Path

try:
    import yaml
except ImportError as e:
    raise ImportError("PyYAML is required: pip install pyyaml") from e

_PROMPTS_DIR = Path(__file__).parent / "v1"
_cache: dict[str, dict] = {}


def _load(file: str) -> dict:
    if file not in _cache:
        path = _PROMPTS_DIR / f"{file}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"Prompt file not found: {path}")
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        _cache[file] = data["prompts"]
    return _cache[file]


def render(file: str, key: str, **kwargs) -> str:
    """Load prompt template `key` from `prompts/v1/{file}.yaml` and render with kwargs."""
    prompts = _load(file)
    if key not in prompts:
        available = list(prompts.keys())
        raise KeyError(f"Prompt key {key!r} not found in '{file}.yaml'. Available: {available}")
    template: str = prompts[key]["template"]
    return template.format(**kwargs) if kwargs else template


def describe(file: str, key: str) -> str:
    """Return the description field for a prompt (useful for logging/debugging)."""
    return _load(file)[key].get("description", "")
