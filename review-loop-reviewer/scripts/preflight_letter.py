#!/usr/bin/env python3
"""preflight_letter.py — 双端通用的发信前预检脚本（支持无参沙箱独立运行）。

检查项：
  1. 目录与文件名格式（严格一层目录 review/from-{reviewer,maintainer}/NNNN-<type>-<slug>.md），
     角色与方向、信件 type 匹配
  2. 编号冲突与连续性检查（扫描 from-reviewer / from-maintainer / resolved 三处）
  3. YAML frontmatter 必填字段、状态请求合法值、日期格式(+08:00)、无行内 # 注释、无模板占位符
  4. 末行完整性标识（—— NNNN 全文完 ——）
  5. 类型专项检查：correction 含「替代：」、delivery 必填非空「我明确没做到的」、review 须选定结论
  6. 跨信路径引用提醒（建议写编号而非 from-*/NNNN 路径，防止移入 resolved 后断链）
  7. 敏感信息泄露扫描（私钥、token、AKIA、Bearer、带密连接串、明文密码，白名单放行脱敏占位符）
  8. 连带检查本信引用的 review/evidence/ 文件存在性、结束行（—— 证据完 ——）与敏感信息
  9. 涉生产动作提示与模板残留拦截

用法：
  python preflight_letter.py <repo_path> <letter_path>
  # 也兼容无法传 CLI 参数的远端沙箱：把下方 REPO / LETTER 替换成实际路径后直接执行。
"""

import argparse
import datetime as dt
import os
import re
import sys

# 兼容无法传 CLI 参数的远端沙箱（替换占位值即可直接执行）
REPO = r'__REPO__'
LETTER = r'__LETTER__'

try:
    if '__file__' in globals():
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import scan_review  # noqa: E402
except ImportError:
    scan_review = None

VALID_STATUSES = {'待对方', '进行中', '待验收', '已关闭'}
REQUIRED_FM_KEYS = ('编号', '议题', '方向', '日期', '针对', '状态请求')
ALLOWED_TYPES = ('request', 'plan', 'ack', 'delivery', 'review', 'objection', 'correction', 'note')
REVIEWER_ALLOWED_TYPES = {'plan', 'review', 'objection', 'correction', 'note'}
MAINTAINER_ALLOWED_TYPES = {'request', 'ack', 'delivery', 'objection', 'correction', 'note'}
FILENAME_RE = re.compile(r'^(\d{4})-(' + '|'.join(ALLOWED_TYPES) + r')-([a-zA-Z0-9._-]+)\.md$')
LOOSE_LETTER_RE = re.compile(r'^(\d{4})-.+\.md$')
DATE_RE = re.compile(r'^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s+([+-]\d{2}):?(\d{2})$')

# 脱敏占位符白名单：维护方按要求脱敏后不应被误杀
REDACTED_VALUE_RE = re.compile(
    r'^(?:'
    r'<[^>]+>|'          # <REDACTED>, <PASSWORD>
    r'\$\{[^}]+\}|'      # ${DB_PASS}
    r'\$[A-Z0-9_]+|'     # $DB_PASS
    r'\*{3,}|'           # ***, ******
    r'x{3,}|'            # xxx, xxxx
    r'redacted|masked|placeholder|changeme|example|dummy|sample|test[_-]?(?:pass|secret)?|'
    r'your[_-][a-z0-9_-]+'
    r')$',
    re.I,
)

SECRET_PATTERNS = [
    ('PRIVATE KEY', re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----'), False),
    ('GitHub Token', re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b'), False),
    ('GitHub Fine-Grained PAT', re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}\b'), False),
    ('AWS Access Key', re.compile(r'\bAKIA[0-9A-Z]{16}\b'), False),
    ('Google API Key', re.compile(r'\bAIza[0-9A-Za-z\-_]{35}\b'), False),
    ('OpenAI/API Secret Key', re.compile(r'\bsk-[A-Za-z0-9_-]{20,}\b'), False),
    ('Slack Token', re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b'), False),
    ('Bearer Token', re.compile(r'(?i)Authorization\s*:\s*Bearer\s+([A-Za-z0-9._\-]{20,})'), True),
    ('Database Credential URL', re.compile(r'(?i)\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^:\s/]*:([^@\s]{4,})@'), True),
    ('Hardcoded Password (quoted)', re.compile(r'(?i)\b(?:password|passwd|sudo_pass|api_secret)\s*[:=]\s*["\']([^"\']{4,})["\']'), True),
    ('Hardcoded Secret (unquoted)', re.compile(r'(?i)\b(?:sudo_pass|api_secret|db_password)\s*[:=]\s*([^\s"\'`#;]{6,})'), True),
]

PLACEHOLDER_PATTERNS = [
    ('模板编号占位符 NNNN', re.compile(r'(?m)^(?:编号|议题|回复):\s*NNNN\b')),
    ('模板日期占位符 YYYY-MM-DD', re.compile(r'(?m)^日期:\s*YYYY-MM-DD')),
    ('模板「针对」占位符 0000', re.compile(r'(?m)^针对:\s*0000\s*$')),
    ('未填标题占位符', re.compile(r'(?m)^#\s*(?:NNNN|<一句话)')),
]


def _read_text(path):
    if scan_review is not None:
        return scan_review.read_text(path)
    with open(path, 'r', encoding='utf-8-sig', errors='replace') as fh:
        return fh.read()


def _parse_frontmatter(text):
    if scan_review is not None:
        return scan_review.parse_frontmatter(text)
    norm = text.replace('\r\n', '\n').lstrip('\ufeff')
    m = re.match(r'^---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)', norm, re.S)
    meta = {}
    inline_comments = []
    body = norm
    if m:
        body = norm[m.end():]
        for line in m.group(1).splitlines():
            s = line.strip()
            if not s or s.startswith('#'):
                continue
            if ':' in line:
                k, v = line.split(':', 1)
                key = k.strip()
                val = v.strip()
                cm = re.search(r'\s+#(?!\d+\b).*$', val) if key == '针对' else re.search(r'\s+#.*$', val)
                if cm:
                    inline_comments.append(key)
                    val = val[:cm.start()].strip()
                meta[key] = val
    h = re.search(r'^#\s+(.+)$', body, re.M)
    title = h.group(1).strip() if h else ''
    return meta, title, bool(m) and bool(meta), inline_comments


def _parse_dt(date_str):
    if scan_review is not None:
        return scan_review.parse_dt(date_str)
    if not date_str:
        return None
    m = DATE_RE.match(date_str.strip())
    if not m:
        return None
    ymd, hm, tzh, tzm = m.groups()
    try:
        sign = 1 if tzh[0] == '+' else -1
        tz = dt.timezone(dt.timedelta(hours=sign * int(tzh[1:]), minutes=sign * int(tzm)))
        return dt.datetime.strptime(f'{ymd} {hm}', '%Y-%m-%d %H:%M').replace(tzinfo=tz)
    except ValueError:
        return None


def _list_repo_letters(repo_abs):
    """列举三处目录已有信件，支持在无 scan_review 的独立沙箱中运行。"""
    if scan_review is not None:
        s = scan_review.scan_repo(repo_abs)
        return s['exists'], s.get('letters', [])
    review_dir = os.path.join(repo_abs, 'review')
    if not os.path.isdir(review_dir):
        return False, []
    found = []
    for side in ('from-reviewer', 'from-maintainer', 'resolved'):
        p = os.path.join(review_dir, side)
        if not os.path.isdir(p):
            continue
        for fname in sorted(os.listdir(p)):
            m = LOOSE_LETTER_RE.match(fname)
            if m and os.path.isfile(os.path.join(p, fname)):
                found.append({'no': m.group(1), 'side': side, 'file': fname})
    return True, found


def strip_html_comments(text):
    return re.sub(r'<!--.*?-->', '', text, flags=re.S)


def _mask_fenced_blocks(text):
    """将围栏代码块内部换行数保留并替换为普通占位，防止代码块中的 ## 干扰章节提取。"""
    def _repl(match):
        lines = match.group(0).splitlines()
        return '\n'.join(['```'] + ['[code]'] * max(0, len(lines) - 2) + ['```'])
    return re.sub(r'(?m)^```[^\n]*\n.*?^```[ \t]*$', _repl, text, flags=re.S)


def extract_section(text, heading_keyword):
    norm = strip_html_comments(text.replace('\r\n', '\n'))
    masked = _mask_fenced_blocks(norm)
    m = re.search(r'(?m)^##\s+.*' + re.escape(heading_keyword) + r'.*$', masked)
    if not m:
        return None
    rest = masked[m.end():]
    # 下一个二级标题、文末提醒分隔线、或末行结束标识处停止（不因普通 --- 分隔线提前截断）
    nxt = re.search(r'(?m)^##\s+|^---\s*\n+\s*提醒[:：]|^——\s*\d{4}\s*全文完\s*——', rest)
    return (rest[:nxt.start()] if nxt else rest).strip()


def scan_secrets(text):
    hits = []
    for label, pat, check_redacted in SECRET_PATTERNS:
        for m in pat.finditer(text):
            if check_redacted and m.lastindex:
                val = m.group(1).strip()
                if REDACTED_VALUE_RE.match(val):
                    continue
            hits.append(label)
            break
    return hits


def preflight(repo, letter_path):
    errors = []
    warnings = []

    repo_abs = os.path.abspath(repo)
    letter_abs = os.path.abspath(letter_path)
    if not os.path.isfile(letter_abs):
        return [f'文件不存在: {letter_abs}'], []

    try:
        rel = os.path.relpath(letter_abs, repo_abs).replace('\\', '/')
    except ValueError:
        return [f'信件路径与仓库不在同一盘符或目录下: repo={repo_abs}, letter={letter_abs}'], []

    parts = rel.split('/')
    if len(parts) != 3 or parts[0] != 'review' or parts[1] not in ('from-reviewer', 'from-maintainer'):
        errors.append(
            f'信件必须直接位于 review/from-reviewer/ 或 review/from-maintainer/ 下（不允许嵌套子目录），当前路径: {rel}'
        )
        side = parts[1] if len(parts) >= 2 and parts[0] == 'review' and parts[1] in ('from-reviewer', 'from-maintainer') else None
    else:
        side = parts[1]

    fname = os.path.basename(letter_abs)
    m_fn = FILENAME_RE.match(fname)
    if not m_fn:
        errors.append(
            f'文件名不合规范: {fname}（应为 NNNN-<type>-<slug>.md，type ∈ {"|".join(ALLOWED_TYPES)}，slug 用英文/数字/短横线）'
        )
        no, ltype = (fname[:4] if fname[:4].isdigit() else None), None
    else:
        no, ltype, _slug = m_fn.groups()
        if side == 'from-reviewer' and ltype not in REVIEWER_ALLOWED_TYPES:
            errors.append(f'from-reviewer/ 不允许使用类型 {ltype}（审核方仅允许 {sorted(REVIEWER_ALLOWED_TYPES)}）')
        elif side == 'from-maintainer' and ltype not in MAINTAINER_ALLOWED_TYPES:
            errors.append(f'from-maintainer/ 不允许使用类型 {ltype}（维护方仅允许 {sorted(MAINTAINER_ALLOWED_TYPES)}）')

    raw = _read_text(letter_abs)
    meta, _title, has_fm, inline_comments = _parse_frontmatter(raw)

    # 1. frontmatter 校验
    if not has_fm:
        errors.append('缺少合法的 YAML frontmatter（必须以 --- 开头并包含字段）')
    else:
        for key in REQUIRED_FM_KEYS:
            if not meta.get(key):
                errors.append(f'frontmatter 缺少必填字段: {key}')
        if inline_comments:
            errors.append(f'frontmatter 字段行尾不允许带 # 注释: {inline_comments}')
        if no and meta.get('编号') and meta['编号'] != no:
            errors.append(f"frontmatter 编号({meta['编号']})与文件名前缀({no})不一致")
        if meta.get('议题') and not re.fullmatch(r'\d{4}', meta['议题']):
            errors.append(f"frontmatter 议题号必须是 4 位数字，当前: {meta['议题']}")
        if meta.get('回复') and not re.fullmatch(r'\d{4}', meta['回复']):
            errors.append(f"frontmatter 回复编号必须是 4 位数字（无回复请删除该行），当前: {meta['回复']}")
        if meta.get('状态请求') and meta['状态请求'] not in VALID_STATUSES:
            errors.append(f"frontmatter 状态请求非法: {meta['状态请求']}（仅允许 {sorted(VALID_STATUSES)}）")

        # 方向与目录匹配
        direction = meta.get('方向', '')
        if side == 'from-reviewer' and not re.search(r'reviewer\s*(?:→|->)\s*maintainer', direction):
            errors.append(f'from-reviewer/ 下的信件方向应为 reviewer → maintainer，当前: {direction}')
        if side == 'from-maintainer' and not re.search(r'maintainer\s*(?:→|->)\s*reviewer', direction):
            errors.append(f'from-maintainer/ 下的信件方向应为 maintainer → reviewer，当前: {direction}')

        # 日期格式与时钟偏差
        parsed_dt = _parse_dt(meta.get('日期', ''))
        if not parsed_dt:
            errors.append(f"frontmatter 日期格式错误（应为 YYYY-MM-DD HH:MM +08:00 且日期有效），当前: {meta.get('日期', '')}")
        else:
            now = dt.datetime.now(parsed_dt.tzinfo)
            skew_h = abs((now - parsed_dt).total_seconds()) / 3600.0
            if skew_h > 12:
                warnings.append(f'信件日期({meta["日期"]})与当前系统时间相差 {skew_h:.1f} 小时，请确认未写预估时间或时钟漂移')

        # 禁止 sha256 进「针对」
        if re.search(r'\b[a-fA-F0-9]{64}\b', meta.get('针对', '')):
            warnings.append('frontmatter「针对」字段包含 64 位哈希（协议已取消 sha256 核对，请改写信编号/commit/tag）')

    # 2. 占位符检查
    for label, pat in PLACEHOLDER_PATTERNS:
        if pat.search(raw):
            errors.append(f'发现未替换的模板占位符: {label}')

    # 3. 末行结束标记
    non_empty = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    last_line = non_empty[-1] if non_empty else ''
    expected_no = no or meta.get('编号', 'NNNN')
    if not re.fullmatch(r'——\s*' + re.escape(expected_no) + r'\s*全文完\s*——', last_line):
        errors.append(f'末行结束标记缺失或编号不匹配（期望: —— {expected_no} 全文完 ——，实际: {last_line!r}）')

    # 4. 编号冲突、连续性与关联编号存在性检查
    repo_exists, all_letters = _list_repo_letters(repo_abs)
    if repo_exists and no:
        other_letters = [
            l for l in all_letters
            if os.path.abspath(os.path.join(repo_abs, 'review', l['side'], l['file'])) != letter_abs
        ]
        other_nos = {l['no'] for l in other_letters}
        colliding = [f"{l['side']}/{l['file']}" for l in other_letters if l['no'] == no]
        if colliding:
            errors.append(f'编号 {no} 与已有信件撞号: {colliding}')
        other_max = max([int(l['no']) for l in other_letters] or [0])
        expected_next = f'{other_max + 1:04d}'
        if int(no) != other_max + 1:
            warnings.append(f'当前信编号为 {no}，而三处目录已有最大号为 {other_max:04d}（建议下一个编号为 {expected_next}）')
        issue_no = meta.get('议题', '')
        if re.fullmatch(r'\d{4}', issue_no) and issue_no != no and issue_no not in other_nos:
            warnings.append(f'frontmatter 议题号 {issue_no} 在现有信件中不存在，请确认未打错议题号')
        reply_no = meta.get('回复', '')
        if re.fullmatch(r'\d{4}', reply_no) and reply_no not in other_nos:
            warnings.append(f'frontmatter 回复编号 {reply_no} 在现有信件中不存在，请确认编号正确')

    # 5. 类型专项检查
    body_no_comments = strip_html_comments(raw)
    if ltype == 'correction':
        if not re.search(r'替代\s*[:：]\s*\d{4}', body_no_comments):
            errors.append('correction 类型信件须在正文开头写明「替代：NNNN」')

    if ltype == 'delivery' and side == 'from-maintainer':
        unverified = extract_section(raw, '我明确没做到的')
        if not unverified:
            errors.append('delivery 交付信必须包含非空的「我明确没做到的」小节')
        elif re.search(r'^（未验证项、失败过的尝试', unverified):
            errors.append('「我明确没做到的」仍为模板提示语，请如实填写')

    if ltype == 'review' and side == 'from-reviewer':
        concl = extract_section(raw, '结论')
        if concl and re.search(r'通过\s*/\s*有条件通过[^\n]*/\s*退回', concl):
            errors.append('review 评审信「结论」仍为模板选项（通过 / 有条件通过 / 退回），请明确选定唯一结论')
        if concl and '退回' in concl and meta.get('状态请求') == '已关闭':
            warnings.append('review 结论含「退回」，但状态请求为「已关闭」，请确认是否应为「待对方」')

    # 6. 跨信路径引用提醒
    path_refs = re.findall(r'from-(?:reviewer|maintainer)/\d{4}[^\s)`]*', body_no_comments)
    if path_refs:
        warnings.append(
            f'正文含目录路径引用 {path_refs[:3]}：议题关闭移入 resolved/ 后会断链，建议直接写信件编号（如 0003）'
        )

    # 7. 信件敏感信息扫描
    for label in scan_secrets(raw):
        errors.append(f'疑似泄露敏感信息（{label}），请立即脱敏后再提交！')

    # 8. 连带校验引用的 review/evidence/ 文件（存在性 + 结束行 + 敏感信息）
    ev_refs = sorted(set(re.findall(r'(?:review/)?evidence/([A-Za-z0-9._-]+)', body_no_comments)))
    for ev_name in ev_refs:
        # 跳过模板示例文件名如 NNNN-<slug>.txt 或含占位符的名字
        if 'NNNN' in ev_name or '<' in ev_name or '>' in ev_name:
            continue
        ev_path = os.path.join(repo_abs, 'review', 'evidence', ev_name)
        if not os.path.isfile(ev_path):
            errors.append(f'正文引用了证据文件 review/evidence/{ev_name}，但文件不存在')
            continue
        if ev_name.endswith(('.txt', '.md', '.log')):
            ev_txt = _read_text(ev_path)
            ev_non_empty = [ln.strip() for ln in ev_txt.splitlines() if ln.strip()]
            ev_last = ev_non_empty[-1] if ev_non_empty else ''
            if not re.fullmatch(r'——\s*证据完\s*——', ev_last):
                errors.append(f'证据文件 review/evidence/{ev_name} 缺少末行结束标记「—— 证据完 ——」')
            for label in scan_secrets(ev_txt):
                errors.append(f'证据文件 review/evidence/{ev_name} 疑似泄露敏感信息（{label}），请立即脱敏！')

    # 9. 涉生产动作模板残留与 AUTH-LOG 提醒
    auth_sec = extract_section(raw, '需要用户授权的动作')
    if auth_sec is not None:
        if side == 'from-maintainer':
            if re.search(r'^（本轮若有', auth_sec):
                errors.append('「需要用户授权的动作」仍为模板提示语，请明确填写（无则写「无，零生产动作」）')
            elif auth_sec and not re.match(r'^无(?:[，,。\s]|$)', auth_sec):
                warnings.append('本信包含「需要用户授权的动作」，请确认动生产前已在 review/AUTH-LOG.md 落档用户原话')
        elif side == 'from-reviewer':
            if re.search(r'^（凡涉及生产环境', auth_sec):
                errors.append('「需要用户授权的动作」仍为模板提示语，请明确填写（无则写「无」）')

    return errors, warnings


def preflight_dir(repo, subdir, git_exe='git'):
    """批量预检指定子目录（如 review/from-reviewer）下待提交的新增/修改信件，并检查全局重号。"""
    import subprocess

    repo_abs = os.path.abspath(repo)
    try:
        out = subprocess.check_output(
            [git_exe, '-C', repo_abs, '-c', 'core.quotepath=false', 'status', '--porcelain', '--', subdir],
            text=True, encoding='utf-8', stderr=subprocess.STDOUT,
        )
    except Exception as exc:
        print(f'[FAIL] 无法读取 git status（{subdir}）: {exc}')
        return 1

    targets = []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        code = line[:2]
        if 'D' in code:
            continue
        path_part = line[3:].split(' -> ')[-1].strip().strip('"')
        if not path_part.lower().endswith('.md'):
            continue
        if os.path.basename(path_part).startswith('_TEMPLATE'):
            continue
        full = os.path.join(repo_abs, path_part)
        if os.path.isfile(full):
            targets.append(path_part)

    total_errors = 0
    for rel_path in targets:
        print(f'[..] preflight: {rel_path}')
        errs, warns = preflight(repo_abs, os.path.join(repo_abs, rel_path))
        for w in warns:
            print(f'  [WARN] {w}')
        for e in errs:
            print(f'  [FAIL] {e}')
        if errs:
            print(f'  PREFLIGHT FAILED ({len(errs)} error(s), {len(warns)} warning(s))')
            total_errors += len(errs)
        else:
            print(f'  PREFLIGHT PASSED (0 errors, {len(warns)} warning(s))')

    # 全局重号检查（拉取后若与对方撞号，立即阻断提交）
    repo_exists, all_letters = _list_repo_letters(repo_abs)
    if repo_exists:
        by_no = {}
        for l in all_letters:
            by_no.setdefault(l['no'], []).append(f"{l['side']}/{l['file']}")
        dups = {k: v for k, v in by_no.items() if len(v) > 1}
        if dups:
            print(f'[FAIL] 检测到重号信件 DUPLICATE_NUMBERS: {dups}')
            total_errors += 1

    if total_errors:
        print(f'PREFLIGHT DIR FAILED ({total_errors} error(s))')
        return 1
    print(f'PREFLIGHT DIR PASSED (checked {len(targets)} letter(s), 0 errors)')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='发信前预检（双端通用）')
    parser.add_argument('repo', nargs='?', help='目标仓库根目录路径（默认使用 REPO 常量）')
    parser.add_argument('letter', nargs='?', help='待检信件路径（相对仓库根目录或绝对路径，默认使用 LETTER 常量）')
    parser.add_argument('--check-dir', dest='check_dir', help='批量预检该子目录下待提交信件并检查重号（如 review/from-reviewer）')
    parser.add_argument('--git', dest='git_exe', default='git', help='配合 --check-dir 使用的 git 可执行路径')
    args = parser.parse_args(argv)

    repo = args.repo if args.repo else (REPO if REPO and REPO != '__REPO__' else None)
    if args.check_dir:
        if not repo:
            parser.error('使用 --check-dir 时必须提供 repo 参数')
        return preflight_dir(repo, args.check_dir, git_exe=args.git_exe)

    letter_arg = args.letter if args.letter else (LETTER if LETTER and LETTER != '__LETTER__' else None)
    if not repo or not letter_arg:
        parser.error('必须提供 repo 和 letter 参数（或在无参沙箱中替换脚本顶部的 REPO / LETTER 常量）')

    letter_path = letter_arg
    if not os.path.isabs(letter_path):
        cand_in_repo = os.path.join(repo, letter_path)
        if os.path.exists(cand_in_repo):
            letter_path = cand_in_repo
        elif not os.path.exists(letter_path):
            letter_path = cand_in_repo

    errors, warnings = preflight(repo, letter_path)
    for w in warnings:
        print(f'[WARN] {w}')
    for e in errors:
        print(f'[FAIL] {e}')
    if errors:
        print(f'PREFLIGHT FAILED ({len(errors)} error(s), {len(warnings)} warning(s))')
        return 1
    print(f'PREFLIGHT PASSED (0 errors, {len(warnings)} warning(s))')
    return 0


if __name__ == '__main__':
    sys.exit(main())
