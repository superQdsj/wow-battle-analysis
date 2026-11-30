"""Unified WCL battle analysis."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from battle_analysis import paths
from battle_analysis.cohort import HEALER_SPECS
from battle_analysis.pipeline import process
from battle_analysis.skill_review import DEFAULT_REVIEWS


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('expected a positive integer')
    return number


def mechanic(value):
    return int(value) if value.isdecimal() else value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--encounter', type=positive, default=2139)
    parser.add_argument('--mechanic', type=mechanic, help='mechanic name, cast ID or damage ID')
    parser.add_argument('--samples', type=positive, default=10)
    parser.add_argument('--key-level', type=positive, default=24)
    parser.add_argument('--healer', choices=HEALER_SPECS, default='holy-paladin')
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--manifest', type=Path, help='JSON file listing reports and optional local raw paths')
    selection.add_argument('--discover', action='store_true', help='discover rosters from WCL rankings')
    parser.add_argument('--ranking-pages', type=positive, default=10, help='maximum WCL ranking pages to scan')
    parser.add_argument('--offline', action='store_true', help='read existing raw pages without contacting WCL')
    parser.add_argument('--cache', type=Path, default=paths.wcl_cache())
    parser.add_argument('--skill-reviews', type=Path, default=DEFAULT_REVIEWS)
    parser.add_argument('--output', type=Path, default=Path('results'), help='new or empty output directory')
    options = parser.parse_args()
    if options.offline and options.discover:
        parser.error('--offline requires an existing manifest or the default frozen cohort')

    output = options.output.resolve()
    try:
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise ValueError(f'Use a new or empty output directory: {output}')
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent) as staging:
            destination = Path(staging)/'results'
            destination.mkdir()
            process(options, destination)
            destination.rename(output)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f'Analysis failed: {error}\n')
    print(f'Results: {output}')


if __name__ == '__main__':
    main()
