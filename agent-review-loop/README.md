# agent-review-loop

**这是"怎么搭这套协同机制"的技能，不是任何一方日常操作的技能。**

三个参与方：远端规划/评审方、本机现场/执行方、用户（动生产/发布动作的唯一逐次授权人）。本技能讲这套 Git 信箱怎么从零建立——目录结构、编号规则、信件 frontmatter、状态表、授权台账、`PROCESS.md` 与两个写信模板（都在 `assets/` 里，可直接复制进新项目）。

日常操作各走各的技能，不要混用：

| 你想做的事 | 用哪个技能 | 谁维护 |
|---|---|---|
| 给一个新仓库搭起 `review/` 往来目录、定协议 | `agent-review-loop`（本目录） | 本机 agent |
| 本机这侧每天怎么读信、改代码、自测、交证据、写交付信、申请授权 | `review-loop-maintainer/` | 本机 agent |
| 远端那侧怎么读信、审交付、出计划定判据、写回信 | `review-loop-reviewer/` | 远端审核方 agent |

两份共用规则仍然只写在每个项目仓库的 `review/PROCESS.md` 里，技能和 `assets/` 模板都只是**起点**；协议改了先改 `PROCESS.md`，再回头对齐模板，别把条文抄成第二处真相。

首次用于 `comfyui-monitor-pack`（GitHub `nmb0725/comfyui-monitor-pack`，`review/` 目录）。
