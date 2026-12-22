"""Remove explicitly approved, regenerable files from one research result directory."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
import subprocess

from battle_analysis.paths import REPO_ROOT, data_root, resolve


PROTECTED = re.compile(r"(^|[-_])(wcl|cache|raw|evidence|formal|holdout|validation|"
                       r"qualification|ablation|freeze|frozen|golden|priority|sensitivity)([-_]|$)", re.I)
RUN_FILES = {"raw.json": "SimC reports", "run.log": "SimC logs", "input.simc": "SimC inputs"}


def component(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", value):
        raise ValueError(f"Invalid path component: {value!r}")
    return value


def regular(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
        return info
    return None


def directory(path):
    return path.is_dir() and not path.is_symlink()


def complete_run(job, audit_versions):
    metrics = job / "metrics.json"
    inputs = job / "input.simc"
    if regular(metrics) is None or regular(inputs) is None:
        return False
    try:
        record = json.loads(metrics.read_bytes())
        identity = [record[key] for key in ("scenario", "strategy", "seed", "iterations")]
        return (
            job.name == "--".join(map(str, identity))
            and record.get("environment_audit_version") in audit_versions
            and re.fullmatch(r"[0-9a-f]{64}", record["binary_sha256"])
            and record["profile_sha256"] == sha256(inputs.read_bytes()).hexdigest()
            and all(key in record for key in ("dps", "settings", "warnings", "cpu_seconds", "wall_seconds"))
        )
    except (KeyError, TypeError, ValueError):
        return False


def plan(root, policy):
    candidates = []
    incomplete = Counter()

    def add(path, category):
        if (info := regular(path)) is not None:
            candidates.append((path, category, info))

    for name in policy["simc_batches"]:
        batch = root / component(name)
        if PROTECTED.search(name):
            raise ValueError(f"Protected batch: {name}")
        if not directory(batch):
            continue
        for job in sorted(batch.iterdir()):
            if not directory(job) or PROTECTED.search(job.name):
                continue
            if not complete_run(job, policy.get("metrics_audit_versions", [2])):
                if any((job / filename).exists() for filename in RUN_FILES):
                    incomplete[name] += 1
                continue
            for filename, category in RUN_FILES.items():
                add(job / filename, category)

    for entry in policy["build_artifacts"]:
        folder, filename = map(component, entry.split("/"))
        target = root / folder / filename
        if PROTECTED.search(folder) or PROTECTED.search(filename) or not folder.endswith("-build"):
            raise ValueError(f"Invalid build artifact: {entry}")
        if directory(target.parent) and (info := regular(target)) is not None:
            if target.suffix == ".o" or (not target.suffix and info.st_mode & stat.S_IXUSR):
                add(target, "Compiled artifacts")
            else:
                raise ValueError(f"Expected an object or executable: {entry}")

    # Only ignored outputs are eligible. Git excludes tracked paths by default.
    relative = {p.relative_to(REPO_ROOT).as_posix(): (p, category, info)
                for p, category, info in candidates}
    if not relative:
        return [], incomplete
    checked = subprocess.run(
        ["git", "check-ignore", "-z", "--stdin"], cwd=REPO_ROOT,
        input=b"".join(name.encode() + b"\0" for name in relative), capture_output=True,
    )
    if checked.returncode not in (0, 1):
        raise ValueError(checked.stderr.decode(errors="replace").strip())
    ignored = set(checked.stdout.decode().split("\0"))
    return [relative[name] for name in relative if name in ignored], incomplete


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", help="Directory name shared by research/ and results/")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true", help="List candidates without deleting (default)")
    modes.add_argument("--apply", action="store_true", help="Delete the listed classes of generated files")
    parser.add_argument("--verbose", action="store_true", help="Print each candidate")
    args = parser.parse_args()
    try:
        study = component(args.study)
        research = resolve("research") / study
        root = resolve("results") / study
        if not all(map(directory, (research.parent, research, root.parent, root))):
            raise ValueError("Expected local research and results directories with no symlinks")
        cache = data_root().resolve()
        if root.is_relative_to(cache) or cache.is_relative_to(root):
            raise ValueError("Results overlap the configured data root")
        manifest = research / "cleanup.json"
        if regular(manifest) is None:
            raise ValueError(f"Missing regular cleanup policy: {manifest}")
        policy = json.loads(manifest.read_bytes())
        files, incomplete = plan(root, policy)
        counts, allocated = Counter(), Counter()
        for path, category, info in files:
            if args.apply:
                parents = path.relative_to(root.parent).parts[:-1]
                if (not directory(root.parent)
                        or not all(directory(root.parent.joinpath(*parents[:n]))
                                   for n in range(1, len(parents) + 1))
                        or regular(path) != info):
                    raise ValueError(f"Changed while cleaning: {path}")
                path.unlink()
            counts[category] += 1
            allocated[category] += info.st_blocks * 512
            if args.verbose:
                print(path.relative_to(root))
        print(f"{'Applied' if args.apply else 'Dry-run'} {root}")
        for category in sorted(counts):
            print(f"{category}: {counts[category]:,} files, {allocated[category]:,} allocated bytes")
        print(f"Total: {sum(counts.values()):,} files, {sum(allocated.values()):,} allocated bytes")
        for name, count in sorted(incomplete.items()):
            print(f"Preserved {name}: {count:,} run directories without matching complete metrics and input")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Cleanup stopped: {error}\n")


if __name__ == "__main__":
    main()
