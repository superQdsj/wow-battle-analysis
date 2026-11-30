"""Full offline regression: replay every maintained pipeline and compare outputs.

Each check runs offline against the data root and compares its output with a
tracked reference. Pipeline outputs are compared file by file with the SHA-256
fingerprints in tests/golden/pipelines.json, after replacing the absolute repo
and data roots with placeholders. Research outputs are compared byte for byte
with their tracked files.

    python3 tools/regress.py                 # run every check
    python3 tools/regress.py --only main dungeon
    python3 tools/regress.py --update-golden # accept current pipeline outputs

Exit status is non-zero when any check fails. Checks whose raw caches are
missing are reported as skipped.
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

GOLDEN = ROOT/'tests'/'golden'/'pipelines.json'
CACHE_FINGERPRINT = {'jsonFiles': 410, 'sha256': '1621cb469bb3e26a4a79392ff34b055c7b2c88ccf8a8ae10188d021d7c462553'}

PIPELINES = {
    'main': [sys.executable, 'main.py', '--offline', '--output', '{out}'],
    'dungeon': [sys.executable, '-m', 'battle_analysis.dungeon', '--output', '{out}'],
    'dungeon_cohort': [sys.executable, '-m', 'battle_analysis.dungeon_cohort', '--output', '{out}'],
}
# Research reproductions: (command, produced file, tracked reference).
RESEARCH = {
    'phase16_drain_fluids': ([sys.executable, '-m', 'research.phase16.drain_fluids.run'],
                             None, 'data/experiments/drain-fluids/candidates.json'),
    'phase19_experiment': ([sys.executable, '-m', 'research.phase19.experiment', '--output', '{out}/x.json'],
                           'x.json', 'research/phase19/experiment.json'),
    'phase19_guide_input': ([sys.executable, '-m', 'research.phase19.build_guide_input', '--output', '{out}/x.json'],
                            'x.json', 'research/phase19/guide-input.json'),
    'phase20_evidence': ([sys.executable, '-m', 'research.phase20.run_analysis'],
                         None, 'research/phase20/evidence.json'),
}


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
        out = Path(directory)/'out'
        run(PIPELINES[name], out)
        actual = tree(out)
    if update:
        golden[name] = actual
        return 'updated', []
    return ('ok', []) if actual == golden.get(name) else ('FAIL', compare(golden.get(name, {}), actual))


def check_research(name):
    command, produced, reference = RESEARCH[name]
    reference = paths.resolve(reference)
    before = reference.read_bytes()
    with TemporaryDirectory() as directory:
        try:
            run(command, directory)
            result = (Path(directory)/produced if produced else reference).read_bytes()
        finally:
            if not produced:
                reference.write_bytes(before)  # never leave a tracked or frozen file modified
    return ('ok', []) if result == before else ('FAIL', [f'differs from {paths.display(reference)}'])


def check_cache():
    from tools.cache_integrity import default_archive, fingerprint
    result = fingerprint(default_archive())
    actual = {key: result[key] for key in CACHE_FINGERPRINT}
    return ('ok', []) if actual == CACHE_FINGERPRINT else ('FAIL', [f'{actual} != {CACHE_FINGERPRINT}'])


def available():
    return (paths.wcl_cache()/'1fPnAdcbGTBJk28C-11-2139-auto'/'fights.json').is_file()


def main():
    checks = ['cache', *PIPELINES, *RESEARCH]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', nargs='+', choices=checks, help='run only these checks')
    parser.add_argument('--update-golden', action='store_true',
                        help='rewrite tests/golden/pipelines.json from the current pipeline outputs')
    options = parser.parse_args()
    if not available():
        print(f'skipped: raw caches not found under {paths.wcl_cache()} (see docs/data.md)')
        return 0
    golden = json.loads(GOLDEN.read_bytes()) if GOLDEN.is_file() else {}
    failed = False
    for name in options.only or checks:
        try:
            if name == 'cache':
                status, details = check_cache()
            elif name in PIPELINES:
                status, details = check_pipeline(name, golden, options.update_golden)
            else:
                status, details = check_research(name)
        except subprocess.CalledProcessError as error:
            status, details = 'FAIL', (error.stderr or '').strip().splitlines()[-3:]
        failed |= status == 'FAIL'
        print(f'{status:8} {name}', flush=True)
        for line in details[:20]:
            print(f'         {line}')
    if options.update_golden:
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(json.dumps(golden, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
