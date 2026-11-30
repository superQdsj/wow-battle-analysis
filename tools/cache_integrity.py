"""Fingerprint the historical WCL JSON caches without writing to them.

The digest is the Phase 19 fingerprint: every ``*.json`` file under the
pre-Phase 21 cache roots, hashed by its legacy repository-relative path. Files
now living under the data root are listed by their legacy path through
knowledge/data-layout.json, so the value stays comparable across the migration
(Phase 19 recorded 410 files, sha256 1621cb46...). A few legacy roots hold
files outside the data root (results/phase16/damage-done outputs), so ARCHIVE
defaults to the checkout that contains the data root.

    python3 tools/cache_integrity.py [ARCHIVE]
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battle_analysis import paths  # noqa: E402

LEGACY_ROOTS = [
    'raw', 'results/experiments', 'results/phase16/damage-done',
    *(f'results/phase{number}/cache' for number in (12, 13, 14)),
]
RAW_PARENTS = [f'phase{number}' for number in (6, 7, 8, 9)]


def default_archive():
    """The checkout holding the data root (this one unless WOW_DATA_ROOT points elsewhere)."""
    return paths.data_root().parent


def legacy_files(archive):
    """Map legacy relative path -> file on disk, for both layouts."""
    files = {}
    for entry in json.loads(paths.DATA_LAYOUT.read_bytes())['entries']:
        legacy = archive/entry['legacy']
        source = legacy if legacy.is_dir() else paths.resolve(entry['canonical'])
        if source.is_dir():
            for path in source.rglob('*.json'):
                files[PurePosixPath(entry['legacy'], path.relative_to(source).as_posix())] = path
    for root in [*LEGACY_ROOTS, *RAW_PARENTS]:
        if (archive/root).is_dir():
            for path in (archive/root).rglob('*.json'):
                files.setdefault(PurePosixPath(path.relative_to(archive).as_posix()), path)
    return files


def fingerprint(archive):
    files = legacy_files(archive)
    raw_dirs = sorted({PurePosixPath(*path.parts[:index + 1]) for path in files
                       if path.parts[0] in RAW_PARENTS
                       for index, part in enumerate(path.parts) if part == 'raw'})
    roots = sorted([*raw_dirs, *map(PurePosixPath, LEGACY_ROOTS)])
    missing = [str(root) for root in roots if not any(path.is_relative_to(root) for path in files)]
    if missing:
        raise ValueError(f'Missing archive directories: {", ".join(missing)}')
    selected = sorted(path for path in files if any(path.is_relative_to(root) for root in roots))
    digest = hashlib.sha256()
    for path in selected:
        digest.update(str(path).encode() + b'\0' + hashlib.sha256(files[path].read_bytes()).digest())
    return {'jsonFiles': len(selected), 'sha256': digest.hexdigest(), 'roots': list(map(str, roots))}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('archive', type=Path, nargs='?', default=default_archive(),
                        help='repository root holding the legacy or Phase 21 layout')
    options = parser.parse_args()
    print(json.dumps(fingerprint(options.archive.resolve()), ensure_ascii=False, indent=2))
