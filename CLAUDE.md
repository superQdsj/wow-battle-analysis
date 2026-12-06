# AI Agent 工作约定

- 原始缓存 `data/` 只读，产物写 `results/` 或临时目录；路径一律经 `battle_analysis/paths.py` 解析。
- 优先用本地缓存。补采 WCL v2 时精简查询、落盘缓存，避免撞 rate limit。
- 结论须能追溯到原始事件的 `文件#JSON Pointer`，并区分现场观察、条件推算与未知：没观察到施法，不代表技能不可用。
- 查询或核对游戏内名词、技能、机制时，以本机客户端为第一手来源（与 Wowhead 不一致时以客户端为准），用法见 [docs/wow-client.md](docs/wow-client.md)。
- 交付前必须通过 `make accept`，有任何跳过都算失败。结果有意变化时，先逐项核对差异，再运行 `python3 tools/regress.py --update-golden`。
- 分支和 commit 可以推送，但未经明确要求不合并 `main`。
- 开展实战策略研究或查阅历史研究成果时，先看 [research/README.md](research/README.md) 与 [docs/research-methodology.md](docs/research-methodology.md)。
