"""Repository and data locations.

Every module resolves files through this module instead of building paths from
``__file__``. Tracked knowledge configurations live under ``knowledge/``; raw
WCL caches and derived inputs live under the untracked data root.

The data root defaults to ``<repo>/data`` and can be moved with the
``WOW_DATA_ROOT`` environment variable, so a git worktree can share one cache.
Paths starting with ``data/`` resolve against the data root.
"""
import json
import os
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE = REPO_ROOT/'knowledge'

# Tracked knowledge configuration.
BOSS_ABILITIES = KNOWLEDGE/'boss-abilities.json'
DEFENSIVE_SKILLS = KNOWLEDGE/'defensive-skills.json'

DATA_PREFIX = 'data'


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def data_root():
    configured = os.environ.get('WOW_DATA_ROOT')
    return Path(configured).expanduser().resolve() if configured else REPO_ROOT/DATA_PREFIX


def data_path(*parts):
    return data_root().joinpath(*parts)


def wcl_cache():
    """Collector cache: ``<code>-<fight>-<encounter>-<pull|auto>/``."""
    return data_path('wcl')


def resolve(reference, base=REPO_ROOT):
    """Resolve a manifest or recorded path to the directory on disk.

    A relative ``data/...`` path maps to the data root; any other relative path
    is taken relative to ``base``. Absolute paths are returned unchanged.
    """
    path = Path(reference)
    if path.is_absolute():
        return path
    if path.parts[:1] == (DATA_PREFIX,):
        return data_root().joinpath(*path.parts[1:])
    return Path(base)/path


def display(path):
    """Stable ``data/...`` spelling for recorded output paths."""
    path = Path(path).resolve()
    for root, prefix in ((data_root(), DATA_PREFIX), (REPO_ROOT, None)):
        try:
            relative = path.relative_to(root)
        except ValueError:
            continue
        return str(PurePosixPath(prefix, relative.as_posix()) if prefix else PurePosixPath(relative.as_posix()))
    return str(path)
