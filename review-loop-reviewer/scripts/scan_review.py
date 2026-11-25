# scan_review.py — 在设备上运行（run_python_on_device），只读。
# 用法：把 REPO 改成仓库根目录的设备原生路径（Windows 用 r'L:\git\xxx'）。
REPO = r'__REPO__'
import os, re
R = os.path.join(REPO, 'review')
def fm(path):
    t = open(path, encoding='utf-8', errors='replace').read()
    m = re.match(r'^---\s*\n(.*?)\n---\s*\n', t.replace('\r\n', '\n'), re.S); d = {}
    if m:
        for line in m.group(1).splitlines():
            if ':' in line:
                k, v = line.split(':', 1); d[k.strip()] = v.strip()
    h = re.search(r'^#\s+(.+)$', t, re.M)
    return d, (h.group(1).strip() if h else '')
if not os.path.isdir(R):
    print('NO_REVIEW_DIR', R); raise SystemExit
letters = []
for side in ('from-reviewer', 'from-maintainer', 'resolved'):
    p = os.path.join(R, side)
    if not os.path.isdir(p): print('MISSING_DIR', side); continue
    for f in sorted(os.listdir(p)):
        if not re.match(r'^\d{4}-.+\.md$', f): continue
        full = os.path.join(p, f); d, title = fm(full)
        body = open(full, encoding='utf-8', errors='replace').read()
        has_fm = body.replace('\r\n', '\n').startswith('---\n') and bool(d)
        last = (body.rstrip().splitlines() or [''])[-1].strip()
        has_end = bool(re.fullmatch(r'——\s*' + f[:4] + r'\s*全文完\s*——', last))
        letters.append(dict(no=f[:4], side=side, file=f, mtime=os.path.getmtime(full), meta=d,
                            title=title, fm=has_fm, end=has_end))
nums = {}
for l in letters: nums.setdefault(l['no'], []).append(l['side'] + '/' + l['file'])
mx = max([int(k) for k in nums] or [0])
import datetime as _dt
tz = _dt.timezone(_dt.timedelta(hours=8))
print('LETTERS（按编号；resolved 也计入编号空间）:')
for l in sorted(letters, key=lambda x: (x['no'], x['side'])):
    md = l['meta']
    print(f"  {l['no']} {l['side']:<16} {l['file']}  | 议题={md.get('议题','-')} 回复={md.get('回复','-')} 状态请求={md.get('状态请求','-')} 日期={md.get('日期','-')}")
    print(f"       {l['title'][:90]}")
    print(f"       完整性: frontmatter={'ok' if l['fm'] else 'MISSING'} 结束行={'ok' if l['end'] else 'MISSING'}  mtime={_dt.datetime.fromtimestamp(l['mtime'], tz):%Y-%m-%d %H:%M:%S %z}")
print('MAX_NO', f'{mx:04d}', '→ NEXT', f'{mx+1:04d}')
print('DUPLICATE_NUMBERS', {k: v for k, v in nums.items() if len(v) > 1} or 'none')
print('INCOMPLETE（缺 frontmatter 或结束行；旧规则下的信没有结束行属正常）', [l['side']+'/'+l['file'] for l in letters if not (l['fm'] and l['end'])])
open_rev = [l['file'] for l in letters if l['side'] == 'from-reviewer']
print('REVIEWER_LETTERS_NOT_RESOLVED', open_rev)
for extra in ('STATUS.md', 'AUTH-LOG.md', 'PROCESS.md'):
    p = os.path.join(R, extra)
    if os.path.exists(p):
        if extra == 'PROCESS.md':
            print('PROCESS.md', os.path.getsize(p), 'bytes'); continue
        print(f'===== {extra}'); print(open(p, encoding='utf-8', errors='replace').read()[:5000])
ev = os.path.join(R, 'evidence')
if os.path.isdir(ev): print('EVIDENCE', sorted(os.listdir(ev)))
ga = os.path.join(REPO, '.gitattributes')
print('GITATTRIBUTES', open(ga).read().strip() if os.path.exists(ga) else 'none')
g = os.path.join(REPO, '.git')
if os.path.isdir(g):
    head = open(os.path.join(g, 'HEAD')).read().strip(); print('GIT_HEAD', head)
    if head.startswith('ref:'):
        rp = os.path.join(g, *head[5:].split('/'))
        if os.path.exists(rp): print('HEAD_COMMIT', open(rp).read().strip()[:12])
    pr = os.path.join(g, 'packed-refs')
    if os.path.exists(pr): print(''.join(l for l in open(pr) if 'tags/' in l or 'remotes' in l or l.startswith('^'))[:1500])
