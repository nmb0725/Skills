---
name: "daily-journal"
description: "将工作汇总写入 Obsidian 日记。在需要记录每日工作日志时调用。"
---

# Daily Journal（日记助手）

将当日工作汇总以结构化格式写入 Obsidian 日记。

## 核心规则

1. 只写入日记，不修改其他文件。
2. 内容结构固定：问题/发现 → 解决方案/记录 → 结论/备注。
3. 避免长字符串转义问题：**必须分段写入，不可单次写入完整内容**。

## 内容结构

每篇日记包含三个章节，按此顺序：

```
### 问题/发现
（今天遇到的问题、需要解决的事项）

### 解决方案/记录
（做了什么、怎么解决的、关键决策）

### 结论/备注
（方案是否可行、后续待办事项、需要追踪的问题）
```

## 写入方法

为避免命令行转义问题，禁止使用单次 `content=` 写入完整内容。必须按以下步骤操作：

### Step 1: 创建文件（含 frontmatter）

用 `obsidian create` 写入文件头和 frontmatter：

```bash
obsidian vault="test" create path="journals/YYYY-MM-DD.md" name="YYYY-MM-DD" content="---\ntags: [日记]\nmodified: YYYY-MM-DD\n---\n\n# YYYY-MM-DD 工作日记" silent
```

### Step 2: 分段追加内容

用多个 `obsidian append` 依次追加每个章节，每段只包含一个小节的内容，不超 15 行：

```bash
obsidian vault="test" append path="journals/YYYY-MM-DD.md" content="\n\n### 问题/发现\n\n- 第 1 条\n- 第 2 条"
obsidian vault="test" append path="journals/YYYY-MM-DD.md" content="\n\n### 解决方案/记录\n\n- 第 1 条\n- 第 2 条"
obsidian vault="test" append path="journals/YYYY-MM-DD.md" content="\n\n### 结论/备注\n\n- 第 1 条\n- 第 2 条"
```

### Step 3: 验证

写入完成后用 `obsidian read` 确认内容完整。

## 注意

- `content=` 中的双引号用 `\n` 表示换行，不要使用 `\"` 来表示其他含义
- 内容中不要包含需要转义双引号的文本，如遇双引号直接移除或改用其他表述
- 日期格式统一为 YYYY-MM-DD