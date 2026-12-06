"""Repository and data locations.

Every module resolves files through this module instead of building paths from
``__file__``. Tracked knowledge configurations live under ``knowledge/``; raw
WCL caches and derived inputs live under the untracked data root.

The data root is, in order: the ``WOW_DATA_ROOT`` environment variable;
``<repo>/data`` when it exists; in a linked git worktree without its own
``data/``, the main worktree's ``data/``; otherwise ``<repo>/data``.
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


def main_worktree(repo=REPO_ROOT):
    """Main worktree of a linked git worktree, or ``None``.

    A linked worktree has a ``.git`` file pointing at
    ``<main>/.git/worktrees/<name>``, whose ``commondir`` leads back to
    ``<main>/.git``.
    """
    marker = Path(repo)/'.git'
    if not marker.is_file():
        return None
    try:
        key, _, value = marker.read_text(encoding='utf-8').strip().partition(':')
        if key != 'gitdir':
            return None
        gitdir = Path(repo)/value.strip()
        commondir = gitdir/'commondir'
        common = gitdir/commondir.read_text(encoding='utf-8').strip() if commondir.is_file() else gitdir.parent.parent
    except OSError:
        return None
    return common.resolve().parent


def data_root(repo=REPO_ROOT):
    configured = os.environ.get('WOW_DATA_ROOT')
    if configured:
        return Path(configured).expanduser().resolve()
    local = Path(repo)/DATA_PREFIX
    if not local.is_dir():
        main = main_worktree(repo)
        if main is not None and (main/DATA_PREFIX).is_dir():
            return main/DATA_PREFIX
    return local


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
