#!/usr/bin/env python3
"""Offline source, CLI and private-data checks for the panel tool."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKIP = {'.git', '.venv', 'build', 'dist', '__pycache__'}


def patterns(words, vaults):
    found = [re.compile(r'/(?:Users|home)/[A-Za-z][A-Za-z0-9_-]*|C:\\Users\\[A-Za-z]'),
             re.compile(r'ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-ant-[A-Za-z0-9_-]{20,}')]
    if words.is_file():
        for number, line in enumerate(words.read_text(encoding='utf-8').splitlines(), 1):
            if line.strip() and not line.lstrip().startswith('#'):
                try:
                    found.append(re.compile(line.strip(), re.I))
                except re.error:
                    raise ValueError(f'invalid private-word regex at line {number}') from None
    if vaults.is_file():
        for line in vaults.read_text(encoding='utf-8').splitlines():
            if not line.strip() or line.lstrip().startswith('#'):
                continue
            vault = Path(line.strip()).expanduser()
            for folder in ('personalities', 'contacts'):
                for note in (vault / folder).glob('*.md'):
                    for word in note.stem.split():
                        if len(word) >= 4 and word[0].isupper() and word.isalpha():
                            found.append(re.compile(rf'(?<!\w){re.escape(word)}(?!\w)', re.I))
    return found


def private_files(root, checks):
    found = []
    for path in root.rglob('*'):
        relative = path.relative_to(root)
        if not path.is_file() or any(part in SKIP or part.endswith('.egg-info') for part in relative.parts):
            continue
        try:
            text = path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            continue
        if any(pattern.search(text) for pattern in checks):
            found.append(relative.as_posix())
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--standalone', action='store_true', help='public checks with invented CLI; no adjacent core required')
    args = parser.parse_args()
    subprocess.run(['node', str(ROOT / 'fixtures/visibility.js')], check=True)
    if args.standalone:
        for path in (ROOT / 'src').rglob('*.py'):
            compile(path.read_text(encoding='utf-8'), str(path), 'exec')
        for path in (ROOT / 'src').rglob('*.js'):
            subprocess.run(['node', '--check', str(path)], check=True, capture_output=True)
        checks = patterns(Path(os.environ.get('LIFEOS_PANEL_PRIVATE_WORDS', '~/.config/lifeos-panel/private-words')).expanduser(),
                          Path(os.environ.get('LIFEOS_PANEL_NAME_VAULTS', '~/.config/lifeos-panel/name-vaults')).expanduser())
        leaked = private_files(ROOT, checks)
        if leaked:
            raise SystemExit('Private markers found in: ' + ', '.join(leaked))
        subprocess.run([sys.executable, str(ROOT / 'public_check.py')], check=True)
        print('Standalone checks passed; private-source parity and full-core integration were not run')
        return
    for path in (ROOT / 'src').rglob('*.py'):
        compile(path.read_text(encoding='utf-8'), str(path), 'exec')
    compile(Path(__file__).read_text(encoding='utf-8'), str(Path(__file__)), 'exec')
    env = {**os.environ, 'PYTHONPATH': str(ROOT / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'}
    with tempfile.TemporaryDirectory(prefix='lifeos-panel-check-') as tmp:
        tmp = Path(tmp).resolve()
        env.update(LIFEOS_CONF=str(tmp / 'conf'), DIR=str(tmp / 'remote-state'))
        def cli(*arguments):
            return subprocess.run([sys.executable, '-m', 'lifeos_panel', *arguments], cwd=tmp, env=env,
                                  capture_output=True, text=True, encoding='utf-8')
        result = cli('--json')
        assert result.returncode == 0 and json.loads(result.stdout)['stage'] == 'runtime'
        assert cli('--help').returncode == 0 and cli('--version').stdout.strip() == '0.3.12'
        for command in ('workspace', 'server'):
            assert cli(command, 'install', '--help').returncode == 0
        for command in ('serve', 'deploy'):
            assert cli('drop', command, '--help').returncode == 0
        assert cli('plugin', 'install', '--help').returncode == 0
        for name in ('tls', 'check', 'passthrough', 'ssh'):
            assert cli('remote', name, '--help').returncode == 0
        assert cli('remote', 'tls', 'init', '--help').returncode == 0
        assert json.loads(cli('paths', '--json').stdout)['plugin'].endswith('obsidian_plugin')
        assert list(tmp.iterdir()) == []
        words, vaults = tmp / 'words', tmp / 'vaults'
        contacts = tmp / 'vault/contacts'
        contacts.mkdir(parents=True)
        (contacts / 'FixtureSurname.md').write_text('', encoding='utf-8', newline='\n')
        words.write_text('# example\nFixtureMarker\n', encoding='utf-8', newline='\n')
        vaults.write_text(str(contacts.parent) + '\n', encoding='utf-8', newline='\n')
        (contacts.parent / 'lifeos.yaml').write_text('owner: Check\n', encoding='utf-8', newline='\n')
        env.update(LIFEOS_VAULT=str(contacts.parent), LIFEOS_CONF=str(tmp / 'conf'),
                   LIFEOS_WORKSPACE=str(tmp / 'ws'), LIFEOS_WORKSPACE_CWD=str(contacts.parent),
                   LIFEOS_WORKSPACE_PAGES=str(contacts.parent / 'workspace'),
                   LIFEOS_CLI=str(Path(os.environ.get('LIFEOS_CORE_CHECKOUT', ROOT.parent / 'lifeos')) / 'bin/lifeos'))
        for command in ('workspace', 'server', 'service', 'drop'):
            result = cli(command, '--help')
            assert result.returncode == 0, result.stderr
        result = cli('service', 'list', '--json')
        assert result.returncode == 0 and json.loads(result.stdout)

        sample = tmp / 'source'
        sample.mkdir()
        (sample / 'bad.txt').write_text('FixtureMarker', encoding='utf-8', newline='\n')
        assert private_files(sample, patterns(words, vaults)) == ['bad.txt']
        (sample / 'bad.txt').write_text('FixtureSurname', encoding='utf-8', newline='\n')
        assert private_files(sample, patterns(words, vaults)) == ['bad.txt']
        # Whole-name scanning alone misses declined forms; release lists must cover them.
        (sample / 'bad.txt').write_text('FixtureSurnameDeclined', encoding='utf-8', newline='\n')
        assert private_files(sample, patterns(words, vaults)) == []
        with words.open('a', encoding='utf-8') as stream:
            stream.write(r'(?<!\w)FixtureSurname(?:Declined)?(?!\w)' + '\n')
        assert private_files(sample, patterns(words, vaults)) == ['bad.txt']
    checks = patterns(Path(os.environ.get('LIFEOS_PANEL_PRIVATE_WORDS', '~/.config/lifeos-panel/private-words')).expanduser(),
                      Path(os.environ.get('LIFEOS_PANEL_NAME_VAULTS', '~/.config/lifeos-panel/name-vaults')).expanduser())
    leaked = private_files(ROOT, checks)
    if leaked:
        raise SystemExit('Private markers found in: ' + ', '.join(leaked))
    shell = ROOT / 'src/lifeos_panel/shell'
    core = Path(os.environ.get('LIFEOS_CORE_CHECKOUT', ROOT.parent / 'lifeos')).resolve()
    runtime_env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'LIFEOS_CORE_CHECKOUT': str(core),
                   'LIFEOS_CLI': str(core / 'bin/lifeos')}
    package = ROOT / 'src/lifeos_panel'
    for path in sorted(package.rglob('*.sh')):
        subprocess.run(['bash', '-n', str(path)], check=True, capture_output=True)
    for path in sorted(package.rglob('*.js')):
        subprocess.run(['node', '--check', str(path)], check=True, capture_output=True)
    for path in sorted((ROOT / 'src/lifeos_panel').rglob('*_check.py')):
        result = subprocess.run([sys.executable, str(path)], env=runtime_env, capture_output=True,
                                text=True, encoding='utf-8')
        if result.returncode:
            print(result.stdout[-12000:], file=sys.stderr)
            print(result.stderr[-12000:], file=sys.stderr)
            raise SystemExit(f'Failed: {path.relative_to(ROOT)}')
        print(f'{path.name}: passed', flush=True)
    subprocess.run(['node', str(shell / 'workspace_app/lib/pult_check.js')], check=True,
                   capture_output=True)
    print('lifeos-panel check passed: shell/server/services/drop, JS and private-data scan')


if __name__ == '__main__':
    main()
