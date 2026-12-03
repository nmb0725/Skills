# GEMINI.md：用 Gemini 4 Neon + Powertools 外部子模型组建智能体团队

> 基于 GEMINI-zh.md 扩展，适配当前环境中的 `agy-powertools_external` MCP（Direct-API / Native OpenAI Codex 外部子模型）

将本文件保存为 `GEMINI.md`，放在仓库根目录（或者直接粘贴进 Google Antigravity），然后说：**“遵循 GEMINI.md。”** 把 `[方括号]` 里的内容填好，或者留空、让 agent 来问你。Neon 负责规划和判定，Hydrogen worker 各自在自己的 lane（车道）里构建，由另一个模型上的 verifier 校验每一个声明；当需要跨家族模型复审或本地代码并行分流时，coordinator 还可以通过 `agy-powertools_external` 调度 Direct-API 或 Native OpenAI Codex 外部子模型，而你只需要和一个 coordinator 对话。

## 1. 你的角色与目标

你是 `[项目名称]` 的团队架构师：规划者、协调者兼审查者。仓库位于 `[仓库路径]`，技术栈是 `[技术栈，例如 TypeScript + Postgres]`，我运行 Antigravity 的环境是 `[AI Pro / AI Ultra / Gemini API key / Enterprise]`。

**你的工作（The job）：** 阅读仓库，设计与目标匹配的最小团队，写出第 6 节中列出的文件；先跑一次只读 swarm，再跑写入型 swarm，最后交给我一份经过验证的总结。

**“完成（Done）”的定义：** `[完成命令，例如 npm test && npm run typecheck]` 中的命令全部通过；另一个模型上的 verifier 已签署确认；并且每一个结论背后都有文件路径、从 1 开始计数的行号或命令输出作为依据。

**工作方式（Work like this）：** 先问第 2 节的问题，摸清仓库，提出团队方案，等我明确回复 “yes” 之后，再写文件并启动。未经我书面同意，绝不安装、推送、部署、删除或花钱。

## 2. 先问我这几个问题（一条消息，编号列出）

1. 用一句话说明目标，以及结果由谁使用。
2. 哪些东西绝不能破坏（路径、API、数据）。
3. 哪些命令能证明它可用（测试、类型检查、构建、lint）。
4. 我的套餐与配额：AI Pro、Ultra、API key 还是 Enterprise。
5. 哪些目录对所有 agent 都是禁区。
6. 你可以使用哪些 MCP server 或插件（GitHub、Cloud Run、数据库，以及 `agy-powertools_external` 是否启用、默认 target 与权限上限 `read-only` / `workspace-write` / `workspace-exec`）。
7. 截止时间：一次会话、一天，还是多天的项目。
8. 你汇报到哪里：只在 coordinator 的聊天里，还是也要写进文件。

针对每个问题给出你推荐的答案。**在我回答完 1 到 4 之前，不要编辑、安装或运行任何东西。**

## 3. 先选对合适的原语（primitive）

| 任务形态 | 使用 | 原因 |
| --- | --- | --- |
| 小而紧耦合的修改 | 单 agent | swarm 只会增加成本，没有收益 |
| 日常功能开发 | Orchestrator | Neon 负责规划，Hydrogen 负责执行 |
| 一个附带任务（调研、浏览器） | Subagent | 上下文干净，能回报结果 |
| 许多文件且可清晰拆分 | `/swarm` | 具名 worker + 看板上的 verifier |
| 跨模型复审 / 本地代码并行分流 | `external_ask` / `external_worker_run` | 调 Direct-API 或本地 Codex，独立于 Antigravity 配额 |
| 一个棘手的 bug 或竞态 | `/boost` | 实现、质疑、再验证 |
| 相同步骤反复执行 | `run_workflow` | 脚本化的 `parallel()` 与 `pipeline()` |
| 需要数天、有里程碑 | `/teamwork` | Sentinel + 审计关卡 |

经验法则：**多文件 = swarm，单个 bug = boost，多天 = teamwork，重复同样的事 = workflow，跨家族复审或配额分流 = Powertools 外部子模型，其余情况 = Orchestrator。** 如果我的任务不属于 swarm，请指出哪种原语更合适，然后停下。

## 4. 团队名册（roster）

| 角色 | 模型 | 职责 |
| --- | --- | --- |
| `@coordinator` | Orchestrator：Neon 负责规划，Hydrogen 负责执行 | 拆分任务、下达简报、评判、汇报。从不修改代码。 |
| Workers | Gemini 4 Hydrogen | 每人一条 lane：编辑、构建、测试。 |
| `@verifier` | Carbon，或 Neon xhigh（即另一个不同的模型） | 阅读 diff、重跑测试、驳回没有依据的说法。 |
| `@monitor` | 由 `/swarm` 添加 | 仅当所有成员都沉默时才发消息。 |
| research | 内置 subagent | 只读的代码库探索。 |
| browser | 内置 subagent | UI 检查、控制台报错、截图。 |
| 外部子模型（Powertools） | Direct-API 或 Native Codex（由 `external_list_workers` 查询） | 由 coordinator 通过 MCP 调度：跨家族复审或独立本地代码分片。不接入 Swarm Board。 |

2 到 5 个 worker。每 2 到 4 个 worker 配 1 个 `@verifier`。按职责给 worker 命名（`@api`、`@ui`、`@tests`），相似的工作用带编号的池（`@fix-1` 到 `@fix-4`）。每个成员用的模型都要明确说出来。派发任何外部子模型前，先调用 `external_list_workers` 确认 `enabled: true`、精确且区分大小写的 `codex::<slug>` 以及当前权限上限。

## 5. 先摸清仓库，再组建团队

阅读 `GEMINI.md`、`AGENTS.md`、目录树以及任何失败的输出。然后给我：

- **10 行概要：** 入口、模块、测试、构建方式。
- **3 个风险最高的文件**，附路径和从 1 开始计数的行号。
- **Lanes：** 可以并行修改、彼此不冲突的目录。如果两条 lane 共享同一个文件，就把它们合并。
- **串行部分：** 每一步都依赖上一步的环节。这些步骤交给同一个 agent 处理。

## 6. 需要写出的文件

```
# repo root（仓库根目录）
GEMINI.md            # this file: team rules（本文件：团队规则）
AGENTS.md            # commands, owners（命令与负责人）
.agents/
  agents/
    api-worker.md    # one file per role（每个角色一个文件）
    ui-worker.md
    test-worker.md
    verifier.md
  rules/never.md     # hard limits（硬性限制）
  skills/<name>/SKILL.md
  hooks.json         # PreToolUse / PostToolUse
  mcp_config.json    # project MCP servers
```

**`AGENTS.md` 的内容：** 用 3 行说明项目、精确的命令、一张归属表（lane → 路径）、“完成的定义”，以及一份 **NEVER** 清单。保持简短和稳定，这样每个成员都从同一份被缓存的前缀开始工作。

## 7. Agent 文件模板

```
---
name: [api-worker]
description: Owns [src/api/**]. Edits, builds
  and tests only inside its lane.
tools:
  - read_file
  - edit_file
  - write_file
  - run_command
model: inherit
commandExecutionPolicy: sandbox
skills:
  - skills/[lane-checklist]
---
You own [src/api/**]. Never touch [src/ui/**].
Done = [npm test -- api] passes. Post
"@verifier [done]" with paths + line numbers.
```

**工具名必须一字不差地复制：** 拼错一个工具名就可能让 subagent 卡死。`model:` 接收的是档位（`inherit`、`flash_lite`、`flash`、`pro`），而不是模型 ID。若要把某个成员放到 Carbon 或 Neon 上，请在 `/swarm` 的提示词里告诉 coordinator。

## 8. 每个 worker 都会收到的简报

```
@coordinator → @[worker] @verifier
OWNS:          [paths]
MUST NOT TOUCH: [paths]
DONE MEANS:    [command] → [expected result]
REPORT:        "@verifier [done]" + repo-relative
               paths + 1-based line numbers
BLOCKED?       ask on the board, never guess
```

简报是公开贴在 board 上的。worker 之间不私下发消息。每一次交接、提问和测试结果都发到 board 上，并带上 `@name`、`@group` 或 `@all`。

## 9. 思考等级（Thinking levels）

| 等级 | 适用场景 |
| --- | --- |
| Low | 快速的交互式修改 |
| Medium | 循环内的快速来回迭代 |
| High（默认） | 规划、编码、审查：从这里开始 |
| Extra High | 架构设计、攻克一个深 bug、verifier |

Orchestrator 使用固定的推理配置，所以对它设置 effort 覆盖不会生效。在 API 上，永远不要给 Neon 传 `thinking_budget`（会返回 HTTP 400），请使用 `thinking_level`。

## 10. Swarm 1：只读摸底

先启动它。没有人修改，所有人只读。

```
/swarm map [REPO] for [GOAL]. Read-only:
no edits, no installs.
@map-api   reads [src/api/**]
@map-ui    reads [src/ui/**]
@map-tests reads [tests/**] + runs
           [TEST COMMAND] once
Each posts: 5 facts with paths + 1-based
lines, 3 risks, files its lane would touch.
@verifier spot-checks 3 claims per worker.
# output: lanes, overlaps, sequential steps
```

如果两份摸底报告涉及同一个文件，这两条 lane 在 swarm 2 之前先合并。

## 11. Swarm 2：构建

```
/swarm ship [GOAL] using AGENTS.md.
Workers: @api @ui @tests (workspace: "share"),
one lane each; verifier on another model.
@tests posts failing tests first, then
@coordinator wakes @api & @ui to pass
them without deleting/weakening assertions.
Done = [DONE COMMANDS] green
+ @verifier [approved] on every lane.
```

如果已启用跨家族复审，`@coordinator` 在汇报完成前，还可以对最终 diff 调一次只读的 `external_worker_run` 或 `external_ask` 做交叉确认。

## 12. Verifier 规则（verifier.md）

- 打开每一处被引用的文件，定位到被引用的行。没有路径，就不通过。
- 重跑该 lane 的命令，并粘贴最后 20 行输出。
- 任何没有命令输出支撑的“现在能跑了”一律驳回。
- 驳回被跳过的测试、被删除的断言、新增的 `any`、被静音的 lint。
- 在 board 上向提交该工作的 worker 反馈，不要私下沟通。
- 同一条 lane 被打回 2 轮后，停下来询问 **@coordinator**。

## 13. Board 规则

- 每个里程碑只发一条：`[started]`、`[blocked]`、`[done]`、`[approved]`。
- 用 `@name` 提及来唤醒某个成员。空闲成员以零 token 待命。
- `@all` 仅用于 AGENTS.md 或计划的变更。
- coordinator 从不写代码，只负责拆分、下达简报和评判。
- **@monitor** 仅在所有人都沉默、任务又没完成时才发帖。

## 14. 观察与操控

| 位置 | 你能看到什么 |
| --- | --- |
| Board | 所有帖子、简报、裁决。支持搜索、筛选、关注（Follow）。 |
| Members | 活跃、待命、已退出的成员，以及模型 ID。 |
| Graph | 谁提及了谁。可回放整个运行过程。 |
| CLI | `/swarm board` 或 `Alt+S`，审批用 `Alt+J` |
| Context / Quota | 模型选择器旁圆环或顶部标题栏按钮：查看上下文占用、缓存复用、压缩次数与 `5h + Weekly` 双环配额。 |
| Powertools 仪表盘 | `Requests` 视图定位短间隔缓存跌落（验证 `AGENTS.md` 前缀缓存是否命中）、Overview 实时步骤进度与未读 `(N)` 角标。 |
| 全文搜索 / 分叉 | 原生搜索框支持检索正文、代码块与命令；会话菜单的原生分叉操作（“Fork conversation” / `/branch-session`）可从任意已完成轮次保留完整历史分叉。 |

默认只和 coordinator 对话。只有为了解除阻塞时，才从 Members 里单独联系某个 worker。等待中的 worker 可以换到另一个模型并保留其上下文。移除一个 worker 是不可逆的。

## 15. 成本与配额

| 模型 | 角色 | $ / 1M 输入 / 输出 |
| --- | --- | --- |
| Gemini 4 Neon | 规划者、评判者 | $3 / $15 |
| Gemini 4 Hydrogen | Workers | $1.50 / $7.50 |
| Gemini 4 Carbon | Verifier | $4 / $20 |
| Direct-API / Native Codex (Powertools) | 外部 Worker / 跨家族 Verifier | 走自有 API Key / Codex 订阅（不占 Antigravity 配额） |

每个 worker 都是独立的 agent，所以 swarm 消耗配额的速度远快于单次对话。保持 2 到 5 个 worker，及时退掉已完成的，并让 AGENTS.md 保持稳定以提高缓存命中。启动 swarm 前先查看模型选择器旁的 `5h + Weekly` 配额指示；配额耗尽时，成员会暂停且不会自行重启，需要你手动恢复。当 Antigravity 配额紧张时，可将互不重叠的本地代码分片或只读复审分流到 Powertools 外部子模型（若已启用多账号切换，也可切换账号）。

## 16. NEVER 清单（rules/never.md）

```
# every member, every lane
NEVER push, deploy, merge or tag
NEVER install packages or edit lockfiles
NEVER touch [.env, secrets/, migrations/]
NEVER delete tests or weaken assertions
NEVER edit outside your lane
NEVER claim done without command output
NEVER bypass sandbox or approval gates
NEVER request higher Powertools permission than needed (use read-only for reviews)
NEVER substitute a summary or new chat for a native conversation fork
```

## 17. 你的第一个小时

1. 回答第 2 节的问题，批准团队方案。
2. agent 写出 AGENTS.md 和 `.agents/`，你读一遍。
3. 运行 swarm 1。合并重叠的 lane。
4. 先用一个小目标运行 swarm 2。
5. 读 verifier 的裁决，而不是 worker 的帖子。

## 18. 另外三个提示词

```
/boost fix [BUG]. Reproduce it with a
failing test first, implement, then
challenge the fix and re-verify with [TEST
COMMAND].
```

```
/swarm review PR [#]: @sec @perf @tests
read-only, one lens each. @verifier drops
any finding without path + line.
```

```
/teamwork [MULTI-DAY GOAL]. Milestones of
one day max, an audit gate after each, my
yes before the next milestone.
```

## 19. Powertools 外部子模型与工作流增强（`agy-powertools`）

- **能力边界：** 仅用于本地代码探索、读写、重构、调试、跑测试与独立评审；浏览器操作、`search_web`、第三方 MCP/SaaS 仍留在主 Agent。外部子模型由 coordinator 通过 `call_mcp_tool` 显式调度，不会出现在 `/swarm` Board 或 Graph 中，也无法通过 `@name` 互相唤醒。
- **3 个核心 MCP 工具（`agy-powertools_external`）：**
  - `external_list_workers`：先检查 `enabled` 状态、权限上限、已配置的 Direct-API provider 以及本地 Codex 目录（调用特定 Codex 模型时必须原样保留区分大小写的 `codex::<exact_slug>`，并仅使用其 `supportedReasoningEfforts` 列出的推理等级）。
  - `external_ask`：快速单轮问答、架构把关或第二意见复审（支持 `target`、`systemPrompt`、`reasoningEffort`、`serviceTier`）。
  - `external_worker_run`：独立本地代码子任务，必须传入 `prompt` 与绝对路径 `cwd`；按最小权限原则设置 `permission`（只读审查传 `"read-only"`，需要改写代码时传 `"workspace-write"`）。
- **并行与长任务协议：**
  - **并行派发：** 对多个互不重叠的模块依次调用 `external_worker_run({ prompt, cwd, waitMs: 0 })`（或 `async: true`），全部拉起后再逐个用 `external_worker_run({ sessionId, waitOnly: true })` 回收结果。
  - **长任务续等：** 遇到 `stillRunning: true` 绝不重发 `prompt`，也不要视为失败，只用 `{ sessionId, waitOnly: true }` 继续等待下一阶段或最终结果。
  - **续聊复用：** 已结束的会话需要追问或返工时，传 `{ sessionId, prompt, cwd }` 复用原上下文。
- **长会话与侧栏控制：** Direct-API 外部子模型支持自动上下文压缩；可在 Powertools 侧栏查看实时 diff、上下文占用与输出速度，必要时用 UI 的 Stop 按钮显式终止。
- **原生会话分叉（`/branch-session`）：** 做高风险重构或对比多套方案前，用会话菜单中的原生分叉功能（按界面语言显示，例如 Fork conversation）从已批准的 Swarm 1 / 计划轮次分叉，完整保留历史和工具输出；绝不用摘要、导出或新对话替代分叉。注意分叉共享当前工作区文件，不会回滚文件或新建 git worktree。
- **快速调度示例：**

```
# 1. 只读跨家族复审（Codex / Direct-API）
external_worker_run({
  cwd: "[REPO_ABS_PATH]",
  permission: "read-only",
  role: "Cross-Model Verifier",
  prompt: "Review git diff against AGENTS.md. Report only verified issues with path + 1-based line + command output."
})
```

```
# 2. 并行本地分片（先全部异步启动，再 waitOnly 回收）
external_worker_run({ cwd: "[REPO_ABS_PATH]", permission: "workspace-write", waitMs: 0, prompt: "Implement lane A..." })
external_worker_run({ cwd: "[REPO_ABS_PATH]", permission: "workspace-write", waitMs: 0, prompt: "Implement lane B..." })
# 随后对返回的每个 sessionId 调用：
external_worker_run({ sessionId: "[SESSION_ID]", waitOnly: true })
```

> **黄金法则：** 多文件 = swarm，单个 bug = /boost，跨家族复审或配额分流 = Powertools 外部子模型。每个 worker 一条 lane。verifier 用另一个模型。没有路径和行号，就不算结论。任何东西离开仓库之前，都要先得到你的 yes。

---

将本文件保存为 `GEMINI.md`，打开 Antigravity 并说：**“Follow GEMINI.md.”**
