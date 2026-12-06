# 研究记录

1. 从最新 `origin/main` 的 `a958978` 创建独立 worktree。阅读项目约定、可选研究方法、事件加载与证据格式。采用已核实的 Boss/NPC ID，独立发现期间没有读取归档中的职业手法结论或职业攻略。
2. 仅检查本地元数据，锁定 UTC 2026-11-22 至 12-05、2139 击杀、队内敏锐、+23/+24、同一 WCL 日志格式。用时间留出，并按角色 ID、角色名和 report/fight 去重。用缓存的敌方施法、Boss 与玩家元数据，补采原缓存缺少或字段不足的 WCL 流。
3. 在发现组做 API 探针，确认 Casts 的 `includeResources`、直接终结前快照、Resources、DamageDone、Buffs 和 CombatantInfo 的用途。确认 Debuffs 的筛选方向反直觉，CombatantInfo 会在 All 窗口返回附带快照。核对本机 SpellName 中的中文名称。
4. 发现组先人工拼接施法、光环、资源和伤害，再把候选规律写进独立脚本。重复的满点生成、暗影技巧回补与残留活化守卫推动了分析方向。随后冻结问题和判据，准备读取留出组。
