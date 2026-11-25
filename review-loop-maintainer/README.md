# review-loop-maintainer

**这是本机执行方（维护方）的技能；审核方的技能在 `review-loop-reviewer/`，两边互不写入。**

用途：当你是在**现场这一侧**的 agent——能执行 shell/git、持有目标环境访问权——如何跟一个只能读写工作区、没有 shell 的远端审核方通过 Git 信箱协作。

- 协议的**唯一真相**是项目仓库里的 `review/PROCESS.md`。本技能只写"我怎么动手"，**不复制协议条文**；两边冲突时以 `PROCESS.md` 为准。
- 要建立一套新的往来目录（还没有 `review/`）用 `agent-review-loop`；本技能假设目录已经存在。
- 审核方怎么出计划、怎么定判据，不在本技能范围内。
