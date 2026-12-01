"""Render a source-linked guide brief from computed observations."""
from collections import Counter


def table(header, rows):
    def line(values):
        return '| ' + ' | '.join(str(value).replace('|', r'\|').replace('\n', ' ') for value in values) + ' |'

    return '\n'.join([line(header), line(['---']*len(header)), *(line(row) for row in rows)])


def ms_range(values):
    return f'{min(values)/1000:.3f}–{max(values)/1000:.3f}' if values else '—'


def guide_input(title, rule, statistics, anomalies, regression):
    samples = statistics['samples']
    rates = statistics['byRound']
    timing = statistics['timingByRole']
    lines = [
        f'# {title} · {rule["name"]} · +{statistics["selection"]["keyLevel"]} 攻略输入', '',
        '按轮写出可执行建议，并把实测事实、战术推断与操作建议分开。引用队号、轮次和原始证据；'
        '分母只涵盖有效样本与已观察伤害段。零伤害记录计入观察，缺段保留为未知。',
        '闪避为物理闪避技能；样本对魔法 AoE 观测到条件性减伤（约 20% 中位，天赋来源缺 CombatantInfo 未证实），'
        '不可当作无条件固定减伤或替代斗篷。光环掌握的证据来自骑士自身 Buff 和团队伤害窗口。'
        '饰品盾只统计指定技能的已匹配实吸，未知技能的实吸与技能分类分开记录。', '',
        f'机制施法 ID {rule["castSpellIds"]}，伤害 ID {rule["damageSpellIds"]}。'
        f'分段容差 {rule["pulseToleranceMs"]} ms，吸收匹配容差 {rule["absorbMatchMs"]} ms。', '',
        '## 样本及证据', '',
        '[原始缓存索引](sample-index.json) · [结构化统计](statistics.json) · [异常报告](anomalies.json) · [技能审核队列](skill-review.json)']
    if regression:
        lines[-1] += ' · [第九阶段回归](regression.json)'
    rows = []
    for sample in samples:
        party = sample['party'].values()
        healer = [actor['name'] for actor in party if actor['spec']=='Holy' and actor['subType']=='Paladin']
        rogue = [actor['name'] for actor in party if actor['spec']=='Subtlety' and actor['subType']=='Rogue']
        folder = f'team-{sample["team"]:02}'
        wcl = f'https://www.warcraftlogs.com/reports/{sample["code"]}?fight={sample["fight"]}'
        rows.append([sample['team'], sample['dayUTC'], ', '.join(healer), ', '.join(rogue),
                     f'[{sample["code"]}/{sample["fight"]}]({wcl})',
                     f'[矩阵]({folder}/matrix.md) · [证据]({folder}/evidence.json)'])
    lines += ['', table(['队', 'UTC 日期', '神圣骑士', '敏锐盗贼', 'WCL', '本地依据'], rows), '']

    clocks = statistics['roundClocks']
    clock_rows = []
    for rate in rates:
        number = rate['round']
        values = clocks[number]
        counts = Counter(row['pulseCount'] for row in values)
        columns = [ms_range([row[key] for row in values if row[key] is not None])
                   for key in ('castMs', 'firstMs', 'lastMs')]
        clock_rows.append([number, *columns, '，'.join(f'{count} 段 × {n} 场' for count, n in sorted(counts.items()))])
    lines += ['## 机制时钟', '', '秒数相对 Boss 开战，首末时刻取自实际伤害记录。', '',
              table(['轮', 'Boss 施法', '首笔', '末笔', '段数'], clock_rows), '']

    skills = list(rates[0]['skills'])
    rate_rows = []
    for rate in rates:
        coverage = rate['skills']
        values = [
            f'{coverage[skill]["uses"]}/{rate["denominator"]} · '
            f'{coverage[skill]["coveredPulses"]}/{coverage[skill]["observedPulsesInUseRounds"]}'
            if coverage[skill]['uses'] else f'0/{rate["denominator"]} · —'
            for skill in skills
        ]
        rate_rows.append([rate['round'], *values, f'{rate["noObservedDefense"]}/{rate["denominator"]}'])
    lines += ['## 敏锐盗贼使用与覆盖', '',
              '每格为使用场数／有效场数 · 确认覆盖段／使用时该玩家的已记录段。同轮可同时记录多种技能。', '',
              table(['轮', *skills, '无观察到的主动防御'], rate_rows), '']

    role_names = {'first':'首次记录', 'followUp':'补覆盖', 'uncertain':'待确认'}
    timing_rows = [[row['round'] or '合计', row['skill'], role_names[row['role']], row['count'],
                    row['minMs'], row['medianMs'], row['maxMs']] for row in timing if row['count']]
    lines += ['## 盗贼施法时点', '',
              '时间相对该玩家本轮首笔已记录的机制伤害，单位 ms。首次按每队、每轮、每技能取最早记录，'
              '补覆盖要求后续施法与 Buff 唯一关联，并有证据显示覆盖延伸到更晚的伤害段。'
              '首次可能晚于首笔伤害，也可能没有可配对的覆盖记录。'
              '逐次施法、覆盖段号和事件见 statistics.json 的 timing。', '',
              table(['轮', '技能', '类别', '次数', '最早', '中位数', '最晚'], timing_rows), '']

    healer_rows = []
    for sample in samples:
        flags = {row['round']:row['healer'].get('flags') if row['healer']['eligible'] else None
                 for row in sample['rounds']}
        labels = ['+'.join(flags[rate['round']]) or '常' if flags.get(rate['round']) is not None else '—'
                  for rate in rates]
        healer_rows.append([sample['team'], *labels])
    lines += ['## 神圣骑士技能安排', '',
              '翼＝复仇之怒，光＝光环掌握，盾＝已匹配的指定饰品吸收，常＝无上述三项记录。'
              '骑士施法时点以团队首笔伤害为零点。statistics.json 的 samples[].rounds[].healer.flags '
              '提供唯一配对的施法时点、Buff、实吸金额与段号。外部技能和治疗量见队伍矩阵与证据。', '',
              table(['队', *(f'第 {rate["round"]} 轮' for rate in rates)], healer_rows), '',
              '## 异常与证据边界', '']
    for row in anomalies:
        context = f'队 {row["team"]}' + (f' 第 {row["round"]} 轮' if 'round' in row else '')
        lines.append(f'- {context} · {row["description"]}')
    if not anomalies:
        lines.append('本次通过事件对账与引用校验，异常报告为空。')
    if regression:
        for sample in regression['changedRounds']:
            for change in sample['pulseCountChanges']:
                lines.append(f'- 队 {sample["team"]} 第 {change["round"]} 轮 · '
                             f'80 ms 口径为 {change["at80ms"]} 段，100 ms 口径为 {change["at100ms"]} 段。')
            for absorb in sample['rematchedAbsorbs']:
                lines.append(f'- 队 {sample["team"]} 第 {absorb["round"]} 轮第 {absorb["pulse"]} 段 · '
                             f'重新匹配一笔实吸，时间差 {absorb["distanceMs"]} ms，证据 `{absorb["absorbRef"]}`。')
    return '\n'.join(lines)+'\n'
