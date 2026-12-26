"""The optional browser panel, chat/sync server, service supervisor and drop reader."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from . import __version__

COMMANDS = ('workspace', 'server', 'service', 'drop', 'plugin', 'remote', 'paths', 'pair')
ROOT = Path(__file__).resolve().parent
RUNTIMES = {'workspace': 'shell/workspace.py', 'server': 'server/lifeos_server.py',
            'service': 'server/services.py', 'drop': 'server/droppull.py'}


def launch(command, env=None):
    """Keep Unix signal handling and preserve Windows argument boundaries and exit codes."""
    if os.name == 'nt':
        raise SystemExit(subprocess.run(command, env=env).returncode)
    os.execve(command[0], command, dict(os.environ) if env is None else env)


def install(tool, arguments):
    parser = argparse.ArgumentParser(prog=f'lifeos-panel {tool} install',
                                     description=f'Install macOS launchd jobs for {tool}.')
    parser.add_argument('vault', nargs='?', help='vault directory; defaults to LIFEOS_VAULT')
    args = parser.parse_args(arguments)
    env = dict(os.environ)
    if args.vault:
        env['LIFEOS_VAULT'] = str(Path(args.vault).expanduser().resolve())
    from .shell.core import _bootstrap_command
    env['LIFEOS_PANEL_CORE_CLI'] = subprocess.check_output(
        [*_bootstrap_command(), 'path', 'cli'], env=env, text=True).strip()
    env['LIFEOS_PANEL_PYTHON'] = sys.executable
    script = 'shell/workspace_install.sh' if tool == 'workspace' else 'server/install.sh'
    run_script(script, env)


def run_script(relative, env=None):
    bash = shutil.which('bash')
    if not bash:
        raise SystemExit('error: this installer requires bash')
    launch([bash, str(ROOT / relative)], env)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ['--shell-path']:
        print(ROOT / 'shell')
        return 0
    if argv and argv[0] == 'paths':
        parser = argparse.ArgumentParser(prog='lifeos-panel paths', description='Installed package resources and documentation.')
        parser.add_argument('--json', action='store_true')
        args = parser.parse_args(argv[1:])
        data = {name: str(ROOT / folder) for name, folder in [('plugin', 'obsidian_plugin'), ('remote', 'remote'),
                ('docs', 'docs'), ('skills', 'skills')]}
        print(json.dumps(data) if args.json else '\n'.join(f'{key}={value}' for key, value in data.items()))
        return 0
    if argv[:1] == ['pair']:
        from .server.pairing import main as pair
        return pair(argv[1:])
    if argv[:1] == ['plugin']:
        if argv[1:2] == ['bundle']:
            parser = argparse.ArgumentParser(prog='lifeos-panel plugin bundle')
            parser.add_argument('destination', type=Path, help='new zip for an empty mobile vault')
            args = parser.parse_args(argv[2:])
            from .obsidian_plugin.install import bundle
            try:
                bundle(args.destination)
            except OSError as error:
                parser.error(str(error))
            return 0
        if argv[1:2] == ['install']:
            launch([sys.executable, str(ROOT / 'obsidian_plugin/install.py'), *argv[2:]])
        parser = argparse.ArgumentParser(prog='lifeos-panel plugin', description='Obsidian plugin: install <vault> [--dry-run] or bundle <new.zip>.')
        parser.parse_args(argv[1:])
        parser.print_help()
        return 0
    if argv[:1] == ['remote']:
        commands = {'tls': 'panel-tls.sh', 'check': 'panel-check.sh', 'passthrough': 'panel-passthrough.sh', 'ssh': 'panel-ssh.py'}
        if len(argv) < 2 or argv[1] in ('--help', '-h'):
            print('Usage: lifeos-panel remote {tls,check,passthrough,ssh} [arguments]')
            return 0
        name = argv[1]
        if name not in commands:
            raise SystemExit('error: unknown remote command')
        if any(flag in argv[2:] for flag in ('--help', '-h')):
            print(f'Usage: lifeos-panel remote {name} [arguments]\n' +
                  (ROOT / 'remote' / commands[name]).read_text(encoding='utf-8').split('set -', 1)[0][:4000])
            return 0
        target = ROOT / 'remote' / commands[name]
        if target.suffix == '.py':
            launch([sys.executable, str(target), *argv[2:]])
        bash = shutil.which('bash')
        if not bash:
            raise SystemExit('error: remote setup requires bash')
        launch([bash, str(target), *argv[2:]])
    if argv and argv[0] in RUNTIMES:
        tool, arguments = argv[0], argv[1:]
        if tool in ('workspace', 'server') and arguments[:1] == ['install']:
            install(tool, arguments[1:])
        if tool == 'drop' and arguments[:1] in (['serve'], ['deploy']):
            mode = arguments[0]
            parser = argparse.ArgumentParser(prog=f'lifeos-panel drop {mode}',
                description='Write-only drop HTTP service.' if mode == 'serve' else 'Deploy the drop box using HOST, ORIGIN and VHOST.')
            parser.parse_args(arguments[1:])
            if mode == 'deploy':
                run_script('server/drop_deploy.sh')
            target = ROOT / 'server/drop.py'
            launch([sys.executable, str(target)])
        launch([sys.executable, str(ROOT / RUNTIMES[tool]), *arguments])
    parser = argparse.ArgumentParser(prog='lifeos-panel', description=__doc__)
    parser.add_argument('--version', action='version', version=__version__)
    parser.add_argument('--json', action='store_true', help='print executable metadata as JSON')
    parser.add_argument('command', nargs='?', choices=COMMANDS)
    args = parser.parse_args(argv)
    if args.command:
        parser.error('place the runtime command before its arguments')
    if args.json:
        print(json.dumps({'version': __version__, 'commands': list(COMMANDS), 'stage': 'runtime',
                          'available': list(COMMANDS)}))
    else:
        parser.print_help()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
