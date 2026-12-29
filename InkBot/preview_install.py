"""Fresh, isolated macOS preview only. No imports of the user's working profile."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from build_catalog import build, ROOT

START = """#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
root="$PWD"
cd "$root/.hermes/workspace"
exec /usr/bin/env -i HOME="$root" HERMES_HOME="$root/.hermes" PATH="/Applications/Hermes Agent.app/Contents/Resources/agent-payload/bin:/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin" LANG=en_US.UTF-8 hermes chat
"""


def install(home, catalog):
    folder = home / 'plugins' / 'inkbot-bridge'
    shutil.copytree(ROOT / 'inkbot-bridge', folder)
    sys.path.insert(0, str(folder))
    import deployment
    import prompt_deploy
    for key in ('SOUL.md', 'AGENTS.md'):
        row = prompt_deploy.preview(home, 'default', key)
        if row['current'] or not row['canApply']:
            raise RuntimeError('模板不是空白状态')
        saved = prompt_deploy.apply(home, 'default', dict(id=key, profile='default',
            action='apply', digest=row['digest'], confirmed=True))
        if not saved['canRestore'] or saved['current'] != row['proposed']:
            raise RuntimeError('模板回读不一致')
    tokens = {x['id']: x['token'] for x in deployment.run(home)['items']
              if x['category'] == 'skill' and x['state'] == 'missing' and not x.get('warning')
              and x.get('token') and x.get('sha256')}
    if tokens:
        result = deployment.run(home, dict(action='install', ids=list(tokens), tokens=tokens))
        if not set(tokens) <= {x['id'] for x in result['items'] if x['state'] == 'current'}:
            raise RuntimeError('技能回读不一致')
    cli = ['hermes', 'plugins']
    subprocess.run(cli + ['enable', 'inkbot-bridge', '--no-allow-tool-override'], check=True, cwd=home)
    listing = subprocess.check_output(cli + ['list', '--user', '--enabled', '--plain'], cwd=home, text=True)
    if not any('inkbot-bridge' in line and catalog['suiteVersion'] in line for line in listing.splitlines()):
        raise RuntimeError('未确认已启用的手机互联版本')
    for label, effort in [('开始聊天', ''), ('快速问答', ' --reasoning low')]:
        start = home.parent / (label + '.command')
        start.write_text(START.rstrip() + effort + '\n')
        start.chmod(0o700)
    print('已核对手机互联、两份模板和', len(tokens), '项推荐技能。')


def main():
    catalog = build(check=True)
    base = Path.home()
    if base.name != 'InkBot Preview' or base.is_symlink():
        raise SystemExit('仅允许隔离试装')
    # Candidate and release may share a suite version. Never open stale code as the new build.
    dest = base / (catalog['suiteVersion'] + '-' + catalog['plugins']['inkbot-bridge']['sha256'][:12])
    if dest.exists() or dest.is_symlink():
        print('目录已存在，未覆盖。请检查：', dest)
        return
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        root = Path(tmp) / 'profile'
        home = root / '.hermes'
        home.mkdir(parents=True, mode=0o700)
        os.environ.update(HOME=str(root), HERMES_HOME=str(home))
        install(home, catalog)
        root.rename(dest)
    print('隔离部署完成，未连接原有账号或网关。双击开始聊天：', dest)
    if os.isatty(1):
        subprocess.run(['/usr/bin/open', str(dest)])


if __name__ == '__main__':
    main()
