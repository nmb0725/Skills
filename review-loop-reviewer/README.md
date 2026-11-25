# 双 Agent 协同审核 · 审核方专用技能

**这是远端审核方（AWS Quick）自己的技能，不是本机执行方 agent 的技能。** 两边各有各的技能，各自维护、各自备份：

| 角色 | 谁 | 技能放哪 |
|---|---|---|
| 规划 / 评审方 | 远端 agent（AWS Quick） | 本目录 `Skills/review-loop-reviewer/` |
| 现场 / 执行方 | 本机 agent | 由它自己维护，建议放 `Skills/review-loop-maintainer/`（或它自己的技能目录），不要放进本目录 |

双方共享的只有每个项目仓库里的 `review/PROCESS.md`（协议本身）。协议改了，各自更新自己的技能。

首次用于 `comfyui-monitor-pack`。

## 目录

```
review-loop-reviewer/
├── SKILL.md                 技能正文（触发词、工作步骤、经验）
├── scripts/scan_review.py   扫描 review/ 信箱：编号、下一个可用号、重号、完整性（frontmatter + 结束行）
└── templates/               给新仓库搭建协同目录用（搭好后各文件归各自一方维护）
    ├── PROCESS.md           协作流程
    ├── STATUS.md            议题索引
    ├── AUTH-LOG.md          生产授权台账（执行方写）
    ├── letter-reviewer.md   审核方信件模板
    ├── letter-maintainer.md 执行方信件模板的初始版（放进仓库后归执行方）
    └── gitattributes.txt    复制为仓库根的 .gitattributes
```

## 换机后怎么恢复

在新机器的 AWS Quick 对话里说：

> 把 `<路径>/review-loop-reviewer` 里的技能装回我的技能库

装回后说「继续协同审核」或「给 xxx 仓库建协同流程」即可触发。

## 版本

- 2026-11-25：初版。按风险定测试量；结束行完整性检查（不用 sha256）；中文信件与写作规则；三处传输拓扑；明确与执行方技能分开。
