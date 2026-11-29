#!/usr/bin/env python3
"""verify_skills.py — 同步/校验三套协同审核技能的共用脚本，并运行端到端自测套件。

用法：
  python verify_skills.py --sync   # 将 agent-review-loop/scripts/ 下的共用脚本同步到 reviewer/maintainer 侧
  python verify_skills.py          # 校验字节一致性 + 模板结构 + 运行全套单元测试
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILLS_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, '..', '..'))

SYNC_MAP = {
    'scan_review.py': [
        os.path.join(SKILLS_ROOT, 'review-loop-reviewer', 'scripts', 'scan_review.py'),
        os.path.join(SKILLS_ROOT, 'review-loop-maintainer', 'scripts', 'scan_review.py'),
    ],
    'preflight_letter.py': [
        os.path.join(SKILLS_ROOT, 'review-loop-reviewer', 'scripts', 'preflight_letter.py'),
        os.path.join(SKILLS_ROOT, 'review-loop-maintainer', 'scripts', 'preflight_letter.py'),
    ],
    'sync_status.py': [
        os.path.join(SKILLS_ROOT, 'review-loop-maintainer', 'scripts', 'sync_status.py'),
    ],
}


def sha256_file(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def do_sync():
    for name, targets in SYNC_MAP.items():
        src = os.path.join(SCRIPT_DIR, name)
        for dst in targets:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
            print(f'[SYNC] {name} -> {os.path.relpath(dst, SKILLS_ROOT)}')


def check_sync_and_structure():
    errors = []
    # 1. 共用脚本字节一致
    for name, targets in SYNC_MAP.items():
        src = os.path.join(SCRIPT_DIR, name)
        if not os.path.isfile(src):
            errors.append(f'缺少源脚本: {src}')
            continue
        src_hash = sha256_file(src)
        for dst in targets:
            if not os.path.isfile(dst):
                errors.append(f'缺少目标脚本: {os.path.relpath(dst, SKILLS_ROOT)}（请运行 --sync）')
            elif sha256_file(dst) != src_hash:
                errors.append(f'脚本漂移: {os.path.relpath(dst, SKILLS_ROOT)} 与源不一致（请运行 --sync）')

    # 2. 不应再存在重复的 review-loop-reviewer/templates/
    dup_tpl = os.path.join(SKILLS_ROOT, 'review-loop-reviewer', 'templates')
    if os.path.exists(dup_tpl):
        errors.append('存在已废弃的重复模板目录: review-loop-reviewer/templates/')

    # 3. 校验唯一模板源完整
    assets_dir = os.path.join(SKILLS_ROOT, 'agent-review-loop', 'assets')
    expected_assets = (
        'PROCESS.md',
        'STATUS.md',
        'AUTH-LOG.md',
        'letter-reviewer.md',
        'letter-maintainer.md',
        'gitattributes.txt',
    )
    for fname in expected_assets:
        p = os.path.join(assets_dir, fname)
        if not os.path.isfile(p):
            errors.append(f'缺少唯一模板文件: agent-review-loop/assets/{fname}')

    # 4. 校验信件模板 frontmatter 不含行内注释
    sys.path.insert(0, SCRIPT_DIR)
    import scan_review  # noqa: E402
    for tpl in ('letter-reviewer.md', 'letter-maintainer.md'):
        p = os.path.join(assets_dir, tpl)
        if os.path.isfile(p):
            _meta, _title, has_fm, inline_c = scan_review.parse_frontmatter(scan_review.read_text(p))
            if not has_fm:
                errors.append(f'模板缺少合法 frontmatter: {tpl}')
            if inline_c:
                errors.append(f'模板 frontmatter 含行内注释: {tpl} -> {inline_c}')

    # 5. 校验三套 SKILL.md 均有合法 frontmatter (name + description)
    for skill in ('agent-review-loop', 'review-loop-reviewer', 'review-loop-maintainer'):
        sp = os.path.join(SKILLS_ROOT, skill, 'SKILL.md')
        if not os.path.isfile(sp):
            errors.append(f'缺少 SKILL.md: {skill}')
            continue
        meta, _t, has_fm, _ic = scan_review.parse_frontmatter(scan_review.read_text(sp))
        if not has_fm or not meta.get('name') or not meta.get('description'):
            errors.append(f'{skill}/SKILL.md frontmatter 缺少 name 或 description')

    return errors


def run_unit_tests():
    sys.path.insert(0, SCRIPT_DIR)
    import preflight_letter  # noqa: E402
    import scan_review  # noqa: E402
    import sync_status  # noqa: E402

    assets_dir = os.path.join(SKILLS_ROOT, 'agent-review-loop', 'assets')

    with tempfile.TemporaryDirectory(prefix='review_loop_test_') as tmp:
        repo = os.path.join(tmp, 'demo-repo')
        rev = os.path.join(repo, 'review')
        os.makedirs(os.path.join(rev, 'from-reviewer'))
        os.makedirs(os.path.join(rev, 'from-maintainer'))
        os.makedirs(os.path.join(rev, 'resolved'))
        os.makedirs(os.path.join(rev, 'evidence'))

        # 模拟 git worktree (.git 是文件) 与含中文 UTF-8 的 .gitattributes
        fake_gitdir = os.path.join(tmp, 'real-gitdir')
        os.makedirs(os.path.join(fake_gitdir, 'refs', 'heads'))
        with open(os.path.join(fake_gitdir, 'HEAD'), 'w', encoding='utf-8') as fh:
            fh.write('ref: refs/heads/main\n')
        with open(os.path.join(fake_gitdir, 'refs', 'heads', 'main'), 'w', encoding='utf-8') as fh:
            fh.write('abcdef1234567890abcdef1234567890abcdef12\n')
        with open(os.path.join(repo, '.git'), 'w', encoding='utf-8') as fh:
            fh.write(f'gitdir: {fake_gitdir}\n')
        with open(os.path.join(repo, '.gitattributes'), 'w', encoding='utf-8') as fh:
            fh.write('# 中文注释 UTF-8 测试\nreview/**  text eol=lf\n')

        shutil.copyfile(os.path.join(assets_dir, 'PROCESS.md'), os.path.join(rev, 'PROCESS.md'))
        shutil.copyfile(os.path.join(assets_dir, 'STATUS.md'), os.path.join(rev, 'STATUS.md'))

        # 写入一个超过 6000 字符的 AUTH-LOG.md，确认末尾最新授权记录不会被截断
        auth_lines = [
            '# 生产授权台账（AUTH-LOG）',
            '| 时间(+08:00) | 动作 | 用户原话 | 范围 | 议题 | 结果 |',
            '|---|---|---|---|---|---|',
        ]
        for i in range(120):
            auth_lines.append(f'| 2026-11-01 10:00 +08:00 | cmd-{i:03d} | "批准第{i}次旧操作" | 单次 | 0001 | ok |')
        auth_lines.append('| 2026-11-29 17:00 +08:00 | deploy-v9 | "批准最新v9上线" | 单次 | 0002 | ok |')
        with open(os.path.join(rev, 'AUTH-LOG.md'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(auth_lines) + '\n')

        # 写一份已关闭议题 0001（移入 resolved/）
        with open(os.path.join(rev, 'resolved', '0001-request-init.md'), 'w', encoding='utf-8') as fh:
            fh.write(
                '---\n编号: 0001\n议题: 0001\n方向: maintainer → reviewer\n'
                '日期: 2026-11-20 10:00 +08:00\n针对: init\n状态请求: 已关闭\n---\n\n'
                '# 0001｜初始化基线评审\n\n内容\n\n—— 0001 全文完 ——\n'
            )

        # 写一份在途议题 0002：审核方发 0002 plan，维护方发 0003 delivery
        l2 = os.path.join(rev, 'from-reviewer', '0002-plan-fix-lock.md')
        with open(l2, 'w', encoding='utf-8') as fh:
            fh.write(
                '---\n编号: 0002\n议题: 0002\n方向: reviewer → maintainer\n'
                '日期: 2026-11-29 16:00 +08:00\n针对: 0001\n状态请求: 待对方\n---\n\n'
                '# 0002｜修复锁竞态计划\n\n## 结论\n- 结论：通过\n\n—— 0002 全文完 ——\n'
            )

        l3 = os.path.join(rev, 'from-maintainer', '0003-delivery-fix-lock.md')
        with open(l3, 'w', encoding='utf-8') as fh:
            fh.write(
                '---\n编号: 0003\n议题: 0002\n回复: 0002\n方向: maintainer → reviewer\n'
                '日期: 2026-11-29 17:00 +08:00\n针对: 0002\n状态请求: 待验收\n---\n\n'
                '# 0003｜交付锁竞态修复\n\n## 我明确没做到的\n未做跨节点压测。\n\n'
                '## 需要用户授权的动作\n无，零生产动作。\n\n—— 0003 全文完 ——\n'
            )

        # 写一个缺结束行的 evidence 文件
        with open(os.path.join(rev, 'evidence', '0003-log.txt'), 'w', encoding='utf-8') as fh:
            fh.write('line 1\nline 2\n')

        # 1) 测试 scan_review.scan_repo
        res = scan_review.scan_repo(repo)
        assert res['exists'] is True
        assert res['max_no'] == '0003' and res['next_no'] == '0004', res
        assert res['git']['commit'] == 'abcdef123456', res['git']
        assert '批准最新v9上线' in res['auth_content'], 'AUTH-LOG 末尾最新记录被截断！'
        assert res['evidence_incomplete'] == ['0003-log.txt'], res['evidence_incomplete']
        assert len(res['issues']) == 2
        iss1, iss2 = res['issues']
        assert iss1['issue'] == '0001' and iss1['status'] == '已关闭' and iss1['ball'] == '无'
        assert iss2['issue'] == '0002' and iss2['status'] == '待验收' and iss2['ball'] == '审核方'
        assert res['status_drift'], '同步前应检测到 STATUS_DRIFT'

        # 测试 scan_review CLI --json
        p_cli = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, 'scan_review.py'), repo, '--json'],
            capture_output=True, text=True, encoding='utf-8', check=True,
        )
        parsed = json.loads(p_cli.stdout)
        assert parsed['next_no'] == '0004'

        # 2) 测试 sync_status
        assert sync_status.sync_status(repo, check=True) == 1
        assert sync_status.sync_status(repo, check=False) == 0
        assert sync_status.sync_status(repo, check=True) == 0
        status_after = scan_review.read_text(os.path.join(rev, 'STATUS.md'))
        assert '修复锁竞态计划' in status_after and '初始化基线评审' in status_after
        assert '当前快照' in status_after and '结构变动记录' in status_after

        # 同步后再扫，STATUS_DRIFT 应为空
        res2 = scan_review.scan_repo(repo)
        assert res2['status_drift'] == [], res2['status_drift']

        # 3) 测试 preflight_letter：正常信件通过
        errs, warns = preflight_letter.preflight(repo, l3)
        assert not errs, f'合法交付信不应报错: {errs}'

        # 4) 测试 preflight_letter：异常拦截（撞号 + 行内注释 + 缺结束行 + 缺未做到 + 敏感密钥 + 路径引用）
        bad = os.path.join(rev, 'from-maintainer', '0003-delivery-bad.md')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write(
                '---\n编号: 0003  # 注释\n议题: 0002\n方向: reviewer → maintainer\n'
                '日期: 2026-11-29 17:05 +08:00\n针对: 0002\n状态请求: 待验收\n---\n\n'
                '# 0003｜坏信\n\n参考 from-reviewer/0002-plan-fix-lock.md\n'
                'token=ghp_1234567890abcdefghijklmnop\n'
            )
        errs_bad, warns_bad = preflight_letter.preflight(repo, bad)
        joined = '\n'.join(errs_bad)
        assert '行尾不允许带 # 注释' in joined, errs_bad
        assert '方向应为 maintainer' in joined, errs_bad
        assert '撞号' in joined, errs_bad
        assert '结束标记' in joined, errs_bad
        assert '我明确没做到的' in joined, errs_bad
        assert '敏感信息' in joined, errs_bad
        assert any('断链' in w for w in warns_bad), warns_bad

        # 5) 测试 correction 缺「替代：NNNN」拦截
        bad_corr = os.path.join(rev, 'from-reviewer', '0004-correction-fix.md')
        with open(bad_corr, 'w', encoding='utf-8') as fh:
            fh.write(
                '---\n编号: 0004\n议题: 0002\n方向: reviewer → maintainer\n'
                '日期: 2026-11-29 17:10 +08:00\n针对: 0002\n状态请求: 待对方\n---\n\n'
                '# 0004｜更正\n\n忘了写替代\n\n—— 0004 全文完 ——\n'
            )
        errs_corr, _ = preflight_letter.preflight(repo, bad_corr)
        assert any('替代：NNNN' in e for e in errs_corr), errs_corr

    print('[OK] 全部单元测试通过（scan_review / sync_status / preflight_letter）')


def main(argv=None):
    parser = argparse.ArgumentParser(description='同步并校验 review-loop 技能组')
    parser.add_argument('--sync', action='store_true', help='将共用脚本从 agent-review-loop 同步到两端技能目录')
    args = parser.parse_args(argv)

    if args.sync:
        do_sync()

    errs = check_sync_and_structure()
    if errs:
        for e in errs:
            print(f'[FAIL] {e}', file=sys.stderr)
        return 1
    print('[OK] 跨技能脚本一致性与模板结构校验通过')

    run_unit_tests()
    return 0


if __name__ == '__main__':
    sys.exit(main())
