"""Reproduce all offline verification metrics for verification.md.

Reads:
- Cached WCL v2 CombatantInfo batches in data/experiments/kr-sub-rogue-talents/
- Cached Kings' Rest Golden Serpent (2139) and 2140/2142/2143 logs in data/wcl/

No network calls required once fetch_kr_talents.py has populated the cache.
"""
from collections import Counter
import glob
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "experiments" / "kr-sub-rogue-talents"
WCL_ROOT = ROOT / "data" / "wcl"


def get_ci(rep, pname):
    if not rep:
        return None
    actors = rep.get("masterData", {}).get("actors", [])
    tids = {a["id"] for a in actors if a.get("name") == pname and a.get("subType") == "Rogue"}
    if not tids:
        tids = {a["id"] for a in actors if a.get("subType") == "Rogue"}
    for ci in rep.get("events", {}).get("data", []):
        if ci.get("sourceID") in tids:
            return ci
    return None


def analyze_top100_talents():
    players = json.loads((DATA_DIR / "players-top100.json").read_text(encoding="utf-8"))
    extras = json.loads((DATA_DIR / "players-extra.json").read_text(encoding="utf-8"))
    sumdoc = json.loads((DATA_DIR / "summary-and-extras.json").read_text(encoding="utf-8"))

    char_id_map = {}
    for p in sorted(glob.glob(str(WCL_ROOT / "issue-18-party-timelines/rankings/page-*.json"))):
        if p.endswith(".request.json"):
            continue
        doc = json.loads(Path(p).read_text(encoding="utf-8"))
        for r in doc["data"]["worldData"]["encounter"]["fightRankings"]["rankings"]:
            code, fid = r["report"]["code"], r["report"]["fightID"]
            for pl in r.get("team", []):
                if pl.get("class") == "Rogue" and pl.get("spec") == "Subtlety":
                    char_id_map[(code, fid, pl["name"])] = pl.get("id")

    raw_recs = []
    for b_idx in range(10):
        doc = json.loads((DATA_DIR / f"batch-{b_idx + 1:02d}.json").read_text(encoding="utf-8"))
        rd = doc["data"]["reportData"]
        for i, pl in enumerate(players[b_idx * 10 : (b_idx + 1) * 10]):
            ci = get_ci(rd.get(f"r{i}"), pl["name"])
            if ci:
                raw_recs.append((pl, ci))
    for i, pl in enumerate(extras):
        ci = get_ci(sumdoc["data"]["reportData"].get(f"e{i}"), pl["name"])
        if ci:
            raw_recs.append((pl, ci))

    dedup = []
    seen = set()
    for pl, ci in raw_recs:
        cid = char_id_map.get((pl["reportCode"], pl["fightID"], pl["name"]))
        key = cid if cid else (pl["name"], pl["region"])
        if key in seen:
            continue
        seen.add(key)
        dedup.append((pl, ci, cid))

    n = len(dedup)
    n24 = sum(1 for pl, _, _ in dedup if pl["keystoneLevel"] >= 24)
    n23 = n - n24
    trickster = sum(1 for _, ci, _ in dedup if {95116, 95141} <= {t["nodeID"] for t in ci["talentTree"]})
    smoke = sum(1 for _, ci, _ in dedup if any(t["id"] == 117738 for t in ci["talentTree"]))
    mirrors = sum(1 for _, ci, _ in dedup if any(t["id"] == 120130 for t in ci["talentTree"]))
    n90692_a = sum(1 for _, ci, _ in dedup if any(t["id"] == 112580 for t in ci["talentTree"]))
    n90692_b = sum(1 for _, ci, _ in dedup if any(t["id"] == 117152 for t in ci["talentTree"]))

    print(f"=== Q1: Kings' Rest Top Subtlety Rogues (strictly deduplicated N={n}: +24={n24}, +23={n23}) ===")
    print(f"  Trickster hero tree: {trickster}/{n} ({trickster/n*100:.1f}%) | Deathstalker: {n-trickster}/{n}")
    print(f"  Trickster Smoke (117738) vs Mirrors (120130): {smoke}/{n} ({smoke/n*100:.1f}%) vs {mirrors}/{n} ({mirrors/n*100:.1f}%)")
    print(f"  Class choice node 90692: 112580={n90692_a}/{n} ({n90692_a/n*100:.1f}%) vs 117152={n90692_b}/{n} ({n90692_b/n*100:.1f}%)")


def get_energy(ev):
    for cr in ev.get("classResources", []):
        if cr.get("type") == 3:
            return cr.get("amount")
    return None


def analyze_local_mechanics():
    dirs = sorted(set(
        glob.glob(str(WCL_ROOT / "*-2139-*"))
        + glob.glob(str(WCL_ROOT / "research-v1/kings-rest-extra-2139/*-2139-*"))
        + glob.glob(str(WCL_ROOT / "issue-18-party-timelines/runs/*/*-2139-*"))
    ))
    evasion_drs, fade_drs = [], []
    feint_durs, fade_durs = [], []
    feint_2gaps, feint_3gaps, feint_gcds = [], [], []
    feint_en, vial_en = [], []

    for d in dirs:
        md_p, cf_p, dt_p = [os.path.join(d, x) for x in ("master-data.json", "casts-friendlies-01.json", "damage-taken-01.json")]
        bf_p, hl_p = os.path.join(d, "buffs-01.json"), os.path.join(d, "healing-01.json")
        if not (os.path.exists(md_p) and os.path.exists(cf_p) and os.path.exists(dt_p)):
            continue
        actors = json.loads(Path(md_p).read_text())["data"]["reportData"]["report"]["masterData"]["actors"]
        cf = json.loads(Path(cf_p).read_text())["data"]["reportData"]["report"]["events"]["data"]
        dt = json.loads(Path(dt_p).read_text())["data"]["reportData"]["report"]["events"]["data"]
        bf = json.loads(Path(bf_p).read_text())["data"]["reportData"]["report"]["events"]["data"] if os.path.exists(bf_p) else []
        hl = json.loads(Path(hl_p).read_text())["data"]["reportData"]["report"]["events"]["data"] if os.path.exists(hl_p) else []

        team_windows = []
        for e in cf:
            if e.get("type") != "cast":
                continue
            aid = e.get("abilityGameID")
            if aid in (31821, 374227):
                team_windows.append((e["timestamp"] - 500, e["timestamp"] + 9000))
            elif aid in (51052, 98008):
                team_windows.append((e["timestamp"] - 500, e["timestamp"] + 7000))

        for a in actors:
            if a.get("subType") != "Rogue":
                continue
            rid = a["id"]
            rcasts = [e for e in cf if e.get("sourceID") == rid and e.get("type") == "cast"]
            if not ({e.get("abilityGameID") for e in rcasts} & {185313, 185438, 280719, 319175}):
                continue

            base_r, eva_r, fade_r = [], [], []
            for e in dt:
                if e.get("targetID") != rid or e.get("abilityGameID") != 1311988 or not e.get("unmitigatedAmount"):
                    continue
                if any(lo <= e["timestamp"] <= hi for lo, hi in team_windows):
                    continue
                bset = set(str(e.get("buffs", "")).split("."))
                if "1966" not in bset or (bset & {"145629", "1245369", "325174", "31224", "374227", "6940", "102342", "31821", "65116", "1295147"}):
                    continue
                ratio = (e.get("amount", 0) + e.get("absorbed", 0)) / e["unmitigatedAmount"]
                has_eva, has_fade = "5277" in bset, "386237" in bset
                if not has_eva and not has_fade:
                    base_r.append(ratio)
                elif has_eva and not has_fade:
                    eva_r.append(ratio)
                elif not has_eva and has_fade:
                    fade_r.append(ratio)
            if base_r and eva_r:
                evasion_drs.append(round((1 - sorted(eva_r)[len(eva_r)//2] / sorted(base_r)[len(base_r)//2]) * 100, 1))
            if base_r and fade_r:
                fade_drs.append(round((1 - sorted(fade_r)[len(fade_r)//2] / sorted(base_r)[len(base_r)//2]) * 100, 1))

            feints = [e["timestamp"] for e in rcasts if e.get("abilityGameID") == 1966]
            for i in range(1, len(feints)):
                feint_2gaps.append((feints[i] - feints[i - 1]) / 1000.0)
            for i in range(2, len(feints)):
                feint_3gaps.append((feints[i] - feints[i - 2]) / 1000.0)
            for ft in feints:
                others = [abs(e["timestamp"] - ft) for e in rcasts if e.get("abilityGameID") not in (1966, 5277, 185313, 121471, 31224, 2983, 1856, 36554)]
                if others:
                    feint_gcds.append(min(others))

            if bf:
                for aid, out in ((1966, feint_durs), (386237, fade_durs)):
                    apps = [e["timestamp"] for e in bf if e.get("targetID") == rid and e.get("abilityGameID") == aid and e.get("type") == "applybuff"]
                    rems = [e["timestamp"] for e in bf if e.get("targetID") == rid and e.get("abilityGameID") == aid and e.get("type") == "removebuff"]
                    for ap in apps:
                        rn = [x for x in rems if x > ap]
                        if rn and rn[0] - ap < 15000:
                            out.append((rn[0] - ap) / 1000.0)

            if hl:
                snaps = []
                for e in dt:
                    if e.get("targetID") == rid and e.get("classResources"):
                        en = get_energy(e)
                        if en is not None:
                            snaps.append((e["timestamp"], en))
                for e in hl:
                    if e.get("classResources"):
                        owner = e.get("sourceID") if e.get("resourceActor", 1) == 1 else e.get("targetID")
                        if owner == rid:
                            en = get_energy(e)
                            if en is not None:
                                snaps.append((e["timestamp"], en))
                snaps.sort()
                for aid, out in ((1966, feint_en), (185311, vial_en)):
                    for e in rcasts:
                        if e.get("abilityGameID") != aid:
                            continue
                        t = e["timestamp"]
                        if any(c.get("abilityGameID") != aid and abs(c["timestamp"] - t) <= 250 for c in rcasts):
                            continue
                        bef = [s for s in snaps if 0 < t - s[0] <= 250]
                        aft = [s for s in snaps if 0 < s[0] - t <= 250]
                        if bef and aft and bef[-1][1] > aft[0][1]:
                            out.append(bef[-1][1] - aft[0][1])

    evasion_drs.sort()
    fade_drs.sort()
    feint_durs.sort()
    fade_durs.sort()
    feint_2gaps.sort()
    feint_3gaps.sort()
    feint_gcds.sort()
    print(f"\n=== Q2 & Q3: Local 59 Golden Serpent Pulls ===")
    print(f"  Clean Evasion Magic DR (n={len(evasion_drs)}): med={evasion_drs[len(evasion_drs)//2]}%, IQR={evasion_drs[len(evasion_drs)//4]}%-{evasion_drs[3*len(evasion_drs)//4]}%")
    print(f"  Clean Fade to Nothing DR (n={len(fade_drs)}): med={fade_drs[len(fade_drs)//2]}%")
    print(f"  Feint buff duration (n={len(feint_durs)}): med={feint_durs[len(feint_durs)//2]:.3f}s")
    print(f"  Fade to Nothing duration (n={len(fade_durs)}): med={fade_durs[len(fade_durs)//2]:.3f}s")
    print(f"  Feint shortest 5 2-cast gaps (s): {[round(x,2) for x in feint_2gaps[:5]]}")
    print(f"  Feint shortest 5 3-cast spans (s): {[round(x,2) for x in feint_3gaps[:5]]}")
    print(f"  Feint nearest GCD ability (ms): min={feint_gcds[0]}, p10={feint_gcds[len(feint_gcds)//10]}, p25={feint_gcds[len(feint_gcds)//4]}")
    print(f"  Feint clean energy drops (n={len(feint_en)}): min={min(feint_en)}, med={sorted(feint_en)[len(feint_en)//2]}, max={max(feint_en)}")
    print(f"  Crimson Vial clean energy drops (n={len(vial_en)}): {sorted(vial_en)}")


if __name__ == "__main__":
    analyze_top100_talents()
    analyze_local_mechanics()
