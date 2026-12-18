"""Regression tests for identifier-collision and redirect vulnerabilities."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from flavors.autoseg.modules import accounts, auth, public_accounts, web_session
from flavors.autoseg.modules.schema_bootstrap import preparar_esquema_compartilhado
from flavors.autoseg.modules.url_safety import safe_local_path
from officina.core import cadastros_v9 as cad
from officina.core import prestadores_ext as ext
from officina.core.banco import criar_banco


class RedirectSafetyTest(unittest.TestCase):
    def test_accepts_same_origin_paths(self):
        self.assertEqual(safe_local_path('/'), '/')
        self.assertEqual(safe_local_path('/os/123?x=1'), '/os/123?x=1')
        self.assertEqual(safe_local_path(' /login?next=%2Fos%2F1 '),
                         '/login?next=%2Fos%2F1')

    def test_rejects_open_redirect_and_header_injection(self):
        for value in ('', 'https://evil.example', '//evil.example',
                      '/\\evil.example', '/%5Cevil.example',
                      '/ok\r\nSet-Cookie: x=1', '/ok%0d%0aSet-Cookie: x=1',
                      '/ok%0aX: 1', '/\x00', '/%00'):
            self.assertEqual(safe_local_path(value), '', repr(value))

    def test_login_page_drops_unsafe_next(self):
        from flavors.autoseg.modules import catalogo_publico_web
        body = catalogo_publico_web.login_page_markup(
            next='/\\evil.example', identifier='x')
        self.assertNotIn('evil.example', body)
        self.assertNotIn('name="next"', body)
        body = catalogo_publico_web.login_page_markup(next='/os/1')
        self.assertIn('name="next"', body)
        self.assertIn('value="/os/1"', body)


class IdentifierCollisionTest(unittest.TestCase):
    CPF = '52998224725'
    OTHER_CPF = '11144477735'
    PASSWORD = 'ExamplePassword2026'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='security_fixes_')
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / 'app.db')
        criar_banco(self.db)
        preparar_esquema_compartilhado(self.db)
        web_session.clear()
        self.addCleanup(web_session.clear)

    def _make_collision(self):
        provider_id = ext.cadastrar(
            self.db, 'Provider Admin', 'provider@example.test', self.PASSWORD,
            documento=self.CPF)
        cad.definir_admin(self.db, provider_id, True)
        with ext.db(self.db) as c:
            client_id = c.execute(
                """INSERT INTO clientes(tipo_pessoa,documento,nome,telefone,email,
                   status,criado_em,dados_incompletos,versao)
                   VALUES('Física',?,'Client Example','51999999999',
                   'client@example.test','Ativo',?,0,1)""",
                (self.CPF, ext.agora())).lastrowid
            user_id = c.execute(
                """INSERT INTO v9_usuarios(nome,cpf,telefone,email,senha_hash,
                   ativo,criado_em,cliente_pf_id) VALUES(?,?,?,?,?,1,?,?)""",
                ('Client Example', self.CPF, '51999999999',
                 'client@example.test', ext.senha_hash(self.PASSWORD),
                 ext.agora(), client_id)).lastrowid
        return provider_id, client_id, user_id

    def test_migration_keeps_cpf_on_client_not_provider(self):
        provider_id, _client_id, user_id = self._make_collision()
        accounts.migrate_legacy(self.db, dry_run=False)
        with sqlite3.connect(self.db) as c:
            provider_cpfs = c.execute(
                """SELECT COUNT(*) FROM account_identifiers i
                   JOIN account_links l ON l.account_id=i.account_id
                   WHERE i.type='cpf' AND l.link_type='provider'""").fetchone()[0]
        self.assertEqual(provider_cpfs, 0)
        client_account = accounts.find_account_by_identifier(self.db, 'cpf', self.CPF)
        link = accounts.account_link(self.db, client_account.id)
        self.assertEqual((link.link_type, link.role, link.client_user_id),
                         ('client', 'customer', user_id))
        provider_account = accounts.find_account_by_identifier(
            self.db, 'email', 'provider@example.test')
        self.assertEqual(accounts.account_link(
            self.db, provider_account.id).legacy_provider_id, provider_id)
        # CPF login uses the client password; provider email keeps admin access.
        client = auth.authenticate(self.db, self.CPF, self.PASSWORD)
        self.assertEqual(client.identity.kind, 'client')
        self.assertEqual(client.principal.role, 'customer')
        provider = auth.authenticate(self.db, 'provider@example.test', self.PASSWORD)
        self.assertEqual((provider.identity.kind, provider.principal.role),
                         ('provider', 'admin'))

    def test_full_session_token_ignores_stale_provider_cpf_owner(self):
        _provider_id, client_id, user_id = self._make_collision()
        accounts.migrate_legacy(self.db, dry_run=False)
        provider_account = accounts.find_account_by_identifier(
            self.db, 'email', 'provider@example.test')
        with ext.db(self.db) as c:
            # Simulate a stale pre-fix row where the provider account owns the CPF.
            c.execute(
                """UPDATE account_identifiers SET account_id=?, is_primary=0
                   WHERE type='cpf' AND normalized=?""",
                (provider_account.id, self.CPF))
            semi_id = c.execute(
                """INSERT INTO public_accounts(display_name,phone_normalized,status,
                   client_id,v9_usuario_id,created_at,updated_at)
                   VALUES('Client Example','51999999999','full',?,?,?,?)""",
                (client_id, user_id, ext.agora(), ext.agora())).lastrowid
        token = public_accounts.full_session_token(self.db, semi_id)
        self.assertIsNotNone(token)
        session = web_session.resolve(self.db, token)
        self.assertEqual((session.identity.kind, session.identity.id,
                          session.principal.role),
                         ('client', user_id, 'customer'))

    def test_registration_blocks_cross_namespace_cpf_collisions(self):
        ext.cadastrar(self.db, 'Provider Two', 'provider2@example.test',
                      self.PASSWORD, documento=self.OTHER_CPF)
        with self.assertRaisesRegex(ValueError, 'CPF já cadastrado'):
            cad.cadastrar_usuario(
                self.db, 'Client Other', self.OTHER_CPF, '51999999999',
                self.PASSWORD, 'client2@example.test')
        cad.cadastrar_usuario(
            self.db, 'Client One', self.CPF, '51988887777',
            self.PASSWORD, 'client1@example.test')
        with self.assertRaisesRegex(ValueError, 'já está cadastrado como cliente'):
            ext.cadastrar(self.db, 'Provider Three', 'provider3@example.test',
                          self.PASSWORD, documento=self.CPF)

    def test_semi_upgrade_blocks_provider_document_cpf(self):
        ext.cadastrar(self.db, 'Provider Two', 'provider2@example.test',
                      self.PASSWORD, documento=self.OTHER_CPF)
        semi, _token = public_accounts.create_semi(self.db, {
            'nome': 'Semi Client', 'telefone': '51977776666'})
        with self.assertRaisesRegex(ValueError, 'CPF já cadastrado'):
            public_accounts.upgrade_self(self.db, semi, {
                'cpf': self.OTHER_CPF, 'email': 'semi@example.test',
                'senha': 'AnotherPassword2026'})


if __name__ == '__main__':
    unittest.main()
