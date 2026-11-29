# AWS Quick / 无 Shell 远端沙箱适配说明

当 `review-loop-reviewer` 运行在 **AWS Quick** 等只能通过文件工具读写工作区、通过 `run_python_on_device` 在远端设备执行只读 Python 的环境时，遵守以下环境特例：

1. **路径格式区分**：
   - 文件工具（`file_write`）使用 Outpost 路径：`/outposts/<设备名>/<盘符>:/git/<repo>/...`（例如 `/outposts/<DEVICE-NAME>/C:/git/<your-repo>/...`）。
   - 设备内 Python（`run_python_on_device`）使用设备原生路径：`r'C:\git\<your-repo>'`。两者混用会报「文件不存在」。

2. **运行 `scan_review.py` 与 `preflight_letter.py`**：
   - 若远端沙箱不支持给脚本传 CLI 参数，读取 `scripts/scan_review.py`，把开头的 `REPO = r'__REPO__'` 替换为目标仓库的设备原生路径后执行。
   - 运行 `scripts/preflight_letter.py` 同理：把开头的 `REPO = r'__REPO__'` 与 `LETTER = r'__LETTER__'` 替换为目标路径后即可独立执行（内置零依赖兜底实现，不要求同目录存在 `scan_review.py`）。
   - 远端沙箱禁止 `subprocess`，因此不要调用 `git` 命令；`scan_review.py` 会纯 Python 读取 `.git/HEAD`、`refs/`、`refs/tags/` 与 `packed-refs`（兼容 `git worktree`）。

3. **避免使用 `file_edit` 改 Outpost 文件**：
   - 对 `/outposts/...` 路径调用 `file_edit` 可能只修改暂存副本，设备上的真实文件未变。
   - 修改尚未告知用户的草稿时，使用 `file_write` 整份覆写，随后用设备内 Python 读回确认内容与末行结束标识。

4. **推送拓扑**：
   - 审核方写用户 PC 工作区 → 用户代推（运行 `"<skill_dir>\scripts\push-review.bat" "<repo_path>"` 或拖拽项目文件夹到 `push-review.bat` 或网页上传；仅当确认 `<repo_path>` 已登记在 `push-repos.txt` 时才提示直接双击）→ 执行方在另一台机器 `git pull`。
   - 不做 git 操作，不在信里写"我将 push"；不要求用户代推时的 commit message 遵守格式。
