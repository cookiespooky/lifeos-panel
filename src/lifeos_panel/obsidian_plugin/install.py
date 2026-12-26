"""Install the Obsidian plugin without overwriting existing connection settings."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
FILES = ('manifest.json', 'main.js', 'styles.css')


def write_settings(path, data):
    fd, temporary = tempfile.mkstemp(prefix='.settings-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as out:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.write('\n')
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def bundle(destination):
    """Package only the distributable plugin files, without reading any vault or CONF."""
    with ZipFile(destination, 'x', compression=ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(HERE / name, '.obsidian/plugins/lifeos-chat/' + name)


def protect_settings(vault):
    relative = '.obsidian/plugins/lifeos-chat/data.json'
    ignore = vault / '.gitignore'
    if ignore.is_symlink() or any((vault / name).is_symlink() for name in (
            '.obsidian', '.obsidian/plugins', '.obsidian/plugins/lifeos-chat', relative)):
        raise ValueError('Refusing to install through a linked settings path')
    git = shutil.which('git')
    if git and subprocess.run([git, '-C', vault, 'rev-parse', '--is-inside-work-tree'], capture_output=True).returncode == 0:
        tracked = subprocess.run([git, '-C', vault, 'ls-files', '--', relative], capture_output=True, check=True)
        if tracked.stdout:
            raise ValueError('Plugin credentials are tracked. Review Git history and rotate exposed keys first.')
    if not ignore.exists() or relative not in ignore.read_text(encoding='utf-8').splitlines():
        with ignore.open('a', encoding='utf-8', newline='\n') as stream:
            stream.write('\n' + relative + '\n')


def install(vault, conf, *, dry_run=False, hostname=None):
    vault, conf = Path(vault).expanduser().resolve(), Path(conf).expanduser().resolve()
    if not (vault / '.obsidian').is_dir():
        raise ValueError('the vault has no .obsidian directory')
    dest = vault / '.obsidian/plugins/lifeos-chat'
    result = {'dry_run': dry_run, 'destination': str(dest), 'files': list(FILES)}
    if dry_run:
        return result
    protect_settings(vault)
    dest.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        shutil.copyfile(HERE / name, dest / name)
    settings = dest / 'data.json'
    token = conf / 'token'
    if not settings.exists() and token.is_file() and token.stat().st_size:
        if hostname is None:
            hostname = platform.node().split('.')[0]
            if platform.system() == 'Darwin':
                hostname = subprocess.check_output(['scutil', '--get', 'LocalHostName'], text=True).strip()
        write_settings(settings, {'endpoint': f'http://{hostname}.local:8790',
                                  'token': token.read_text(encoding='utf-8').strip(), 'folder': 'chat'})
    stats = conf / 'stats-token'
    if settings.is_file() and stats.is_file() and stats.stat().st_size:
        data = json.loads(settings.read_text(encoding='utf-8'))
        if not data.get('statsToken'):
            data['statsToken'] = stats.read_text(encoding='utf-8').strip()
            write_settings(settings, data)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog='lifeos-panel plugin install', description=__doc__)
    parser.add_argument('vault', nargs='?', default=os.environ.get('LIFEOS_VAULT'), help='Obsidian vault directory')
    parser.add_argument('--conf', default=os.environ.get('LIFEOS_CONF', '~/.config/lifeos'), help='configuration directory')
    parser.add_argument('--dry-run', action='store_true', help='show the destination without writing files or reading tokens')
    parser.add_argument('--json', action='store_true', help='print JSON')
    args = parser.parse_args(argv)
    if not args.vault:
        parser.error('pass a vault directory or set LIFEOS_VAULT')
    try:
        result = install(args.vault, args.conf, dry_run=args.dry_run)
    except (OSError, ValueError) as error:
        parser.exit(2, f'error: {error}\n')
    print(json.dumps(result) if args.json else f"plugin destination: {result['destination']}")


if __name__ == '__main__':
    main()
