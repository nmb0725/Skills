# review-loop-maintainer（双 Agent 协同审核 · 执行方专用）

**本技能仅限现场与执行方（Maintainer）使用；审核方技能在 `review-loop-reviewer/`，两边互不写入。**

- 协议的**唯一真相**是目标项目仓库的 `review/PROCESS.md`；本技能只讲执行方怎么做，不复制协议。
- 给新项目初始化 `review/` 骨架请用 `agent-review-loop/`；本技能假设目录已存在。
- **防角色串台提醒**：请勿在同一 Agent 宿主里同时全局挂载 `review-loop-reviewer` 与 `review-loop-maintainer`；若做同机双会话互审，请在对话开头显式声明本会话扮演「执行方」还是「审核方」。

## 目录结构

```text
review-loop-maintainer/
├── SKILL.md                            执行方通用工作流（v3）
├── README.md                           本说明
├── references/
│   └── linux-systemd-testing.md        Linux / 远程机 / systemd 与并发对账避坑手册
└── scripts/
    ├── scan_review.py                  拉取后扫描校验来信、议题状态与漂移（同步自 agent-review-loop）
    ├── preflight_letter.py             发信前预检：编号/格式/结束行/必填项/密钥泄露（同步自 agent-review-loop）
    └── sync_status.py                  按 frontmatter 自动刷新 STATUS.md（同步自 agent-review-loop）
```
