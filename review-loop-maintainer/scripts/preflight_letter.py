#!/usr/bin/env python3
"""preflight_letter.py — 双端通用的发信前预检脚本。

检查项：
  1. 目录与文件名格式（NNNN-<type>-<slug>.md），方向与所在目录匹配
  2. 编号冲突检查（扫描 from-reviewer / from-maintainer / resolved 三处）
  3. YAML frontmatter 必填字段、状态请求合法值、日期格式(+08:00)、无行内 # 注释、无未替换占位符
  4. 末行完整性标识（—— NNNN 全文完 ——）
  5. 类型专项检查：correction 含「替代：」、delivery 必填非空「我明确没做到的」
  6. 跨信路径引用提醒（建议写编号而非 from-*/NNNN 路径，防止移入 resolved 后断链）
  7. 敏感信息泄露扫描（私钥、token、AKIA、明文密码）
  8. 若维护方信声明了需用户授权动作，提醒核对 AUTH-LOG.md

用法：
  python preflight_letter.py <repo_path> <letter_path>
"""

import argparse
import datetime as dt
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan_review  # noqa: E402

REQUIRED_FM_KEYS = ('编号', '议题', '方向', '日期', '针对', '状态请求')
ALLOWED_TYPES = ('request', 'plan', 'ack', 'delivery', 'review', 'objection', 'correction', 'note')
FILENAME_RE = re.compile(r'^(\d{4})-(' + '|'.join(ALLOWED_TYPES) + r')-([a-zA-Z0-9._-]+)\.md$')

SECRET_PATTERNS = [
    ('PRIVATE KEY', re.compile(r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----')),
    ('GitHub Token', re.compile(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b')),
    ('GitHub Fine-Grained PAT', re.compile(r'\bgithub_pat_[A-Za-z0-9_]{20,}\b')),
    ('AWS Access Key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('OpenAI/API Secret Key', re.compile(r'\bsk-[A-Za-z0-9_-]{20,}\b')),
    ('Slack Token', re.compile(r'\bxox[baprs]-[A-Za-z0-9-]{10,}\b')),
    ('Hardcoded Password', re.compile(r'(?i)(?:password|passwd|sudo_pass|api_secret)\s*[:=]\s*["\'][^"\']{4,}["\']')),
]

PLACEHOLDER_PATTERNS = [
    ('模板编号占位符 NNNN', re.compile(r'(?m)^(?:编号|议题|回复):\s*NNNN\b')),
    ('模板日期占位符 YYYY-MM-DD', re.compile(r'(?m)^日期:\s*YYYY-MM-DD')),
    ('未填标题占位符', re.compile(r'(?m)^#\s*(?:NNNN|<一句话)')),
]


def strip_html_comments(text):
    return re.sub(r'<!--.*?-->', '', text, flags=re.S)


def extract_section(text, heading_keyword):
    norm = strip_html_comments(text.replace('\r\n', '\n'))
    m = re.search(r'(?m)^##\s+.*' + re.escape(heading_keyword) + r'.*$', norm)
    if not m:
        return None
    rest = norm[m.end():]
    nxt = re.search(r'(?m)^##\s+|^---\s*$', rest)
    return (rest[:nxt.start()] if nxt else rest).strip()


def preflight(repo, letter_path):
    errors = []
    warnings = []

    repo_abs = os.path.abspath(repo)
    letter_abs = os.path.abspath(letter_path)
    if not os.path.isfile(letter_abs):
        return [f'文件不存在: {letter_abs}'], []

    rel = os.path.relpath(letter_abs, repo_abs).replace('\\', '/')
    parts = rel.split('/')
    if len(parts) < 3 or parts[0] != 'review' or parts[1] not in ('from-reviewer', 'from-maintainer'):
        errors.append(f'信件必须位于 review/from-reviewer/ 或 review/from-maintainer/ 下，当前路径: {rel}')
        side = None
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

    raw = scan_review.read_text(letter_abs)
    meta, title, has_fm, inline_comments = scan_review.parse_frontmatter(raw)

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
        if meta.get('状态请求') and meta['状态请求'] not in scan_review.VALID_STATUSES:
            errors.append(f"frontmatter 状态请求非法: {meta['状态请求']}（仅允许 {sorted(scan_review.VALID_STATUSES)}）")

        # 方向与目录匹配
        direction = meta.get('方向', '')
        if side == 'from-reviewer' and not re.search(r'reviewer\s*(?:→|->)\s*maintainer', direction):
            errors.append(f'from-reviewer/ 下的信件方向应为 reviewer → maintainer，当前: {direction}')
        if side == 'from-maintainer' and not re.search(r'maintainer\s*(?:→|->)\s*reviewer', direction):
            errors.append(f'from-maintainer/ 下的信件方向应为 maintainer → reviewer，当前: {direction}')

        # 日期格式与时钟偏差
        parsed_dt = scan_review.parse_dt(meta.get('日期', ''))
        if not parsed_dt:
            errors.append(f"frontmatter 日期格式错误（应为 YYYY-MM-DD HH:MM +08:00），当前: {meta.get('日期', '')}")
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

    # 4. 编号冲突与连续性检查
    scan = scan_review.scan_repo(repo_abs)
    if scan['exists'] and no:
        other_letters = [
            l for l in scan['letters']
            if os.path.abspath(os.path.join(repo_abs, 'review', l['side'], l['file'])) != letter_abs
        ]
        colliding = [f"{l['side']}/{l['file']}" for l in other_letters if l['no'] == no]
        if colliding:
            errors.append(f'编号 {no} 与已有信件撞号: {colliding}')
        other_max = max([int(l['no']) for l in other_letters] or [0])
        expected_next = f'{other_max + 1:04d}'
        if int(no) != other_max + 1:
            warnings.append(f'当前信编号为 {no}，而三处目录已有最大号为 {other_max:04d}（建议下一个编号为 {expected_next}）')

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

    # 6. 跨信路径引用提醒
    path_refs = re.findall(r'from-(?:reviewer|maintainer)/\d{4}[^\s)`]*', body_no_comments)
    if path_refs:
        warnings.append(
            f'正文含目录路径引用 {path_refs[:3]}：议题关闭移入 resolved/ 后会断链，建议直接写信件编号（如 0003）'
        )

    # 7. 敏感信息扫描
    for label, pat in SECRET_PATTERNS:
        if pat.search(raw):
            errors.append(f'疑似泄露敏感信息（{label}），请立即脱敏后再提交！')

    # 8. 维护方涉生产动作提醒
    if side == 'from-maintainer':
        auth_sec = extract_section(raw, '需要用户授权的动作')
        if auth_sec and not re.search(r'^（本轮若有', auth_sec):
            if not re.match(r'^无(?:[，,。\s]|$)', auth_sec):
                warnings.append('本信包含「需要用户授权的动作」，请确认动生产前已在 review/AUTH-LOG.md 落档用户原话')

    return errors, warnings


def main(argv=None):
    parser = argparse.ArgumentParser(description='发信前预检（双端通用）')
    parser.add_argument('repo', help='目标仓库根目录路径')
    parser.add_argument('letter', help='待检信件路径（相对或绝对路径）')
    args = parser.parse_args(argv)

    letter_path = args.letter
    if not os.path.isabs(letter_path) and not os.path.exists(letter_path):
        letter_path = os.path.join(args.repo, letter_path)

    errors, warnings = preflight(args.repo, letter_path)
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
