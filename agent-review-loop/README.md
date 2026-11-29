# agent-review-loop

**这是双 Agent 协同审核机制的「搭建技能 + 公共模板与脚本唯一真相源」。**

三套技能分工如下，互不越界：

| 你想做的事 | 用哪个技能 | 说明 |
|---|---|---|
| 给新仓库搭建 `review/` 骨架、维护统一协议模板与脚本 | `agent-review-loop`（本目录） | 模板 (`assets/`) 与脚本 (`scripts/`) 的唯一源头 |
| 审核方日常读信、审交付、定判据、写回信 | `review-loop-reviewer/` | 只写 `from-reviewer/` 新文件 |
| 执行方日常读信、改代码、自测、交证据、刷索引、申请授权 | `review-loop-maintainer/` | 负责代码、`from-maintainer/`、`STATUS.md`、`AUTH-LOG.md` |

## 目录结构

```text
agent-review-loop/
├── SKILL.md                       搭建流程与硬边界
├── README.md                      本说明
├── assets/                        唯一标准模板（bootstrap 时复制到目标仓库）
│   ├── PROCESS.md                 v3 通用协作流程与文件协议
│   ├── STATUS.md                  往来索引模板（支持 sync_status.py 自动刷新）
│   ├── AUTH-LOG.md                生产授权台账模板
│   ├── letter-reviewer.md         审核方信件模板
│   ├── letter-maintainer.md       执行方信件模板
│   └── gitattributes.txt          review/** text eol=lf
└── scripts/                       双端共用的确定性工具
    ├── scan_review.py             信箱扫描、议题聚合、漂移检测与完整性校验
    ├── sync_status.py             按 frontmatter 自动刷新 STATUS.md 索引表
    ├── preflight_letter.py        发信前预检（编号/格式/结束行/密钥泄露/必填项）
    └── verify_skills.py           跨技能脚本一致性校验与自动化测试套件
```

每个具体项目启用后，该项目的唯一协议真相是仓库自己的 `review/PROCESS.md`；模板只作为新项目起点。
