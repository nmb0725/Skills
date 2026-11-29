#!/usr/bin/env python3
"""sync_status.py — 按信件 frontmatter 自动刷新 review/STATUS.md 的在途与已关闭议题表。

设计原则：
  - STATUS.md 是缓存，真相以信件 frontmatter 与所在目录（resolved/）为准。
  - 只替换 <!-- AUTO-ISSUES-START -->..<!-- AUTO-ISSUES-END -->
    与 <!-- AUTO-CLOSED-START -->..<!-- AUTO-CLOSED-END --> 之间的表格，
    完全保留手写的「当前快照」与「结构变动记录」区块。

用法：
  python sync_status.py <repo_path> [--check] [--dry-run]
"""

import argparse
import os
import re
import sys
import tempfile

# 允许直接加载同目录的 scan_review.py
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan_review  # noqa: E402

ISSUES_START = '<!-- AUTO-ISSUES-START -->'
ISSUES_END = '<!-- AUTO-ISSUES-END -->'
CLOSED_START = '<!-- AUTO-CLOSED-START -->'
CLOSED_END = '<!-- AUTO-CLOSED-END -->'


def escape_cell(text):
    return str(text).replace('|', r'\|').replace('\n', ' ').strip()


def build_active_table(issues):
    header = [
        '| 议题 | 标题 | 状态 | 球在谁那 | 最后一封 | 最后动作(+08:00) |',
        '|---|---|---|---|---|---|',
    ]
    active = [iss for iss in issues if not iss['all_resolved']]
    if not active:
        header.append('| — | 暂无在途议题 | — | — | — | — |')
        return '\n'.join(header)
    for iss in active:
        last_action = f"{iss['last_date']} {iss['last_sender']}"
        header.append(
            f"| {iss['issue']} | {escape_cell(iss['title'])} | {iss['status']} | "
            f"{iss['ball']} | {iss['last_no']} | {escape_cell(last_action)} |"
        )
    return '\n'.join(header)


def build_closed_table(issues):
    header = [
        '| 议题 | 标题 | 关闭时间(+08:00) | 最后一封 | 往来位置 |',
        '|---|---|---|---|---|',
    ]
    closed = [iss for iss in issues if iss['all_resolved']]
    if not closed:
        header.append('| — | — | — | — | `resolved/` |')
        return '\n'.join(header)
    for iss in closed:
        header.append(
            f"| {iss['issue']} | {escape_cell(iss['title'])} | "
            f"{escape_cell(iss['last_date'])} | {iss['last_no']} | `resolved/` |"
        )
    return '\n'.join(header)


def replace_block(content, start_marker, end_marker, replacement):
    pattern = re.compile(
        re.escape(start_marker) + r'.*?' + re.escape(end_marker),
        re.S,
    )
    if not pattern.search(content):
        return None
    block = f'{start_marker}\n{replacement}\n{end_marker}'
    # 使用 lambda 避免 replacement 中的反斜杠（如 Windows 路径或 \|）被 re.sub 二次转义
    return pattern.sub(lambda _m: block, content, count=1)


def _atomic_write_text(path, text):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(prefix='.status_sync_', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as fh:
            fh.write(text)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def sync_status(repo, check=False, dry_run=False):
    data = scan_review.scan_repo(repo)
    if not data['exists']:
        print(f"[ERROR] 未找到 review 目录: {data['review_dir']}", file=sys.stderr)
        return 2

    status_path = os.path.join(repo, 'review', 'STATUS.md')
    if not os.path.exists(status_path):
        print(f"[ERROR] 未找到 STATUS.md: {status_path}", file=sys.stderr)
        return 2

    for iss in data['issues']:
        if iss['partial_resolved']:
            print(
                f"[WARN] 议题 {iss['issue']} 仅有部分信件在 resolved/，其余仍在活跃目录，请核对是否遗漏归档。",
                file=sys.stderr,
            )
        if iss['pending_archive']:
            print(
                f"[INFO] 议题 {iss['issue']} 已请求关闭，待维护方将整串信件 git mv 移入 resolved/。",
                file=sys.stderr,
            )

    original = scan_review.read_text(status_path)
    norm = original.replace('\r\n', '\n')

    active_md = build_active_table(data['issues'])
    closed_md = build_closed_table(data['issues'])

    updated = replace_block(norm, ISSUES_START, ISSUES_END, active_md)
    if updated is None:
        print(
            f"[ERROR] STATUS.md 缺少合法标记 {ISSUES_START} .. {ISSUES_END}，"
            "请参考 agent-review-loop/assets/STATUS.md 修复后再运行。",
            file=sys.stderr,
        )
        return 2

    has_c_start = CLOSED_START in updated
    has_c_end = CLOSED_END in updated
    if has_c_start or has_c_end:
        closed_updated = replace_block(updated, CLOSED_START, CLOSED_END, closed_md)
        if closed_updated is None:
            print(
                f"[ERROR] STATUS.md 的已关闭区块标记损坏或倒置（{CLOSED_START} .. {CLOSED_END}），已中止写入。",
                file=sys.stderr,
            )
            return 2
        updated = closed_updated
    elif any(i['all_resolved'] for i in data['issues']):
        print(
            f"[WARN] STATUS.md 缺少 {CLOSED_START} .. {CLOSED_END} 标记，已关闭议题表未更新。",
            file=sys.stderr,
        )

    changed = (updated != norm)
    if check:
        if changed:
            print('[DRIFT] STATUS.md 与当前信件状态不一致，请运行 sync_status.py 刷新。')
            return 1
        print('[OK] STATUS.md 与信件 frontmatter 一致。')
        return 0

    if dry_run:
        print(updated)
        return 0

    if not changed:
        print('[OK] STATUS.md 已是最新，无需改动。')
        return 0

    _atomic_write_text(status_path, updated)
    active_cnt = sum(not i['all_resolved'] for i in data['issues'])
    closed_cnt = sum(i['all_resolved'] for i in data['issues'])
    print(f'[UPDATED] 已刷新 {status_path}（在途 {active_cnt} 项，已关闭 {closed_cnt} 项）')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='按信件 frontmatter 自动刷新 review/STATUS.md')
    parser.add_argument('repo', nargs='?', default='.', help='目标仓库根目录路径（默认当前目录）')
    parser.add_argument('--check', action='store_true', help='仅检查是否漂移，漂移时退出码为 1')
    parser.add_argument('--dry-run', action='store_true', help='打印更新后的全文但不写入文件')
    args = parser.parse_args(argv)
    return sync_status(os.path.abspath(args.repo), check=args.check, dry_run=args.dry_run)


if __name__ == '__main__':
    sys.exit(main())
