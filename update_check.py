"""Check GitHub and install a verified update at the user’s request."""
from contextlib import suppress
from dataclasses import dataclass
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit


CURRENT_VERSION = '1.5.0'
_REPO = 'mortified-cs/meowfishing_macro'
BRANCH = 'feature/multi-area-selling'
SOURCE = f'{_REPO} @ {BRANCH}'
_ROOT = Path(__file__).resolve().parent
_COMMON = ('Meowfishing.pyw', 'update_check.py', 'shorelines.npz', 'sale_replay.html')
_WINDOWS = ('Meowfishing.ico', 'requirements-windows.txt')
_MAC = ('mac_backend.py', 'requirements-mac.txt', 'Meowfishing.icns', 'Meowfishing.png')
_MAX_FILE = 8 * 1024 * 1024
_SETUP = 'Meowfishing-Setup.cmd'
_LATEST = f'/repos/{_REPO}/releases/latest'
_TEMP_PREFIX = 'meowfishing-update-'
_MAX_SETUP = 128 * 1024
_TAG = re.compile(r'v(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}')


class UpdateError(RuntimeError):
    """A short message safe to display without URLs or raw server responses."""


@dataclass(frozen=True)
class Release:
    version: str
    sha256: str
    size: int

    @property
    def tag(self):
        return 'v' + self.version


def _download_path(tag):
    return f'/{_REPO}/releases/download/{tag}/{_SETUP}'


def _read(response, limit, deadline):
    length = response.getheader('Content-Length')
    if length is not None and (not re.fullmatch('[0-9]{1,10}', length) or int(length) > limit):
        raise UpdateError('GitHub returned an unexpected file size.')
    data = bytearray()
    while True:
        if time.monotonic() >= deadline:
            raise UpdateError('GitHub took too long to respond. Try again later.')
        block = response.read1(min(65536, limit + 1 - len(data)))
        if not block:
            break
        data.extend(block)
        if len(data) > limit:
            raise UpdateError('The GitHub response was too large.')
    if length is not None and int(length) != len(data):
        raise UpdateError('The GitHub response was incomplete.')
    return bytes(data)


def _fetch(tag=None):
    """No automatic redirects. Only a setup download may move to GitHub's CDN."""
    host, path, limit = 'api.github.com', _LATEST, 1024 * 1024
    headers = {'User-Agent': 'Meowfishing-Macro/' + CURRENT_VERSION}
    if tag is None:
        headers['Accept'] = 'application/vnd.github+json'
    else:
        host, path, limit = 'github.com', _download_path(tag), _MAX_SETUP
    return _request(host, path, limit, headers)


def _request(host, path, limit, headers):
    try:
        context = ssl.create_default_context()
        # Standalone Python on macOS may lack a configured OpenSSL CA path.
        if sys.platform == 'darwin' and Path('/etc/ssl/cert.pem').is_file():
            context.load_verify_locations('/etc/ssl/cert.pem')
        deadline = time.monotonic() + 20
        while True:
            connection = http.client.HTTPSConnection(host, timeout=8, context=context)
            try:
                connection.request('GET', path, headers=headers)
                with connection.getresponse() as response:
                    if response.status == 200:
                        return _read(response, limit, deadline)
                    if response.status in (403, 429):
                        raise UpdateError('GitHub limited this request. Try again later.')
                    if host != 'github.com' or response.status not in (301, 302, 303, 307, 308):
                        raise UpdateError('GitHub could not provide the update. Try again later.')
                    cdn = urlsplit(response.getheader('Location', ''))
                    if (cdn.scheme != 'https' or cdn.netloc != 'release-assets.githubusercontent.com'
                            or not cdn.path.startswith('/github-production-release-asset/')
                            or cdn.fragment):
                        raise UpdateError('GitHub redirected to an unexpected download site.')
                    host = cdn.netloc
                    path = cdn.path + ('?' + cdn.query if cdn.query else '')
            finally:
                connection.close()
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise UpdateError('Could not connect securely to GitHub. Check your connection.') from exc


@dataclass(frozen=True)
class ForkBuild:
    commit: str
    files: tuple[tuple[str, str, int], ...]

    @property
    def tag(self):
        return self.commit[:8]


def _metadata(path):
    data = _request('api.github.com', f'/repos/{_REPO}/git/{path}', 1024 * 1024,
                    {'User-Agent': 'Meowfishing-Macro/' + CURRENT_VERSION,
                     'Accept': 'application/vnd.github+json', 'Cache-Control': 'no-cache'})
    try:
        info = json.loads(data)
        if isinstance(info, dict):
            return info
    except (ValueError, RecursionError):
        pass
    raise UpdateError('GitHub returned unreadable branch details.')


def _object_id(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{40}', value)


def _branch_head():
    ref = _metadata('ref/heads/' + BRANCH)
    obj = ref.get('object')
    if (ref.get('ref') != 'refs/heads/' + BRANCH or not isinstance(obj, dict)
            or obj.get('type') != 'commit' or not _object_id(obj.get('sha'))):
        raise UpdateError('Could not verify the selected GitHub branch.')
    return obj['sha']


def _payload():
    return _COMMON + (_MAC if sys.platform == 'darwin' else _WINDOWS)


def _blob_id(data):
    # Compare the exact bytes to GitHub's Git blob ID for the pinned tree.
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def _installed(build, root):
    payload = _payload()
    return all((root/name).is_file() and (root/name).stat().st_size == size
               and _blob_id((root/name).read_bytes()) == oid
               for name, oid, size in build.files if name in payload)


def check_fork() -> ForkBuild | None:
    """Compare installed app files. Documentation-only pushes need no reinstall."""
    commit = _branch_head()
    info = _metadata('trees/' + commit)
    tree = info.get('tree')
    if info.get('truncated') is not False or not isinstance(tree, list):
        raise UpdateError('Could not verify the GitHub file list.')
    scripts = ('Install.command',) if sys.platform == 'darwin' else ('Install.cmd', 'setup_windows.py')
    files = []
    for name in _payload() + scripts:
        rows = [item for item in tree if isinstance(item, dict) and item.get('path') == name]
        if len(rows) != 1:
            raise UpdateError('The selected build is incomplete.')
        row = rows[0]
        size = row.get('size')
        if (row.get('type') != 'blob' or row.get('mode') not in ('100644', '100755')
                or not _object_id(row.get('sha')) or type(size) is not int or not 0 < size <= _MAX_FILE):
            raise UpdateError('The selected build contains an unexpected file.')
        files.append((name, row['sha'], size))
    build = ForkBuild(commit, tuple(files))
    return None if _installed(build, _ROOT) else build


def _stage_fork(build, folder):
    # Only local allowlisted names from a fresh, identical offer may be written.
    if check_fork() != build:
        raise UpdateError('The branch changed. Check for updates again.')
    for name, oid, size in build.files:
        data = _request('raw.githubusercontent.com', f'/{_REPO}/{build.commit}/{name}', size,
                        {'User-Agent': 'Meowfishing-Macro/' + CURRENT_VERSION})
        if len(data) != size or _blob_id(data) != oid:
            raise UpdateError('A GitHub file failed verification. Nothing was installed.')
        if name == 'Install.cmd':
            # Match the checkout line endings specified by .gitattributes.
            data = data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
        with (folder/name).open('xb') as out:
            out.write(data)
    if _branch_head() != build.commit:
        raise UpdateError('The branch changed during download. Check for updates again.')
    return folder / ('Install.command' if sys.platform == 'darwin' else 'Install.cmd')


def check_latest() -> Release | None:
    """Return a newer stable release, or None when the app is up to date."""
    try:
        info = json.loads(_fetch())
    except (ValueError, RecursionError) as exc:
        raise UpdateError('GitHub returned unreadable release details.') from exc
    if (not isinstance(info, dict) or type(info.get('draft')) is not bool
            or type(info.get('prerelease')) is not bool):
        raise UpdateError('GitHub returned invalid release details.')
    if info['draft'] or info['prerelease']:
        return None
    tag = info.get('tag_name')
    if not isinstance(tag, str) or not _TAG.fullmatch(tag):
        raise UpdateError('The release version could not be verified.')
    if tuple(map(int, tag[1:].split('.'))) <= tuple(map(int, CURRENT_VERSION.split('.'))):
        return None
    assets = info.get('assets')
    if not isinstance(assets, list):
        raise UpdateError('The release has no setup file.')
    matches = [a for a in assets if isinstance(a, dict) and a.get('name') == _SETUP]
    if len(matches) != 1:
        raise UpdateError('The release must have exactly one setup file.')
    asset = matches[0]
    size, digest = asset.get('size'), asset.get('digest')
    if (asset.get('state') != 'uploaded'
            or asset.get('browser_download_url') != 'https://github.com' + _download_path(tag)
            or type(size) is not int or not 0 < size <= _MAX_SETUP
            or not isinstance(digest, str) or not re.fullmatch('sha256:[0-9a-f]{64}', digest)):
        raise UpdateError('GitHub could not verify the setup file.')
    return Release(tag[1:], digest[7:], size)


def prepare_update(release: Release) -> Path:
    """Recheck the offer, verify in memory and return the path for the caller."""
    latest = check_latest()
    if latest is None or latest != release:
        raise UpdateError('The release changed. Check for updates again.')
    data = _fetch(latest.tag)
    if len(data) != latest.size or hashlib.sha256(data).hexdigest() != latest.sha256:
        raise UpdateError('Setup failed verification. Nothing was installed.')
    path = None
    try:
        path = Path(tempfile.mkdtemp(prefix=_TEMP_PREFIX)) / _SETUP
        with path.open('xb') as script:
            script.write(data)
        return path
    except OSError as exc:
        if path is not None:
            cleanup_update(path)
        raise UpdateError('Could not save the update. Check available disk space.') from exc


def cleanup_update(path: Path):
    """Remove just the staged file and empty directory after setup exits."""
    path = Path(path)
    folder = path.parent
    if (path.name != _SETUP or not folder.name.startswith(_TEMP_PREFIX)
            or folder.parent != Path(tempfile.gettempdir()) or folder.is_symlink()
            or (sys.platform == 'win32' and folder.is_junction())):
        return
    with suppress(OSError):
        path.unlink(missing_ok=True)
        folder.rmdir()

def install_update(release):
    """Run the pinned setup in a private directory, returning a local launch command."""
    if isinstance(release, ForkBuild):
        try:
            with tempfile.TemporaryDirectory(prefix=_TEMP_PREFIX) as temp:
                script = _stage_fork(release, Path(temp))
                command, directory = _run_setup(script)
                root = (Path(command[-1]) / 'Contents' / 'Resources'
                        if sys.platform == 'darwin' else directory)
                if not _installed(release, root):
                    raise UpdateError('Could not verify the installed build. Reinstall from the fork ZIP.')
                return command, directory
        except OSError as exc:
            raise UpdateError('Could not stage or check the update. Check available disk space.') from exc
    script = prepare_update(release)
    try:
        return _run_setup(script)
    finally:
        cleanup_update(script)


def _run_setup(script):
    try:
        if sys.platform == 'darwin':
            command = ['/bin/bash', script.name, '--update']
            flags = 0
        else:
            # Pass only constant arguments to cmd, even when TEMP contains metacharacters.
            command = [str(Path(os.environ['SystemRoot']) / 'System32' / 'cmd.exe'),
                       '/d', '/c', script.name, '--update']
            flags = subprocess.CREATE_NO_WINDOW
        proc = subprocess.run(command, cwd=script.parent, check=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, creationflags=flags, timeout=900)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError('Setup did not finish. Check your connection and free disk space.') from exc

    if sys.platform == 'darwin':
        bundle = Path.home() / 'Applications' / 'Meowfishing Macro.app'
        if not (bundle / 'Contents' / 'Resources' / '.meowfishing-install').is_file():
            raise UpdateError('Could not find the updated application.')
        return ['/usr/bin/open', '-n', str(bundle)], bundle.parent

    # Accept only the build name emitted after shortcut and package verification.
    names = re.findall(rb'^MEOWFISHING_BUILD=(build-[0-9]{1,5}-[0-9]{1,5})\r?$', proc.stdout, re.M)
    if len(names) != 1:
        raise UpdateError('Could not confirm the Windows installation.')
    base = (Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'MeowfishingMacro').resolve()
    target = (base / names[0].decode('ascii')).resolve()
    python = target / 'python' / 'pythonw.exe'
    app = target / 'Meowfishing.pyw'
    if (target.parent != base or not (target / '.installed').is_file() or
            not python.is_file() or not app.is_file()):
        raise UpdateError('Could not verify the new installation folder.')
    return [str(python), '-I', '-B', str(app)], target
