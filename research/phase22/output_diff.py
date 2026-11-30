"""Structural diff of two pipeline output trees, for reviewing semantic changes.

    python3 -m research.phase22.output_diff BEFORE AFTER [--limit N]

Compares every JSON file by JSON Pointer (lists by index) and every other file
by bytes. Prints changed pointers grouped by file, with old and new values
abbreviated. Used for the item-by-item check before ``--update-golden``.
"""
import argparse
import json
from pathlib import Path


def walk(left, right, pointer, out):
    if type(left) is not type(right):
        out.append((pointer, left, right))
    elif isinstance(left, dict):
        for key in sorted(left.keys() | right.keys(), key=str):
            child = f'{pointer}/{key}'
            if key not in left:
                out.append((child, '<absent>', right[key]))
            elif key not in right:
                out.append((child, left[key], '<absent>'))
            else:
                walk(left[key], right[key], child, out)
    elif isinstance(left, list):
        for index in range(max(len(left), len(right))):
            child = f'{pointer}/{index}'
            if index >= len(left):
                out.append((child, '<absent>', right[index]))
            elif index >= len(right):
                out.append((child, left[index], '<absent>'))
            else:
                walk(left[index], right[index], child, out)
    elif left != right:
        out.append((pointer, left, right))


def short(value, width=160):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= width else text[:width] + '…'


def diff_trees(before, after):
    files = sorted({p.relative_to(before) for p in before.rglob('*') if p.is_file()}
                   | {p.relative_to(after) for p in after.rglob('*') if p.is_file()})
    report = {}
    for name in files:
        left, right = before / name, after / name
        if not left.exists() or not right.exists():
            report[str(name)] = [('', 'present' if left.exists() else '<absent>', 'present' if right.exists() else '<absent>')]
        elif left.read_bytes() != right.read_bytes():
            if name.suffix == '.json':
                changes = []
                walk(json.loads(left.read_bytes()), json.loads(right.read_bytes()), '', changes)
                report[str(name)] = changes
            else:
                report[str(name)] = [('', '<bytes differ>', '')]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--limit', type=int, default=20, help='changes printed per file')
    options = parser.parse_args()
    report = diff_trees(options.before, options.after)
    for name, changes in report.items():
        print(f'== {name} ({len(changes)} changes)')
        for pointer, old, new in changes[:options.limit]:
            print(f'  {pointer}\n    - {short(old)}\n    + {short(new)}')
    print(f'{len(report)} files differ')


if __name__ == '__main__':
    main()
