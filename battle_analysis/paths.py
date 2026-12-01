"""Repository and data locations.

Every module resolves files through this module instead of building paths from
``__file__``. Tracked inputs live under ``knowledge/`` and ``cohorts/``; raw WCL
caches and derived inputs live under the untracked data root.

The data root defaults to ``<repo>/data`` and can be moved with the
``WOW_DATA_ROOT`` environment variable, so a git worktree can share one cache.
Manifest paths that start with ``data/`` resolve against the data root. Paths
used before Phase 21 resolve through ``knowledge/data-layout.json``.
"""
import json
import os
from functools import lru_cache
from pathlib import Path, PurePosixPath

REPO_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE = REPO_ROOT/'knowledge'
COHORTS = REPO_ROOT/'cohorts'
RESULTS = REPO_ROOT/'results'
DATA_LAYOUT = KNOWLEDGE/'data-layout.json'

# Tracked knowledge configuration.
ENCOUNTERS = KNOWLEDGE/'encounters.json'
SKILL_REVIEWS = KNOWLEDGE/'skill-reviews.json'
PHASE9_BASELINE = KNOWLEDGE/'phase9-baseline.json'
DUNGEON_MECHANICS = KNOWLEDGE/'dungeon-mechanics.json'
DUNGEON_SKILLS = KNOWLEDGE/'dungeon-skills.json'
BOSS_ABILITIES = KNOWLEDGE/'boss-abilities.json'

# Tracked sample manifests.
GOLDEN_SERPENT_COHORT = COHORTS/'golden-serpent-plus24.json'
KINGS_REST_PILOT = COHORTS/'kings-rest-pilot.json'
KINGS_REST_COHORT = COHORTS/'kings-rest-plus24.json'

DATA_PREFIX = 'data'


def data_root():
    configured = os.environ.get('WOW_DATA_ROOT')
    return Path(configured).expanduser().resolve() if configured else REPO_ROOT/DATA_PREFIX


def data_path(*parts):
    return data_root().joinpath(*parts)


def wcl_cache():
    """Collector cache: ``<code>-<fight>-<encounter>-<pull|auto>/`` and ``rankings-*/``."""
    return data_path('wcl')


def supplementary_cache():
    """Report-level event pages outside a boss pull (Phase 13 transitions)."""
    return data_path('wcl', 'supplementary')


def experiments_data():
    """Imported WCL request/response pairs and independent experiment artifacts."""
    return data_path('experiments')


def derived_data(name):
    """Outputs of earlier runs that later pipelines read as inputs."""
    return data_path('derived', name)


@lru_cache(maxsize=1)
def legacy_layout():
    entries = json.loads(DATA_LAYOUT.read_bytes())['entries']
    return {entry['legacy']: entry['canonical'] for entry in entries}


def _relative_parts(reference):
    path = Path(reference)
    if not path.is_absolute():
        return PurePosixPath(PurePosixPath(*path.parts))
    try:
        return PurePosixPath(path.resolve().relative_to(REPO_ROOT).as_posix())
    except ValueError:
        pass
    # Absolute paths recorded by another checkout (for example in
    # data/derived/phase12-cold/sample-index.json): match a legacy location
    # by its path components. A bare ``raw`` is too generic to match.
    parts = PurePosixPath(path.as_posix()).parts
    matches = [(len(legacy_parts), index) for legacy in legacy_layout()
               for legacy_parts in [PurePosixPath(legacy).parts]
               if len(legacy_parts) > 1
               for index in range(1, len(parts) - len(legacy_parts) + 1)
               if parts[index:index + len(legacy_parts)] == legacy_parts]
    if not matches:
        return None
    _, index = max(matches)
    return PurePosixPath(*parts[index:])


def resolve(reference, base=REPO_ROOT):
    """Resolve a manifest or recorded path to the directory on disk.

    A relative ``data/...`` path always maps to the data root. Otherwise a path
    that exists as given (relative to ``base``) wins, so a manifest can point at
    its own raw pages or at an older checkout, and pre-Phase 21 locations map
    through the data layout. Unknown paths are returned relative to ``base``.
    """
    if not Path(reference).is_absolute() and Path(reference).parts[:1] == (DATA_PREFIX,):
        return data_root().joinpath(*Path(reference).parts[1:])
    literal = Path(reference) if Path(reference).is_absolute() else Path(base)/reference
    if literal.exists():
        return literal
    relative = _relative_parts(reference)
    if relative is None:
        return Path(reference)
    layout = legacy_layout()
    for depth in range(len(relative.parts), 0, -1):
        prefix = PurePosixPath(*relative.parts[:depth]).as_posix()
        if prefix in layout:
            return resolve(PurePosixPath(layout[prefix], *relative.parts[depth:]))
    return literal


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
