"""Parse workspace/server arguments before importing vault-dependent runtime modules."""
import argparse
import sys


def parser(tool):
    result = argparse.ArgumentParser(prog=f'lifeos-panel {tool}', description=(
        'Browser workspace and local pages.' if tool == 'workspace' else 'Chat and vault sync server.'))
    if tool == 'workspace':
        result.add_argument('what', choices=['run', 'check', 'where', 'refresh', 'password'])
        result.add_argument('which', nargs='?', choices=['server', 'deepseek'], help='source to refresh')
        result.add_argument('--user', help='login to change; defaults to the owner')
        result.add_argument('--remove', action='store_true', help='remove --user and close its sessions')
        result.add_argument('--rename', metavar='LOGIN', help='rename --user while preserving its sessions')
        result.add_argument('--port', type=int, help='workspace port; defaults to workspace_port or 8794')
    else:
        result.add_argument('--tls-cert', help='PEM certificate chain for HTTPS and phone pairing')
        result.add_argument('--tls-key', help='PEM private key path for the TLS listener')
        result.add_argument('--host', default='0.0.0.0')
        result.add_argument('--port', type=int, default=8790)
    return result


def prepare(tool):
    """Help and invalid arguments never discover paths or initialize runtime state."""
    parser(tool).parse_args()
    import core
    try:
        core._load_context()
    except RuntimeError as error:
        print(f'error: {error}', file=sys.stderr)
        print('hint: run from a vault containing lifeos.yaml or set LIFEOS_VAULT; '
              'install the core CLI or set LIFEOS_CLI', file=sys.stderr)
        raise SystemExit(2) from None
