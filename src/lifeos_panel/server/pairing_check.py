"""Fresh device registration against an isolated TLS listener and a disposable core."""
from datetime import datetime, timedelta, timezone
import http.client
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile
import threading
from urllib.parse import urlsplit, parse_qs

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

import pairing


def tls(folder):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'localhost')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(minutes=10))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]), critical=False)
            .sign(key, hashes.SHA256()))
    chain = folder / 'test.pem'
    chain.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private = folder / 'private.pem'
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(chain, private)
    return server, ssl.create_default_context(cafile=str(chain))


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    vault, conf = root / 'vault', root / 'conf'
    vault.mkdir()
    (vault / 'lifeos.yaml').write_text('owner: Test\n', encoding='utf-8')
    os.environ.update(LIFEOS_CONF=str(conf), LIFEOS_VAULT=str(vault))
    import lifeos_server as runtime
    clock = [1]
    fixtures = pairing.Devices(conf, vault, lambda: clock[0])
    device, ticket = fixtures.invite()
    clock[0] += pairing.TTL
    assert not fixtures.claim(ticket)
    device, ticket = fixtures.invite()
    pending = fixtures.claim(ticket)
    assert not fixtures.approve(device, '') and not fixtures.approve(device, pending['code'])
    assert not fixtures.accepts(pending['token'])
    for url in ('http://localhost', 'https://localhost/path', 'https://name@localhost'):
        try:
            pairing.invitation(url, ticket)
        except ValueError:
            continue
        raise AssertionError('unsafe origin')
    devices = pairing.Devices(conf, vault)
    server, client = tls(root)
    srv = runtime.ThreadingHTTPServer(('127.0.0.1', 0), runtime.Handler)
    srv.token = 'fixture-master'
    srv.socket = server.wrap_socket(srv.socket, server_side=True)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()

    def call(path, token='', data=None):
        conn = http.client.HTTPSConnection('localhost', srv.server_port, timeout=5, context=client)
        conn.request('POST' if data is not None else 'GET', path,
                     body=json.dumps(data) if data is not None else None,
                     headers={'Authorization': 'Bearer ' + token})
        response = conn.getresponse()
        result = response.status, json.loads(response.read())
        conn.close()
        return result

    try:
        device, ticket = devices.invite()
        uri = pairing.invitation(f'https://localhost:{srv.server_port}', ticket)
        payload = {'invite': parse_qs(urlsplit(uri).query)['invite'][0]}
        status, grant = call('/pair', data=payload)
        assert status == 200 and srv.token not in uri and grant['token'] not in uri
        assert call('/pair', data=payload)[0] == 403
        assert call('/sync/list', grant['token'])[0] == 401
        assert devices.approve(device, grant['code'])
        assert devices.active() == [device]
        assert call('/sync/list', grant['token'])[0] == 200
        assert call('/ask', grant['token'], {})[0] == 401
        assert devices.revoke(device)
        assert call('/sync/list', grant['token'])[0] == 401
        for secret in (ticket, grant['token'], srv.token):
            assert secret.encode() not in devices.path.read_bytes()
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join()
print('TLS phone pairing: pending, expiry, rejection, approval, one use, limited scope and revocation passed')
