"""Move pre-Phase 21 raw caches into the data root, or move them back.

The plan comes from knowledge/data-layout.json. Each entry moves one directory
by rename, so no file content is rewritten. Content hashes are compared before
and after, and the completed moves are logged to <data root>/MIGRATION.json so
``--revert`` can restore the legacy layout (for example before checking out a
pre-Phase 21 commit in the same working tree).

    python3 tools/migrate_data.py            # dry run
    python3 tools/migrate_data.py --apply
    python3 tools/migrate_data.py --revert
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from battle_analysis import paths  # noqa: E402

ARCHIVED = {f'phase{number}/': f'archive/phase{number:02}/' for number in (6, 7, 8, 9)}


def tree_hash(directory):
    digest = hashlib.sha256()
    count = 0
    for path in sorted(p for p in directory.rglob('*') if p.is_file() and p.name != '.DS_Store'):
        digest.update(path.relative_to(directory).as_posix().encode() + b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
        count += 1
    return {'files': count, 'sha256': digest.hexdigest()}


def source_for(legacy):
    candidates = [paths.REPO_ROOT/legacy]
    for old, new in ARCHIVED.items():
        if legacy.startswith(old):
            candidates.append(paths.REPO_ROOT/(new + legacy[len(old):]))
    return next((path for path in candidates if path.is_dir()), None)


def prune_empty_parents(directory):
    """Remove directories left empty by a move, stopping at the first non-empty one."""
    for path in [directory, *directory.parents]:
        if path == paths.REPO_ROOT or not path.is_relative_to(paths.REPO_ROOT):
            break
        leftovers = [child for child in path.iterdir() if child.name != '.DS_Store']
        if leftovers:
            break
        for child in path.iterdir():
            child.unlink()
        path.rmdir()


def attic(legacy):
    return paths.data_path('attic', *Path(legacy).parts)


def plan():
    rows = []
    for entry in json.loads(paths.DATA_LAYOUT.read_bytes())['entries']:
        source = source_for(entry['legacy'])
        target = paths.resolve(entry['canonical'])
        duplicate = entry.get('duplicate', False)
        if source is None:
            status = 'done' if target.is_dir() else 'missing'
        elif duplicate:
            status = 'move_duplicate'
        elif target.exists():
            status = 'conflict'
        else:
            status = 'move'
        rows.append({**entry, 'source': source, 'target': attic(entry['legacy']) if duplicate else target,
                     'canonicalPath': target, 'status': status})
    return rows


def apply(rows):
    conflicts = [row for row in rows if row['status'] == 'conflict']
    if conflicts:
        raise SystemExit('Refusing to overwrite: ' + ', '.join(str(row['target']) for row in conflicts))
    log_path = paths.data_path('MIGRATION.json')
    log = json.loads(log_path.read_bytes()) if log_path.is_file() else {'moves': []}
    # Duplicates are checked against their canonical copy, so move them last.
    for row in sorted(rows, key=lambda row: row['status'] == 'move_duplicate'):
        if row['status'] not in {'move', 'move_duplicate'}:
            continue
        before = tree_hash(row['source'])
        if row['status'] == 'move_duplicate':
            canonical = tree_hash(row['canonicalPath'])
            if canonical != before:
                raise SystemExit(f"Duplicate differs from {row['canonicalPath']}: {row['source']}")
        row['target'].parent.mkdir(parents=True, exist_ok=True)
        row['source'].rename(row['target'])
        after = tree_hash(row['target'])
        if after != before:
            raise SystemExit(f"Content changed while moving {row['source']}")
        prune_empty_parents(row['source'].parent)
        log['moves'].append({'legacy': row['legacy'], 'from': str(row['source'].relative_to(paths.REPO_ROOT)),
                             'to': paths.display(row['target']), **after})
        print(f"moved {row['legacy']} -> {paths.display(row['target'])} ({after['files']} files)")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(log, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def revert():
    log_path = paths.data_path('MIGRATION.json')
    log = json.loads(log_path.read_bytes())
    for move in reversed(log['moves']):
        source = paths.resolve(move['to'])
        destination = paths.REPO_ROOT/move['legacy']
        if destination.exists():
            raise SystemExit(f'Refusing to overwrite {destination}')
        if tree_hash(source) != {'files': move['files'], 'sha256': move['sha256']}:
            raise SystemExit(f'Content changed since migration: {source}')
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.rename(destination)
        prune_empty_parents(source.parent)
        print(f"restored {move['to']} -> {move['legacy']}")
    log_path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--apply', action='store_true', help='perform the moves')
    action.add_argument('--revert', action='store_true', help='restore the legacy layout from MIGRATION.json')
    options = parser.parse_args()
    if options.revert:
        revert()
        return
    rows = plan()
    for row in rows:
        source = row['source'].relative_to(paths.REPO_ROOT) if row['source'] else '-'
        print(f"{row['status']:15} {source} -> {paths.display(row['target'])}")
    if options.apply:
        apply(rows)


if __name__ == '__main__':
    main()
