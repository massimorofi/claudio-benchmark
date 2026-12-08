"""Loading and validation of the benchmark suite configuration.

The canonical config lives at ``config/engines.json`` and declares the three
engine entries (``adk``, ``claude_code``, ``opencode``) with their Claudio
Agent API endpoint settings, plus the benchmark list and results layout root.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = REPO_ROOT / "config" / "engines.json"

REQUIRED_ENGINES = ("adk", "claude_code", "opencode")
REQUIRED_ENGINE_KEYS = ("base_url", "api_endpoint", "probe_path")


class ConfigError(Exception):
    """Raised when the suite configuration is missing or invalid."""


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load and validate the engines config, returning it as a dict."""
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not cfg_path.is_file():
        raise ConfigError(f"config file not found: {cfg_path}")
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"config file is not valid JSON: {cfg_path}: {exc}") from exc
    _validate(cfg, cfg_path)
    return cfg


def _validate(cfg: Any, cfg_path: Path) -> None:
    if not isinstance(cfg, dict):
        raise ConfigError(f"config must be a JSON object: {cfg_path}")
    engines = cfg.get("engines")
    if not isinstance(engines, dict) or not engines:
        raise ConfigError(f"config must declare a non-empty 'engines' object: {cfg_path}")
    for name in REQUIRED_ENGINES:
        if name not in engines:
            raise ConfigError(f"config is missing required engine {name!r}: {cfg_path}")
    for name, engine in engines.items():
        if not isinstance(engine, dict):
            raise ConfigError(f"engine {name!r} must be an object: {cfg_path}")
        for key in REQUIRED_ENGINE_KEYS:
            if not engine.get(key):
                raise ConfigError(f"engine {name!r} is missing required key {key!r}: {cfg_path}")
    benchmarks = cfg.get("benchmarks")
    if not isinstance(benchmarks, list) or not benchmarks:
        raise ConfigError(f"config must declare a non-empty 'benchmarks' list: {cfg_path}")
    for bench in benchmarks:
        if not isinstance(bench, dict) or not bench.get("id"):
            raise ConfigError(f"every benchmark needs an 'id': {cfg_path}")
    if not cfg.get("results_dir"):
        raise ConfigError(f"config must declare 'results_dir': {cfg_path}")


def engine_names(cfg: dict[str, Any]) -> list[str]:
    """Return the declared engine names in config order."""
    return list(cfg["engines"])


def get_engine(cfg: dict[str, Any], name: str) -> dict[str, Any]:
    """Return the config block for one engine, raising if unknown."""
    try:
        return cfg["engines"][name]
    except KeyError as exc:
        raise ConfigError(
            f"unknown engine {name!r}; declared engines: {', '.join(engine_names(cfg))}"
        ) from exc


def benchmark_ids(cfg: dict[str, Any]) -> list[str]:
    """Return the declared benchmark ids in config order."""
    return [bench["id"] for bench in cfg["benchmarks"]]
