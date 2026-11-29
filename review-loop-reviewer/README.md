# review-loop-reviewer（双 Agent 协同审核 · 审核方专用）

**本技能仅限审核方（Reviewer）使用。** 角色边界与宿主无关——无论你运行在 Antigravity、AWS Quick 还是其他 Agent 宿主上，审核方只写目标仓库的 `review/from-reviewer/` 新文件，不改代码、不改 `STATUS.md`、不碰生产。

三套技能分工：

| 角色 / 场景 | 技能目录 | 说明 |
|---|---|---|
| 给新仓库搭建 `review/` 骨架、维护唯一模板与公共脚本 | `agent-review-loop/` | 模板（`assets/`）与脚本（`scripts/`）的唯一真相源 |
| 规划 / 评审方日常审核与回信 | `review-loop-reviewer/`（本目录） | 只写 `review/from-reviewer/` |
| 现场 / 执行方日常改代码、自测、刷索引与授权落档 | `review-loop-maintainer/` | 维护代码、`from-maintainer/`、`STATUS.md`、`AUTH-LOG.md` |

## 目录结构

```text
review-loop-reviewer/
├── SKILL.md                        审核方通用工作流（v3）
├── README.md                       本说明
├── references/
│   └── aws-quick.md                AWS Quick / 无 Shell 远端沙箱专用注意事项
└── scripts/
    ├── scan_review.py              只读扫描信箱、议题聚合、漂移检测（同步自 agent-review-loop）
    ├── preflight_letter.py         发信前预检：编号/格式/结束行/密钥扫描（同步自 agent-review-loop）
    ├── push-review.bat             Windows 多项目一键同步（支持 CLI 传参或读取 push-repos.txt）
    └── push-repos.txt.example      多项目同步配置示例
```

## 多项目同步（Windows）

- **单项目精准同步（推荐，零配置适用任意新项目）**：
  ```bat
  scripts\push-review.bat "C:\git\your-project"
  ```
  也可以直接把目标项目文件夹**拖到 `scripts\push-review.bat` 图标上**，或在未配置 `push-repos.txt` 时双击 `push-review.bat` 按提示拖入/粘贴项目路径回车。
- **固定多项目一键批量同步**：若长期固定维护某几个项目，可复制 `scripts/push-repos.txt.example` 为 `scripts/push-repos.txt`（已加入 `.gitignore`，不会随仓库提交），填入项目清单后双击 `scripts/push-review.bat`，即逐个仓库执行「检查非 detached HEAD → 先 `pull --rebase --autostash` → 自动 `preflight_letter.py` 与重号检查 → 仅提交指定子目录 → `push`」。未登记在 `push-repos.txt` 中的新项目请使用上面的单项目命令行或拖拽方式。

## 全局挂载（跨项目生效）

> **防角色串台提醒**：请勿在同一 Agent 宿主里同时全局挂载 `review-loop-reviewer` 与 `review-loop-maintainer`；若做同机双会话互审，请在对话开头显式声明本会话扮演「审核方」还是「执行方」。

在 Windows 上可通过目录联接挂到全局技能目录（将路径替换为你的本机仓库路径）：
```bat
mklink /J "%USERPROFILE%\.gemini\config\skills\review-loop-reviewer" "<你的Skills仓库路径>\review-loop-reviewer"
```
