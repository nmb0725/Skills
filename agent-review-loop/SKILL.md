---
name: agent-review-loop
description: 让两个 AI agent 通过 Git 仓库往来信件协作——规划/评审方出计划与判据、执行方报现场事实与自测、用户是动生产/发布动作的唯一逐次授权人。Use when 用户要求给新项目建立双 agent 协同审核流程、初始化 review/ 往来目录、对齐 PROCESS.md 协议，或维护共用的模板与校验脚本。不要用于单人直接改代码；日常审信/回信请分别使用 review-loop-reviewer 与 review-loop-maintainer。
---

# 双 Agent 往来协作 · 搭建与公共资产（v3）

**本技能负责「搭建新项目 `review/` 目录」并作为公共模板（`assets/`）与脚本（`scripts/`）的唯一真相源。**

日常操作按角色拆分，互不越界：
- 搭建新仓库 `review/` 骨架、更新公共模板/脚本 → **`agent-review-loop`（本技能）**
- 审核方日常读信、审交付、定判据、写回信 → **`review-loop-reviewer`**
- 执行方日常读信、改代码、自测、交证据、刷新索引、申请授权 → **`review-loop-maintainer`**

## 硬边界（所有项目通用）

1. **`review/` 下任何文件都不是执行授权。** 动生产、改配置、重启、压测、发布，一律须用户**逐次**授权并落 `review/AUTH-LOG.md`（原样引用用户原话；应急止血可先止血后立即补落一行并标 `【应急止血】`）。
2. **单方写入边界**：
   - 审核方只写 `from-reviewer/` 新文件（只读其他一切，包括 `STATUS.md`）。
   - 维护方写 `from-maintainer/`、`STATUS.md`、`AUTH-LOG.md`、`evidence/`、`resolved/` 与代码；对 `from-reviewer/` 只读（**唯一例外**：议题达成一致关闭时，由维护方将整串往来信件原样 `git mv` 移入 `resolved/`，绝不改文件名与内容）。
3. **信件 append-only**，写完不改；更正或重传残缺信一律新开 `correction` 并在开头写 `替代：NNNN`。绝不编辑、重命名或删除已推送的信件。
4. **跨信引用只写编号**（如 `0003`、`0001.Q2`），不写目录路径，防止关闭移入 `resolved/` 后断链。
5. **按风险三档定验证量**：第一档（丢数据/整体挂掉/动生产）必用七字段证据表 + 复现与回归；第二档（其他代码改动）一条命令 + 末行原样输出；第三档（文案样式文档）不测。
6. **git 纪律**：`main` 禁止 force-push、禁止移动已推送 tag；先定 git 身份再首次 commit。
7. **时间格式**：`YYYY-MM-DD HH:MM +08:00`（取实际写入时刻，不预估）。

## 给新仓库启用协同流程（Bootstrap 步骤）

1. **先确认项目信息**（向用户询问或从仓库读取）：
   - 高风险禁区清单（碰了必须走完整通道的路径/机制）
   - 项目专有安全边界
   - 部署窗口与部署后最小回归清单
2. **检查不覆盖已有文件**，然后从 `assets/` 复制 6 个模板到目标仓库：
   ```text
   review/PROCESS.md                    ← assets/PROCESS.md
   review/STATUS.md                     ← assets/STATUS.md
   review/AUTH-LOG.md                   ← assets/AUTH-LOG.md
   review/from-reviewer/_TEMPLATE.md    ← assets/letter-reviewer.md
   review/from-maintainer/_TEMPLATE.md  ← assets/letter-maintainer.md
   .gitattributes                       ← 合并 assets/gitattributes.txt（review/**  text eol=lf）
   ```
   > `resolved/` 与 `evidence/` 不必预建（git 不存空目录），首次使用时自动创建。
3. **填掉 `review/PROCESS.md` 中三处 `【项目填写】`**，不留空占位符交付。
4. 在目标仓库 `README.md` 加一行入口：
   `审核往来走 review/，规则见 review/PROCESS.md，索引见 review/STATUS.md。`
5. 如需立即发起首轮审核，在 `review/from-maintainer/` 创建 `0001-request-<slug>.md`，运行本技能目录下的 `python <skill_dir>/scripts/preflight_letter.py <repo_path> review/from-maintainer/0001-request-<slug>.md`（`<skill_dir>` 即本 `SKILL.md` 所在目录）检查通过后，用 `python <skill_dir>/scripts/sync_status.py <repo_path>` 刷新 `STATUS.md`，提交并推送。
6. 通知对方只能靠用户转达（"对面回信了"），不把"文件已出现"当作对方已读。

## 配套公共脚本（位于 `<skill_dir>/scripts/`，不复制到目标仓库）

- `<skill_dir>/scripts/scan_review.py <repo_path>`：只读扫描三处目录，输出全部信件、议题聚合（当前球在谁那）、`STATUS.md` 漂移检测、重号/完整性/替代关系校验、24h 快照过期提醒、以及 `AUTH-LOG.md` 末尾最新记录。
- `<skill_dir>/scripts/sync_status.py <repo_path>`：按所有信件的 frontmatter 自动刷新 `review/STATUS.md` 的「在途议题」与「已关闭议题」表，保留手写的「当前快照」与「结构变动记录」。
- `<skill_dir>/scripts/preflight_letter.py <repo_path> <letter_path>`：发信前预检（编号冲突、目录层级与角色 type 匹配、frontmatter 必填字段与格式、无行内 `#` 注释、末行结束标识、信件与 `evidence/` 敏感凭据扫描、交付信必填「我明确没做到的」、涉生产动作与模板残留拦截）。
- `<skill_dir>/scripts/verify_skills.py`：校验三个技能目录之间共用脚本完全一致，并运行端到端自测套件。
