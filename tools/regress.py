"""Full offline regression: replay the maintained generic pipelines and compare outputs.

Each check runs offline against ``data/wcl`` and writes only into a temporary
directory. Every evidence pointer in the outputs must resolve against the raw
caches, with matching event fields (``tools/evidence_check.py``). Pipeline
outputs are then compared file by file with the SHA-256 fingerprints in
``tests/golden/pipelines.json``, after replacing the temporary output root, data
root and repo root with placeholders.

    python3 tools/regress.py                  # development: missing inputs are skipped and reported
    python3 tools/regress.py --strict         # acceptance: any skipped check fails the run
    python3 tools/regress.py --only boss_timeline_2139
    python3 tools/regress.py --update-golden  # accept current pipeline outputs

Exit status: 0 when nothing failed (and, with --strict, nothing was skipped);
1 otherwise. A run with skipped checks is not a full regression.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from battle_analysis import boss_discovery, paths  # noqa: E402
from tools import evidence_check  # noqa: E402

GOLDEN = ROOT/'tests'/'golden'/'pipelines.json'

CHECKS = {
    'boss_timeline_2139': {
        'encounters': (2139,),
        'commands': [
            [sys.executable, '-m', 'battle_analysis.boss_timeline',
             '--encounter', '2139', '--cache', '{wcl}', '--include-supplementary', '--output', '{out}/run'],
        ],
    },
    'boss_timeline_2140': {
        'encounters': (2140,),
        'commands': [
            [sys.executable, '-m', 'battle_analysis.boss_timeline',
             '--encounter', '2140', '--cache', '{wcl}', '--include-supplementary', '--output', '{out}/run'],
        ],
    },
    'defensive_strategy': {
        'encounters': (2139, 2140),
        'commands': [
            [sys.executable, '-m', 'battle_analysis.boss_timeline',
             '--encounter', '2139', '--cache', '{wcl}', '--include-supplementary', '--output', '{out}/boss-2139'],
            [sys.executable, '-m', 'battle_analysis.boss_timeline',
             '--encounter', '2140', '--cache', '{wcl}', '--include-supplementary', '--output', '{out}/boss-2140'],
            [sys.executable, '-m', 'battle_analysis.defensive_strategy',
             '--boss-dir', '{out}/boss-2139', '{out}/boss-2140', '--output', '{out}/run'],
        ],
    },
}


def read(path):
    return json.loads(Path(path).read_bytes())


def requirements(name):
    """Encounters that must have cached pulls under data/wcl; missing ones skip the check."""
    wcl = paths.wcl_cache()
    if not wcl.is_dir():
        return [paths.display(wcl)]
    missing = []
    for encounter_id in CHECKS[name]['encounters']:
        if not boss_discovery.pull_directories(encounter_id, wcl):
            missing.append(f'{paths.display(wcl)}/*-{encounter_id}-*')
    return missing


def normalized(path, out_root):
    data = path.read_bytes()
    for root, token in (
        (Path(out_root).resolve(), b'<OUT>'),
        (Path(out_root), b'<OUT>'),
        (paths.data_root(), b'<DATA>'),
        (paths.REPO_ROOT, b'<REPO>'),
    ):
        data = data.replace(str(root).encode(), token)
    return hashlib.sha256(data).hexdigest()


def tree(directory, out_root):
    return {path.relative_to(directory).as_posix(): normalized(path, out_root)
            for path in sorted(directory.rglob('*')) if path.is_file()}


def run(command, out_root):
    wcl = str(paths.wcl_cache())
    subprocess.run([part.format(out=out_root, wcl=wcl) for part in command],
                   cwd=ROOT, check=True, capture_output=True, text=True)


def compare(expected, actual):
    lines = []
    for name in sorted(expected.keys() | actual.keys()):
        if expected.get(name) != actual.get(name):
            state = 'missing' if name not in actual else 'unexpected' if name not in expected else 'changed'
            lines.append(f'{state}: {name}')
    return lines


def check_pipeline(name, golden, update):
    with TemporaryDirectory() as directory:
        for command in CHECKS[name]['commands']:
            run(command, directory)
        stats, problems = evidence_check.check(directory)
        actual = tree(Path(directory)/'run', directory)
    if problems or not stats['refs']:
        return 'FAIL', [f'evidence: {line}' for line in problems] or ['evidence: no refs found']
    evidence = [f'evidence: {evidence_check.describe(stats)}, 0 problems']
    if update:
        golden[name] = actual
        return 'updated', evidence
    return ('ok', evidence) if actual == golden.get(name) else ('FAIL', compare(golden.get(name, {}), actual))


def main():
    checks = list(CHECKS)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', nargs='+', choices=checks, help='run only these checks')
    parser.add_argument('--strict', action='store_true', help='fail when any check is skipped (acceptance mode)')
    parser.add_argument('--update-golden', action='store_true',
                        help='rewrite tests/golden/pipelines.json from the current pipeline outputs')
    options = parser.parse_args()
    golden = read(GOLDEN) if GOLDEN.is_file() else {}
    if options.update_golden and not options.only:
        golden = {}
    counts = {'ok': 0, 'updated': 0, 'skipped': 0, 'FAIL': 0}
    for name in options.only or checks:
        missing = requirements(name)
        if missing:
            status, details = 'skipped', [f'missing input: {item}' for item in missing]
        else:
            try:
                status, details = check_pipeline(name, golden, options.update_golden)
            except subprocess.CalledProcessError as error:
                status, details = 'FAIL', (error.stderr or '').strip().splitlines()[-3:]
        counts[status] += 1
        print(f'{status:8} {name}', flush=True)
        for line in details[:5]:
            print(f'         {line}')
        if len(details) > 5:
            print(f'         ... {len(details) - 5} more')
    if options.update_golden and not counts['skipped'] and not counts['FAIL']:
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(json.dumps(golden, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    elif options.update_golden:
        print('golden fingerprints NOT updated: some checks were skipped or failed')
    summary = ', '.join(f'{count} {status}' for status, count in counts.items() if count)
    print(f'summary: {summary}')
    if counts['skipped']:
        print('WARNING: incomplete regression; inputs are missing (see docs/data.md).'
              + ('' if options.strict else ' Use --strict for acceptance.'))
    failed = counts['FAIL'] or (options.strict and counts['skipped'])
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
