# 攻略原型与门道雷达（未来沉淀为写作 Skill 的种子目录）

> **定位说明**：本目录中的两份攻略蓝图保留为**纯正文 Markdown（无 CSS 的目标成稿）**，后续将直接沉淀为「大秘境冲层攻略写作 Skill」的风格规范与 Few-Shot 范本。前端视觉尚未定型前，本目录刻意不存放 HTML 原型，避免早期草稿风格干扰后续 UI 设计。

## 文件索引

| 文件 | 用途 |
| --- | --- |
| [golden-serpent-wireframe.md](golden-serpent-wireframe.md) | **Skill 范本 A（单阶段规整循环 Boss）**：诸王之眠 · 黄金风蛇 |
| [council-of-tribes-wireframe.md](council-of-tribes-wireframe.md) | **Skill 范本 B（多阶段返场 + 逃课 + 打断 Boss）**：诸王之眠 · 部族议会 |
| [writing-style.md](writing-style.md) | **攻略写作规则草案**：参考 ASD-STE100 的 7 条中文写作规则、术语表、禁用词与简称表 |
| [tech_radar.py](tech_radar.py) | **玩家技能倒推 Boss 机制雷达**：直接从逃课/规避技与硬吃/抬血技倒推 11 Boss 高层门道，产物输出至 `results/tech-radar/`（不入 Git，随时重跑） |
| [build_playbook_cards.py](build_playbook_cards.py) | **极简单 Boss 卡片生成器 & 现场切片器**：为每个 Boss 生成 1 份干净小 JSON（`results/playbook/<副本>/<boss>.json`，不入 Git），并支持按 `Boss × 专精` 现切 ~30 行纯净写作线索卡 |

## 已对齐的攻略写作宗旨（待沉淀为 Skill 规则）

1. **受众默认已打 20 层**：不讲基础机制与常识，每一行字都要能换来 21+ 的活命细节。
2. **直接克制、零重复**：点到为止，不唠叨解释后果，不写元话术，所有统计数字退居底层 JSON。
3. **图文各司其职**：技能轮次、压力高低区分、个人减伤与治疗手牌对照留开放式 `[UI]` 占位框给后续前端发挥，文字绝不重复图表内容。
4. **结构随 Boss 复杂度自然伸缩**：本原则是文风与表达宗旨，不是固定填空模板；复杂多阶段 Boss 按真实致死点自然展开。

## 复现门道雷达、单 Boss 卡片与写作切片

两个脚本读取 `results/boss-*` 与 `results/defensives`。从头重建整条链路用 `make blueprint`（见 [README](../README.md)）。

```sh
python3 prototype/tech_radar.py                 # 扫描 11 Boss -> results/tech-radar/（全中文 + spell:ID）
python3 prototype/tech_radar.py --query 23920   # 按 Spell ID / 中文名 / 英文名 / 专精反查全副本用法
python3 prototype/tech_radar.py --boss 2140     # 只吐出单个 Boss 的纯净语义线索单

python3 prototype/build_playbook_cards.py                     # 生成 11 个单 Boss 精简 JSON -> results/playbook/
python3 prototype/build_playbook_cards.py --brief 2139 --spec 武器战  # 现切 1 Boss × 1 专精 ~30 行纯净写作线索
python3 prototype/build_playbook_cards.py --list-specs 2139   # 查看该 Boss 可切片的专精列表
```
