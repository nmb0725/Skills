#!/usr/bin/env python3
"""scan_review.py — 只读扫描 review/ 信箱、议题聚合、STATUS 漂移与完整性检查。

用法（双端通用，零第三方依赖）：
  python scan_review.py <repo_path> [--json] [--tail 30]
  # 也兼容无参数沙箱：把下方 REPO = r'__REPO__' 替换成仓库路径后直接执行。
"""

import argparse
import datetime as dt
import json
import os
import re
import sys

# 兼容无法传 CLI 参数的远端沙箱（替换 __REPO__ 即可）
REPO = r'__REPO__'

VALID_STATUSES = {'待对方', '进行中', '待验收', '已关闭'}
LETTER_RE = re.compile(r'^(\d{4})-(request|plan|ack|delivery|review|objection|correction|note)-.+\.md$')
LOOSE_LETTER_RE = re.compile(r'^(\d{4})-.+\.md$')
DATE_RE = re.compile(r'^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s+([+-]\d{2}):?(\d{2})$')
DEFAULT_TZ = dt.timezone(dt.timedelta(hours=8))

ISSUES_START = '<!-- AUTO-ISSUES-START -->'
ISSUES_END = '<!-- AUTO-ISSUES-END -->'
CLOSED_START = '<!-- AUTO-CLOSED-START -->'
CLOSED_END = '<!-- AUTO-CLOSED-END -->'


def read_text(path):
    with open(path, 'r', encoding='utf-8-sig', errors='replace') as fh:
        return fh.read()


def strip_inline_comment(value, key=''):
    """剥离 YAML 行内 # 注释（仅剥离前面有空白的 #），同时标记是否发现行内注释。

    在「针对」字段中允许 `PR #12` / `issue #42` 这类 `#数字` 引用，不误判为行内注释。
    """
    had_comment = False
    if key == '针对':
        # 仅当空白后的 # 不是紧跟纯数字的 issue/PR 引用时视为行内注释
        m = re.search(r'\s+#(?!\d+\b).*$', value)
    else:
        m = re.search(r'\s+#.*$', value)
    if m:
        had_comment = True
        value = value[:m.start()]
    return value.strip(), had_comment


def _strip_comments_and_fences(text):
    """剥离 HTML 注释与围栏代码块，避免标题提取被注释或示例干扰。"""
    no_html = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    return re.sub(r'(?m)^```[^\n]*\n.*?^```[ \t]*$', '', no_html, flags=re.S)


def parse_frontmatter(text):
    norm = text.replace('\r\n', '\n')
    if norm.startswith('\ufeff'):
        norm = norm[1:]
    m = re.match(r'^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)', norm, re.S)
    meta = {}
    inline_comments = []
    body = norm
    if m:
        body = norm[m.end():]
        for line in m.group(1).splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue
            if ':' in line:
                k, v = line.split(':', 1)
                key = k.strip()
                clean_v, had_c = strip_inline_comment(v.strip(), key=key)
                meta[key] = clean_v
                if had_c:
                    inline_comments.append(key)
    clean_body = _strip_comments_and_fences(body)
    h = re.search(r'^#\s+(.+)$', clean_body, re.M)
    title = h.group(1).strip() if h else ''
    has_fm = bool(m) and bool(meta)
    return meta, title, has_fm, inline_comments


def parse_dt(date_str):
    if not date_str:
        return None
    m = DATE_RE.match(date_str.strip())
    if not m:
        return None
    ymd, hm, tzh, tzm = m.groups()
    try:
        sign = 1 if tzh[0] == '+' else -1
        offset = dt.timedelta(hours=sign * int(tzh[1:]), minutes=sign * int(tzm))
        tz = dt.timezone(offset)
        return dt.datetime.strptime(f'{ymd} {hm}', '%Y-%m-%d %H:%M').replace(tzinfo=tz)
    except ValueError:
        return None


def infer_sender(side, meta):
    direction = meta.get('方向', '')
    if 'reviewer' in direction and 'maintainer' in direction:
        if direction.index('reviewer') < direction.index('maintainer'):
            return '审核方'
        return '维护方'
    if side == 'from-reviewer':
        return '审核方'
    if side == 'from-maintainer':
        return '维护方'
    return '未知'


def infer_ball(status, sender, all_resolved):
    if all_resolved:
        return '无'
    if status == '已关闭':
        # 尚未全部移入 resolved/，球归维护方执行 Step 6 归档
        return '维护方'
    if status == '进行中':
        return sender
    if status in ('待对方', '待验收'):
        if sender == '审核方':
            return '维护方'
        if sender == '维护方':
            return '审核方'
    return '待确认'


def resolve_git_dir(repo):
    g = os.path.join(repo, '.git')
    if os.path.isdir(g):
        return g
    if os.path.isfile(g):
        content = read_text(g).strip()
        if content.startswith('gitdir:'):
            raw = content.split(':', 1)[1].strip()
            return raw if os.path.isabs(raw) else os.path.normpath(os.path.join(repo, raw))
    return None


def _collect_loose_tags(common_dir):
    tags_dir = os.path.join(common_dir, 'refs', 'tags')
    found = []
    if not os.path.isdir(tags_dir):
        return found
    for root, _dirs, files in os.walk(tags_dir):
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, tags_dir).replace('\\', '/')
            sha = read_text(full).strip()[:12]
            if sha:
                found.append(f'{sha} refs/tags/{rel}')
    return found


def read_git_info(repo):
    info = {'head': None, 'commit': None, 'refs_sample': ''}
    gdir = resolve_git_dir(repo)
    if not gdir or not os.path.isdir(gdir):
        return info
    common_file = os.path.join(gdir, 'commondir')
    common_dir = gdir
    if os.path.isfile(common_file):
        rel = read_text(common_file).strip()
        common_dir = rel if os.path.isabs(rel) else os.path.normpath(os.path.join(gdir, rel))

    head_path = os.path.join(gdir, 'HEAD')
    if os.path.exists(head_path):
        head = read_text(head_path).strip()
        info['head'] = head
        if head.startswith('ref:'):
            ref_rel = head[4:].strip()
            ref_path = os.path.join(gdir, *ref_rel.split('/'))
            if os.path.exists(ref_path):
                info['commit'] = read_text(ref_path).strip()[:12]
            else:
                alt_ref = os.path.join(common_dir, *ref_rel.split('/'))
                if os.path.exists(alt_ref):
                    info['commit'] = read_text(alt_ref).strip()[:12]
            packed = os.path.join(common_dir, 'packed-refs')
            packed_lines = []
            if os.path.exists(packed):
                raw_packed = read_text(packed).splitlines()
                packed_lines = [
                    ln for ln in raw_packed
                    if 'tags/' in ln or 'remotes/' in ln
                ]
                if not info['commit']:
                    for ln in raw_packed:
                        if ln.endswith(' ' + ref_rel):
                            info['commit'] = ln.split()[0][:12]
                            break
            loose_tags = _collect_loose_tags(common_dir)
            combined = loose_tags + packed_lines
            if combined:
                # 优先展示最新的松散 tag 以及末尾较新的 packed refs
                info['refs_sample'] = '\n'.join(combined[-40:])[:1500]
        else:
            info['commit'] = head[:12]
    return info


def _split_md_row(line):
    """按未转义的 | 切分 Markdown 表格行，兼容标题中的 \\|。"""
    s = line.strip()
    if not (s.startswith('|') and s.endswith('|')):
        return None
    inner = s[1:-1]
    cells = re.split(r'(?<!\\)\|', inner)
    return [c.replace(r'\|', '|').strip() for c in cells]


def extract_status_tables(status_text):
    """分别提取 STATUS.md 中「在途议题」与「已关闭议题」表的已登记记录，用于精确漂移检测。"""
    norm = status_text.replace('\r\n', '\n')
    active = {}
    closed = {}

    def _parse_section(text, target, is_closed):
        for line in text.splitlines():
            cells = _split_md_row(line)
            if not cells or not re.fullmatch(r'\d{4}', cells[0]):
                continue
            issue_no = cells[0]
            if is_closed:
                # | 议题 | 标题 | 关闭时间(+08:00) | 最后一封 | 往来位置 |
                target[issue_no] = {
                    'title': cells[1] if len(cells) > 1 else '',
                    'closed_at': cells[2] if len(cells) > 2 else '',
                    'last_no': cells[3] if len(cells) > 3 else '',
                }
            else:
                # | 议题 | 标题 | 状态 | 球在谁那 | 最后一封 | 最后动作(+08:00) |
                target[issue_no] = {
                    'title': cells[1] if len(cells) > 1 else '',
                    'status': cells[2] if len(cells) > 2 else '',
                    'ball': cells[3] if len(cells) > 3 else '',
                    'last_no': cells[4] if len(cells) > 4 else '',
                }

    m_act = re.search(re.escape(ISSUES_START) + r'(.*?)' + re.escape(ISSUES_END), norm, re.S)
    m_cls = re.search(re.escape(CLOSED_START) + r'(.*?)' + re.escape(CLOSED_END), norm, re.S)
    if m_act or m_cls:
        if m_act:
            _parse_section(m_act.group(1), active, is_closed=False)
        if m_cls:
            _parse_section(m_cls.group(1), closed, is_closed=True)
        return active, closed

    # 回退：按二级标题区分
    mode = None
    for line in norm.splitlines():
        if re.match(r'^##\s+.*在途', line):
            mode = 'active'
            continue
        if re.match(r'^##\s+.*已关闭', line):
            mode = 'closed'
            continue
        if re.match(r'^##\s+', line):
            mode = None
            continue
        if mode == 'active':
            _parse_section(line, active, is_closed=False)
        elif mode == 'closed':
            _parse_section(line, closed, is_closed=True)
    return active, closed


def format_status_display(text, tail_closed=15):
    """完整保留「在途议题」「当前快照」「结构变动记录」，仅当已关闭表过长时折叠旧行。"""
    norm = text.replace('\r\n', '\n')
    m_cls = re.search(re.escape(CLOSED_START) + r'(.*?)' + re.escape(CLOSED_END), norm, re.S)
    if not m_cls:
        return norm, False
    block_lines = m_cls.group(1).strip('\n').splitlines()
    # 表头 2 行 + 数据行
    if len(block_lines) <= tail_closed + 4:
        return norm, False
    header = block_lines[:2]
    rows = block_lines[2:]
    omitted = len(rows) - tail_closed
    compact_block = '\n'.join(
        header
        + [f'| ... | （已省略更早的 {omitted} 条已关闭议题，完整保留最近 {tail_closed} 条） | ... | ... | ... |']
        + rows[-tail_closed:]
    )
    replacement = f'{CLOSED_START}\n{compact_block}\n{CLOSED_END}'
    new_text = norm[:m_cls.start()] + replacement + norm[m_cls.end():]
    return new_text, True


def format_auth_display(text, tail_rows=30):
    """完整保留 AUTH-LOG 顶部规则与底部预告区，仅在台账数据行过多时省略较早记录。"""
    norm = text.replace('\r\n', '\n')
    lines = norm.splitlines()
    # 定位台账表格数据行区间
    table_start = None
    for idx, ln in enumerate(lines):
        if re.match(r'^\|\s*---', ln):
            table_start = idx + 1
            break
    if table_start is None:
        if len(lines) <= tail_rows + 25:
            return norm, False
        head = lines[:20]
        tail = lines[-tail_rows:]
        omitted = len(lines) - len(head) - len(tail)
        return '\n'.join(head + [f'...（已省略中间 {omitted} 行，完整保留末尾 {tail_rows} 行）...'] + tail), True

    table_end = table_start
    while table_end < len(lines) and (lines[table_end].lstrip().startswith('|') or not lines[table_end].strip()):
        table_end += 1
    # 退回末尾空行
    while table_end > table_start and not lines[table_end - 1].strip():
        table_end -= 1

    rows = lines[table_start:table_end]
    if len(rows) <= tail_rows + 5:
        return norm, False
    omitted = len(rows) - tail_rows
    new_lines = (
        lines[:table_start]
        + [f'...（已省略较早的 {omitted} 条授权记录，完整保留末尾 {tail_rows} 条）...']
        + rows[-tail_rows:]
        + lines[table_end:]
    )
    return '\n'.join(new_lines), True


def scan_repo(repo, tail_lines=30, now=None):
    now = now or dt.datetime.now(DEFAULT_TZ)
    review_dir = os.path.join(repo, 'review')
    if not os.path.isdir(review_dir):
        return {'exists': False, 'review_dir': review_dir}

    letters = []
    missing_dirs = []
    for side in ('from-reviewer', 'from-maintainer', 'resolved'):
        p = os.path.join(review_dir, side)
        if not os.path.isdir(p):
            # resolved/ 是按需创建的目录，刚初始化仓库时不存在属于正常现象
            if side != 'resolved':
                missing_dirs.append(side)
            continue
        for fname in sorted(os.listdir(p)):
            m_loose = LOOSE_LETTER_RE.match(fname)
            if not m_loose:
                continue
            no = m_loose.group(1)
            full = os.path.join(p, fname)
            if not os.path.isfile(full):
                continue
            body = read_text(full)
            meta, title, has_fm, inline_comments = parse_frontmatter(body)
            non_empty = [ln.strip() for ln in body.splitlines() if ln.strip()]
            last = non_empty[-1] if non_empty else ''
            has_end = bool(re.fullmatch(r'——\s*' + re.escape(no) + r'\s*全文完\s*——', last))
            m_strict = LETTER_RE.match(fname)
            strict_name = bool(m_strict)
            ltype = m_strict.group(2) if m_strict else None
            mtime_ts = os.path.getmtime(full)
            mtime_dt = dt.datetime.fromtimestamp(mtime_ts, DEFAULT_TZ)
            parsed_date = parse_dt(meta.get('日期', ''))
            future_skew_min = None
            if parsed_date:
                diff_min = round((parsed_date - now).total_seconds() / 60.0, 1)
                if diff_min > 10.0:
                    future_skew_min = diff_min
            replaces = []
            if ltype == 'correction':
                clean_body = re.sub(r'<!--.*?-->', '', body, flags=re.S)
                replaces = sorted(set(re.findall(r'替代\s*[:：]\s*(\d{4})', clean_body)))
            letters.append({
                'no': no,
                'side': side,
                'file': fname,
                'type': ltype,
                'strict_name': strict_name,
                'meta': meta,
                'title': title,
                'fm': has_fm,
                'end': has_end,
                'inline_comments': inline_comments,
                'mtime': mtime_dt.strftime('%Y-%m-%d %H:%M:%S %z'),
                'future_skew_min': future_skew_min,
                'sender': infer_sender(side, meta),
                'replaces': replaces,
                'superseded_by': [],
            })

    # 记录 correction 替代关系
    superseded_map = {}
    for l in letters:
        for old_no in l['replaces']:
            superseded_map.setdefault(old_no, []).append(l['no'])
    for l in letters:
        if l['no'] in superseded_map:
            l['superseded_by'] = superseded_map[l['no']]

    nums = {}
    for l in letters:
        nums.setdefault(l['no'], []).append(f"{l['side']}/{l['file']}")
    max_no = max([int(k) for k in nums] or [0])
    duplicates = {k: v for k, v in nums.items() if len(v) > 1}
    incomplete = [
        f"{l['side']}/{l['file']}"
        for l in letters
        if not (l['fm'] and l['end']) and not l['superseded_by']
    ]
    superseded_incomplete = [
        f"{l['side']}/{l['file']} (已被 {','.join(l['superseded_by'])} 替代)"
        for l in letters
        if not (l['fm'] and l['end']) and l['superseded_by']
    ]
    open_rev = [l['file'] for l in letters if l['side'] == 'from-reviewer']

    # 议题聚合
    issues_map = {}
    for l in sorted(letters, key=lambda x: (int(x['no']), x['side'])):
        issue_no = l['meta'].get('议题') or l['no']
        if not re.fullmatch(r'\d{4}', issue_no):
            issue_no = l['no']
        issues_map.setdefault(issue_no, []).append(l)

    issues = []
    for issue_no in sorted(issues_map.keys(), key=int):
        chain = issues_map[issue_no]
        first = chain[0]
        latest = chain[-1]
        all_resolved = all(item['side'] == 'resolved' for item in chain)
        any_resolved = any(item['side'] == 'resolved' for item in chain)
        partial_resolved = any_resolved and not all_resolved
        status = '已关闭' if all_resolved else (latest['meta'].get('状态请求') or '未知')
        pending_archive = (not all_resolved) and (status == '已关闭')
        ball = infer_ball(status, latest['sender'], all_resolved)
        raw_title = first['title'] or first['file']
        clean_title = re.sub(r'^\d{4}\s*[｜|:-]\s*', '', raw_title).strip() or raw_title
        issues.append({
            'issue': issue_no,
            'title': clean_title,
            'status': status,
            'ball': ball,
            'last_no': latest['no'],
            'last_side': latest['side'],
            'last_sender': latest['sender'],
            'last_date': latest['meta'].get('日期', '-'),
            'count': len(chain),
            'all_resolved': all_resolved,
            'partial_resolved': partial_resolved,
            'pending_archive': pending_archive,
        })

    # 检查 evidence/
    evidence_dir = os.path.join(review_dir, 'evidence')
    evidence_files = []
    evidence_incomplete = []
    if os.path.isdir(evidence_dir):
        for ef in sorted(os.listdir(evidence_dir)):
            full = os.path.join(evidence_dir, ef)
            if not os.path.isfile(full):
                continue
            evidence_files.append(ef)
            if ef.endswith(('.txt', '.md', '.log')):
                txt = read_text(full)
                non_empty = [ln.strip() for ln in txt.splitlines() if ln.strip()]
                last = non_empty[-1] if non_empty else ''
                if not re.fullmatch(r'——\s*证据完\s*——', last):
                    evidence_incomplete.append(ef)

    # 读取 STATUS / AUTH-LOG / PROCESS 并检测 STATUS 漂移 + 快照 24h 过期
    status_path = os.path.join(review_dir, 'STATUS.md')
    auth_path = os.path.join(review_dir, 'AUTH-LOG.md')
    process_path = os.path.join(review_dir, 'PROCESS.md')

    status_content = read_text(status_path) if os.path.exists(status_path) else None
    auth_content = read_text(auth_path) if os.path.exists(auth_path) else None
    process_bytes = os.path.getsize(process_path) if os.path.exists(process_path) else None

    status_drift = []
    snapshot_expired = None
    if status_content is not None:
        rec_active, rec_closed = extract_status_tables(status_content)
        actual_active_ids = set()
        actual_closed_ids = set()
        for iss in issues:
            ino = iss['issue']
            if iss['all_resolved']:
                actual_closed_ids.add(ino)
                if ino in rec_active:
                    status_drift.append(f"议题 {ino} 已全部移入 resolved/，但仍停留在 STATUS.md 在途议题表")
                elif ino not in rec_closed:
                    status_drift.append(f"议题 {ino} 已关闭但未出现在 STATUS.md 已关闭议题表")
                elif rec_closed[ino]['last_no'] != iss['last_no']:
                    status_drift.append(
                        f"已关闭议题 {ino} 最后一封漂移：STATUS={rec_closed[ino]['last_no']}，实际={iss['last_no']}"
                    )
            else:
                actual_active_ids.add(ino)
                if ino not in rec_active:
                    status_drift.append(f"议题 {ino} 未出现在 STATUS.md 在途议题表（状态={iss['status']}，球={iss['ball']}）")
                else:
                    rec = rec_active[ino]
                    diffs = []
                    if rec['status'] != iss['status']:
                        diffs.append(f"状态(STATUS={rec['status']} vs 信={iss['status']})")
                    if rec['ball'] != iss['ball']:
                        diffs.append(f"球(STATUS={rec['ball']} vs 信={iss['ball']})")
                    if rec['last_no'] != iss['last_no']:
                        diffs.append(f"最后一封(STATUS={rec['last_no']} vs 信={iss['last_no']})")
                    if diffs:
                        status_drift.append(f"议题 {ino} 漂移：" + '、'.join(diffs))
        for stale in sorted(set(rec_active.keys()) - actual_active_ids - actual_closed_ids):
            status_drift.append(f"STATUS.md 在途表残留未知议题 {stale}")
        for stale in sorted(set(rec_closed.keys()) - actual_closed_ids):
            if stale in actual_active_ids:
                status_drift.append(f"议题 {stale} 仍在途，但错误出现在 STATUS.md 已关闭表")
            else:
                status_drift.append(f"STATUS.md 已关闭表残留未知议题 {stale}")

        m_snap = re.search(r'采集时间[^\d]*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}\s+[+-]\d{2}:?\d{2})', status_content)
        if m_snap:
            snap_dt = parse_dt(m_snap.group(1))
            if snap_dt:
                age_h = round((now - snap_dt).total_seconds() / 3600.0, 1)
                snapshot_expired = {
                    'collected_at': m_snap.group(1),
                    'age_hours': age_h,
                    'expired_24h': age_h > 24.0,
                }

    auth_display, auth_truncated = (
        format_auth_display(auth_content, tail_rows=tail_lines) if auth_content is not None else (None, False)
    )
    status_display, status_truncated = (
        format_status_display(status_content, tail_closed=min(tail_lines, 15)) if status_content is not None else (None, False)
    )

    ga_path = os.path.join(repo, '.gitattributes')
    gitattributes = read_text(ga_path).strip() if os.path.exists(ga_path) else None

    return {
        'exists': True,
        'repo': repo,
        'missing_dirs': missing_dirs,
        'letters': letters,
        'issues': issues,
        'max_no': f'{max_no:04d}',
        'next_no': f'{max_no + 1:04d}',
        'duplicate_numbers': duplicates,
        'incomplete_letters': incomplete,
        'superseded_incomplete': superseded_incomplete,
        'reviewer_letters_not_resolved': open_rev,
        'evidence_files': evidence_files,
        'evidence_incomplete': evidence_incomplete,
        'status_drift': status_drift,
        'snapshot_expired': snapshot_expired,
        'process_bytes': process_bytes,
        'status_content': status_display,
        'status_truncated': status_truncated,
        'auth_content': auth_display,
        'auth_truncated': auth_truncated,
        'gitattributes': gitattributes,
        'git': read_git_info(repo),
    }


def print_human(data):
    if not data['exists']:
        print('NO_REVIEW_DIR', data['review_dir'])
        return
    if data['missing_dirs']:
        print('MISSING_DIRS', ', '.join(data['missing_dirs']))

    print('LETTERS（按编号；resolved 也计入编号空间）:')
    for l in sorted(data['letters'], key=lambda x: (int(x['no']), x['side'])):
        md = l['meta']
        print(
            f"  {l['no']} {l['side']:<16} {l['file']}  | 议题={md.get('议题', '-')} "
            f"回复={md.get('回复', '-')} 状态请求={md.get('状态请求', '-')} 日期={md.get('日期', '-')}"
        )
        print(f"       {l['title'][:90]}")
        extras = []
        if l['inline_comments']:
            extras.append(f"frontmatter含行内注释={l['inline_comments']}")
        if not l['strict_name']:
            extras.append('文件名非标准type')
        if l['future_skew_min'] is not None:
            extras.append(f"日期超前当前时间={l['future_skew_min']}min（疑似预估时间或时钟偏快）")
        if l['superseded_by']:
            extras.append(f"已被 {','.join(l['superseded_by'])} 替代")
        extra_str = ('  ⚠ ' + '; '.join(extras)) if extras else ''
        print(
            f"       完整性: frontmatter={'ok' if l['fm'] else 'MISSING'} "
            f"结束行={'ok' if l['end'] else 'MISSING'}  mtime={l['mtime']}{extra_str}"
        )

    print('\nISSUES（议题聚合视图）:')
    if not data['issues']:
        print('  (无议题)')
    for iss in data['issues']:
        warns = []
        if iss['partial_resolved']:
            warns.append('部分信件未移入resolved')
        if iss['pending_archive']:
            warns.append('已请求关闭，待维护方整串移入resolved')
        warn = ('  ⚠ ' + '；'.join(warns)) if warns else ''
        print(
            f"  议题 {iss['issue']} | 状态={iss['status']:<4} | 球={iss['ball']:<4} | "
            f"最后一封={iss['last_no']}({iss['last_sender']}) | 共{iss['count']}封 | {iss['title'][:60]}{warn}"
        )

    print(f"\nMAX_NO {data['max_no']} → NEXT {data['next_no']}")
    print('DUPLICATE_NUMBERS', data['duplicate_numbers'] or 'none')
    print('INCOMPLETE_LETTERS', data['incomplete_letters'] or 'none')
    if data['superseded_incomplete']:
        print('SUPERSEDED_INCOMPLETE', data['superseded_incomplete'])
    print('REVIEWER_LETTERS_NOT_RESOLVED', data['reviewer_letters_not_resolved'] or 'none')
    print('STATUS_DRIFT', data['status_drift'] or 'none')
    if data['snapshot_expired']:
        s = data['snapshot_expired']
        flag = '⚠ 已超24h（新计划/go-no-go前须重采）' if s['expired_24h'] else 'fresh'
        print(f"SNAPSHOT_AGE {s['collected_at']} ({s['age_hours']}h) -> {flag}")
    if data['evidence_files']:
        print('EVIDENCE', data['evidence_files'])
        if data['evidence_incomplete']:
            print('EVIDENCE_INCOMPLETE', data['evidence_incomplete'])

    if data['process_bytes'] is not None:
        print('PROCESS.md', data['process_bytes'], 'bytes')
    if data['status_content'] is not None:
        print('===== STATUS.md')
        print(data['status_content'])
    if data['auth_content'] is not None:
        print('===== AUTH-LOG.md')
        print(data['auth_content'])

    print('GITATTRIBUTES', data['gitattributes'] or 'none')
    git = data['git']
    if git['head']:
        print('GIT_HEAD', git['head'])
    if git['commit']:
        print('HEAD_COMMIT', git['commit'])
    if git['refs_sample']:
        print(git['refs_sample'].rstrip())


def main(argv=None):
    parser = argparse.ArgumentParser(description='只读扫描 review/ 协同信箱')
    parser.add_argument('repo', nargs='?', help='目标仓库根目录路径（默认使用 REPO 常量或当前目录）')
    parser.add_argument('--json', action='store_true', dest='as_json', help='以 JSON 格式输出')
    parser.add_argument('--tail', type=int, default=30, help='AUTH-LOG/已关闭表超长时保留的末尾行数（默认 30）')
    args = parser.parse_args(argv)

    if args.repo:
        repo = os.path.abspath(args.repo)
    elif REPO and REPO != '__REPO__':
        repo = os.path.abspath(REPO)
    else:
        repo = os.getcwd()

    data = scan_repo(repo, tail_lines=args.tail)
    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print_human(data)
    return 0


if __name__ == '__main__':
    sys.exit(main())
