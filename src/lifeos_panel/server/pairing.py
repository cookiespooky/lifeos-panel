"""Issue short-lived invitations locally. Only an interactive host can approve sync."""
import argparse
from contextlib import closing, contextmanager
import hashlib
import re
import secrets
import sqlite3
import sys
import time
from urllib.parse import urlencode, urlsplit

TTL = 120


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Devices:
    def __init__(self, conf, vault, clock=time.time):
        self.path = conf / 'paired-devices' / (digest(str(vault.resolve())) + '.sqlite')
        self.clock = clock

    @contextmanager
    def transaction(self):
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, invite TEXT UNIQUE, '
                       'expires INTEGER, token TEXT UNIQUE, code TEXT, active INTEGER DEFAULT 0)')
            db.execute('DELETE FROM devices WHERE active=0 AND expires<=?', (self.clock(),))
            yield db

    def invite(self):
        device = secrets.token_hex(8)
        ticket = secrets.token_urlsafe(32)
        with self.transaction() as db:
            db.execute('INSERT INTO devices(id,invite,expires) VALUES (?,?,?)',
                       (device, digest(ticket), self.clock() + TTL))
        return device, ticket

    def claim(self, ticket):
        if not isinstance(ticket, str) or not re.fullmatch(r'[\w-]{43}', ticket) or not self.path.is_file():
            return None
        token = 'device-' + secrets.token_urlsafe(32)
        code = f'{secrets.randbelow(10**8):08d}'
        with self.transaction() as db:
            result = db.execute('UPDATE devices SET invite=NULL,token=?,code=? WHERE invite=? AND expires>?',
                                (digest(token), code, digest(ticket), self.clock()))
            return {'token': token, 'code': code} if result.rowcount == 1 else None

    def approve(self, device, code):
        with self.transaction() as db:
            result = db.execute('UPDATE devices SET active=1,code=NULL WHERE id=? AND active=0 '
                                'AND code=? AND expires>?', (device, code, self.clock()))
            if result.rowcount == 1:
                return True
            db.execute('DELETE FROM devices WHERE id=? AND active=0', (device,))
            return False

    def revoke(self, device):
        with self.transaction() as db:
            return db.execute('DELETE FROM devices WHERE id=?', (device,)).rowcount == 1

    def active(self):
        with self.transaction() as db:
            return [row[0] for row in db.execute('SELECT id FROM devices WHERE active=1')]

    def accepts(self, token):
        if not token.startswith('device-') or not self.path.is_file():
            return False
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute('SELECT 1 FROM devices WHERE token=? AND active=1',
                              (digest(token),)).fetchone() is not None


def invitation(origin, ticket):
    url = urlsplit(origin)
    if (url.scheme != 'https' or not url.hostname or url.username is not None or
            origin != 'https://' + url.netloc or not re.fullmatch(r'[A-Za-z0-9.-]+(:[0-9]+)?', url.netloc)):
        raise ValueError('Enter an HTTPS origin without a path, credentials or query')
    return 'obsidian://lifeos-pair?' + urlencode(dict(origin=origin, invite=ticket))


def main(argv):
    parser = argparse.ArgumentParser(prog='lifeos-panel pair')
    commands = parser.add_subparsers(dest='operation', required=True)
    commands.add_parser('invite').add_argument('origin', help='HTTPS origin of the TLS sync server')
    commands.add_parser('revoke').add_argument('id')
    commands.add_parser('list')
    args = parser.parse_args(argv)
    from ..shell.core import CONF, VAULT
    devices = Devices(CONF, VAULT)
    if args.operation == 'list':
        for device in devices.active():
            print(device)
        return 0
    if args.operation == 'revoke':
        if not devices.revoke(args.id):
            parser.error('unknown device')
        print('Access revoked')
        return 0
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error('show the invitation only in a local interactive terminal')
    try:
        import qrcode
    except ImportError:
        parser.error('install the optional qrcode package in this environment')
    try:
        invitation(args.origin, '')
    except ValueError as error:
        parser.error(str(error))
    device, ticket = devices.invite()
    approved = False
    try:
        qr = qrcode.QRCode()
        qr.add_data(invitation(args.origin, ticket))
        print(f'Sync device {device} at {args.origin}. Expires in {TTL}s.')
        qr.print_ascii(invert=True)
        code = input('Enter the eight digits shown by the intended phone to allow sync, or Enter to reject: ')
        approved = devices.approve(device, code)
        if not approved:
            parser.error('invitation rejected or expired')
        print(f'Sync approved. Revoke with lifeos-panel pair revoke {device}')
    finally:
        if not approved:
            devices.revoke(device)
    return 0
