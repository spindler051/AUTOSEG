"""Minimal OAuth 2.1 authorization server for the AUTOSEG MCP endpoint.

ChatGPT custom connectors support OAuth/no-auth rather than custom API-key
headers. This module provides protected-resource and authorization-server
metadata, dynamic client registration (public clients + PKCE S256),
authorization-code and refresh-token grants, and a silent authorize step that
reuses the existing AUTOSEG browser session instead of adding a separate
consent UI.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from flavors.autoseg.modules import accounts, identity, web_session
from officina.core import prestadores_ext as ext

SCOPE = 'mcp:use'
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 24 * 3600
CODE_TTL = 300
TOKEN_PREFIX = 'autoseg_oauth_'
REFRESH_PREFIX = 'autoseg_refresh_'
CLIENT_PREFIX = 'autoseg_oauth_client_'


def _now():
    from datetime import datetime
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _epoch():
    return int(time.time())


def _hash(value):
    return hashlib.sha256(str(value).encode('utf-8')).hexdigest()


def public_origin():
    return (os.environ.get('AUTOSEG_PUBLIC_URL') or 'https://autoseg.app').strip().rstrip('/')


def resource_url():
    return public_origin() + '/mcp'


def protected_resource_metadata_url():
    return public_origin() + '/.well-known/oauth-protected-resource'


def install(banco):
    with ext.db(banco) as c:
        c.execute('''CREATE TABLE IF NOT EXISTS mcp_oauth_clients(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_id TEXT NOT NULL UNIQUE,
            client_name TEXT NOT NULL DEFAULT '',
            redirect_uris TEXT NOT NULL,
            created_at TEXT NOT NULL
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS mcp_oauth_codes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code_hash TEXT NOT NULL UNIQUE,
            client_id TEXT NOT NULL,
            account_id INTEGER,
            identity_kind TEXT NOT NULL,
            identity_id INTEGER NOT NULL,
            redirect_uri TEXT NOT NULL,
            scopes TEXT NOT NULL,
            code_challenge TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            used_at TEXT,
            created_at TEXT NOT NULL
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS mcp_oauth_tokens(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT NOT NULL UNIQUE,
            refresh_hash TEXT NOT NULL UNIQUE,
            client_id TEXT NOT NULL,
            account_id INTEGER,
            identity_kind TEXT NOT NULL,
            identity_id INTEGER NOT NULL,
            scopes TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            refresh_expires_at INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            last_used_at TEXT,
            revoked_at TEXT
        )''')


def _json(handler, status, payload, *, headers=None):
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    handler.send_response(status)
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(raw)))
    handler.send_header('Cache-Control', 'no-store, max-age=0')
    handler.send_header('X-Content-Type-Options', 'nosniff')
    for key, value in (headers or {}).items():
        handler.send_header(key, value)
    handler.end_headers()
    handler.wfile.write(raw)


def _redirect(handler, location):
    handler.send_response(302)
    handler.send_header('Location', location)
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Content-Length', '0')
    handler.end_headers()


def _oauth_error(handler, status, error, description):
    return _json(handler, status, {'error': error, 'error_description': description})


def _valid_redirect_uri(uri):
    if not isinstance(uri, str) or not 1 <= len(uri) <= 1000:
        return False
    parsed = urlparse(uri)
    if parsed.scheme == 'https' and parsed.netloc and not parsed.fragment:
        return True
    if (parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost')
            and not parsed.fragment):
        return True
    return False


def _load_client(banco, client_id):
    if not isinstance(client_id, str) or not client_id.startswith(CLIENT_PREFIX):
        return None
    with ext.db(banco) as c:
        row = c.execute('SELECT * FROM mcp_oauth_clients WHERE client_id=?',
                        (client_id,)).fetchone()
    if row is None:
        return None
    result = dict(row)
    try:
        result['redirect_uris'] = [str(x) for x in json.loads(result['redirect_uris'])]
    except Exception:
        return None
    return result


def register_client(banco, payload):
    if not isinstance(payload, dict):
        raise ValueError('Registro de cliente inválido.')
    method = str(payload.get('token_endpoint_auth_method') or 'none')
    if method != 'none':
        raise ValueError('Este servidor aceita somente clientes públicos com PKCE.')
    uris = payload.get('redirect_uris')
    if not isinstance(uris, list) or not uris or len(uris) > 10:
        raise ValueError('Informe redirect_uris válidas.')
    clean = []
    for uri in uris:
        if not _valid_redirect_uri(uri):
            raise ValueError('redirect_uri inválida.')
        if uri not in clean:
            clean.append(uri)
    name = str(payload.get('client_name') or 'Cliente MCP')[:120]
    client_id = CLIENT_PREFIX + secrets.token_urlsafe(24)
    with ext.db(banco) as c:
        c.execute('''INSERT INTO mcp_oauth_clients
            (client_id,client_name,redirect_uris,created_at) VALUES(?,?,?,?)''',
            (client_id, name, json.dumps(clean, ensure_ascii=False), _now()))
    return {
        'client_id': client_id,
        'client_name': name,
        'redirect_uris': clean,
        'grant_types': ['authorization_code', 'refresh_token'],
        'response_types': ['code'],
        'token_endpoint_auth_method': 'none',
        'client_id_issued_at': _epoch(),
    }


def _add_query(uri, params):
    parsed = urlparse(uri)
    query = parse_qs(parsed.query, keep_blank_values=True)
    for key, value in params.items():
        if value is not None:
            query[key] = [value]
    encoded = urlencode(query, doseq=True)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, encoded, ''))


def _pkce_valid(verifier, challenge):
    if not isinstance(verifier, str) or not 20 <= len(verifier) <= 128:
        return False
    digest = hashlib.sha256(verifier.encode('ascii', 'strict')).digest()
    expected = base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')
    return secrets.compare_digest(expected, str(challenge))


def _authorize(handler, banco):
    parsed = urlparse(handler.path)
    qs = parse_qs(parsed.query, keep_blank_values=True)

    def q(name):
        return str((qs.get(name) or [''])[0])

    client_id = q('client_id')
    redirect_uri = q('redirect_uri')
    state = q('state')
    client = _load_client(banco, client_id)
    if client is None:
        return _json(handler, 400, {
            'error': 'invalid_client',
            'error_description': 'Cliente OAuth não registrado.'})
    if redirect_uri not in client['redirect_uris']:
        return _json(handler, 400, {
            'error': 'invalid_request',
            'error_description': 'redirect_uri não autorizada para este cliente.'})

    def fail_redirect(error, description):
        location = _add_query(redirect_uri, {
            'error': error, 'error_description': description,
            'state': state or None, 'iss': public_origin()})
        return _redirect(handler, location)

    if q('response_type') != 'code':
        return fail_redirect('unsupported_response_type', 'Use response_type=code.')
    challenge = q('code_challenge')
    if not challenge or q('code_challenge_method') != 'S256':
        return fail_redirect('invalid_request', 'PKCE S256 obrigatório.')
    resource = q('resource')
    if resource and resource not in (resource_url(), public_origin()):
        return fail_redirect('invalid_target', 'recurso não corresponde ao MCP AUTOSEG.')

    from flavors.autoseg.modules import login_web
    session = login_web.unified_session(handler, banco)
    if session is None:
        next_path = parsed.path + (('?' + parsed.query) if parsed.query else '')
        return _redirect(handler, '/login?' + urlencode({'next': next_path}))

    code = secrets.token_urlsafe(32)
    scopes = SCOPE
    with ext.db(banco) as c:
        c.execute('''INSERT INTO mcp_oauth_codes
            (code_hash,client_id,account_id,identity_kind,identity_id,
             redirect_uri,scopes,code_challenge,expires_at,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?)''',
            (_hash(code), client_id, session.account_id,
             session.identity.kind, int(session.identity.id),
             redirect_uri, scopes, challenge, _epoch() + CODE_TTL, _now()))
    location = _add_query(redirect_uri, {
        'code': code, 'state': state or None, 'iss': public_origin()})
    return _redirect(handler, location)


def _issue_tokens(banco, *, client_id, account_id, identity_kind,
                  identity_id, scopes):
    access = TOKEN_PREFIX + secrets.token_urlsafe(32)
    refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
    now = _epoch()
    with ext.db(banco) as c:
        c.execute('''INSERT INTO mcp_oauth_tokens
            (token_hash,refresh_hash,client_id,account_id,identity_kind,
             identity_id,scopes,expires_at,refresh_expires_at,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?)''',
            (_hash(access), _hash(refresh), client_id, account_id,
             identity_kind, int(identity_id), scopes, now + ACCESS_TTL,
             now + REFRESH_TTL, _now()))
    return {
        'access_token': access,
        'token_type': 'Bearer',
        'expires_in': ACCESS_TTL,
        'refresh_token': refresh,
        'scope': scopes,
    }


def _token(handler, banco):
    try:
        size = int(handler.headers.get('Content-Length', '0') or 0)
    except ValueError:
        return _oauth_error(handler, 400, 'invalid_request', 'Content-Length inválido.')
    if size <= 0 or size > 64 * 1024:
        return _oauth_error(handler, 400, 'invalid_request', 'Corpo inválido ou grande demais.')
    try:
        data = parse_qs(handler.rfile.read(size).decode('utf-8'),
                        keep_blank_values=True, max_num_fields=100)
    except Exception:
        return _oauth_error(handler, 400, 'invalid_request', 'Formulário inválido.')

    def p(name):
        return str((data.get(name) or [''])[0])

    grant = p('grant_type')
    client_id = p('client_id')
    if grant == 'authorization_code':
        code = p('code')
        redirect_uri = p('redirect_uri')
        verifier = p('code_verifier')
        client = _load_client(banco, client_id)
        if client is None:
            return _oauth_error(handler, 401, 'invalid_client', 'Cliente OAuth inválido.')
        if redirect_uri not in client['redirect_uris']:
            return _oauth_error(handler, 400, 'invalid_grant', 'redirect_uri inválida.')
        if not code or not verifier:
            return _oauth_error(handler, 400, 'invalid_request', 'code e code_verifier obrigatórios.')
        with ext.db(banco) as c:
            row = c.execute('SELECT * FROM mcp_oauth_codes WHERE code_hash=?',
                            (_hash(code),)).fetchone()
            if row is None or row['used_at'] is not None or int(row['expires_at']) <= _epoch():
                return _oauth_error(handler, 400, 'invalid_grant', 'Código inválido ou expirado.')
            if str(row['client_id']) != client_id or str(row['redirect_uri']) != redirect_uri:
                return _oauth_error(handler, 400, 'invalid_grant', 'Código não pertence a este cliente.')
            try:
                valid_pkce = _pkce_valid(verifier, row['code_challenge'])
            except (UnicodeEncodeError, ValueError):
                valid_pkce = False
            if not valid_pkce:
                return _oauth_error(handler, 400, 'invalid_grant', 'PKCE inválido.')
            cur = c.execute('UPDATE mcp_oauth_codes SET used_at=? WHERE id=? AND used_at IS NULL',
                            (_now(), int(row['id'])))
            if cur.rowcount != 1:
                return _oauth_error(handler, 400, 'invalid_grant', 'Código já utilizado.')
            code_owner = {
                'account_id': row['account_id'],
                'identity_kind': row['identity_kind'],
                'identity_id': row['identity_id'],
                'scopes': row['scopes'],
            }
        payload = _issue_tokens(
            banco, client_id=client_id, account_id=code_owner['account_id'],
            identity_kind=code_owner['identity_kind'],
            identity_id=code_owner['identity_id'], scopes=code_owner['scopes'])
        return _json(handler, 200, payload)
    if grant == 'refresh_token':
        refresh = p('refresh_token')
        if not refresh:
            return _oauth_error(handler, 400, 'invalid_request', 'refresh_token obrigatório.')
        with ext.db(banco) as c:
            row = c.execute('SELECT * FROM mcp_oauth_tokens WHERE refresh_hash=?',
                            (_hash(refresh),)).fetchone()
            if (row is None or row['revoked_at'] is not None
                    or int(row['refresh_expires_at']) <= _epoch()):
                return _oauth_error(handler, 400, 'invalid_grant', 'Refresh token inválido ou expirado.')
            if client_id and str(row['client_id']) != client_id:
                return _oauth_error(handler, 400, 'invalid_grant', 'Refresh token não pertence a este cliente.')
            access = TOKEN_PREFIX + secrets.token_urlsafe(32)
            new_refresh = REFRESH_PREFIX + secrets.token_urlsafe(32)
            now = _epoch()
            cur = c.execute('''UPDATE mcp_oauth_tokens SET
                token_hash=?,refresh_hash=?,expires_at=?,refresh_expires_at=?,last_used_at=NULL
                WHERE id=? AND refresh_hash=? AND revoked_at IS NULL''',
                (_hash(access), _hash(new_refresh), now + ACCESS_TTL,
                 now + REFRESH_TTL, int(row['id']), _hash(refresh)))
            if cur.rowcount != 1:
                return _oauth_error(handler, 400, 'invalid_grant', 'Refresh token já utilizado.')
            scopes = row['scopes']
        return _json(handler, 200, {
            'access_token': access, 'token_type': 'Bearer',
            'expires_in': ACCESS_TTL, 'refresh_token': new_refresh,
            'scope': scopes})
    return _oauth_error(handler, 400, 'unsupported_grant_type', 'grant_type não suportado.')


def _register(handler, banco):
    try:
        size = int(handler.headers.get('Content-Length', '0') or 0)
    except ValueError:
        return _oauth_error(handler, 400, 'invalid_client_metadata', 'Content-Length inválido.')
    if size <= 0 or size > 64 * 1024:
        return _oauth_error(handler, 400, 'invalid_client_metadata', 'Corpo inválido.')
    try:
        payload = json.loads(handler.rfile.read(size).decode('utf-8'))
        result = register_client(banco, payload)
    except Exception as exc:
        return _oauth_error(handler, 400, 'invalid_client_metadata', str(exc))
    return _json(handler, 201, result)


def _protected_resource_metadata():
    return {
        'resource': resource_url(),
        'authorization_servers': [public_origin()],
        'scopes_supported': [SCOPE],
        'bearer_methods_supported': ['header'],
        'resource_documentation': public_origin() + '/mcp',
    }


def _authorization_server_metadata():
    origin = public_origin()
    return {
        'issuer': origin,
        'authorization_endpoint': origin + '/oauth/authorize',
        'token_endpoint': origin + '/oauth/token',
        'registration_endpoint': origin + '/oauth/register',
        'response_types_supported': ['code'],
        'grant_types_supported': ['authorization_code', 'refresh_token'],
        'code_challenge_methods_supported': ['S256'],
        'token_endpoint_auth_methods_supported': ['none'],
        'scopes_supported': [SCOPE],
        'authorization_response_iss_parameter_supported': True,
        'client_id_metadata_document_supported': False,
    }


def handle_get(handler, path, banco):
    path = path.rstrip('/') or '/'
    cors = {'Access-Control-Allow-Origin': '*'}
    if path in ('/.well-known/oauth-protected-resource',
                '/.well-known/oauth-protected-resource/mcp'):
        _json(handler, 200, _protected_resource_metadata(), headers=cors)
        return True
    if path in ('/.well-known/oauth-authorization-server',
                '/.well-known/openid-configuration'):
        _json(handler, 200, _authorization_server_metadata(), headers=cors)
        return True
    if path == '/oauth/authorize':
        _authorize(handler, banco)
        return True
    if path in ('/oauth/token', '/oauth/register'):
        _json(handler, 405, {'error': 'invalid_request',
                             'error_description': 'Use POST.'},
              headers={'Allow': 'POST'})
        return True
    return False


def handle_post(handler, path, banco):
    path = path.rstrip('/') or '/'
    if path == '/oauth/token':
        _token(handler, banco)
        return True
    if path == '/oauth/register':
        _register(handler, banco)
        return True
    if path in ('/oauth/authorize',):
        _json(handler, 405, {'error': 'invalid_request',
                             'error_description': 'Use GET.'},
              headers={'Allow': 'GET'})
        return True
    return False
