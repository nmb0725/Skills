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


def read_text(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        return fh.read()


def strip_inline_comment(value):
    """剥离 YAML 行内 # 注释（仅剥离前面有空白的 #），同时标记是否发现行内注释。"""
    had_comment = False
    m = re.search(r'\s+#.*$', value)
    if m:
        had_comment = True
        value = value[:m.start()]
    return value.strip(), had_comment


def parse_frontmatter(text):
    norm = text.replace('\r\n', '\n')
    m = re.match(r'^---\s*\n(.*?)\n---\s*\n', norm, re.S)
    meta = {}
    inline_comments = []
    if m:
        for line in m.group(1).splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue
            if ':' in line:
                k, v = line.split(':', 1)
                clean_v, had_c = strip_inline_comment(v.strip())
                key = k.strip()
                meta[key] = clean_v
                if had_c:
                    inline_comments.append(key)
    h = re.search(r'^#\s+(.+)$', norm, re.M)
    title = h.group(1).strip() if h else ''
    has_fm = norm.startswith('---\n') and bool(meta)
    return meta, title, has_fm, inline_comments


def parse_dt(date_str):
    if not date_str:
        return None
    m = DATE_RE.match(date_str.strip())
    if not m:
        return None
    ymd, hm, tzh, tzm = m.groups()
    sign = 1 if tzh[0] == '+' else -1
    offset = dt.timedelta(hours=sign * int(tzh[1:]), minutes=sign * int(tzm))
    tz = dt.timezone(offset)
    return dt.datetime.strptime(f'{ymd} {hm}', '%Y-%m-%d %H:%M').replace(tzinfo=tz)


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
    if all_resolved or status == '已关闭':
        return '无'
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


def read_git_info(repo):
    info = {'head': None, 'commit': None, 'refs_sample': ''}
    gdir = resolve_git_dir(repo)
    if not gdir or not os.path.isdir(gdir):
        return info
    head_path = os.path.join(gdir, 'HEAD')
    if os.path.exists(head_path):
        head = read_text(head_path).strip()
        info['head'] = head
        if head.startswith('ref:'):
            ref_rel = head[4:].strip()
            ref_path = os.path.join(gdir, *ref_rel.split('/'))
            # git worktree 的公共 refs 在 commondir 下
            common_file = os.path.join(gdir, 'commondir')
            common_dir = gdir
            if os.path.isfile(common_file):
                rel = read_text(common_file).strip()
                common_dir = rel if os.path.isabs(rel) else os.path.normpath(os.path.join(gdir, rel))
            if os.path.exists(ref_path):
                info['commit'] = read_text(ref_path).strip()[:12]
            else:
                alt_ref = os.path.join(common_dir, *ref_rel.split('/'))
                if os.path.exists(alt_ref):
                    info['commit'] = read_text(alt_ref).strip()[:12]
            packed = os.path.join(common_dir, 'packed-refs')
            if os.path.exists(packed):
                lines = [
                    ln for ln in read_text(packed).splitlines(True)
                    if 'tags/' in ln or 'remotes/' in ln or ln.startswith('^')
                ]
                info['refs_sample'] = ''.join(lines)[:1500]
                if not info['commit']:
                    for ln in read_text(packed).splitlines():
                        if ln.endswith(' ' + ref_rel):
                            info['commit'] = ln.split()[0][:12]
                            break
        else:
            info['commit'] = head[:12]
    return info


def extract_status_issues(status_text):
    """从 STATUS.md 表格中提取已登记的议题号与状态，用于漂移检测。"""
    found = {}
    for line in status_text.splitlines():
        m = re.match(r'^\|\s*(\d{4})\s*\|([^|]*)\|([^|]*)\|', line)
        if m:
            found[m.group(1)] = {
                'col2': m.group(2).strip(),
                'col3': m.group(3).strip(),
            }
    return found


def tail_table_file(text, tail_lines=30):
    """保留文档开头表头/规则，若超长则截断中间并完整保留末尾 tail_lines 行。"""
    lines = text.splitlines()
    if len(lines) <= tail_lines + 25:
        return text, False
    head = lines[:20]
    tail = lines[-tail_lines:]
    omitted = len(lines) - len(head) - len(tail)
    combined = '\n'.join(head + [f'...（已省略中间 {omitted} 行，完整保留末尾 {tail_lines} 行）...'] + tail)
    return combined, True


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
            strict_name = bool(LETTER_RE.match(fname))
            mtime_ts = os.path.getmtime(full)
            mtime_dt = dt.datetime.fromtimestamp(mtime_ts, DEFAULT_TZ)
            parsed_date = parse_dt(meta.get('日期', ''))
            clock_skew_min = None
            if parsed_date:
                clock_skew_min = round((mtime_dt - parsed_date).total_seconds() / 60.0, 1)
            letters.append({
                'no': no,
                'side': side,
                'file': fname,
                'strict_name': strict_name,
                'meta': meta,
                'title': title,
                'fm': has_fm,
                'end': has_end,
                'inline_comments': inline_comments,
                'mtime': mtime_dt.strftime('%Y-%m-%d %H:%M:%S %z'),
                'clock_skew_min': clock_skew_min,
                'sender': infer_sender(side, meta),
            })

    nums = {}
    for l in letters:
        nums.setdefault(l['no'], []).append(f"{l['side']}/{l['file']}")
    max_no = max([int(k) for k in nums] or [0])
    duplicates = {k: v for k, v in nums.items() if len(v) > 1}
    incomplete = [f"{l['side']}/{l['file']}" for l in letters if not (l['fm'] and l['end'])]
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
        ball = infer_ball(status, latest['sender'], all_resolved)
        # 标题优先取首封信去掉前缀编号后的标题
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
            if ef.endswith('.txt') or ef.endswith('.md') or ef.endswith('.log'):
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
        recorded = extract_status_issues(status_content)
        for iss in issues:
            rec = recorded.get(iss['issue'])
            if not rec:
                status_drift.append(f"议题 {iss['issue']} 未出现在 STATUS.md（实际状态={iss['status']}，球={iss['ball']}）")
            elif not iss['all_resolved'] and rec['col3'] != iss['status']:
                status_drift.append(f"议题 {iss['issue']} 状态漂移：STATUS={rec['col3']}，最新信={iss['status']}")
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

    auth_display, auth_truncated = (tail_table_file(auth_content, tail_lines) if auth_content is not None else (None, False))
    status_display, status_truncated = (tail_table_file(status_content, tail_lines) if status_content is not None else (None, False))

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
        if l['clock_skew_min'] is not None and abs(l['clock_skew_min']) > 120:
            extras.append(f"日期与mtime偏差={l['clock_skew_min']}min")
        extra_str = ('  ⚠ ' + '; '.join(extras)) if extras else ''
        print(
            f"       完整性: frontmatter={'ok' if l['fm'] else 'MISSING'} "
            f"结束行={'ok' if l['end'] else 'MISSING'}  mtime={l['mtime']}{extra_str}"
        )

    print('\nISSUES（议题聚合视图）:')
    if not data['issues']:
        print('  (无议题)')
    for iss in data['issues']:
        warn = '  ⚠ 部分信件未移入resolved' if iss['partial_resolved'] else ''
        print(
            f"  议题 {iss['issue']} | 状态={iss['status']:<4} | 球={iss['ball']:<4} | "
            f"最后一封={iss['last_no']}({iss['last_sender']}) | 共{iss['count']}封 | {iss['title'][:60]}{warn}"
        )

    print(f"\nMAX_NO {data['max_no']} → NEXT {data['next_no']}")
    print('DUPLICATE_NUMBERS', data['duplicate_numbers'] or 'none')
    print('INCOMPLETE_LETTERS', data['incomplete_letters'] or 'none')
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
    parser.add_argument('--tail', type=int, default=30, help='AUTH-LOG/STATUS 超长时保留的末尾行数（默认 30）')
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
