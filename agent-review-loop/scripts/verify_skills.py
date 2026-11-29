#!/usr/bin/env python3
"""verify_skills.py — 同步/校验三套协同审核技能的共用脚本，并运行端到端自测套件。

用法：
  python verify_skills.py --sync   # 将 agent-review-loop/scripts/ 下的共用脚本同步到 reviewer/maintainer 侧
  python verify_skills.py          # 校验字节一致性 + 模板结构 + 运行全套单元测试
"""

import argparse
import datetime as dt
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

    # 6. 校验仓库 .gitignore 忽略 push-repos.txt
    gi_path = os.path.join(SKILLS_ROOT, '.gitignore')
    if os.path.isfile(gi_path):
        gi_lines = [ln.strip() for ln in scan_review.read_text(gi_path).splitlines()]
        if 'push-repos.txt' not in gi_lines:
            errors.append('.gitignore 缺少 push-repos.txt，存在推送私人配置风险')

    return errors


def run_unit_tests():
    sys.path.insert(0, SCRIPT_DIR)
    import preflight_letter  # noqa: E402
    import scan_review  # noqa: E402
    import sync_status  # noqa: E402

    assets_dir = os.path.join(SKILLS_ROOT, 'agent-review-loop', 'assets')
    tz8 = dt.timezone(dt.timedelta(hours=8))
    now = dt.datetime.now(tz8)
    ts_now = now.strftime('%Y-%m-%d %H:%M +08:00')
    ts_1h_ago = (now - dt.timedelta(hours=1)).strftime('%Y-%m-%d %H:%M +08:00')
    ts_old = (now - dt.timedelta(days=9)).strftime('%Y-%m-%d %H:%M +08:00')

    with tempfile.TemporaryDirectory(prefix='review_loop_test_') as tmp:
        repo = os.path.join(tmp, 'demo-repo')
        rev = os.path.join(repo, 'review')
        os.makedirs(os.path.join(rev, 'from-reviewer'))
        os.makedirs(os.path.join(rev, 'from-maintainer'))
        os.makedirs(os.path.join(rev, 'evidence'))
        # 故意先不建 resolved/，验证按需目录不报 MISSING_DIRS

        # 模拟 git worktree (.git 是文件)、松散 tag 与含中文 UTF-8 的 .gitattributes
        fake_gitdir = os.path.join(tmp, 'real-gitdir')
        os.makedirs(os.path.join(fake_gitdir, 'refs', 'heads'))
        os.makedirs(os.path.join(fake_gitdir, 'refs', 'tags'))
        with open(os.path.join(fake_gitdir, 'HEAD'), 'w', encoding='utf-8') as fh:
            fh.write('ref: refs/heads/main\n')
        with open(os.path.join(fake_gitdir, 'refs', 'heads', 'main'), 'w', encoding='utf-8') as fh:
            fh.write('abcdef1234567890abcdef1234567890abcdef12\n')
        with open(os.path.join(fake_gitdir, 'refs', 'tags', 'v1.2.3'), 'w', encoding='utf-8') as fh:
            fh.write('11223344556677889900aabbccddeeff00112233\n')
        with open(os.path.join(repo, '.git'), 'w', encoding='utf-8') as fh:
            fh.write(f'gitdir: {fake_gitdir}\n')
        with open(os.path.join(repo, '.gitattributes'), 'w', encoding='utf-8') as fh:
            fh.write('# 中文注释 UTF-8 测试\nreview/**  text eol=lf\n')

        shutil.copyfile(os.path.join(assets_dir, 'PROCESS.md'), os.path.join(rev, 'PROCESS.md'))
        shutil.copyfile(os.path.join(assets_dir, 'STATUS.md'), os.path.join(rev, 'STATUS.md'))

        # 刚初始化无 resolved/ 时不应报 MISSING_DIRS
        res_init = scan_review.scan_repo(repo)
        assert res_init['missing_dirs'] == [], res_init['missing_dirs']
        assert 'refs/tags/v1.2.3' in res_init['git']['refs_sample'], res_init['git']

        os.makedirs(os.path.join(rev, 'resolved'))

        # 写入一个含 120 条记录 + 40 行底部预告的 AUTH-LOG.md，确认末尾最新授权记录不会被底部预告顶掉
        auth_lines = [
            '# 生产授权台账（AUTH-LOG）',
            '| 时间(+08:00) | 动作 | 用户原话 | 范围 | 议题 | 结果 |',
            '|---|---|---|---|---|---|',
        ]
        for i in range(120):
            auth_lines.append(f'| 2026-11-01 10:00 +08:00 | cmd-{i:03d} | "批准第{i}次旧操作" | 单次 | 0001 | ok |')
        auth_lines.append(f'| {ts_now} | deploy-v9 | "批准最新v9上线" | 单次 | 0002 | ok |')
        auth_lines.append('\n## 尚未申请、将来可能要的动作（预告，不构成授权）')
        for j in range(40):
            auth_lines.append(f'- 预告动作 {j}')
        with open(os.path.join(rev, 'AUTH-LOG.md'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(auth_lines) + '\n')

        # 写一份已关闭议题 0001（移入 resolved/）
        with open(os.path.join(rev, 'resolved', '0001-request-init.md'), 'w', encoding='utf-8') as fh:
            fh.write(
                f'---\n编号: 0001\n议题: 0001\n方向: maintainer → reviewer\n'
                f'日期: {ts_old}\n针对: init\n状态请求: 已关闭\n---\n\n'
                '# 0001｜初始化基线评审\n\n内容\n\n—— 0001 全文完 ——\n'
            )

        # 写一份在途议题 0002：标题特意含 | 和 Windows 反斜杠 C:\new\test，验证转义与漂移检测
        l2 = os.path.join(rev, 'from-reviewer', '0002-plan-fix-lock.md')
        with open(l2, 'w', encoding='utf-8-sig') as fh:  # 故意带 UTF-8 BOM + 尾随空格 ---
            fh.write(
                f'--- \n编号: 0002\n议题: 0002\n方向: reviewer → maintainer\n'
                f'日期: {ts_1h_ago}\n针对: PR #12\n状态请求: 待对方\n---\n\n'
                '# 0002｜修复 A | B 及 C:\\new\\test 路径\n\n## 结论\n- 结论：通过\n\n—— 0002 全文完 ——\n'
            )

        # 合法 evidence 文件
        with open(os.path.join(rev, 'evidence', '0003-ok.txt'), 'w', encoding='utf-8') as fh:
            fh.write('output line 1\npassword = "<REDACTED>"\n—— 证据完 ——\n')

        l3 = os.path.join(rev, 'from-maintainer', '0003-delivery-fix-lock.md')
        with open(l3, 'w', encoding='utf-8') as fh:
            fh.write(
                f'---\n编号: 0003\n议题: 0002\n回复: 0002\n方向: maintainer → reviewer\n'
                f'日期: {ts_now}\n针对: 0002\n状态请求: 待验收\n---\n\n'
                '# 0003｜交付锁竞态修复\n\n证据见 `evidence/0003-ok.txt`，脱敏示例 `password = "<REDACTED>"`。\n\n'
                '## 我明确没做到的\n未做跨节点压测。\n\n'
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
        assert '批准最新v9上线' in res['auth_content'], 'AUTH-LOG 末尾最新记录被截断或被预告顶掉！'
        assert res['evidence_incomplete'] == ['0003-log.txt'], res['evidence_incomplete']
        assert len(res['issues']) == 2
        iss1, iss2 = res['issues']
        assert iss1['issue'] == '0001' and iss1['status'] == '已关闭' and iss1['ball'] == '无'
        assert iss2['issue'] == '0002' and iss2['status'] == '待验收' and iss2['ball'] == '审核方'
        assert res['status_drift'], '同步前应检测到 STATUS_DRIFT'
        # 确认 BOM 信件 0002 解析正常且 PR #12 不报行内注释
        l2_rec = [x for x in res['letters'] if x['no'] == '0002'][0]
        assert l2_rec['fm'] is True and l2_rec['inline_comments'] == [], l2_rec

        # 测试非法日期不崩溃
        assert scan_review.parse_dt('2026-02-30 12:00 +08:00') is None
        assert scan_review.parse_dt('2026-11-29 12:00 +25:00') is None

        # 测试 scan_review CLI --json
        p_cli = subprocess.run(
            [sys.executable, os.path.join(SCRIPT_DIR, 'scan_review.py'), repo, '--json'],
            capture_output=True, text=True, encoding='utf-8', check=True,
        )
        parsed = json.loads(p_cli.stdout)
        assert parsed['next_no'] == '0004'

        # 2) 测试 sync_status（含反斜杠与管道符标题不损坏表格、同步后无漂移）
        assert sync_status.sync_status(repo, check=True) == 1
        assert sync_status.sync_status(repo, check=False) == 0
        assert sync_status.sync_status(repo, check=True) == 0
        status_after = scan_review.read_text(os.path.join(rev, 'STATUS.md'))
        assert r'修复 A \| B 及 C:\new\test 路径' in status_after, status_after
        assert '当前快照' in status_after and '结构变动记录' in status_after

        res2 = scan_review.scan_repo(repo)
        assert res2['status_drift'] == [], f'刚同步完不应误报漂移: {res2["status_drift"]}'

        # 2b) 测试审核方发「已关闭」但尚未移入 resolved/ -> 球归维护方，且 pending_archive=True
        l4 = os.path.join(rev, 'from-reviewer', '0004-review-close.md')
        with open(l4, 'w', encoding='utf-8') as fh:
            fh.write(
                f'---\n编号: 0004\n议题: 0002\n回复: 0003\n方向: reviewer → maintainer\n'
                f'日期: {ts_now}\n针对: 0003\n状态请求: 已关闭\n---\n\n'
                '# 0004｜评审通过可关闭\n\n## 结论\n- **结论**：通过\n\n'
                '## 需要用户授权的动作\n无\n\n—— 0004 全文完 ——\n'
            )
        errs_l4, warns_l4 = preflight_letter.preflight(repo, l4)
        assert not errs_l4 and not warns_l4, (errs_l4, warns_l4)
        res_close_req = scan_review.scan_repo(repo)
        iss2_close = [x for x in res_close_req['issues'] if x['issue'] == '0002'][0]
        assert iss2_close['ball'] == '维护方' and iss2_close['pending_archive'] is True, iss2_close
        # 未跑 sync_status 前应检测到状态/球/最后一封漂移
        assert res_close_req['status_drift'], '新增 0004 后应检测到 STATUS 漂移'

        # 2c) 测试全部移入 resolved/ 但未同步 STATUS.md -> scan_review 与 sync_status --check 均报漂移
        assert sync_status.sync_status(repo, check=False) == 0
        for p_mv in (l2, l3, l4):
            shutil.move(p_mv, os.path.join(rev, 'resolved', os.path.basename(p_mv)))
        res_unarchived = scan_review.scan_repo(repo)
        assert res_unarchived['status_drift'], '移入 resolved 未同步 STATUS.md 时必须检测到漂移'
        assert sync_status.sync_status(repo, check=True) == 1
        assert sync_status.sync_status(repo, check=False) == 0
        assert scan_review.scan_repo(repo)['status_drift'] == []

        # 2d) 测试 STATUS.md 标记倒置不破坏原文件
        st_path = os.path.join(rev, 'STATUS.md')
        saved_st = scan_review.read_text(st_path)
        broken_st = saved_st.replace('<!-- AUTO-CLOSED-START -->', '__TMP__').replace(
            '<!-- AUTO-CLOSED-END -->', '<!-- AUTO-CLOSED-START -->'
        ).replace('__TMP__', '<!-- AUTO-CLOSED-END -->')
        with open(st_path, 'w', encoding='utf-8') as fh:
            fh.write(broken_st)
        assert sync_status.sync_status(repo, check=False) == 2
        assert scan_review.read_text(st_path) == broken_st, '标记损坏时绝不可清空原 STATUS.md'
        with open(st_path, 'w', encoding='utf-8') as fh:
            fh.write(saved_st)

        # 3) 测试 STATUS.md 超长已关闭表展示仍保留「当前快照」
        long_closed = [
            '| 议题 | 标题 | 关闭时间(+08:00) | 最后一封 | 往来位置 |',
            '|---|---|---|---|---|',
        ] + [f'| {i:04d} | 旧议题 {i} | 2026-10-01 10:00 +08:00 | {i:04d} | `resolved/` |' for i in range(10, 50)]
        long_status = sync_status.replace_block(saved_st, sync_status.CLOSED_START, sync_status.CLOSED_END, '\n'.join(long_closed))
        disp_st, trunc_st = scan_review.format_status_display(long_status, tail_closed=10)
        assert trunc_st is True and '当前快照' in disp_st and '旧议题 49' in disp_st and '结构变动记录' in disp_st

        # 4) 测试 correction 替代残缺信件 -> 原残缺信不再留在 incomplete_letters
        broken_5 = os.path.join(rev, 'from-reviewer', '0005-plan-broken.md')
        with open(broken_5, 'w', encoding='utf-8') as fh:
            fh.write(f'---\n编号: 0005\n议题: 0005\n方向: reviewer → maintainer\n日期: {ts_now}\n针对: init\n状态请求: 待对方\n---\n\n# 0005｜传了一半')
        corr_6 = os.path.join(rev, 'from-reviewer', '0006-correction-fix-0005.md')
        with open(corr_6, 'w', encoding='utf-8') as fh:
            fh.write(
                f'---\n编号: 0006\n议题: 0005\n方向: reviewer → maintainer\n日期: {ts_now}\n针对: 0005\n状态请求: 待对方\n---\n\n'
                '# 0006｜重传 0005\n\n替代：0005\n\n完整内容\n\n—— 0006 全文完 ——\n'
            )
        res_corr = scan_review.scan_repo(repo)
        assert res_corr['incomplete_letters'] == [], res_corr['incomplete_letters']
        assert len(res_corr['superseded_incomplete']) == 1, res_corr['superseded_incomplete']

        # 5) 测试 preflight_letter：合法信件（含脱敏占位符 + 合法 evidence）0 errors 0 warnings
        l7 = os.path.join(rev, 'from-maintainer', '0007-delivery-clean.md')
        with open(l7, 'w', encoding='utf-8') as fh:
            fh.write(
                f'---\n编号: 0007\n议题: 0005\n回复: 0006\n方向: maintainer → reviewer\n'
                f'日期: {ts_now}\n针对: 0006\n状态请求: 待验收\n---\n\n'
                '# 0007｜干净交付\n\n证据见 `review/evidence/0003-ok.txt`。\n\n'
                '## 我明确没做到的\n本轮无未验证项（已全覆盖）。\n\n'
                '## 需要用户授权的动作\n无，零生产动作。\n\n—— 0007 全文完 ——\n'
            )
        errs_ok, warns_ok = preflight_letter.preflight(repo, l7)
        assert not errs_ok and not warns_ok, (errs_ok, warns_ok)

        # 6) 测试 preflight_letter：综合异常拦截（撞号 + 行内注释 + 方向错 + 角色type错 + 针对0000 + 缺结束行 + 缺未做到 + 授权模板残留 + 敏感密钥 + 路径引用 + evidence 缺失/缺结束行/泄密）
        with open(os.path.join(rev, 'evidence', '0007-leak.txt'), 'w', encoding='utf-8') as fh:
            fh.write('Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.payload\n—— 证据完 ——\n')
        bad = os.path.join(rev, 'from-maintainer', '0007-review-bad.md')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write(
                f'---\n编号: 0007  # 注释\n议题: 0005\n方向: reviewer → maintainer\n'
                f'日期: {ts_now}\n针对: 0000\n状态请求: 待验收\n---\n\n'
                '# 0007｜坏信\n\n参考 from-reviewer/0005-plan-broken.md\n'
                '证据：evidence/0003-log.txt、evidence/0007-leak.txt、evidence/9999-missing.txt\n'
                'token=ghp_1234567890abcdefghijklmnop\n\n'
                '## 需要用户授权的动作\n（本轮若有：先落 AUTH-LOG.md 一行再执行。）\n'
            )
        errs_bad, warns_bad = preflight_letter.preflight(repo, bad)
        joined = '\n'.join(errs_bad)
        assert '不允许使用类型 review' in joined, errs_bad
        assert '行尾不允许带 # 注释' in joined, errs_bad
        assert '方向应为 maintainer' in joined, errs_bad
        assert '占位符 0000' in joined, errs_bad
        assert '撞号' in joined, errs_bad
        assert '结束标记' in joined, errs_bad
        assert '疑似泄露敏感信息（GitHub Token）' in joined, errs_bad
        assert '0003-log.txt 缺少末行结束标记' in joined, errs_bad
        assert '0007-leak.txt 疑似泄露敏感信息（Bearer Token）' in joined, errs_bad
        assert '9999-missing.txt，但文件不存在' in joined, errs_bad
        assert '仍为模板提示语' in joined, errs_bad
        assert any('断链' in w for w in warns_bad), warns_bad

        # 7) 测试嵌套子目录被拦截 + review 未选结论被拦截
        nested_dir = os.path.join(rev, 'from-reviewer', 'sub')
        os.makedirs(nested_dir)
        nested_file = os.path.join(nested_dir, '0008-review-nested.md')
        with open(nested_file, 'w', encoding='utf-8') as fh:
            fh.write(
                f'---\n编号: 0008\n议题: 0005\n方向: reviewer → maintainer\n'
                f'日期: {ts_now}\n针对: 0007\n状态请求: 待对方\n---\n\n'
                '# 0008｜嵌套\n\n## 结论\n- **结论**：通过 / 有条件通过（免复审微调项） / 退回（需复审必改项）\n\n—— 0008 全文完 ——\n'
            )
        errs_nested, _ = preflight_letter.preflight(repo, nested_file)
        joined_n = '\n'.join(errs_nested)
        assert '不允许嵌套子目录' in joined_n, errs_nested
        assert '仍为模板选项' in joined_n, errs_nested

        # 8) 测试 preflight_letter.py 在独立目录（无 scan_review.py）与无参常量沙箱模式下运行
        os.remove(bad)  # 移除测试 6 制造的 0007 撞号坏文件
        sandbox_dir = os.path.join(tmp, 'isolated_sandbox')
        os.makedirs(sandbox_dir)
        standalone_pf = os.path.join(sandbox_dir, 'preflight_standalone.py')
        pf_src = scan_review.read_text(os.path.join(SCRIPT_DIR, 'preflight_letter.py'))
        pf_src = pf_src.replace("REPO = r'__REPO__'", f"REPO = r'{repo}'").replace(
            "LETTER = r'__LETTER__'", "LETTER = r'review/from-maintainer/0007-delivery-clean.md'"
        )
        with open(standalone_pf, 'w', encoding='utf-8') as fh:
            fh.write(pf_src)
        p_sb = subprocess.run(
            [sys.executable, standalone_pf],
            cwd=sandbox_dir, capture_output=True, text=True, encoding='utf-8',
        )
        assert p_sb.returncode == 0 and 'PREFLIGHT PASSED' in p_sb.stdout, (p_sb.returncode, p_sb.stdout, p_sb.stderr)

    print('[OK] 全部单元测试与边界回归用例通过（scan_review / sync_status / preflight_letter）')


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
