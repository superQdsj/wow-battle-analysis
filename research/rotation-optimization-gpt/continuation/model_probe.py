"""Isolate individual SimC modeling branches for a diagnostic, never policy selection."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

from battle_analysis.paths import resolve, write_json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiment import OUTPUT, PROJECT, SIMC_COMMIT, compare, digest, execute
from protocol import FINAL

# These sanctioned diagnostics replace one SimC mode branch on both A/B arms.
# Stock validation always uses the unmodified pinned binary.
SWITCHES = (
    ("if ( !rogue->bugs )\n      {\n        h = rogue->apply_combat_rating_dr",
     'if ( !rogue->bugs || phase85_probe( "dance-dr" ) )\n      {\n        h = rogue->apply_combat_rating_dr'),
    ("if ( p->bugs )\n    {\n      energize_type = action_energize::ON_HIT;",
     'if ( p->bugs && !phase85_probe( "bite-energize" ) )\n    {\n      energize_type = action_energize::ON_HIT;'),
    ("!( p()->bugs && ab::data().id() == p()->talent.subtlety.goremaws_bite->id() )",
     '!( p()->bugs && !phase85_probe( "bite-energize" ) && ab::data().id() == p()->talent.subtlety.goremaws_bite->id() )'),
    ("if ( !p()->bugs && target != this->target )",
     'if ( ( !p()->bugs || phase85_probe( "clone-scale" ) ) && target != this->target )'),
    ("p()->bugs && p()->buffs.cloud_cover->check() ?",
     'p()->bugs && !phase85_probe( "fazed-duration" ) && p()->buffs.cloud_cover->check() ?'),
    ("trigger_ancient_arts( !p->bugs || trigger_ancient_arts )",
     'trigger_ancient_arts( !p->bugs || phase85_probe( "clone-arts" ) || trigger_ancient_arts )'),
)
PROBE = '''#include <cstdlib>
#include <string_view>
namespace {
bool phase85_probe(std::string_view name)
{
  const char* setting = std::getenv("WOW_PHASE85_SIMC_DIAGNOSTIC");
  return setting && name == setting;
}
}
'''
ENV_KEY = "WOW_PHASE85_SIMC_DIAGNOSTIC"


def timed_command(command, cwd, log):
    process = subprocess.run(["/usr/bin/time", "-p", *command], cwd=cwd,
                             capture_output=True, text=True, timeout=300)
    log.write_text(process.stdout + process.stderr)
    if process.returncode:
        raise RuntimeError(f"Probe build command failed. See {log}")


def compile_probe(build):
    commands = json.loads((build / "compile_commands.json").read_text())
    step = next(row for row in commands if row["file"].endswith("/engine/class_modules/sc_rogue.cpp"))
    source = Path(step["file"])
    root = source.parents[2]
    commit = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if commit != SIMC_COMMIT:
        raise ValueError(f"Unrecognized SimC source commit: {commit}")
    original = source.read_text()
    upstream = subprocess.check_output(["git", "-C", str(root), "show", f"{commit}:engine/class_modules/sc_rogue.cpp"], text=True)
    if original != upstream:
        raise ValueError("SimC rogue source differs from the pinned Git object")
    changed = PROBE + original
    for old, new in SWITCHES:
        if changed.count(old) != 1:
            raise ValueError(f"Diagnostic substitution is ambiguous: {old}")
        changed = changed.replace(old, new)
    dest = OUTPUT / "continuation-simc-probe-build"
    dest.mkdir(parents=True, exist_ok=True)
    modified = dest / "sc_rogue.cpp"
    compiled = dest / "sc_rogue.cpp.o"
    binary = dest / "simc-probe"
    if binary.is_file() and modified.is_file() and changed == modified.read_text():
        return binary
    modified.write_text(changed)
    command = shlex.split(step["command"])
    command[command.index("-o") + 1] = str(compiled)
    command[command.index(str(source))] = str(modified)
    timed_command(command, step["directory"], dest / "compile.log")

    link = shlex.split((build / "CMakeFiles/simc.dir/link.txt").read_text())
    link[link.index("-o") + 1] = str(binary)
    archive = next(i for i, word in enumerate(link) if word.endswith("/libengine.a"))
    # The replacement object satisfies the rogue symbols before the static archive.
    link.insert(archive, str(compiled))
    timed_command(link, build, dest / "link.log")
    return binary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simc-build", required=True, type=resolve)
    parser.add_argument("--jobs", default=6, type=int)
    args = parser.parse_args()
    probe = compile_probe(args.simc_build)
    stock = args.simc_build / "simc"
    arms = {
        "v2": (PROJECT / "apls/independent-v2.simc").read_text(),
        "community": (PROJECT / "apls/community.simc").read_text(),
    }
    keys = ("s144", "w289h")
    seeds = (3303181, 3303187, 3303191)
    os.environ.pop(ENV_KEY, None)
    stock_runs = execute(stock, "continuation-probe-stock", arms, keys, seeds, 800, args.jobs)
    parity = execute(probe, "continuation-probe-parity", arms, keys, seeds, 800, args.jobs)
    for a, b in zip(stock_runs, parity, strict=True):
        if a["dps"] != b["dps"] or a["actions"] != b["actions"]:
            raise RuntimeError("Probe binary differs from stock with all interventions inactive")
    results = {"stock_binary_sha256": digest(stock.read_bytes()), "probe_binary_sha256": digest(probe.read_bytes()),
               "parity_runs": len(parity), "modes": {}, "declared_scenes": list(FINAL)}
    for mode in ("stock", "dance-dr", "bite-energize", "clone-scale", "fazed-duration", "clone-arts"):
        if mode == "stock":
            runs = parity
        else:
            os.environ[ENV_KEY] = mode
            runs = execute(probe, f"continuation-probe-{mode}", arms, keys, seeds, 800, args.jobs)
        out = {}
        for key in keys:
            a = [row for row in runs if row["scenario"] == key and row["strategy"] == "v2"]
            b = [row for row in runs if row["scenario"] == key and row["strategy"] == "community"]
            out[key] = compare(a, b)
        results["modes"][mode] = out
        print(mode, {k: v["relative_pct"] for k, v in out.items()}, flush=True)
    os.environ.pop(ENV_KEY, None)
    write_json(OUTPUT / "continuation-model-probe.json", results)


if __name__ == "__main__":
    main()
