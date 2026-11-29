"""Fingerprint historical WCL JSON and fixture files without writing to the archive."""

import argparse
import hashlib
import json
from pathlib import Path


def fingerprint(archive):
    raw_dirs = [
        path.relative_to(archive)
        for number in (6, 7, 8, 9)
        for path in (archive / f'phase{number}').rglob('raw')
        if path.is_dir()
    ]
    roots = sorted([
        *raw_dirs, Path('raw'), Path('results/experiments'),
        *(Path('results') / f'phase{number}' / 'cache' for number in (12, 13, 14)),
        Path('results/phase16/damage-done'),
    ])
    missing = [str(path) for path in roots if not (archive / path).is_dir()]
    if missing:
        raise ValueError(f'Missing archive directories: {", ".join(missing)}')
    files = sorted({path.relative_to(archive) for root in roots
                    for path in (archive / root).rglob('*.json')})
    digest = hashlib.sha256()
    for path in files:
        digest.update(str(path).encode() + b'\0' + hashlib.sha256((archive / path).read_bytes()).digest())
    return {'jsonFiles': len(files), 'sha256': digest.hexdigest(), 'roots': sorted(map(str, roots))}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    options = parser.parse_args()
    print(json.dumps(fingerprint(options.archive), ensure_ascii=False, indent=2))
