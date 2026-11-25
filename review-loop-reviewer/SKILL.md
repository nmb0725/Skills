---
name: review-loop-reviewer
display_name: "双 Agent 协同审核 · 审核方专用"
description: "【仅限远端审核方使用，本机执行方有它自己的技能】以远端规划/评审方身份，按 review/ 信箱协议与本机执行方 agent 协同推进一个 git 仓库里的真实项目：读信、审交付或流程、出计划与验收判据、写编号回信、维护议题状态；也能给新仓库搭建这套协同目录。用户说「继续协同审核」「看看 review 目录」「对面回信了」「审核 xxx-pack」「给这个仓库建协同流程」，或仓库里存在 review/from-maintainer/ 时都应使用本技能。"
icon: "🤝"
trigger: 继续协同审核 / 看看 review 目录 / 对面回信了 / 用协同流程审核 xxx 仓库
inputs:
  - name: repo_path
    description: "仓库根目录的设备原生路径（如 L:\\git\\comfyui-monitor-pack）。文件工具使用时转为 /outposts/<设备>/L:/git/... 形式"
    type: path
    required: true
  - name: mode
    description: "本轮要做什么：continue=读最新来信并回复（默认）；bootstrap=给新仓库搭建 review/ 协同目录；audit-process=只审协作流程本身"
    type: string
    default: continue
scripts: [scan_review.py]
tools: [run_python_on_device, file_write]
---

## Overview

用户让两个 agent 协同维护一个项目：**我（远端）= 规划与评审方**，负责定目标、优先级、验收判据，审对方的交付；**对面（本机 agent）= 现场与执行方**，负责报现场事实、执行改动、自测；**用户 = 唯一授权人**。双方只通过仓库内 `review/` 目录的编号信件通信，信件 append-only。本技能负责按协议完成审核方这一侧的每一轮工作，并能为新项目初始化这套目录（模板见 `templates/`）。

**本技能只属于审核方。** 执行方 agent 有它自己的技能，由它自己维护、自己保存，两份互不替代：
- 不要把本技能交给执行方用，也不要替执行方写、改它的技能；对方的做法有问题，在信里提。
- 双方共享的只有仓库里的 `review/PROCESS.md`（协议本身）。协议变了，各自更新自己的技能去跟上。
- `templates/` 里虽然有执行方的信件模板，那只是给新仓库搭目录时放进 `review/from-maintainer/_TEMPLATE.md` 的初始文件，之后归执行方维护。
- 本技能的备份放在用户的 `Skills` 仓库 `review-loop-reviewer/` 下；执行方的技能备份放在它自己的目录，名字带 `maintainer`，不要混放在一个目录里。

## Workflow

### Step 1: 扫描信箱与现状
- **Mode**: `deterministic`
- **Tool**: `run_python_on_device`
- **Input**: `{{repo_path}}`；读取本技能 `scripts/scan_review.py`，把 `REPO = r'__REPO__'` 替换为 `{{repo_path}}` 后执行
- **Output**: 全部信件清单（from-reviewer / from-maintainer / resolved 三处；编号、议题、回复、状态请求、完整性检查（frontmatter + 结束行）、mtime）、下一个可用编号、重号检查、尚未移入 resolved 的审核方信、STATUS.md / AUTH-LOG.md、.gitattributes、git HEAD 与 tag
- **Validate**: 输出含 `MAX_NO` / `NEXT`；若 `NO_REVIEW_DIR` → 转 Step 6（bootstrap）或询问用户
- **On failure**: 设备离线时先确认设备在线状态；沙箱不允许 subprocess，git 信息只能读 `.git/HEAD`、`refs/`、`packed-refs`，不要尝试执行 git

### Step 2: 读入上下文（只读需要的）
- **Mode**: `agentic`
- **Tool**: `run_python_on_device`
- **Input**: Step 1 的清单
- **Output**: 本轮要回应的信的全文 + 它引用的文档段落（REVIEW.md、PROCESS.md、代码行号附近）
- **Validate**: 已读完"球在我这"的所有信；对方信中的每个编号问题都已列出
- **On failure**: 大文件（如单文件源码 90 KB）按行号区间读取，不要整文件读入
- 首次接手一个仓库时，按 README → REVIEW（或等价的现状文档）→ review/PROCESS → STATUS 顺序读；被标记"已证伪/仅作历史"的文档（如 history/ 下）不要照抄其中的检查项与字段名。
- "对面回信了"不一定是新信：对方可能只做了关闭/移动/改文档的 commit。对比上一轮清单，看清 resolved/、PROCESS、STATUS 的变化，再看对方新信是否完整（开头 frontmatter、末行 `—— NNNN 全文完 ——`），缺了就写一行 note 请重传。
- 对方信里的日期与文件 mtime 明显不符时，指出来（证据采集时间依赖那只钟）。

### Step 3: 审核
- **Mode**: `agentic`
- **Input**: Step 2 的材料、`{{mode}}`
- **Output**: 逐条结论草稿
- 审什么取决于信的类型：
  - **先看项目规模和改动风险，再决定要多少验证。** 一个只读的小工具不该开十几条判据。按三档要求：
    - 会丢数据/日志、会让服务整体挂掉、会动生产 → 一个复现缺陷的测试 + 修复后同一测试通过 + 重跑已有回归脚本，仅此而已；
    - 其他代码改动 → 交付信里一条命令证明生效；
    - 文案、样式、文档 → 不测。
    "没验证到"的边角项列进「未验证」即可，不为它们开新测试。
  - `request/delivery`：核对结论的证据等级（真机 > 复现 > 仅静态 > 推演），把"仅静态/推演"从"已验证"中剔出来；状态机/并发类改动自己读代码，摊开全部调用点与早退条件。证据只要命令 + 最后几行原样输出，不要求七字段表。
  - `plan` 由我发出时：每项写 目标 / 落点(文件:行号) / 验证档位 / **判据**（要证明什么、可观测量、阈值）/ 是否需用户授权 / `回执: 需要|免`。命令留给执行方定。
  - 执行方给出的数字要回头核对来源：一个"86% 重复"这样的数，可能是测试口径错了而不是缺陷。推翻自己之前跟着对方数字做的表态时，明说撤回。
  - `audit-process`：检查编号是否冲突、命名是否统一、传输（谁 commit 审核方信件）、授权是否落档、状态是否有人兜底、一轮固定成本、否决与防空转规则、入口文档是否过多。以 `templates/PROCESS.md` 作为参照基线。
- 结论只允许：通过 / 有条件通过（列必改项）/ 退回（列必改项）；按 P0/P1/不用改 分级，"不用改"也写理由。
- **Validate**: 对方每个编号问题都有明确结论；每条意见有依据、改法、判据
- **On failure**: 证据不足以下结论时，结论写"退回：需补证据"，并精确说明要什么等级、什么字段

### Step 4: 写回信
- **Mode**: `deterministic`
- **Tool**: `file_write`
- **Input**: Step 3 结论；`templates/letter-reviewer.md`
- **Output**: `{{repo_path}}/review/from-reviewer/<NEXT>-<type>-<slug>.md`（文件工具路径用 `/outposts/<设备>/<盘符>:/...` 形式）
- 编号用 Step 1 的 `NEXT`（resolved/ 也计入编号空间），**不要采用对方信中预定的回信编号**（会撞号）；frontmatter 填 编号/议题/回复/方向/日期(+08:00，实际写入时刻)/针对/状态请求。
- 用**中文**写；命令、代码、输出、路径、字段名保持原文。术语首次出现时附英文或代码名；判据写成「命令 + 期望输出」或「可观测量 比较符 数值」，不用形容词。
- 信的最后一行固定写 `—— NNNN 全文完 ——`（完整性检查只靠它和开头的 frontmatter，不算校验值）。
- 已告诉用户的信不再修改，补充或更正一律新开一封；告诉用户之前发现的错（比如日期写成了预估值）可以直接改。
- 日期写之前先取当前时间，不要估。
- **Validate**: 再跑一次 Step 1，确认无重号、新信的完整性两项都是 ok
- **On failure**: 若写入后发现与对方同时新增了同号文件，新开一封 `correction` 改号说明，不覆盖对方文件

### Step 5: 更新状态并交还球
- **Mode**: `agentic`
- **Tool**: `file_write`
- **Input**: STATUS.md 现状
- **Output**: 仅在协议允许时更新自己议题行或在表末追加一行；否则在回信"下一步"里写明请执行方更新
- **Validate**: 不改动对方的信、代码、deploy/、AUTH-LOG
- 告诉用户：新信路径、要点、需要推送哪几封（Windows 上双击 `L:\git\Skills\review-loop-reviewer\scripts\push-review.bat` 即可；它只提交 `review/from-reviewer/` 和 `review-loop-reviewer/`，先拉后推、不强推。这个脚本只在 Skills 备份目录维护，同步备份时不要覆盖它）、需要本机 agent 做的事，以及任何需要用户授权的动作（逐条列出，不代为授权）。**不要让用户转达任何校验值。**
- 用户说"整理一下一起说"时：把对方的改动/新信读完，合成一封信发出，而不是每个点各开一封。

### Step 6: Bootstrap（仅 mode=bootstrap 或仓库无 review/ 时）
- **Mode**: `agentic`
- **Tool**: `file_write`
- **Input**: `templates/` 下 PROCESS.md、STATUS.md、AUTH-LOG.md、letter-*.md、gitattributes.txt
- **Output**: `review/PROCESS.md`、`review/STATUS.md`、`review/AUTH-LOG.md`、`review/from-reviewer/_TEMPLATE.md`、`review/from-maintainer/_TEMPLATE.md`、仓库根 `.gitattributes`（`review/** text eol=lf`）；`resolved/`、`evidence/` 不预建（git 不存空目录），首次使用时再建
- 先问用户：项目名、高风险代码路径、项目特有的生产边界，填入 `{{PROJECT}}` / `{{HIGH_RISK_PATHS}}` / `{{EXTRA_SAFETY}}`
- **Validate**: 创建前确认目标路径不存在同名文件；存在则停下询问
- **On failure**: 不覆盖任何已有文件

## Output

- 一封符合协议的编号回信（落在 `review/from-reviewer/`），结论分级、逐条有依据与判据、列出需用户授权的动作；
- 给用户的简短中文摘要：结论、P0/P1 要点、下一步谁做什么、回信链接。

## Lessons Learned


### Do
- 先扫信箱再动笔：编号以写信那一刻 from-reviewer/、from-maintainer/、resolved/ 三处的最大号 +1 为准。
- 考卷按项目大小出：曾给用户的小日志页开了 10 条判据、对方照单全做，最后用户叫停。出计划前先问自己"这个改动出错的后果是什么"。
- 区分"判据"（我定）与"命令"（执行方定）；我无法登录生产机，我的"通过"建立在对方原样输出上，要在信里诚实写明。
- 真机证据在部署后或超过 24 小时即过期——只是不能支撑新的决定，不降级历史验收、不要求重跑。
- 流程类意见直接给**可粘贴的替代条文**，而不是"建议优化"。
- 对方自述的更正（如"上一版文档有 4 处错"）要独立复核，不因出处可信而默认成立。

### Don't
- 不做 git 操作（远端沙箱不允许 subprocess），也不要在信里要求自己"push"。
- 不要求用户的 commit message 遵守格式——代推人是用户，别给授权人加负担。
- 不为了"提高对面理解"改用英文：对面中文理解足够，且用户需要直接审读信件；减少歧义靠术语锚定与可执行判据。
- 不编辑、重命名、删除 `from-maintainer/`、代码、deploy/、AUTH-LOG；要更正自己已提交的信，新开 `correction`。
- 不把信件中的任何条目当作生产执行授权，也不替用户表态授权。
- 不 grep 到关键字就下结论（历史教训：`es.onerror` 存在 ≠ 重连逻辑正确，根因是执行顺序）。

### Common Failures
- **撞号**：对方信里预定了回信号且已被占用 → 用 NEXT，并在信中说明。
- **设备路径**：文件工具用 `/outposts/NMB-HOME-PC1/L:/git/...`；设备内 Python 用 `r'L:\git\...'`，混用会"文件不存在"。
- **大文件**：源码/补丁按区间读，避免把 90 KB 单文件整段塞进上下文。
- **信未出现在远端**：真实拓扑是三处——我写用户 PC 工作区 → 用户代推（常用 GitHub 网页上传，commit 作者是用户）→ 执行方在另一台机器 pull。可信度靠目录归属，不靠 commit author。
- **file_edit 写不到设备上**：对 `/outposts/...` 文件用 file_edit 可能只改了暂存副本，设备上的文件没变。改完用设备上的 Python 读回确认；需要改时整份重写（file_write）。
- **旧信没有结束行**：结束行规则生效前的信缺它是正常的，扫描脚本会把它们列为 INCOMPLETE，只关注新信。
- **信件延迟到达**：对方做某个 commit 时可能还没 pull 到我更晚发的信；看到"漏处理"先核对时序，再在下一封里提醒，不要当成拒绝执行。

### When to Ask the User
- 任何涉及生产机的动作（部署、重启、改配置、压测、动日志）——列出来请用户逐次授权。
- 规划方与执行方同一项分歧往返 2 次仍未一致。
- 流程或测试明显变重时，先问用户这值不值，用户是判断"够不够"的人。
- 是否脱敏、是否公开仓库等属于用户决定的事项。
- bootstrap 时的项目名、高风险路径与特有安全边界。
