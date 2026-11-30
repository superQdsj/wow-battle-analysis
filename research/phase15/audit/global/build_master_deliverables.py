"""Phase 15 Master Agent Aggregation, Conflict Resolution & Deduplicated Issue Register Builder.

Reads:
  - results/phase15/audit/global/global-audit.json
  - results/phase15/audit/global/computed-global-stats.json
  - results/phase15/audit/golden-serpent/*.json
  - results/phase15/audit/mchimba/*.json
  - results/phase15/audit/council/*.json
  - results/phase15/audit/dazar/*.json

Writes (all in results/phase15/audit/):
  - accuracy-audit.json
  - mechanic-coverage.json
  - tactical-audit.json
  - consistency-audit.json
  - data-gap-audit.json
  - issue-register.json
  - master-metrics.json (helper summary for audit-report.md)
"""
from collections import Counter, defaultdict
import json
from pathlib import Path

ROOT = Path('/Users/xialiqun/Desktop/wow-battle-analysis')
AUDIT = ROOT / 'results/phase15/audit'
BOSS_DIRS = [
    (2139, 'Golden Serpent (黄金巨蛇)', 'golden-serpent'),
    (2142, 'Mchimba the Embalmer (殓尸者姆沁巴)', 'mchimba'),
    (2140, 'The Council of Tribes (部落议会)', 'council'),
    (2143, 'King Dazar (达萨大王)', 'dazar'),
]

GUIDES = [
    'phase14/subtlety-rogue.md',
    'phase14/arms-warrior.md',
    'phase14/elemental-shaman.md',
    'phase14/blood-death-knight.md',
    'phase14/holy-paladin.md',
    'phase14/five-player-team.md',
]


def load_json(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path: Path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def main():
    g_audit = load_json(AUDIT / 'global/global-audit.json')
    g_stats = load_json(AUDIT / 'global/computed-global-stats.json')

    # 1. Merge accuracy-audit.json
    all_claims = []
    for c in g_audit['claims']:
        c_copy = dict(c)
        c_copy['sourceAgent'] = 'Master (Global)'
        all_claims.append(c_copy)

    agent_labels = {
        2139: 'Agent A (Golden Serpent)',
        2142: 'Agent B (Mchimba)',
        2140: 'Agent C (Council of Tribes)',
        2143: 'Agent D (King Dazar)',
    }
    for eid, _, bdir in BOSS_DIRS:
        for c in load_json(AUDIT / bdir / 'accuracy-audit.json'):
            c_copy = dict(c)
            c_copy['sourceAgent'] = agent_labels[eid]
            # Master Agent resolution note on Evasion (5277) cross-boss conflict
            if c_copy['claimId'] in ('GS-010', 'CT-013'):
                c_copy['masterResolutionNote'] = (
                    '主 Agent 跨 4 Boss 独立复核（隔离相同玩家/技能/其余 Buff）：闪避（5277）对 Gust/Barrel/Arc/Gilded/Quake/Drain 均为 0 招架/0 闪避（hitType=1），'
                    '但同时关联约 16%–30% 实测减伤（2139 Gust 降 30.4%，2140 Arc/Barrel/流血降 ~20%–35%，2143 Gilded/Quake 降 ~16%–19%）。'
                    '因此：1）skills.py 与 subtlety-rogue.md L25 称“仅时间重叠”与原始 unmitigatedAmount 矛盾（Agent A 成立）；'
                    '2）但闪避不能闪避/免疫 P3 冲锋或闪电，将其与暗影斗篷并列作硬吃保命牌仍具致命误导性（Agent C 成立）。'
                )
            all_claims.append(c_copy)

    # Check PASS vs NONE alignment
    anomalies = [
        (c['claimId'], c['status'], c['severity'])
        for c in all_claims
        if (c['status'] == 'PASS' and c['severity'] != 'NONE') or (c['status'] != 'PASS' and c['severity'] == 'NONE')
    ]

    write_json(AUDIT / 'accuracy-audit.json', all_claims)

    # 2. Merge mechanic-coverage.json
    merged_mechanics = {
        'versionContext': g_audit['sampleAudit'],
        'bosses': [],
        'summary': {},
    }
    total_mechs = 0
    total_must_fix = 0
    mech_by_boss_summary = {}
    spec_checklist_summary = defaultdict(Counter)

    for eid, bname, bdir in BOSS_DIRS:
        mc = load_json(AUDIT / bdir / 'mechanic-coverage.json')
        mechs = mc['mechanics']
        total_mechs += len(mechs)
        mf = sum(1 for m in mechs if m.get('mustFixBeforeRelease'))
        total_must_fix += mf
        guide_cov_counts = defaultdict(Counter)
        for m in mechs:
            for gkey, gval in m.get('guideCoverage', {}).items():
                st = gval.get('status') if isinstance(gval, dict) else gval
                guide_cov_counts[gkey][st] += 1
        mech_by_boss_summary[str(eid)] = {
            'bossName': bname,
            'totalMechanics': len(mechs),
            'mustFixBeforeRelease': mf,
            'guideCoverageCounts': {k: dict(v) for k, v in guide_cov_counts.items()},
        }
        # Summarize specChecklists
        sc = mc.get('specChecklists', {})
        for sp_key, sp_val in sc.items():
            # normalize spec key
            sp_norm = sp_key
            items = sp_val if isinstance(sp_val, list) else (sp_val.get('items', []) if isinstance(sp_val, dict) else [])
            if isinstance(sp_val, dict) and not items:
                # Could be dict of skill -> {status: ...}
                for subk, subv in sp_val.items():
                    if isinstance(subv, dict) and 'status' in subv:
                        spec_checklist_summary[sp_norm][subv['status']] += 1
                    elif isinstance(subv, str) and subv in ('COMPLETE', 'PARTIAL', 'MISSING', 'UNKNOWN', 'N/A'):
                        spec_checklist_summary[sp_norm][subv] += 1
            else:
                for it in items:
                    if isinstance(it, dict) and 'status' in it:
                        spec_checklist_summary[sp_norm][it['status']] += 1

        merged_mechanics['bosses'].append({
            'encounterId': eid,
            'bossName': bname,
            'sourceAgent': agent_labels[eid],
            'mechanics': mechs,
            'specChecklists': sc,
        })

    merged_mechanics['summary'] = {
        'totalMechanicsAcross4Bosses': total_mechs,
        'totalMustFixBeforeRelease': total_must_fix,
        'byBoss': mech_by_boss_summary,
        'specChecklistStatusCountsRaw': {k: dict(v) for k, v in spec_checklist_summary.items()},
    }
    write_json(AUDIT / 'mechanic-coverage.json', merged_mechanics)

    # 3. Merge tactical-audit.json (plus 2 global tactical items: CDR talent assumptions & cross-boss transitions)
    all_tactical = [
        {
            'tacticalId': 'GL-TAC-001',
            'guideFile': 'phase14/holy-paladin.md, phase14/elemental-shaman.md, phase14/blood-death-knight.md',
            'lines': 'holy-paladin.md L6, elemental-shaman.md L6, blood-death-knight.md L8/L47',
            'encounterId': 0,
            'specs': ['Holy', 'Elemental', 'Blood'],
            'originalAdvice': '以跨场实测施法间隔中位数/最短值制定固定冷却排班：复仇之怒按 ~90–95s 循环（替代名义 120s）、星界转移按 ~91s 排 R1→R4、吸血鬼之血按 29.5s 固定节奏轮换。',
            'factualBasis': '复仇之怒 5 队最短 90.2–93.2s（但 team-04/05 队内中位 102.7s/102.1s），星界转移最短 91.0s（依赖 Planes Traveler），吸血鬼之血队间中位从 27.2s（team-02）到 42.8s（team-04）剧烈分化。',
            'applicabilityConditions': '90s 翅膀与 90s 星界必须点出对应 30s 减 CD 天赋；吸血鬼之血依赖赤红渴望符能消耗速率，绝非固定 29.5s CD。',
            'skillAvailability': '未点出对应天赋或符能节奏慢的队伍无法在 90–95s / 29.5s 内转好技能。',
            'cooldownAndChargeLimits': '基线冷却分别为 120s（翅膀/星界）与 90s（吸血鬼，赤红渴望动态缩减）。',
            'crossMechanicConflicts': '未标注天赋前提和动态 CDR 波动会导致整场排班在 R4/R5 后雪崩错位。',
            'crossSpecConflicts': '若奶骑按 120s 翅膀排班，团队 2/5/8 轴完全失效，连带影响全队 DPS 个人大牌交点。',
            'failureFallbacks': '攻略未提供“未点减 CD 天赋（120s 基线）”的替代排班。',
            'verdict': 'CONDITIONAL',
            'severity': 'P1',
            'issueCategories': ['KNOWLEDGE_GAP', 'TACTICAL_CONFLICT', 'STATISTICS_ERROR'],
            'mustFixBeforeRelease': True,
            'suggestedFix': '显式声明 90s 翅膀/星界的天赋硬前提并提供 120s 基线备选方案；将血 DK 吸血鬼改写为动态符能节奏（队间 27–43s）而非固定 29.5s 轮换。',
            'sourceAgent': 'Master (Global)',
        },
        {
            'tacticalId': 'GL-TAC-002',
            'guideFile': 'phase14/five-player-team.md',
            'lines': 'L14',
            'encounterId': 0,
            'specs': ['All'],
            'originalAdvice': '援引第十三阶段“113–140s / 130s，消耗 1–3 个长冷却技能”提醒队长开 Boss 前 3 秒口头确认翅膀/光掌/斗篷/AMZ 就绪状态。',
            'factualBasis': '本批 5 队实际转场间隔为 2139→2142 (465.6–498.0s)、2142→2140 (109.5–130.2s)、2140→2143 (125.7–131.6s)；但 140s/1 技能来自 +22 恢复德样本，本批仅 team-01 有转场施法缓存（耗 3 个：星界/翅膀/牺牲、斗篷/星界/翅膀）。',
            'applicabilityConditions': '2142→2140 与 2140→2143 间隔仅 ~110–131s，长冷却（120–180s）确实存在跨 Boss 占用风险。',
            'skillAvailability': '确认开战前就绪状态本身合理，但引用的统计口径混杂了 +22 恢复德样本。',
            'cooldownAndChargeLimits': '120–180s 长冷却（光掌/集结/AMZ/冰封/土元素/斗篷）在 110–131s 转场内若小怪末波使用将无法在开战前转好。',
            'crossMechanicConflicts': '小怪末波交大牌会直接影响议会 P1 与达萨 R1 开场。',
            'crossSpecConflicts': '无。',
            'failureFallbacks': '缺少小怪末波停交长冷却的时间红线（如 Boss 前 90–120s 停交 2m/3m 牌）。',
            'verdict': 'PARTIAL',
            'severity': 'P2',
            'issueCategories': ['STATISTICS_ERROR', 'DATA_LIMITATION'],
            'mustFixBeforeRelease': False,
            'suggestedFix': '替换为本批 5 队实测转场时长（109.5–130.2s / 125.7–131.6s），明确说明仅 team-01 有转场施法缓存并剔除 +22 恢复德数据。',
            'sourceAgent': 'Master (Global)',
        },
    ]
    for eid, _, bdir in BOSS_DIRS:
        for t in load_json(AUDIT / bdir / 'tactical-audit.json'):
            tc = dict(t)
            tc['sourceAgent'] = agent_labels[eid]
            all_tactical.append(tc)
    write_json(AUDIT / 'tactical-audit.json', all_tactical)

    # 4. Merge consistency-audit.json (plus global cross-guide conflicts)
    all_conflicts = [
        {
            'conflictId': 'GL-CON-001',
            'encounterId': 0,
            'claimIds': ['GL-001', 'GS-019', 'MC-020'],
            'guidesAndLines': [
                'phase14/five-player-team.md L5',
                'phase14/arms-warrior.md L3, L38, L55',
                'phase14/subtlety-rogue.md L3',
                'phase14/elemental-shaman.md L3',
                'phase14/blood-death-knight.md L3',
                'phase14/holy-paladin.md L3',
                'phase14/role-comparison.md L3',
            ],
            'conflictDescription': '仅 five-player-team.md L5 披露武器战 Ysemeow@白银之手在 team-01 与 team-03 重复出现，其余 5 份个人攻略（含武器战自身攻略）及 role-comparison.md 均隐含 5 名独立玩家，导致武器战个人习惯（如黄金巨蛇 R7 集结呐喊 2/3 来自 Ysemeow、姆沁巴 15/16 次拳击来自 Ysemeow）被高估为全员共识。',
            'rawDataEvidence': 'master-data.json: Ysemeow@白银之手 appears as Arms Warrior in both team-01 (1fPnAdcbGTBJk28C/11) and team-03 (jm7nPhK9VCx1y2tk/52).',
            'correctExplanation': '本批 5 场通关样本实际仅含 4 名独立武器战玩家，跨队统计必须注明 n=5 场 / 4 名独立武器战。',
            'impactScope': 'All 6 guides + role-comparison.md (especially arms-warrior.md)',
            'severity': 'P2',
            'unifiedStandard': '全部 6 份攻略及横向对比报告统一在样本说明中注明“5 场样本含 4 名独立武器战（Ysemeow 出现于 team-01/03）”。',
            'sourceAgent': 'Master (Global)',
        },
        {
            'conflictId': 'GL-CON-002',
            'encounterId': 0,
            'claimIds': ['GL-007'],
            'guidesAndLines': [
                'phase14/elemental-shaman.md L7',
                'phase14/arms-warrior.md L7',
                'phase14/role-comparison.md L15-L17',
            ],
            'conflictDescription': 'elemental-shaman.md L7 宣称“元素萨满触发了全队最多的 57 次跨机制名义冷却冲突预警”，直接与同批 cohort-summary.json 中神圣圣骑士的 217 次（46+13+121+37）矛盾，且未说明武器战与血 DK 为 0 是因未纳入冷却监控表。',
            'rawDataEvidence': 'results/phase14/analysis/cohort-summary.json: nominalReuseRisks Holy=217, Elemental=57, Subtlety=31, Arms=0 (unmonitored), Blood=0 (unmonitored).',
            'correctExplanation': '全队最多的是神圣圣骑士（217 次）；元素萨 57 次仅是已纳入监控的两名 DPS 中最多（高于敏锐贼 31 次）。',
            'impactScope': 'phase14/elemental-shaman.md, phase14/role-comparison.md',
            'severity': 'P1',
            'unifiedStandard': '统一口径为：已配置监控的三专精预警数为神圣骑 217 次、元素萨 57 次、敏锐贼 31 次；武器战与血 DK 未配置监控。',
            'sourceAgent': 'Master (Global)',
        },
        {
            'conflictId': 'GL-CON-003',
            'encounterId': 0,
            'claimIds': ['GL-015'],
            'guidesAndLines': [
                'phase14/five-player-team.md L14',
                'phase14/role-comparison.md L61',
            ],
            'conflictDescription': 'role-comparison.md L61 声称总则“仅沿用第十三阶段单队全本转场观察”，但 five-player-team.md L14 的“113–140s、1–3 个技能”实际混入了第十三阶段 +22 恢复德样本（140.35s、1 个铁木树皮）与本批 team-01（113.37s、3 个技能）。',
            'rawDataEvidence': 'results/phase13/analysis/plus22-between-2142-2140.json (140.35s, 1 cast: Ironbark 102342) vs plus24-between-2142-2140.json (113.37s, 3 casts).',
            'correctExplanation': '5 队 +24 实际转场时长可直接从 fights.json 计算（109.5–130.2s 与 125.7–131.6s），但仅 team-01 有转场施法数据；不应混入 +22 恢复德数据。',
            'impactScope': 'phase14/five-player-team.md, phase14/role-comparison.md',
            'severity': 'P2',
            'unifiedStandard': '剔除 +22 恢复德数据，分别报告本批 5 队实测转场时长与 team-01 单队转场施法消耗。',
            'sourceAgent': 'Master (Global)',
        },
    ]
    for eid, _, bdir in BOSS_DIRS:
        for c in load_json(AUDIT / bdir / 'consistency-audit.json'):
            cc = dict(c)
            cc['sourceAgent'] = agent_labels[eid]
            all_conflicts.append(cc)
    write_json(AUDIT / 'consistency-audit.json', all_conflicts)

    # 5. Merge data-gap-audit.json (with dedicated Section 10.3 Tank Data Special Audit block)
    all_gaps = []
    for g in g_audit['globalDataGaps']:
        gc = dict(g)
        gc['sourceAgent'] = 'Master (Global)'
        all_gaps.append(gc)
    for eid, _, bdir in BOSS_DIRS:
        for g in load_json(AUDIT / bdir / 'data-gap-audit.json'):
            gc = dict(g)
            gc['sourceAgent'] = agent_labels[eid]
            all_gaps.append(gc)

    gap_cat_counts = Counter()
    for g in all_gaps:
        for cat in g.get('categories', []):
            gap_cat_counts[cat] += 1

    data_gap_doc = {
        'summary': {
            'totalGaps': len(all_gaps),
            'byCategoryMultiLabel': dict(gap_cat_counts),
            'bySeverity': dict(Counter(g['severity'] for g in all_gaps)),
            'engineChangeNeededCount': sum(1 for g in all_gaps if g.get('engineChangeNeeded')),
            'additionalApiNeededCount': sum(1 for g in all_gaps if g.get('additionalApiNeeded')),
            'affectsReleaseCount': sum(1 for g in all_gaps if g.get('affectsRelease')),
        },
        'tankDataSpecialAudit': {
            'scope': 'Section 10.3 Blood Death Knight Structural Data Audit across all 20 Boss fights',
            'meleeDamageShareVerified': {
                'meleeHits': g_stats['melee_summary']['Blood']['melee_hits'],
                'meleeRawM': g_stats['melee_summary']['Blood']['melee_raw_M'],
                'meleeActualM': g_stats['melee_summary']['Blood']['melee_amount_M'],
                'meleeAbsorbedM': g_stats['melee_summary']['Blood']['melee_absorbed_M'],
                'meleeParried': g_stats['melee_summary']['Blood']['melee_parried'],
                'nonMeleeRawM': g_stats['melee_summary']['Blood']['nonmelee_raw_M'],
                'totalRawM': g_stats['melee_summary']['Blood']['total_raw_M'],
                'meleePctOfRaw': g_stats['melee_summary']['Blood']['melee_pct_of_raw'],
                'verdict': 'CONFIRMED (54.82% vs claimed 54.8%; Mchimba reaches 85.29%, Council 58.08%, Golden Serpent 53.5%, Dazar 40.05%).',
            },
            'omittedSurvivalWindowsFromExcludingMelee': (
                'CONFIRMED CRITICAL: In team-02 Council (2140), Blood DK survived unparried Backhand R4 + Barrel Through R5 (2.57M) '
                'only to be dropped to 1 HP and proc Purgatory (114556/116888, 542k save) 0.511s later by a 2.09M Akaali MELEE auto-attack. '
                'Across all 84 tank-buster rounds, 83/84 (98.8%) had melee hits within ±3s (278 hits, 53.95M raw damage).'
            ),
            'bloodShieldDrainedByMelee': {
                'meleeAbsorbsCount': g_stats['bdk_blood_shield_absorbs']['melee']['count'],
                'meleeAbsorbsM': g_stats['bdk_blood_shield_absorbs']['melee']['M'],
                'nonMeleeAbsorbsCount': g_stats['bdk_blood_shield_absorbs']['non_melee']['count'],
                'nonMeleeAbsorbsM': g_stats['bdk_blood_shield_absorbs']['non_melee']['M'],
                'meleeSharePct': round(100.0 * g_stats['bdk_blood_shield_absorbs']['melee']['amount'] / (g_stats['bdk_blood_shield_absorbs']['melee']['amount'] + g_stats['bdk_blood_shield_absorbs']['non_melee']['amount']), 2),
                'within3sOfTankBusterM': 20.08,
                'verdict': '71.54% of Blood Shield absorption (231.15M) is consumed by melee auto-attacks, including 20.08M within ±3s of tank-busters.',
            },
            'drwAndDeathPactCooldownMonitoring': 'CONFIRMED OMITTED from allocation.json (DRW 53 casts only in SUPPORT buff 81256; Death Pact 8 casts only in heal + healing-absorb removedebuff 48743).',
            'existingRawResourceReconstruction': {
                'runicPower': 'EXISTING_RAW_DATA: classResources(type=6) present on 2,068/4,184 BDK damage-taken events and 9,026/9,026 (100%) BDK healing events.',
                'boneShieldStacks': 'EXISTING_RAW_DATA: 195181 has 785 removebuffstack + 690 applybuffstack + 1,670 refreshbuff events with exact stack counts.',
                'hpAndShieldSnapshots': 'EXISTING_RAW_DATA: hitPoints, maxHitPoints, absorb present on damage-taken and healing streams.',
            },
            'deathStrikeTimingReinterpretation': (
                'Current before/during/after effective healing rates suffer massive double-counting across overlapping windows '
                '(86/114 = 75.4% duplicated between Blade & Maul on Dazar; 95 duplicated between Tail & Gust on Golden Serpent) '
                'and ignore melee intake, Runic Power bank, and pre-hit Blood Shield generation.'
            ),
            'engineSufficiencyConclusion': (
                'INSUFFICIENT FOR COMPLETE TANK SURVIVAL GUIDE: Current engine only supports discrete boss-mechanic mitigation snapshots '
                'and cannot support a complete tank survival guide without integrating melee (abilityGameID=1), Blood Shield melee drain, '
                'existing Runic Power / Bone Shield stack streams, Purgatory/Death Pact debuffs, and deduplicated Death Strike accounting.'
            ),
        },
        'gaps': all_gaps,
    }
    write_json(AUDIT / 'data-gap-audit.json', data_gap_doc)

    # 6. Build DEDUPLICATED unified issue-register.json (Section 13.2 F)
    # Every root issue merges duplicates across bosses/guides while preserving ALL affected guides & Claim/Tactical/Conflict/Gap IDs.
    issues = [
        {
            'issueId': 'ISS-001',
            'title': '隐匿两起真实队友阵亡与一起血 DK 炼狱触发，且给出致死级错误建议（议会武器战“法反常规不用”+达萨盗贼佯攻下暴毙）',
            'categories': ['GUIDE_ERROR', 'ENGINE_DEFECT', 'TACTICAL_CONFLICT', 'CONTENT_OMISSION'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '5 场样本中存在 2 起真实阵亡与 1 起炼狱假死触发，6 份攻略全部隐匿：'
                '1）team-02 议会 159.47s 武器战无减伤被 Arc Lightning 满血秒杀（999,540/999,540，过量 36,473），同时 5 队武器战 P3 共 23 次开法反并成功反射 17 次 Arc Lightning（14–1,721ms 提前消耗且 0 伤），因引擎只看受击记录导致 arms-warrior.md L117 反写“法术反射：常规不用”；'
                '2）team-01 达萨 99.04s 敏锐贼先吃 Searing Gold（578k）+ Gilded R2 跌至 53% 血，即使开着佯攻（buffs 含 1966）仍被 Quaking Leap（609k，过量 31k）秒杀，且 analyzer.py covers() 因死前 1ms removebuff 丢弃了佯攻；'
                '3）team-02 议会 149.84s 血 DK 在未招架 Backhand R4 + Barrel R5（2.57M）后 0.511s 吃 2.09M 平砍触发炼狱（114556/116888，免死吸收 542k）。'
            ),
            'affectedGuides': [
                'phase14/arms-warrior.md', 'phase14/subtlety-rogue.md',
                'phase14/blood-death-knight.md', 'phase14/holy-paladin.md',
                'phase14/five-player-team.md',
            ],
            'relatedIds': ['GL-010', 'CT-017', 'CT-022', 'CT-037', 'CT-TAC-001', 'CT-TAC-004', 'CT-CON-007', 'CT-GAP-001', 'CT-GAP-002', 'KD-007', 'KD-CON-007', 'KD-GAP-001', 'GL-GAP-005'],
            'rawEvidence': [
                'kbFvg7yYjaTh3zAr/fight8/pull9/damage-taken-01.json#/data/reportData/report/events/data/215 (Arms 999,540 one-shot)',
                '1fPnAdcbGTBJk28C/fight11/pull11/damage-taken-01.json#/data/reportData/report/events/data/327 (Rogue 609,537 death with Feint)',
                'kbFvg7yYjaTh3zAr/fight8/pull9/healing-01.json#/data/reportData/report/events/data/1774 (BDK Shroud of Purgatory)',
            ],
            'suggestedFix': '删除武器战议会“法反常规不用”并改为 P3 Arc Lightning 核心反射技能；补充两起阵亡与炼狱反例，强调半血吃 Quaking Leap 仅靠佯攻不足以存活；修复 covers() 在死亡同毫秒区间边界与无受击反射检测。',
        },
        {
            'issueId': 'ISS-002',
            'title': '达萨大王 Gilded Destruction R6 被截断至 0.01–2.00s，却被谎称为“整套 16 秒 AoE”并误计入斗篷免疫证据',
            'categories': ['GUIDE_ERROR', 'STATISTICS_ERROR', 'TACTICAL_CONFLICT'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '完整 Gilded Destruction 为 15.0s（1 次初始击 + 15 跳 DoT = 16 击）。但慢队 R6（~256s）因 Boss 击杀被严重截断：'
                'team-01（258.68s 击杀）R6 仅持续 2.001s（每人 1–3 击，全队 2.77M）；team-04（256.18s 击杀）R6 仅持续 0.008s（全队 5 人均只吃 1 击，2.93M）！'
                'five-player-team.md L87 却称“多吃 R5 和 R6 两轮整套 16 秒 AoE”，subtlety-rogue.md 还把 team-04 R6 的 Boss 死亡截断（全队 1 击）算作斗篷 16→1 跳免疫与“R3+R6 排班”依据。'
            ),
            'affectedGuides': [
                'phase14/five-player-team.md', 'phase14/subtlety-rogue.md',
                'phase14/holy-paladin.md', 'phase14/arms-warrior.md',
                'phase14/elemental-shaman.md', 'phase14/blood-death-knight.md',
            ],
            'relatedIds': ['KD-002', 'KD-006', 'KD-010', 'KD-050', 'KD-TAC-001', 'KD-CON-002'],
            'rawEvidence': [
                '1fPnAdcbGTBJk28C/fight11/pull11/damage-taken-01.json (Gilded R6 span=2.001s, 13 hits)',
                'ZjgCNa2kAH7GLvrw/fight1/pull12/damage-taken-01.json (Gilded R6 span=0.008s, 5 hits across 5 players)',
            ],
            'suggestedFix': '明确标注样本中 R6 均因 Boss 死亡被截断至 0.01–2.0s（1–3 击），未经历完整 15s 伤害；剔除 team-04 R6 作为斗篷免疫样本；若战斗拖至 270s+ 才需按完整 R6 排大牌。',
        },
        {
            'issueId': 'ISS-003',
            'title': '引擎仅关联“有伤害命中的 Buff”导致严重盲区：漏掉姆沁巴 12/37 次 Drain Fluids 取消与议会 2 次隐遁/消失消冲锋',
            'categories': ['GUIDE_ERROR', 'ENGINE_DEFECT', 'TACTICAL_CONFLICT', 'CONTENT_OMISSION'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                'analyzer.py 仅在玩家有对应伤害事件时记录 Buff 覆盖，导致“使用技能直接取消后续跳伤或消掉整次机制”的事件全部隐身：'
                '1）姆沁巴 Drain Fluids 中，3/5 队敏锐贼交了暗影斗篷（team-01 R2、team-04 R4、team-05 R2）、4/5 队敏锐贼交了 5 次消失、3/3 暗夜武器战交了影遁、team-03 奶骑交了圣盾术共 12 次在首跳后直接打断引导，subtlety-rogue.md L44/L103 却反称“5 队均未在 Mchimba 依赖斗篷”；'
                '2）部落议会 P3 冲锋中，team-02 敏锐贼用消失（R8, 264.81s）、team-01 武器战用影遁（R7, 252.19s）直接取消整次冲锋（0 命中），全本攻略完全遗漏；'
                '3）议会武器战 17/23 次法反成功反射 Arc Lightning 同属此引擎盲区。'
            ),
            'affectedGuides': [
                'phase14/subtlety-rogue.md', 'phase14/arms-warrior.md',
                'phase14/holy-paladin.md', 'phase14/five-player-team.md',
            ],
            'relatedIds': ['MC-009', 'MC-014', 'MC-TAC-001', 'MC-GAP-001', 'CT-022', 'CT-052', 'CT-GAP-001'],
            'rawEvidence': [
                '1fPnAdcbGTBJk28C/fight11/pull5/casts-friendlies-01.json (Rogue Cloak 41.45s, Vanish 9.12s/205.60s)',
                'AF7PD3HBZJvGLxRY/fight6/pull5/casts-friendlies-01.json (Rogue Cloak 41.61s, Vanish 77.90s/224.40s)',
                'kbFvg7yYjaTh3zAr/fight8/pull9/casts-friendlies-01.json (Rogue Vanish 264.81s cancelling Barrel R8)',
                '1fPnAdcbGTBJk28C/fight11/pull9/casts-friendlies-01.json (Arms Shadowmeld 252.19s cancelling Barrel R7)',
            ],
            'suggestedFix': '重写姆沁巴盗贼/战士/奶骑 Drain 应对（把斗篷/消失/影遁/无敌打断引导列为高层核心技巧），补充议会 P3 消失/影遁消冲锋；引擎侧增加“机制窗内主动防御/脱战施法 + 后续 0 命中”关联逻辑。',
        },
        {
            'issueId': 'ISS-004',
            'title': '黄金巨蛇第 4 波小怪（251s）与第 8 轮 Gust（244s 结束）时间轴因果颠倒',
            'categories': ['GUIDE_ERROR', 'TACTICAL_CONFLICT'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                'Lucre’s Call（265923）严格按 65.0s 周期施放（起手 54/119/184/249s，完成 56/121/186/251s），而 R8 Serpentine Gust 在 239.0s 起手、244.0–244.1s 结束（4/5 队吃满 6 段，仅 team-01 242.53s 截断于 4/6 段）。'
                '第 4 波小怪在 R8 Gust 结束后 7 秒才刷出，物理上绝不可能叠增伤给 R8 Gust！但 subtlety-rogue.md L32、holy-paladin.md L37、five-player-team.md L35、role-comparison.md L30 均错误设定 255s 分水岭并称第 4 波小怪会使 R8 Gust 致命。'
            ),
            'affectedGuides': [
                'phase14/subtlety-rogue.md', 'phase14/holy-paladin.md',
                'phase14/five-player-team.md', 'phase14/role-comparison.md',
            ],
            'relatedIds': ['GS-012', 'GS-015', 'GS-049', 'GS-055', 'GS-060', 'GS-TAC-008', 'GS-CON-009'],
            'rawEvidence': [
                'jm7nPhK9VCx1y2tk/fight52/pull2/casts-enemies-01.json (Lucre #4 begincast 249.02s / cast 251.03s; Gust R8 hits 239.04–244.03s)',
                'ZjgCNa2kAH7GLvrw/fight1/pull2/casts-enemies-01.json (Lucre #4 begincast 249.12s; Gust R8 hits 239.08–244.10s)',
            ],
            'suggestedFix': '修正时间分水岭：>244.1s 吃满 R8 Gust 6 段；>251.0s 刷第 4 波小怪（威胁后续第 9 轮 Gust ~267s 而非已结束的 R8）。',
        },
        {
            'issueId': 'ISS-005',
            'title': '物理免疫技能“保护祝福（1022）”被误归因于黄金巨蛇纯魔法 Gust/Spit Gold，且达萨大王 4 次真实 BoP 全部遗漏',
            'categories': ['GUIDE_ERROR', 'KNOWLEDGE_GAP', 'TACTICAL_CONFLICT', 'CONTENT_OMISSION'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '保护祝福仅免疫物理伤害与物理流血，对魔法完全无效。'
                '1）黄金巨蛇中，arms-warrior.md L34/L41 与 holy-paladin.md L21/L28/L36 将 team-02 R1（6.42s，实际免疫卫兵物理 Heavy Slams 5 跳）和 team-04 R8（229.08s，Spit 3 跳全额吃伤且在 Gust 落地同毫秒消失）错写成魔法 Gust/Spit 的减伤手段，极易误导奶骑把保护浪费在纯魔法伤害上；'
                '2）达萨大王中，奶骑实际施放了 4 次保护祝福（3 次给武器战清矛流血/免疫 Quake，1 次 team-04 奶骑给自己免疫牺牲物理转伤），全部 6 份攻略零提及且 arms-warrior.md L107 反称战士不需要奶骑给保护。'
            ),
            'affectedGuides': [
                'phase14/arms-warrior.md', 'phase14/holy-paladin.md',
                'phase14/five-player-team.md',
            ],
            'relatedIds': ['GS-022', 'GS-026', 'GS-047', 'GS-TAC-004', 'GS-CON-008', 'KD-020', 'KD-045', 'KD-CON-005'],
            'rawEvidence': [
                'kbFvg7yYjaTh3zAr/fight8/pull2/damage-taken-01.json (BoP 6.42s immuned Heavy Slams physical, Spit Gold full damage)',
                'ZjgCNa2kAH7GLvrw/fight1/pull2/damage-taken-01.json (BoP 229.08s, Spit full damage, expired 239.09s)',
                '1fPnAdcbGTBJk28C/fight11/pull11/casts-friendlies-01.json & AF7PD3HBZJvGLxRY/fight6/pull12/casts-friendlies-01.json (4x BoP on Dazar)',
            ],
            'suggestedFix': '在黄金巨蛇中明确保护祝福仅用于开场同拉卫兵的物理 Heavy Slams（绝不用于纯魔法 Gust/Spit）；在达萨大王补充 4 次真实保护祝福用法（解矛流血、免疫 Quake、自保免疫牺牲物理转伤）。',
        },
        {
            'issueId': 'ISS-006',
            'title': '将 Explosive Acids（1312143）与 Drain Fluids（267618）混并：虚构血 DK 3 次被点 Drain 并虚高 Drain 单跳伤害至 1.10M',
            'categories': ['GUIDE_ERROR', 'ENGINE_DEFECT', 'STATISTICS_ERROR', 'CONTENT_OMISSION'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                'phase13/mechanics.json 将 1312143（Explosive Acids 落地酸液）强行并入 drain 机制。'
                '血 DK 实际被 Drain Fluids（267618）点名 0/37 次！blood-death-knight.md L20/53/55/113 宣称的“team-02 血 DK 偶发被点 3 轮 Drain，AMS 实吸 2.76M”实为吃了 4 轮（含 222.38s 未归窗第 4 轮 1,099,444 全吸）Explosive Acids（1312143），AMS 实际吸收 3.86M。'
                '同时该混并把 subtlety-rogue.md L39 与 five-player-team.md L44 的 Drain 单跳最高伤害虚高至 1.10M（真实 267618 最高单跳仅 878k），且全部 6 份攻略完全遗漏了 Explosive Acids 躲酸液机制。'
            ),
            'affectedGuides': [
                'phase14/blood-death-knight.md', 'phase14/subtlety-rogue.md',
                'phase14/five-player-team.md', 'phase14/arms-warrior.md',
                'phase14/elemental-shaman.md', 'phase14/holy-paladin.md',
            ],
            'relatedIds': ['MC-033', 'MC-004', 'MC-048', 'MC-CON-001', 'MC-TAC-002', 'MC-GAP-002'],
            'rawEvidence': [
                'kbFvg7yYjaTh3zAr/fight8/pull5/damage-taken-01.json (BDK 0 hits of 267618; 6 hits of 1312143 across 4 rounds including 222.38s 1,099,444)',
            ],
            'suggestedFix': '拆分 267618（Drain Fluids 点名引导，单跳最高 878k，不点坦克）与 1312143（Explosive Acids 酸液落点，最高 1.10M，所有成员需躲避或硬吃开魔法盾）。',
        },
        {
            'issueId': 'ISS-007',
            'title': '元素萨满“自然守护者（31616）”被误作裸吃单发重击的防猝死底线，且存在严重的跨机制窗口污染与重复统计',
            'categories': ['GUIDE_ERROR', 'STATISTICS_ERROR', 'TACTICAL_CONFLICT', 'ENGINE_DEFECT'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '自然守护者仅在玩家跌破 35% HP 且存活后自动回血，绝无法防止超过最大生命值的单发秒杀。'
                '达萨 Quaking Leap 单击最高打元素萨 1.09M（已超约 1.05M 满血上限，team-03 Q2 仅剩 7.7% HP），elemental-shaman.md L16/L88 却将其写为裸吃 Quake/Slam 的“防猝死底线”。'
                '此外，因 [-10s, +5s] 宽窗归因，达萨 Quake 真实触发仅 11 次（5.83M，非 12 次/6.35M，第 12 次由 7.82s 前 Gilded 触发）；议会总计仅 16 次实际触发（8.75M）却被重复计为 12+11=23 次；黄金巨蛇 23 次中有 4 次实为 Spit 触发；姆沁巴 6 次中有 2 次实为 8.7s 前 Burn 触发。'
            ),
            'affectedGuides': ['phase14/elemental-shaman.md', 'phase14/role-comparison.md'],
            'relatedIds': ['KD-024', 'KD-TAC-003', 'GS-031', 'MC-028', 'CT-028', 'KD-GAP-004'],
            'rawEvidence': [
                '1fPnAdcbGTBJk28C/fight11/pull11/healing-01.json (92.04s NG triggered 7.82s before Quake by Gilded)',
                'jm7nPhK9VCx1y2tk/fight52/pull11/damage-taken-01.json (Ele Shaman dropped to 7.7% HP by Quake)',
            ],
            'suggestedFix': '删除“自然守护者为裸吃单发重击提供防猝死底线”的危险表述，改为明确告知单发超血上限重击必须靠满血+神圣壁垒/土元素/星界吃住，自然守护者仅作受击存活后的自动抬血；修复所有 4 Boss 重复/错窗计数。',
        },
        {
            'issueId': 'ISS-008',
            'title': '关键排班轮次与机制时序多处致命写错：达萨 Maul+Blade 错写 R2/R4/R5、议会 4.2s 顺序写反、黄金巨蛇战士剑在人在 R3+R6（93s）不可执行',
            'categories': ['GUIDE_ERROR', 'TACTICAL_CONFLICT'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '多份攻略出现直接导致排班崩盘的轮次与时序硬伤：'
                '1）holy-paladin.md L92 将达萨 Maul+Blade 重叠错写成 R2/R4/R5（实际 Blade R2 在 68–71s，距 Maul R1 115s 相差 44–52s，正确为 Blade R3/R4/R5，与血 DK 攻略直接矛盾）；'
                '2）blood-death-knight.md L63/L114 与 five-player-team.md L60 将议会 P2 4.2s 间隔写反为“Backhand 后 4.2s 接 Barrel”，实测 4.2s 是 Barrel R1 → Backhand R1，真实易伤期 Backhand → Barrel 仅 9.10s（BH4 → Barrel R5，仍在 10s 易伤内）；'
                '3）five-player-team.md L30/L33 给武器战排黄金巨蛇 R3(81s)+R6(174s) 剑在人在（间隔仅 93s < 120s 冷却，完全不可执行且日志 0/5，实测为 R1+R5 4/5 队）；'
                '4）five-player-team.md L66 称“5/5 队全部用保护+圣盾单吃议会 P3 R6/R7”并建议“提前指定奶骑无敌单吃”，但仅 3/5 队在 R6/R7 用过该组合，且非点名奶骑开无敌无法替点名者吃冲锋。'
            ),
            'affectedGuides': [
                'phase14/holy-paladin.md', 'phase14/five-player-team.md',
                'phase14/blood-death-knight.md', 'phase14/arms-warrior.md',
            ],
            'relatedIds': ['KD-040', 'KD-CON-001', 'KD-TAC-004', 'CT-037', 'CT-052', 'CT-TAC-003', 'CT-TAC-004', 'GS-054', 'GS-TAC-009', 'GS-CON-002'],
            'rawEvidence': [
                'all 5 teams 2143 casts-enemies (Blade R2 ~70s vs Maul R1 ~115s; Maul overlaps Blade R3/R4/R5)',
                'all 5 teams 2140 casts-enemies (Barrel R1 -> 4.2s -> Backhand R1; Backhand R4 -> 9.10s -> Barrel R5)',
                'all 5 teams 2139 casts-friendlies (Arms Die by the Sword R1+R5 in 4/5 teams, 0/5 in R3+R6)',
            ],
            'suggestedFix': '逐一更正达萨为 Blade R3/R4/R5、议会为 Barrel R1→4.2s→Backhand R1 与 BH4→9.1s→Barrel R5、黄金巨蛇团队表为 R1+R5 剑在人在，并限定奶骑无敌单吃仅适用于奶骑本人被点名（或经验证的拦截机制）。',
        },
        {
            'issueId': 'ISS-009',
            'title': '四 Boss 共 14+ 项重要机制被系统性遗漏（全攻略缺失或关键职业缺失）',
            'categories': ['CONTENT_OMISSION', 'KNOWLEDGE_GAP'],
            'severity': 'P0',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '独立建立四 Boss 完整机制目录（共 42 项机制，36 项为发布前必须修复）后，发现大量高危机制被 6 份攻略整体遗漏：'
                '• 黄金巨蛇：卫兵正面锥形 Suppression Slam（270003，5/5 队 7 起手）、Spit Gold 初始溅射 1312104（曾双溅射打残 team-04 战士至 18.5% HP）、Molten Gold 放池规则、Gust 击退站位；'
                '• 姆沁巴：Command Constructs / Embalm（1312848 开场清怪前提）、Explosive Acids（1312143）、Burning Ground（267874，26 次施法、783k 单击）、Entomb 的 Struggle/Open Coffin 操作，且奶骑/血 DK/团队攻略均漏写 Burn Corruption（奶骑吃 11/37 次 9.20M！），反把重心放在“奶骑被关棺”（实测 0/15，仅点 DPS）；'
                '• 部落议会：Whirling Axes（50 次施法、8.22M 总伤）、Thundering Totem · Disruption（23 次读条打断/封法术）、Torrent Totem（1.63M，单击 943k 打奶骑）；'
                '• 达萨大王：Searing Gold 正面喷吐（57 击、29.41M 第 5 大伤害源，直接诱发 team-01 盗贼阵亡）、Impaling Spear（9 击、最高 2.11M）、Reban Hunting Leap 完整处理与 P1 80s 血量转阶段机制。'
            ),
            'affectedGuides': GUIDES,
            'relatedIds': ['GS-003', 'GS-057', 'MC-007', 'MC-050', 'CT-055', 'KD-007', 'KD-011', 'KD-020', 'KD-045'],
            'rawEvidence': ['results/phase15/audit/mechanic-coverage.json (42 mechanics across 4 bosses, 36 mustFixBeforeRelease)'],
            'suggestedFix': '对照独立机制目录补齐上述缺失机制的触发条件、躲避/站位/转火/打断操作及对应职业应对。',
        },
        {
            'issueId': 'ISS-010',
            'title': '敏锐盗贼“闪避（5277）”跨攻略矛盾与认知错误：0 闪避但全本实测 16%–30% 减伤（主 Agent 跨子代理裁决）',
            'categories': ['GUIDE_ERROR', 'ENGINE_DEFECT', 'KNOWLEDGE_GAP', 'TACTICAL_CONFLICT'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '主 Agent 独立隔离同玩家/同技能/同其余 Buff 后证实：闪避（5277）在全部 4 Boss 的非平砍技能（Gust/Barrel/Arc/Drain/Gilded/Quake）上均产生 0 次闪避（全部 hitType=1），'
                '但同时带来 16%–30% 实测减伤（2139 Gust 降 30.4%，2140 Arc/Barrel 降 ~20%–35%，2143 Gilded/Quake 降 ~16%–19%）。'
                '因此：1）skills.py 与 subtlety-rogue.md L25 称“闪避仅有时序重叠”被 raw/unmitigatedAmount 证伪；2）subtlety-rogue.md L68 把闪避与暗影斗篷并列作 P3 冲锋/闪电兜底牌仍具误导性（既不闪避冲锋也不能像斗篷一样免疫魔法）。'
            ),
            'affectedGuides': ['phase14/subtlety-rogue.md'],
            'relatedIds': ['GS-010', 'GS-TAC-005', 'GS-GAP-001', 'CT-013', 'CT-TAC-002'],
            'rawEvidence': [
                '1fPnAdcbGTBJk28C/fight11/pull2/damage-taken-01.json (Serpentine Gust with5277=0.3252 vs without5277=0.4671, -30.4%)',
                'all 5 teams 2140/2143 damage-taken (Barrel 3/3 hitType=1, Arc 2/2 hitType=1, Gilded -16.3%)',
            ],
            'suggestedFix': '更正技能库与攻略：明确闪避在当前样本版本对 Boss 技能不触发闪避免疫，但伴随约 20%–30% 减伤（具体触发天赋待补采 CombatantInfo 确认），可作常规辅助减伤但绝不可替代斗篷或佯攻。',
        },
        {
            'issueId': 'ISS-011',
            'title': '跨攻略严重统计单位混淆：“5 场累计个人总伤”与“单场全队总伤”混称“总伤”',
            'categories': ['GUIDE_ERROR', 'STATISTICS_ERROR'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '敏锐贼、神圣骑、五人队三份攻略中的伤害范围为“单场全队 5 人总伤”（如黄金巨蛇 Gust 55.8–62.0M、议会 Arc 26.8–34.9M），'
                '而武器战、元素萨、血 DK 三份攻略中的“总伤”（如血 DK Gust 73.51M、元素萨 66.98M、武器战 60.35M）实为“5 场累计个人总伤”却未标注“5 场累计”，导致读者看到单名坦克总伤高于全队总伤的荒谬矛盾！'
            ),
            'affectedGuides': GUIDES,
            'relatedIds': ['GS-020', 'GS-030', 'GS-041', 'GS-CON-001', 'MC-016', 'MC-026', 'CT-017', 'CT-035', 'KD-012', 'KD-022', 'KD-CON-008'],
            'rawEvidence': ['all 20 pulls damage-taken-*.json (verified per-fight team vs 5-fight cumulative personal totals)'],
            'suggestedFix': '全系列统一伤害口径：明确标注“单场全队总伤（区间）”与“单场个人场均/区间承伤”，若保留 5 场累计值必须显式写明“5 场累计个人承伤”。',
        },
        {
            'issueId': 'ISS-012',
            'title': '防御姿态（386208）与大墓地的意志（206967）的百分比减伤被引擎与攻略误标为“实吸（吸收护盾）”',
            'categories': ['GUIDE_ERROR', 'ENGINE_DEFECT', 'KNOWLEDGE_GAP'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '全本 88/88 笔防御姿态（386208）absorbed 事件严格等于 (amount+absorbed) 的 15.00%（Counter({0.15: 88})）；124 笔大墓地的意志（206967）最高精确为 35.00%（<35% HP 减伤）。'
                '二者均为 WoW Midnight 战斗日志以 SPELL_ABSORBED 记录的百分比减伤，并非消耗型护盾池！skills.py 错把 386208 放入 SPOTLIGHT_ABSORBS 标为“实吸”，导致武器战与血 DK 攻略错误表述，且 rawDamage=(amount+absorbed) 将其算回原始伤害造成口径失真。'
            ),
            'affectedGuides': ['phase14/arms-warrior.md', 'phase14/blood-death-knight.md', 'phase14/role-comparison.md'],
            'relatedIds': ['GL-004', 'GL-011', 'GL-GAP-003', 'GS-024', 'MC-018', 'MC-055', 'CT-020', 'KD-013', 'KD-027'],
            'rawEvidence': [
                '1fPnAdcbGTBJk28C/fight11/pull9/healing-01.json#/data/reportData/report/events/data/1053 (386208 = 134,446 / 896,310 = 0.1500)',
                'results/phase15/audit/global/computed-global-stats.json#special_absorbs',
            ],
            'suggestedFix': '在攻略与引擎中将 386208 与 206967 归类为“百分比减伤（日志以 absorbed 计量）”，严禁与鲜血护盾/AMS/壁垒等吸收盾混称“实吸”。',
        },
        {
            'issueId': 'ISS-013',
            'title': '核心职业数据与多攻略互相矛盾：议会 BoP 次数（4 vs 5）、集结呐喊轮次（team-05 R2 vs R8）、奶骑 Soulcoil 间隔、元素萨 57 预警“全队最多”',
            'categories': ['GUIDE_ERROR', 'STATISTICS_ERROR', 'TACTICAL_CONFLICT'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '多处直接数字与归属矛盾：'
                '1）elemental-shaman.md L7 宣称 57 次名义冷却预警为“全队最多”，实际神圣圣骑士为 217 次（近 4 倍）；'
                '2）holy-paladin.md L7 将 Soulcoil Barrier 实测间隔误写为“128.1–133.5s、每场稳定 2–3 次”，实际 133.5s 是中位数（最长 199.5s），20 场共 35 次（场均 1.75 次）；'
                '3）elemental-shaman.md L17 称议会 P3 冲锋“4 次保护祝福全给元素萨”，实际共 5 次（含 team-05 R6 给敏锐贼）；'
                '4）blood-death-knight.md L68 与 five-player-team.md L68 宣称 team-05 R8 同步开了 AMZ + 集结呐喊，实际 team-05 武器战在 P2 R2（100.1s）已交集结，P3 R8 并无集结；'
                '5）holy-paladin.md L48–49 称 4/5 队翅膀双覆姆沁巴 Slam R2+Drain R4，实际 team-05 在 Slam R2 后 6.8s 才开翅膀（仅 3/5 队），且 L53 排班自相矛盾导致 R4 无光掌/Soulcoil；'
                '6）黄金巨蛇 4 次血 DK AMZ 中有 2 次（team-04 R2、team-02 R8）与复仇之怒重叠，并非全交在无翅膀空窗；'
                '7）部落议会 P3 冲锋与闪电最小间隔实际为 0.40s（399ms），非 1.88–2.82s；team-02 Poison Nova（3.40M）仅命中血 DK（盗贼斗篷、奶骑驱散）。'
            ),
            'affectedGuides': GUIDES,
            'relatedIds': ['GL-007', 'GL-013', 'GL-CON-002', 'CT-029', 'CT-039', 'CT-CON-001', 'CT-CON-002', 'MC-040', 'MC-045', 'MC-CON-002', 'MC-CON-006', 'GS-043', 'GS-CON-005'],
            'rawEvidence': ['results/phase15/audit/global/computed-global-stats.json', 'results/phase15/audit/council/computed-stats.json', 'results/phase15/audit/mchimba/computed-stats.json'],
            'suggestedFix': '逐条按原始脚本核对值修正所有数字、轮次归属与跨攻略描述，消除全部 39 项跨文档冲突。',
        },
        {
            'issueId': 'ISS-014',
            'title': '达萨大王 4 vs 5 轮 Gilded 分水岭归因错误（实为 80s P1 转阶段跳机制）、血 DK 每轮预开 AMS 排班不可执行、矮人石像形态清 3/15 轮 Maul 被遗漏',
            'categories': ['GUIDE_ERROR', 'TACTICAL_CONFLICT', 'CONTENT_OMISSION', 'KNOWLEDGE_GAP'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '1）4 轮 vs 5 轮 Gilded 并非“240s 总时长分水岭”，而是 team-02/05 在 80s 前将 Boss 压入坐骑阶段直接跳过了 P1 第 2 轮 Gilded（80s）；'
                '2）5–6 轮队伍中 Gilded R2(80s) 与 R3(113–115s) 仅间隔 33–35s，低于血 DK AMS 最短实测冷却（40.5s），故“每轮预开 AMS”在未跳 P1 第 2 轮的队伍中不可执行；且预开 AMS 实为全额吸收 599k–879k 初始爆发防挂 DoT（护盾量不足仍会挂上 DoT），奶骑 4 次预开圣盾术亦触发 16→1；'
                '3）Blade Combo 仅持续 2.4s，攻略误读负 gapMs 写成“与 Maul 重叠 8.5s”；同时 3/15 轮 Maul 流血（team-03 R2、team-04 R1、team-05 R2）被矮人血 DK 石像形态（65116）在 0.47–0.93s 秒清，真实三重叠为 12/15 轮。'
            ),
            'affectedGuides': [
                'phase14/blood-death-knight.md', 'phase14/subtlety-rogue.md',
                'phase14/arms-warrior.md', 'phase14/elemental-shaman.md',
                'phase14/holy-paladin.md', 'phase14/five-player-team.md',
                'phase14/role-comparison.md',
            ],
            'relatedIds': ['KD-005', 'KD-011', 'KD-033', 'KD-035', 'KD-TAC-002', 'KD-TAC-005', 'KD-CON-003', 'KD-CON-006'],
            'rawEvidence': ['results/phase15/audit/dazar/computed-stats.json'],
            'suggestedFix': '将达萨分水岭修正为“80s P1 压血跳过第 2 轮 Gilded”与“255s+ 第 6 轮（末轮截断）”；修正 AMS 预开条件（盾量需吃满初始爆发 + R2→R3 33s 需二选一）；补充矮人石像形态秒清 Maul 技巧并更正 Blade 2.4s 时长。',
        },
        {
            'issueId': 'ISS-015',
            'title': '鲜血死亡骑士结构性数据与统计错误：平砍（54.82%）与平砍耗盾（71.54%）被排除、Blade 招架少算过半（54/100 错报 24/100）、灵打重复统计 86+95 笔',
            'categories': ['STATISTICS_ERROR', 'ENGINE_DEFECT', 'GUIDE_ERROR', 'DATA_LIMITATION'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '1）近战平砍占血 DK 总承伤 54.82%（573.48M，姆沁巴高达 85.29%）、消耗 71.54% 鲜血护盾（231.15M），且 83/84 次重击 ±3s 内伴随 278 次平砍（53.95M，直接导致 team-02 议会炼狱），引擎排除 abilityGameID=1 使血 DK 攻略缺乏完整生存支撑；'
                '2）Blade Combo 实际招架 54/100 斩（44 有刃舞、10 无刃舞），血 DK 攻略只数了整轮 0 伤的 6 轮（24/100）并把招架全归因于符文刃舞；'
                '3）[-10s, +5s] 恢复窗导致达萨 Blade 与 Maul 重复统计 86 笔相同灵打（75.4%）、黄金巨蛇 Tail 与 Gust 重复统计 95 笔，且有效治疗率受平砍/前置血盾影响不能单独证明“受击后灵打更优”；'
                '4）全本 8 次死亡契约附带治疗吸收负面 Debuff（48743）未提及；奶骑在黄金巨蛇/议会对血 DK 直接施放神圣壁垒（432459）均为 0 次（全为圣光锻造弹射 Buff 432496，所谓“11 次/14 次”是按跳伤链接虚增）。'
            ),
            'affectedGuides': ['phase14/blood-death-knight.md', 'phase14/holy-paladin.md', 'phase14/role-comparison.md'],
            'relatedIds': ['GL-009', 'GL-010', 'GL-GAP-001', 'GS-044', 'GS-CON-006', 'CT-035', 'CT-CON-004', 'KD-027', 'KD-032', 'KD-051', 'KD-052'],
            'rawEvidence': [
                'results/phase15/audit/global/computed-global-stats.json#melee_summary',
                'results/phase15/audit/dazar/computed-stats.json (54/100 Blade parries, 86 duplicate DS heals)',
                'results/phase15/audit/golden-serpent/computed-stats.json (0/24 direct Bulwark casts on BDK, 95 duplicate DS heals)',
            ],
            'suggestedFix': '将 abilityGameID=1 纳入坦克分析，修正 Blade 54/100 招架与灵打去重统计，补充死亡契约治疗吸收惩罚，区分奶骑主目标施放与圣光锻造弹射壁垒。',
        },
        {
            'issueId': 'ISS-016',
            'title': 'role-comparison.md 严重误判数据能力：4 类“不可见/缺失”数据实为原始缓存已有（EXISTING_RAW_DATA）',
            'categories': ['GUIDE_ERROR', 'ENGINE_DEFECT'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                'role-comparison.md 未核查原始 JSON 字段，将至少 4 类已完整存在于缓存的数据误判为“完全不可见/无法评估”：'
                '1）血 DK 符能（classResources type=6：damage-taken 2,068 笔、healing 9,026/9,026 笔 100%）与白骨之盾精确层数（195181 共 1,475 次叠层事件）；'
                '2）玩家 (x, y) 空间坐标（damage-taken 6,346 笔、healing 44,752/44,752 笔 100%，已成功证明元素萨议会未中闪电时距血 DK 中位 21.62 码 vs 命中时 7.09 码）；'
                '3）武器战防御姿态全程覆盖率（可直接由 buffs 386208 区间计算：黄金巨蛇 0%–1.85%、姆沁巴 0%–14.2%、议会 4.36%–11.93%、达萨 7.1%–12.3%）；'
                '4）光环掌握/法反/闪避对队友及自身的实际减伤验证（raw mitigated/unmitigatedAmount 即可直接量化，如姆沁巴光掌期间元素萨减伤率由 27.15% 升至 38.05%）。'
            ),
            'affectedGuides': ['phase14/role-comparison.md'],
            'relatedIds': ['GL-016', 'GL-017', 'GL-GAP-002', 'GS-062', 'MC-056', 'MC-057', 'CT-058', 'CT-059', 'KD-053', 'KD-055'],
            'rawEvidence': ['results/phase15/audit/global/computed-global-stats.json#bdk_resource_check', 'results/phase15/audit/global/computed-global-stats.json#spatial_check'],
            'suggestedFix': '重写 role-comparison.md 第四章数据缺失清单，准确区分 EXISTING_RAW_DATA（引擎未提取）与真正需补采 API 的项（Interrupts/Dispels/Debuffs/CombatantInfo）。',
        },
        {
            'issueId': 'ISS-017',
            'title': '动态/天赋依赖型冷却被直接当作固定排班周期，未注明天赋硬前提与波动范围',
            'categories': ['KNOWLEDGE_GAP', 'TACTICAL_CONFLICT', 'STATISTICS_ERROR'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '1）神圣骑复仇之怒 2/5/8（44→146→239s）与 1/4/7（16→109→211s）强依赖使 120s 基线降至 90s 的天赋（如 Call of the Righteous，实测持续 18.0s 而非 20s），且 team-04/05 队内中位 102s+；'
                '2）元素萨星界转移 91s（R1→R4）强依赖 Planes Traveler 天赋（基线 120s）；'
                '3）血 DK 吸血鬼之血队间中位从 27.2s（team-02）到 42.8s（team-04）分化，不能写死“按 29.5s 节奏轮换”。'
            ),
            'affectedGuides': ['phase14/holy-paladin.md', 'phase14/elemental-shaman.md', 'phase14/blood-death-knight.md', 'phase14/five-player-team.md'],
            'relatedIds': ['GL-006', 'GL-010', 'GL-012', 'GL-TAC-001', 'GS-033', 'GS-046', 'GS-TAC-001'],
            'rawEvidence': ['results/phase15/audit/global/computed-global-stats.json#cast_summary'],
            'suggestedFix': '为所有低于名义冷却的排班明示前置天赋与实测持续时间（如翅膀 18s），并给出未点该天赋时的备选轮次方案。',
        },
        {
            'issueId': 'ISS-018',
            'title': '真正需要补采 WCL API 的底层证据缺口（Interrupts / Dispels / Debuffs / CombatantInfo / Deaths）导致打断归属、驱散、天赋与免疫因果无法闭合',
            'categories': ['DATA_LIMITATION', 'ENGINE_DEFECT'],
            'severity': 'P1',
            'blocksRelease': True,
            'masterVerified': True,
            'description': (
                '当前仅采集 Casts/DamageTaken/Buffs/Healing 5 个流，缺失 WCL Interrupts、Dispels、Debuffs、CombatantInfo 与 Deaths：'
                '1）全本打断施法次数（风剪 54、心灵冰冻 52、拳击 46、脚踢 12）存在大量重叠抢断（如姆沁巴 95 次施法对应 81 次起手），无法证实“谁成功打断了哪一跳”或“主断位归属”，更无法凭 0 命中直接等价为 100% 打断（亦可能被群晕/击杀中断）；'
                '2）缺乏 Debuffs 流无法直接验证 Gilded Destruction/Desiccation/Shattered Defenses/Entomb 施加与移除；'
                '3）缺乏 CombatantInfo 无法验证各队是否点出 90s 翅膀、Planes Traveler、幽魂之狼减伤或闪避减伤天赋。'
            ),
            'affectedGuides': GUIDES + ['phase14/role-comparison.md'],
            'relatedIds': ['GL-GAP-006', 'MC-020', 'MC-025', 'CT-018', 'KD-018', 'KD-026'],
            'rawEvidence': ['battle_analysis/collector.py L30-36 (only 5 streams collected)'],
            'suggestedFix': '发布前对 5 份报告的 20 个 Boss pull 补采 Interrupts、Dispels、Debuffs 与开场 CombatantInfo（请求量极小），并在攻略中严禁将打断施法次数等同于成功打断次数。',
        },
        {
            'issueId': 'ISS-019',
            'title': '80ms vs 100ms 伤害分段与吸收匹配容差未统一，仍影响第十四阶段 4 个机制轮次与血盾实吸',
            'categories': ['ENGINE_DEFECT', 'STATISTICS_ERROR'],
            'severity': 'P2',
            'blocksRelease': False,
            'masterVerified': True,
            'description': (
                'phase13/run.py L59 对所有非基线机制硬编码 pulseToleranceMs=80、absorbMatchMs=80，mechanics.json 中 2142/2140/2143 亦保持 80ms（仅 2139 Gust 改为 100ms）。'
                '导致 4 个机制轮次脉冲分裂：team-04 达萨 Gilded R4（16 跳误拆成 17 段）、team-04 黄金巨蛇 Spit R7（5 段拆成 6 段）、team-04 议会 Arc R8（90ms 拆成 2 段）、team-02 达萨 Hunting Leap R5（5 段拆成 8 段）；同时黄金巨蛇 Tail Thrash 漏配 1 笔 82ms 鲜血护盾实吸（183,959，16.65M→16.84M）。'
            ),
            'affectedGuides': GUIDES,
            'relatedIds': ['GL-GAP-004', 'GS-GAP-004', 'CT-GAP-005', 'KD-GAP-006'],
            'rawEvidence': ['results/phase15/audit/global/computed-global-stats.json#tolerance_diffs_80_vs_100'],
            'suggestedFix': '将 phase13/run.py L59 与 mechanics.json 的 pulseToleranceMs/absorbMatchMs 统一校准至 100ms 并回归验证。',
        },
        {
            'issueId': 'ISS-020',
            'title': '重复玩家（Ysemeow@白银之手）未在 5 份职业攻略披露，且导致黄金巨蛇 R7 集结呐喊与姆沁巴拳击统计偏差',
            'categories': ['STATISTICS_ERROR', 'CONTENT_OMISSION', 'GUIDE_ERROR'],
            'severity': 'P2',
            'blocksRelease': False,
            'masterVerified': True,
            'description': (
                'Ysemeow@白银之手同时为 team-01 与 team-03 的武器战（占 2/5 样本）。'
                '黄金巨蛇 R7 集结呐喊 3/5 队中 2 队来自 Ysemeow（仅 2/4 独立战士），却被渲染为“全队公认固定交点”；姆沁巴武器战 16 次拳击中 15 次来自 Ysemeow（其余 3 名战士共仅 1 次）。'
            ),
            'affectedGuides': [
                'phase14/arms-warrior.md', 'phase14/subtlety-rogue.md',
                'phase14/elemental-shaman.md', 'phase14/blood-death-knight.md',
                'phase14/holy-paladin.md', 'phase14/five-player-team.md', 'phase14/role-comparison.md',
            ],
            'relatedIds': ['GL-001', 'GL-CON-001', 'GS-019', 'GS-CON-004', 'MC-020'],
            'rawEvidence': ['results/phase15/audit/global/preflight-metadata.json#duplicate_players'],
            'suggestedFix': '在所有 6 份攻略显式披露重复玩家，并将黄金巨蛇 R7 集结呐喊降级为“常见选项（3/5 场，2/4 独立战士）”而非全队公认固定安排。',
        },
        {
            'issueId': 'ISS-021',
            'title': '跨 Boss 转场冷却引用混入 +22 恢复德样本，且缺少 team-02 至 team-05 转场施法缓存',
            'categories': ['STATISTICS_ERROR', 'DATA_LIMITATION', 'GUIDE_ERROR'],
            'severity': 'P2',
            'blocksRelease': False,
            'masterVerified': True,
            'description': (
                'five-player-team.md L14 引用“113–140s、消耗 1–3 个长冷却”，其中 140.35s 与“1 个技能（铁木树皮 102342）”实际来自第十三阶段 +22 恢复德跑本而非本批 +24 神圣骑阵容。'
                '本批 5 队真实转场时长为 2142→2140 109.5–130.2s、2140→2143 125.7–131.6s，仅 team-01 有转场施法缓存。'
            ),
            'affectedGuides': ['phase14/five-player-team.md', 'phase14/role-comparison.md'],
            'relatedIds': ['GL-015', 'GL-CON-003', 'GL-TAC-002', 'GL-GAP-007'],
            'rawEvidence': ['results/phase13/analysis/plus22-between-2142-2140.json', 'results/phase15/audit/global/computed-global-stats.json#inter_boss_gaps'],
            'suggestedFix': '剔除 +22 恢复德数据，改报本批 5 队实测转场时长并标注施法数据仅覆盖 team-01；后续按需补采 team-02..05 共 12 个转场窗口。',
        },
        {
            'issueId': 'ISS-022',
            'title': '黄金巨蛇 Spit→Gust 间隔交替为 3.0s/6.0s（非恒定 3.0s）、姆沁巴 236.5s 分水岭不精确及末轮截断未标注',
            'categories': ['GUIDE_ERROR', 'STATISTICS_ERROR'],
            'severity': 'P2',
            'blocksRelease': False,
            'masterVerified': True,
            'description': (
                '1）黄金巨蛇 Spit Gold 结束距 Gust 首段并非恒定 3.0s：奇数轮为 2.97–3.03s（20/40），偶数轮为 5.98–6.03s（20/40）；Tail Thrash 为瞬发单体而非 3.5s 持续重叠；'
                '2）黄金巨蛇 team-05 敏锐贼实测 6.14s 预开斗篷免疫 Spit R1（hitType=10），不应被归类为“仅 R6 延迟斗篷流”；'
                '3）姆沁巴 Slam R4 出现在 229.93–237.19s（team-02 击杀于 R4 读条中途 235.67s，team-05 仅 7 轮 Drain 非 8 轮，team-03 Drain R8 在击杀前 635ms 截断），“236/236.4/236.5/237s”四份攻略口径不一且仅为 5 场样本观察值而非普适硬规律；'
                '4）部落议会“285–290s 多第 8 轮冲锋”同样受 P2 压血速度驱动而非固定总时长，且多份攻略漏写 Barrel R5（直接从 R1–R4 跳到 R6–R8）。'
            ),
            'affectedGuides': GUIDES,
            'relatedIds': ['GS-004', 'GS-008', 'GS-021', 'GS-046', 'GS-CON-011', 'MC-012', 'MC-044', 'MC-CON-004', 'CT-009', 'CT-CON-003'],
            'rawEvidence': [
                'results/phase15/audit/golden-serpent/computed-stats.json',
                'results/phase15/audit/mchimba/computed-stats.json',
                'results/phase15/audit/council/computed-stats.json',
            ],
            'suggestedFix': '更正 Spit→Gust 奇偶轮 3s/6s 节奏、team-05 预斗篷流派、议会 R5 编号，并将所有快慢队时间点统一标注为“当前 5 场样本观测区间（受阶段压血与时间轴漂移影响）”。',
        },
        {
            'issueId': 'ISS-023',
            'title': '0 施法技能过度推断与部分职业核心技巧/应急预案缺失',
            'categories': ['CONTENT_OMISSION', 'KNOWLEDGE_GAP'],
            'severity': 'P2',
            'blocksRelease': False,
            'masterVerified': True,
            'description': (
                '1）元素萨净化灵魂/清毒图腾/石壁图腾、奶骑责难（Rebuke 0 次）、盗贼肾击/偷袭（0 次）在 5 场中施法为 0，仅说明样本队伍未触发或未点出，绝不代表在开荒/漏断场景无价值；'
                '2）系统遗漏多项高层专属职业技巧：姆沁巴斗篷/消失/影遁/圣盾取消 Drain Fluids、议会 P3 消失/影遁消冲锋、达萨矮人石像形态清 Maul、奶骑自保 BoP 免疫牺牲物理转伤、武器战议会 P3 法反反射 Arc Lightning、血 DK 炼狱与死亡契约治疗吸收管理、奶骑 Cleanse（全本实测 3 次，议会 2 次/姆沁巴 1 次）。'
            ),
            'affectedGuides': GUIDES,
            'relatedIds': ['GS-058', 'MC-009', 'MC-046', 'CT-022', 'CT-052', 'KD-033', 'KD-045'],
            'rawEvidence': ['results/phase15/audit/global/computed-global-stats.json#cast_summary'],
            'suggestedFix': '补充上述经原始日志验证的职业专属高阶技巧，并对 0 施法应急技能显式标注“样本 0 次实测，基于机制资料作开荒备选”。',
        },
    ]

    write_json(AUDIT / 'issue-register.json', issues)

    # 7. Compute master metrics for audit-report.md
    by_guide_status = defaultdict(Counter)
    by_guide_sev = defaultdict(Counter)
    for c in all_claims:
        by_guide_status[c['guideFile']][c['status']] += 1
        by_guide_sev[c['guideFile']][c['severity']] += 1

    by_boss_status = defaultdict(Counter)
    by_boss_sev = defaultdict(Counter)
    for c in all_claims:
        by_boss_status[str(c['encounterId'])][c['status']] += 1
        by_boss_sev[str(c['encounterId'])][c['severity']] += 1

    metrics = {
        'totalClaims': len(all_claims),
        'claimsByStatus': dict(Counter(c['status'] for c in all_claims)),
        'claimsBySeverity': dict(Counter(c['severity'] for c in all_claims)),
        'statusSeverityAnomalies': anomalies,
        'byGuideStatus': {k: dict(v) for k, v in sorted(by_guide_status.items())},
        'byGuideSeverity': {k: dict(v) for k, v in sorted(by_guide_sev.items())},
        'byBossStatus': {k: dict(v) for k, v in sorted(by_boss_status.items())},
        'byBossSeverity': {k: dict(v) for k, v in sorted(by_boss_sev.items())},
        'totalMechanics': total_mechs,
        'totalMechanicsMustFix': total_must_fix,
        'totalTactical': len(all_tactical),
        'tacticalBySeverity': dict(Counter(t['severity'] for t in all_tactical)),
        'tacticalByVerdict': dict(Counter(t['verdict'] for t in all_tactical)),
        'totalConflicts': len(all_conflicts),
        'conflictsBySeverity': dict(Counter(c['severity'] for c in all_conflicts)),
        'totalDataGaps': len(all_gaps),
        'dataGapsBySeverity': dict(Counter(g['severity'] for g in all_gaps)),
        'dataGapsByCategory': dict(gap_cat_counts),
        'deduplicatedIssues': len(issues),
        'issuesBySeverity': dict(Counter(i['severity'] for i in issues)),
        'issuesBlockingRelease': sum(1 for i in issues if i['blocksRelease']),
    }
    write_json(AUDIT / 'global/master-metrics.json', metrics)
    print(json.dumps(metrics, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
