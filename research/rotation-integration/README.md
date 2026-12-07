# 欺诈者敏锐盗贼输出 · Phase 8.6 / 8.7

从 Phase 8 的 `697b9fa` 分出 `integrate/rotation-optimization`，用两个合并提交继承 Gemini `29b3910` 和 GPT `83f2e1d` 的完整历史。研究交付面向 [#39](https://github.com/superQdsj/wow-battle-analysis/issues/39) 和 [#40](https://github.com/superQdsj/wow-battle-analysis/issues/40)。

| 交付 | 文件 |
| --- | --- |
| 双组统一验收与交叉审查 | [验收报告](acceptance.md) · [逐场证据](evidence/acceptance.json) |
| 融合策略和独立留出 | [执行 APL](unified.simc) · [冻结清单](freeze.json) · [留出报告](holdout.md) · [逐场证据](evidence/holdout.json) |
| 高层大秘境训练 | [操作练习](player-guide.md) |
| 探索、负向实验与资源 | [研究记录](research-log.md) · [开发批次摘要](evidence/development.json) |
| 两组历史研究 | [Gemini](../rotation-optimization/README.md) · [GPT](../rotation-optimization-gpt/README.md) · [GPT 续研](../rotation-optimization-gpt/continuation/README.md) |

## 复现

从仓库根目录执行。需要 Python 3.10+ 和 SimC 1210-01，`midnight@98b7c5e0d0598af4299c36b9dca1d89b25095914`，Live DBC `12.1.7.71319`。当前二进制的 SHA-256 为 `415d38f47587387287da85e90833c6f0f1fdb9267e38342ac657545e1ed7c5c8`。可以用 `SIMC_BIN` 或 `--simc /path/to/simc` 指定二进制。脚本输出写入 `results/rotation-integration/`，保留汇总证据。原始模拟报告经解析后从临时目录清理。

```sh
export PYTHONPATH=.
python3 research/rotation-integration/run.py smoke
python3 research/rotation-integration/run.py acceptance
python3 research/rotation-integration/search.py screen
python3 research/rotation-integration/search.py confirm
python3 research/rotation-integration/refine.py probe
python3 research/rotation-integration/refine.py repeat
python3 research/rotation-integration/challenge.py
python3 research/rotation-integration/validate.py
make accept
```

使用 APL 时把完整 [unified.simc](unified.simc) 加在同版本、同专精的角色档案之后，角色档案应仅定义角色、天赋、装备和消耗品。该 APL 自带预战准备、CD 与循环动作清单。 `--jobs` 控制并发 SimC 进程，每个进程使用固定的单线程设置。

WCL 复核读取项目 `data/wcl/` 及历史 GPT 续研工作树下的缓存，命令为 `PYTHONPATH=. python3 research/rotation-integration/audit_wcl.py --route-checkout /path/to/rotation-optimization-gpt`。路线缓存丢失时可依照原续研脚本重新获取，或查看已锁定的 [示例审计](evidence/wcl-audit.json)。SimC 比较本身可离线复跑。
