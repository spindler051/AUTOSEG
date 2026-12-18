"""Provider-only unified login adapter and HTTP integration tests."""
import http.cookiejar
import os
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flavors.autoseg.modules import accounts, auth, identity, login_web, web_session
from flavors.autoseg.modules import portal_prestador as portal_module
from flavors.autoseg.modules.portal_prestador import PortalPrestador
from officina.application.object_policy import Principal
from officina.core import cadastros_v9 as cad
from officina.core import prestadores_ext as ext
from officina.core.banco import criar_banco


class Handler:
    headers = {}
    def pagina(self, title, body, session):
        self.title, self.body, self.session = title, body, session
        return 'sent'


class LoginWebTest(unittest.TestCase):
    def setUp(self):
        self.handler = Handler()
        self.ident = identity.Identity('provider', 3, 'Fictitious Provider', 'tech@example.invalid', provider_id=3)
        self.membership = identity.Membership('provider', 3, 'employee', provider_id=3)
        self.principal = Principal(3, 'employee', provider_id=3)

    def test_render_form(self):
        self.assertEqual('sent', login_web.render_login(self.handler))
        self.assertEqual('Entrar', self.handler.title)
        self.assertIn('action="/login"', self.handler.body)
        self.assertIn('name="identificador"', self.handler.body)
        self.assertIn('name="senha"', self.handler.body)
        self.assertIn('autocomplete="username"', self.handler.body)
        self.assertIn('autocomplete="current-password"', self.handler.body)
        self.assertNotIn('Usar login antigo', self.handler.body)
        self.assertEqual(1, self.handler.body.count('data-login-form="1"'))

    def test_render_rate_limit_message(self):
        login_web.render_login(self.handler, error='rate')
        self.assertIn('Muitas tentativas', self.handler.body)
        self.assertNotIn('Credenciais inválidas', self.handler.body)

    def test_html_escaping(self):
        login_web.render_login(self.handler, '<tag>', '<script>')
        self.assertNotIn('<tag>', self.handler.body)
        self.assertNotIn('<script>', self.handler.body)
        self.assertIn('&lt;script&gt;', self.handler.body)

    def test_provider_creates_session(self):
        result = auth.LoginResult(5, self.ident, self.membership, self.principal, 'account')
        created = ('opaque-token', SimpleNamespace(csrf='x'))
        with (patch.object(login_web.auth, 'authenticate', return_value=result),
              patch.object(login_web.web_session, 'current_credential', return_value='hash'),
              patch.object(login_web.web_session, 'create', return_value=created) as create):
            self.assertEqual(created, login_web.authenticate_and_create('db', 'tech@example.invalid', 'pw'))
            self.assertEqual('account', create.call_args.args[6])

    def test_client_creates_unified_session(self):
        client = identity.Identity('client', 8, 'Client', client_id=15)
        membership = identity.Membership('client', 8, 'customer', client_id=15)
        principal = Principal(8, 'customer', client_id=15)
        result = auth.LoginResult(None, client, membership, principal, 'legacy')
        expected = ('opaque-token', SimpleNamespace(identity=client))
        with (patch.object(login_web.auth, 'authenticate', return_value=result),
              patch.object(login_web.web_session, 'current_credential', return_value='hash'),
              patch.object(login_web.web_session, 'create', return_value=expected)):
            self.assertEqual(expected, login_web.authenticate_and_create('db', 'cpf', 'password'))

    def test_missing_credential(self):
        result = auth.LoginResult(None, self.ident, self.membership, self.principal, 'legacy')
        with (patch.object(login_web.auth, 'authenticate', return_value=result),
              patch.object(login_web.web_session, 'current_credential', return_value=None)):
            with self.assertRaises(auth.LoginError) as err:
                login_web.authenticate_and_create('db', 'id', 'pw')
            self.assertEqual('invalid', err.exception.code)

    def test_explicit_rollback_keeps_existing_unified_cookie(self):
        self.handler.headers = {'Cookie': 'autosseg_unified=' + 'A' * 48}
        session = SimpleNamespace(identity=self.ident, principal=self.principal,
            csrf='csrf', credential='hash', telemetry_session='random', expires_at=123.0)
        with (patch.dict(os.environ, {'AUTOSEG_UNIFIED_LOGIN': '0'}),
              patch.object(login_web.web_session, 'resolve', return_value=session) as resolve):
            result = login_web.provider_session(self.handler, 'db')
        self.assertEqual(3, result['pid'])
        resolve.assert_called_once()

    def test_provider_session_flag_on_maps_legacy_dict(self):
        self.handler.headers = {'Cookie': 'autosseg_unified=' + 'A' * 48}
        session = SimpleNamespace(identity=self.ident, principal=self.principal,
            csrf='csrf', credential='hash', telemetry_session='random', expires_at=123.0)
        with patch.object(login_web.web_session, 'resolve', return_value=session):
            result = login_web.provider_session(self.handler, 'db')
            self.assertEqual(3, result['pid'])
            self.assertEqual('Fictitious Provider', result['nome'])
            self.assertTrue(result['unified'])
            self.assertFalse(result['admin'])
            self.assertNotIn('cred', result)

    def test_provider_session_rejects_client_and_fake_tokens(self):
        self.handler.headers = {'Cookie': 'autosseg_unified=' + 'A' * 48}
        client = identity.Identity('client', 8, 'Client', client_id=15)
        session = SimpleNamespace(identity=client, principal=Principal(8, 'customer', client_id=15))
        with patch.object(login_web.web_session, 'resolve', return_value=session):
            self.assertIsNone(login_web.provider_session(self.handler, 'db'))
        self.handler.headers = {'Cookie': 'autosseg_unified=invalid'}
        self.assertIsNone(login_web.provider_session(self.handler, 'db'))

    def test_no_password_in_error(self):
        with patch.object(login_web.auth, 'authenticate', side_effect=auth.LoginError('invalid')):
            with self.assertRaises(auth.LoginError) as err:
                login_web.authenticate_and_create('db', 'user@example.invalid', 's3cret!')
            self.assertNotIn('s3cret!', str(err.exception))
            self.assertNotIn('user@example.invalid', str(err.exception))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _browser(follow=True):
    handlers = [urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())]
    if not follow:
        handlers.insert(0, _NoRedirect())
    return urllib.request.build_opener(*handlers)


def _request(client, base, path, data=None, headers=None):
    body = (urllib.parse.urlencode(data, doseq=True).encode()
            if data is not None else None)
    request = urllib.request.Request(base + path, body, headers or {})
    try:
        with client.open(request, timeout=20) as response:
            return (response.status, response.headers,
                    response.read().decode('utf-8', 'replace'))
    except urllib.error.HTTPError as error:
        try:
            body = error.read()
        except (ConnectionError, OSError):
            body = b''
        return (error.code, error.headers,
                body.decode('utf-8', 'replace'))


def _flag(value):
    return patch.dict(os.environ, {'AUTOSEG_UNIFIED_LOGIN': value})


def _unified_cookie(headers):
    for value in headers.get_all('Set-Cookie') or ():
        if value.startswith('autosseg_unified='):
            return value
    return None


def _cookie_token(header):
    return header.split(';', 1)[0].split('=', 1)[1]


class UnifiedLoginHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='login_web_http_')
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / 'app.db')
        criar_banco(self.db)
        from flavors.autoseg.modules.schema_bootstrap import preparar_esquema_compartilhado
        preparar_esquema_compartilhado(self.db)
        accounts.install(self.db)
        self.provider_password = 'ProviderPassword123'
        self.client_password = 'ClientPassword123'
        self.provider_id = ext.cadastrar(
            self.db, 'Provider Example', 'provider@example.test',
            self.provider_password)
        self.client_id = cad.cadastrar_usuario(
            self.db, 'Client Example', '52998224725', '51999999999',
            self.client_password, 'client@example.test')
        accounts.migrate_legacy(self.db, dry_run=False)
        web_session.clear()
        self.addCleanup(web_session.clear)
        self._clear_attempts()
        self.addCleanup(self._clear_attempts)
        self.server = PortalPrestador(self.db, '127.0.0.1', 0)
        self.server.iniciar()
        self.addCleanup(self.server.parar)
        self.base = f'http://127.0.0.1:{self.server.porta}'

    def _token(self, identifier, password):
        result = auth.authenticate(self.db, identifier, password)
        credential = web_session.current_credential(
            self.db, result.source, result.account_id, result.identity)
        token, _session = web_session.create(
            self.db, result.account_id, result.identity, result.membership,
            result.principal, credential, result.source)
        return token

    def _set_provider_active(self, active):
        with ext.db(self.db) as connection:
            connection.execute(
                'UPDATE prestadores SET ativo=? WHERE id=?',
                (int(active), self.provider_id))
            link = connection.execute(
                'SELECT account_id FROM account_links WHERE provider_id=?',
                (self.provider_id,)).fetchone()
            if link:
                connection.execute(
                    'UPDATE accounts SET active=? WHERE id=?',
                    (int(active), link['account_id']))
                connection.execute(
                    'UPDATE account_links SET active=? WHERE account_id=?',
                    (int(active), link['account_id']))

    def _clear_attempts(self):
        with portal_module.LOCK_LOGIN:
            portal_module.TENTATIVAS.clear()

    def test_explicit_rollback_serves_provider_login_at_login(self):
        with _flag('0'):
            status, _headers, body = _request(_browser(), self.base, '/login')
            self.assertEqual(200, status)
            self.assertIn('action="/login"', body)
            self.assertIn('name="email"', body)
            self.assertNotIn('name="identificador"', body)

            jar = http.cookiejar.CookieJar()
            client = urllib.request.build_opener(
                _NoRedirect(), urllib.request.HTTPCookieProcessor(jar))
            status, headers, _body = _request(
                client, self.base, '/login',
                {'identificador': 'provider@example.test',
                 'senha': self.provider_password})
            self.assertEqual(200, status)
            self.assertIsNone(_unified_cookie(headers))
            self.assertNotIn('autosseg_session', {cookie.name for cookie in jar})

            status, headers, _body = _request(
                client, self.base, '/login',
                {'email': 'provider@example.test',
                 'senha': self.provider_password})
            self.assertEqual(303, status)
            self.assertEqual('/', headers['Location'])
            self.assertIn('autosseg_session', {cookie.name for cookie in jar})

    def test_login_next_rejects_backslash_and_control_chars(self):
        for bad in ('/\\evil.example', '/\r\nX-Injected: 1',
                    '/%0d%0aX-Injected: 1'):
            status, _headers, body = _request(
                _browser(), self.base,
                '/login?next=' + urllib.parse.quote(bad, safe=''))
            self.assertEqual(200, status)
            self.assertNotIn('evil.example', body)
            self.assertNotIn('X-Injected', body)
            self.assertNotIn('name="next"', body)
            status, headers, _body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'provider@example.test',
                 'senha': self.provider_password, 'next': bad})
            self.assertEqual(303, status)
            self.assertEqual('/', headers['Location'])
            self.assertIsNone(headers.get('X-Injected'))

    def test_unset_flag_defaults_to_unified(self):
        with patch.dict(os.environ, {}, clear=True):
            status, _headers, body = _request(_browser(), self.base, '/login')
            self.assertEqual(200, status)
            self.assertIn('name="identificador"', body)
            self.assertNotIn('name="email"', body)
            status, headers, _body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'provider@example.test', 'senha': self.provider_password})
        self.assertEqual(303, status)
        self.assertEqual('/', headers['Location'])
        self.assertIsNotNone(_unified_cookie(headers))

    def test_unset_flag_client_login_reaches_client_home(self):
        with patch.dict(os.environ, {}, clear=True):
            status, headers, _body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'client@example.test', 'senha': self.client_password})
            self.assertEqual(303, status)
            self.assertEqual('/', headers['Location'])
            cookie = _unified_cookie(headers)
            self.assertIsNotNone(cookie)
            status, _headers, body = _request(
                _browser(), self.base, '/',
                headers={'Cookie': cookie.split(';', 1)[0]})
        self.assertEqual(200, status)
        self.assertIn('<span>Cliente</span>', body)

    def test_entrar_is_removed(self):
        for flag in ('1', '', '0'):
            with _flag(flag):
                status, _headers, body = _request(
                    _browser(follow=False), self.base, '/entrar')
                self.assertEqual(404, status)
                self.assertNotIn('name="identificador"', body)
                self.assertNotIn('name="email"', body)
                status, _headers, body = _request(
                    _browser(follow=False), self.base, '/entrar',
                    {'identificador': 'provider@example.test',
                     'senha': self.provider_password})
                self.assertEqual(404, status)
                self.assertNotIn('name="identificador"', body)

    def test_flag_on_renders_unified_form(self):
        with _flag('1'):
            status, _headers, body = _request(_browser(), self.base, '/login')
        self.assertEqual(200, status)
        self.assertIn('name="identificador"', body)
        self.assertIn('name="senha"', body)
        self.assertIn('action="/login"', body)
        self.assertIn('login-shell', body)
        self.assertIn('login-brand', body)
        self.assertIn('login-headline', body)
        self.assertNotIn('Usar login antigo', body)

    def test_provider_login_opens_portal(self):
        with _flag('1'):
            status, headers, _body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'provider@example.test',
                 'senha': self.provider_password})
            self.assertEqual(303, status)
            self.assertEqual('/', headers['Location'])
            cookie = _unified_cookie(headers)
            self.assertIsNotNone(cookie)
            for attribute in ('HttpOnly', 'SameSite=Lax', 'Path=/'):
                self.assertIn(attribute, cookie)
            token = _cookie_token(cookie)
            status, _headers, body = _request(
                _browser(), self.base, '/',
                headers={'Cookie': f'autosseg_unified={token}'})
        self.assertEqual(200, status)
        self.assertIn('Visão geral', body)

    def test_proxy_header_marks_cookie_secure(self):
        with _flag('1'):
            status, headers, _body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'provider@example.test',
                 'senha': self.provider_password},
                headers={'CF-Ray': 'test'})
        self.assertEqual(303, status)
        self.assertIn('; Secure', _unified_cookie(headers))

    def test_wrong_password_is_generic_and_sets_no_cookie(self):
        with _flag('1'):
            status, headers, body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'provider@example.test',
                 'senha': 'WrongPassword123'})
        self.assertEqual(200, status)
        self.assertIn('Credenciais inválidas.', body)
        self.assertIsNone(_unified_cookie(headers))
        self.assertNotIn('WrongPassword123', body)
        self.assertNotIn('Provider Example', body)
        with ext.db(self.db) as connection:
            stored = connection.execute(
                'SELECT senha_hash FROM prestadores WHERE id=?',
                (self.provider_id,)).fetchone()['senha_hash']
        self.assertNotIn(stored, body)

    def test_client_allowed_and_inactive_provider_rejected(self):
        with _flag('1'):
            status, headers, _body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'client@example.test',
                 'senha': self.client_password})
            self.assertEqual(303, status)
            self.assertEqual('/', headers['Location'])
            self.assertIsNotNone(_unified_cookie(headers))
            self._set_provider_active(False)
            status, headers, body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'provider@example.test',
                 'senha': self.provider_password})
            self.assertEqual(200, status)
            self.assertIn('Credenciais inválidas.', body)
            self.assertIsNone(_unified_cookie(headers))

    def test_client_wrong_password_is_generic(self):
        with _flag('1'):
            status, headers, body = _request(
                _browser(follow=False), self.base, '/login',
                {'identificador': 'client@example.test',
                 'senha': 'WrongPassword123'})
        self.assertEqual(200, status)
        self.assertIsNone(_unified_cookie(headers))
        self.assertIn('Credenciais inválidas.', body)
        self.assertNotIn(self.client_password, body)
        self.assertNotIn('Client Example', body)

    def test_legacy_email_field_uses_unified_login(self):
        jar = http.cookiejar.CookieJar()
        client = urllib.request.build_opener(
            _NoRedirect(), urllib.request.HTTPCookieProcessor(jar))
        with _flag('1'):
            status, headers, _body = _request(
                client, self.base, '/login',
                {'email': 'provider@example.test',
                 'senha': self.provider_password})
            self.assertEqual(303, status)
            self.assertEqual('/', headers['Location'])
            self.assertIsNotNone(_unified_cookie(headers))
            self.assertNotIn('autosseg_session', {cookie.name for cookie in jar})
            status, _headers, body = _request(client, self.base, '/')
            self.assertEqual(200, status)
            self.assertIn('Visão geral', body)

    def test_logged_in_client_is_redirected_away_from_login(self):
        jar = http.cookiejar.CookieJar()
        client = urllib.request.build_opener(
            _NoRedirect(), urllib.request.HTTPCookieProcessor(jar))
        with _flag('1'):
            status, _headers, _body = _request(
                client, self.base, '/login',
                {'identificador': 'client@example.test',
                 'senha': self.client_password})
            self.assertEqual(303, status)
            status, headers, _body = _request(client, self.base, '/login')
            self.assertEqual(303, status)
            self.assertEqual('/', headers['Location'])
            status, headers, _body = _request(
                client, self.base, '/login',
                {'identificador': 'client@example.test',
                 'senha': self.client_password})
            self.assertEqual(303, status)
            self.assertEqual('/', headers['Location'])

    def test_explicit_rollback_keeps_existing_unified_session(self):
        token = self._token('provider@example.test', self.provider_password)
        with _flag('0'):
            status, _headers, body = _request(
                _browser(), self.base, '/',
                headers={'Cookie': f'autosseg_unified={token}'})
        self.assertEqual(200, status)
        self.assertIn('Visão geral', body)

    def test_client_token_opens_client_home_but_not_provider_portal(self):
        token = self._token('client@example.test', self.client_password)
        headers = {'Cookie': f'autosseg_unified={token}'}
        with _flag('1'):
            status, _headers, body = _request(_browser(), self.base, '/', headers=headers)
            denied, _deny_headers, private_body = _request(
                _browser(follow=False), self.base, '/financeiro', headers=headers)
        self.assertEqual(200, status)
        self.assertIn('<span>Cliente</span>', body)
        self.assertNotIn('Visão geral', body)
        self.assertEqual(403, denied)
        self.assertNotIn('Financeiro', private_body)

    def test_repeated_failures_are_rate_limited(self):
        with _flag('1'):
            client = _browser(follow=False)
            for _attempt in range(10):
                status, _headers, _body = _request(
                    client, self.base, '/login',
                    {'identificador': 'provider@example.test',
                     'senha': 'WrongPassword123'})
                self.assertEqual(200, status)
            status, _headers, body = _request(
                client, self.base, '/login',
                {'identificador': 'provider@example.test',
                 'senha': self.provider_password})
        self.assertEqual(429, status)
        self.assertIn('Muitas tentativas', body)
        self.assertNotIn('autosseg_unified=', body)

    def test_explicit_rollback_rate_limiter_uses_provider_page(self):
        with _flag('0'):
            client = _browser(follow=False)
            for _attempt in range(10):
                status, _headers, _body = _request(
                    client, self.base, '/login',
                    {'email': 'provider@example.test',
                     'senha': 'WrongPassword123'})
                self.assertEqual(200, status)
            status, headers, body = _request(
                client, self.base, '/login',
                {'email': 'provider@example.test',
                 'senha': self.provider_password})
        self.assertEqual(200, status)
        self.assertIn('Muitas tentativas', body)
        self.assertIsNone(_unified_cookie(headers))


if __name__ == '__main__':
    unittest.main()
