"""Render the cohort index and observed defensive-cast timing chart."""
from collections import defaultdict
from html import escape

from cohort import PHASE, ROOT, load


def write_index(data):
    rows=['# 黄金巨蛇 +24 · 样本索引','',
          '原始事件以 JSON Pointer 引用。每队 evidence.json 中的引用以该队 raw 目录为基准。','',
          '| 队 | 日期 UTC | 神圣骑士 | 敏锐盗贼 | WCL | 矩阵及原始事件 |',
          '| --- | --- | --- | --- | --- | --- |']
    for sample in data['samples']:
        names={member['spec']:member['name'] for member in sample['party'].values()}
        result=ROOT/sample['result']
        raw=ROOT/sample['raw']
        fight=sample['fight']
        buff_pages=' · '.join(f'[Buffs {i}]({page})' for i,page in enumerate(sorted(raw.glob('buffs-*.json')),1))
        rows.append(f"| {sample['team']} | {sample['dayUTC']} | {names['Holy']} | {names['Subtlety']} | "
                    f"[Fight {fight}](https://www.warcraftlogs.com/reports/{sample['code']}?fight={fight}&type=damage-done) | "
                    f"[矩阵]({result/'matrix.md'}) · [证据]({result/'evidence.json'}) · "
                    f"[施法]({raw/'casts-friendlies-01.json'}) · {buff_pages} · "
                    f"[伤害]({raw/'damage-taken-01.json'}) · [治疗与吸收]({raw/'healing-01.json'}) |")
    rows += ['', '## 敏锐盗贼使用率与覆盖', '',
             '| 轮次 | 有效样本 | 佯攻使用／覆盖段 | 暗影斗篷使用／覆盖段 | 闪避使用／时间重叠 | 无已观察主动防御 |',
             '| --- | --- | --- | --- | --- | --- |']
    for r in data['byRound']:
        cells=[]
        for k in ('佯攻','暗影斗篷','闪避'):
            v=r['skills'][k]
            coverage=f"{v['coveredPulses']}/{v['observedPulsesInUseRounds']}" if v['uses'] else '—'
            cells.append(f"{v['uses']}/{r['denominator']} · {coverage}")
        rows.append('| '+' | '.join([str(r['round']),str(r['denominator']),*cells,
                                      f"{r['noObservedDefense']}/{r['denominator']}"])+' |')
    rounds=[r['round'] for r in data['byRound']]
    header=['队伍',*(f'第 {i} 轮' for i in rounds)]
    rows += ['', '## 神圣骑士技能安排', '',
             '翼＝复仇之怒，光＝光环掌握，盾＝已证实的饰品吸收，常＝无上述三项记录。', '',
             '| '+' | '.join(header)+' |','| '+' | '.join(['---']*len(header))+' |']
    for sample in data['samples']:
        schedule={r['round']:r['healer'] for r in sample['rounds']}
        cells=[]
        for i in rounds:
            row=schedule.get(i)
            cells.append('—' if row is None or not row['eligible'] else
                         '+'.join(key for key in ('翼','光','盾') if key in row['flags']) or '常')
        rows.append('| '+' | '.join([str(sample['team']),*cells])+' |')
    (PHASE/'sample-index.md').write_text('\n'.join(rows)+'\n')


def write_timing(data):
    skills=('佯攻','暗影斗篷')
    left,right=-3000,5000
    def position(value):
        return (value-left)/(right-left)*100
    markup=['''<section id="gust-defensive-timing" aria-labelledby="gust-defensive-title">
  <h2 id="gust-defensive-title">盗贼个人技能施放时机</h2>
  <p class="text-small">每点是一次施法。0 秒是该玩家本轮首笔机制伤害记录，包含零伤害记录。</p>''']
    for i,skill in enumerate(skills):
        casts=sorted((cast for cast in data['timing'] if cast['skill']==skill),key=lambda cast:cast['deltaMs'])
        bins=defaultdict(int)
        markup.append(f'  <div class="gust-time-row"><span>{skill}<br><small>{len(casts)} 次</small></span><div class="gust-time-plot lane-{i}"><span class="gust-time-zero"></span>')
        for cast in casts:
            t=cast['deltaMs']
            assert left<=t<=right
            b=t//135
            y=bins[b]*7+5
            bins[b]+=1
            note=f"队 {cast['team']} · 第 {cast['round']} 轮 · {t:+,} ms"
            if cast['missingTeamFirstPulse']:
                note+=' · 首段无该玩家记录'
            markup.append(f'    <i style="--x:{position(t):.4f}%;--y:{y}px" data-tooltip="{escape(note)}"></i>')
        markup.append('  </div></div>')
    markup.append('''  <div class="gust-time-row"><span class="text-small">首笔前后</span><div class="gust-time-axis text-small"><span>−3 s</span><span class="gust-time-origin">0 s</span><span>+5 s</span></div></div>
</section>
<style>
#gust-defensive-timing { display: grid; gap: .5rem; color: var(--foreground); }
#gust-defensive-timing .gust-time-row { display:grid; grid-template-columns: 5.4rem minmax(0,1fr); gap:.5rem; align-items:center; }
#gust-defensive-timing small { color:var(--muted-foreground); }
#gust-defensive-timing .gust-time-plot { position:relative; min-height:8.2rem; border-bottom:1px solid var(--border); }
#gust-defensive-timing .lane-1 { min-height:3.25rem; }
#gust-defensive-timing .gust-time-zero { position:absolute; inset:0 auto 0 37.5%; border-left:1px solid var(--border); pointer-events:none; }
#gust-defensive-timing i { display:block; position:absolute; width:6px; height:6px; border-radius:50%; top:var(--y); left:var(--x); transform:translateX(-50%); background:var(--viz-series-1,var(--blue,currentColor)); }
#gust-defensive-timing .lane-1 i { background:var(--viz-series-2,var(--purple,currentColor)); }
#gust-defensive-timing .gust-time-axis { position:relative; display:flex; justify-content:space-between; }
#gust-defensive-timing .gust-time-origin { position:absolute; left:37.5%; transform:translateX(-50%); }
</style>''')
    (PHASE/'defensive-timing.html').write_text('\n'.join(markup)+'\n')


if __name__=='__main__':
    document=load(PHASE/'comparison.json')
    write_index(document)
    write_timing(document)
