"""Full offline regression: replay every maintained pipeline and compare outputs.

Each check runs offline against the data root and writes only into a temporary
directory. Pipeline outputs are compared file by file with the SHA-256
fingerprints in tests/golden/pipelines.json, after replacing the absolute repo
and data roots with placeholders. Research reproductions are compared byte for
byte with their tracked or frozen reference files, which are never written;
their hashes are checked again afterwards.

    python3 tools/regress.py                  # development: missing inputs are skipped and reported
    python3 tools/regress.py --strict         # acceptance: any skipped check fails the run
    python3 tools/regress.py --only main dungeon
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

from battle_analysis import paths  # noqa: E402
from tools.cache_integrity import default_archive, fingerprint  # noqa: E402

GOLDEN = ROOT/'tests'/'golden'/'pipelines.json'
CACHE_FINGERPRINT = {'jsonFiles': 410, 'sha256': '1621cb469bb3e26a4a79392ff34b055c7b2c88ccf8a8ae10188d021d7c462553'}

PIPELINES = {
    'main': [sys.executable, 'main.py', '--offline', '--output', '{out}/run'],
    'dungeon': [sys.executable, '-m', 'battle_analysis.dungeon', '--output', '{out}/run'],
    'dungeon_cohort': [sys.executable, '-m', 'battle_analysis.dungeon_cohort', '--output', '{out}/run'],
}
# Research reproductions: (command writing {out}/result.json, reference compared against).
RESEARCH = {
    'phase16_drain_fluids': ([sys.executable, '-m', 'research.phase16.drain_fluids.run', '--output', '{out}/result.json'],
                             'data/experiments/drain-fluids/candidates.json'),
    'phase19_experiment': ([sys.executable, '-m', 'research.phase19.experiment', '--output', '{out}/result.json'],
                           'research/phase19/experiment.json'),
    'phase19_guide_input': ([sys.executable, '-m', 'research.phase19.build_guide_input', '--output', '{out}/result.json'],
                            'research/phase19/guide-input.json'),
    'phase20_evidence': ([sys.executable, '-m', 'research.phase20.run_analysis', '--output', '{out}/result.json'],
                         'research/phase20/evidence.json'),
    'phase22_mitigation_probe': ([sys.executable, '-m', 'research.phase22.mitigation_probe', '--output', '{out}/result.json'],
                                 'research/phase22/mitigation-probe.json'),
    'phase22_issue_evidence': ([sys.executable, '-m', 'research.phase22.issue_evidence', '--output', '{out}/result.json'],
                               'research/phase22/issue-evidence.json'),
}


def read(path):
    return json.loads(Path(path).read_bytes())


def pull_dirs(manifest):
    rows = read(manifest)
    references = [row['raw'] for row in rows if 'raw' in row]
    references += [ref for row in rows for ref in row.get('pulls', {}).values()]
    return [paths.resolve(ref) for ref in references]


def legacy_dirs(prefix):
    return [paths.resolve(ref) for ref in paths.legacy_layout() if ref.startswith(prefix)]


def requirements(name):
    """Directories and files a check reads; a missing one skips the check."""
    golden = pull_dirs(paths.GOLDEN_SERPENT_COHORT)
    cohort = pull_dirs(paths.KINGS_REST_COHORT)
    needs = {
        'cache': [paths.resolve(entry['canonical']) for entry in read(paths.DATA_LAYOUT)['entries']],
        'main': golden,
        'dungeon': [*pull_dirs(paths.KINGS_REST_PILOT), *legacy_dirs('results/phase13/cache/plus'),
                    paths.derived_data('phase12-cold')],
        'dungeon_cohort': cohort,
        'phase16_drain_fluids': [*cohort, paths.derived_data('phase14-replay')],
        'phase19_experiment': [*cohort, paths.supplementary_cache()/'plus24-between-2140-2143'],
        'phase19_guide_input': [],
        'phase20_evidence': [*golden, *cohort, *legacy_dirs('results/phase12/cache/')],
        'phase22_mitigation_probe': [*golden, *cohort, *pull_dirs(paths.KINGS_REST_PILOT),
                                     *legacy_dirs('results/phase12/cache/')],
        'phase22_issue_evidence': [*cohort, *pull_dirs(paths.KINGS_REST_PILOT)],
    }[name]
    if name in RESEARCH:
        needs = [*needs, paths.resolve(RESEARCH[name][1])]
    return [path for path in needs if not path.exists()
            or (path.parent == paths.wcl_cache() and not path.name.startswith('rankings-')
                and not (path/'fights.json').is_file())]


def normalized(path):
    data = path.read_bytes()
    for root, token in ((paths.data_root(), b'<DATA>'), (paths.REPO_ROOT, b'<REPO>')):
        data = data.replace(str(root).encode(), token)
    return hashlib.sha256(data).hexdigest()


def tree(directory):
    return {path.relative_to(directory).as_posix(): normalized(path)
            for path in sorted(directory.rglob('*')) if path.is_file()}


def run(command, out):
    subprocess.run([part.format(out=out) for part in command], cwd=ROOT, check=True,
                   capture_output=True, text=True)


def compare(expected, actual):
    lines = []
    for name in sorted(expected.keys() | actual.keys()):
        if expected.get(name) != actual.get(name):
            state = 'missing' if name not in actual else 'unexpected' if name not in expected else 'changed'
            lines.append(f'{state}: {name}')
    return lines


def check_pipeline(name, golden, update):
    with TemporaryDirectory() as directory:
        run(PIPELINES[name], directory)
        actual = tree(Path(directory)/'run')
    if update:
        golden[name] = actual
        return 'updated', []
    return ('ok', []) if actual == golden.get(name) else ('FAIL', compare(golden.get(name, {}), actual))


def check_research(name):
    command, reference = RESEARCH[name]
    reference = paths.resolve(reference)
    expected = reference.read_bytes()
    with TemporaryDirectory() as directory:
        run(command, directory)
        result = (Path(directory)/'result.json').read_bytes()
    if reference.read_bytes() != expected:
        return 'FAIL', [f'reference was modified during the check: {paths.display(reference)}']
    return ('ok', []) if result == expected else ('FAIL', [f'differs from {paths.display(reference)}'])


def check_cache():
    result = fingerprint(default_archive())
    actual = {key: result[key] for key in CACHE_FINGERPRINT}
    return ('ok', []) if actual == CACHE_FINGERPRINT else ('FAIL', [f'{actual} != {CACHE_FINGERPRINT}'])


def main():
    checks = ['cache', *PIPELINES, *RESEARCH]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', nargs='+', choices=checks, help='run only these checks')
    parser.add_argument('--strict', action='store_true', help='fail when any check is skipped (acceptance mode)')
    parser.add_argument('--update-golden', action='store_true',
                        help='rewrite tests/golden/pipelines.json from the current pipeline outputs')
    options = parser.parse_args()
    golden = read(GOLDEN) if GOLDEN.is_file() else {}
    counts = {'ok': 0, 'updated': 0, 'skipped': 0, 'FAIL': 0}
    for name in options.only or checks:
        missing = requirements(name)
        if missing:
            status, details = 'skipped', [f'missing input: {paths.display(path)}' for path in missing]
        else:
            try:
                if name == 'cache':
                    status, details = check_cache()
                elif name in PIPELINES:
                    status, details = check_pipeline(name, golden, options.update_golden)
                else:
                    status, details = check_research(name)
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
