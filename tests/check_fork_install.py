"""Run real update setup only on disposable GitHub-hosted runners."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch


def main():
    if (os.environ.get('GITHUB_ACTIONS') != 'true'
            or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted'):
        raise SystemExit('This install check requires a hosted Actions runner.')
    installed = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(installed))
    import update_check as updates
    assert updates._ROOT == installed

    # Pin to this checkout even if another push arrives while CI is running.
    # Only the GitHub responses are fixtures. Stage, setup, and the installed
    # app verification run through the same code as an accepted GUI update.
    def git(*args):
        return subprocess.check_output(['git', *args])

    head = git('rev-parse', 'HEAD').decode().strip()
    ref = dict(ref='refs/heads/feature/multi-area-selling', object=dict(type='commit', sha=head))
    rows, payload = [], {}
    for entry in git('ls-tree', 'HEAD').decode().splitlines():
        mode, kind, sha, name = entry.split(maxsplit=3)
        if kind == 'blob':
            data = git('cat-file', 'blob', sha)
            payload[f'/mortified-cs/meowfishing_macro/{head}/{name}'] = data
            rows.append(dict(mode=mode, type=kind, path=name, sha=sha, size=len(data)))

    def metadata(path):
        if path == 'ref/heads/feature/multi-area-selling':
            return ref
        assert path == 'trees/' + head
        return dict(truncated=False, tree=rows)

    def raw(host, path, limit, headers):
        assert host == 'raw.githubusercontent.com'
        return payload[path]

    with patch.object(updates, '_metadata', metadata), patch.object(updates, '_request', raw):
        assert updates.check_fork() is None, 'Clean installation differs from source'
        with tempfile.TemporaryDirectory() as older, patch.object(updates, '_ROOT', Path(older)):
            offer = updates.check_fork()
            assert offer.commit == head
            command, directory = updates.install_update(offer)
        if sys.platform == 'darwin':
            assert command[:2] == ['/usr/bin/open', '-n']
            target = Path(command[-1]) / 'Contents' / 'Resources'
        else:
            assert Path(command[0]).name == 'pythonw.exe' and directory != installed
            target = directory
        with patch.object(updates, '_ROOT', target):
            assert updates.check_fork() is None
    print('Native fork update verified', sys.platform, head)


if __name__ == '__main__':
    main()
