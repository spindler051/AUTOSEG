"""HTTP tests for the permission-aware MCP endpoint and key management."""
from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

from flavors.autoseg.modules import accounts, auth, web_session, mcp_api
from flavors.autoseg.modules.portal_prestador import PortalPrestador
from flavors.autoseg.modules.schema_bootstrap import preparar_esquema_compartilhado
from officina.core import cadastros_v9 as cad
from officina.core import prestadores_ext as ext


class McpApiHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='autoseg_mcp_')
        self.addCleanup(self.tmp.cleanup)
        self.database = str(Path(self.tmp.name) / 'mcp.db')
        preparar_esquema_compartilhado(self.database)
        accounts.install(self.database)

        self.provider_password = 'ProviderPassword123'
        self.employee_password = 'EmployeePassword123'
        self.client_password = 'ClientPassword123'
        self.provider_id = ext.cadastrar(
            self.database, 'Provider Admin', 'provider@example.test',
            self.provider_password)
        cad.definir_admin(self.database, self.provider_id, True)
        self.employee_id = ext.cadastrar(
            self.database, 'Provider Employee', 'employee@example.test',
            self.employee_password)
        self.client_id = cad.cadastrar_usuario(
            self.database, 'Client Person', '52998224725', '51999999999',
            self.client_password, 'client@example.test')
        accounts.migrate_legacy(self.database, dry_run=False)

        self.env = patch.dict(os.environ, {'AUTOSEG_UNIFIED_LOGIN': '1'})
        self.env.start()
        self.addCleanup(self.env.stop)
        web_session.clear()
        self.addCleanup(web_session.clear)
        self.portal = PortalPrestador(self.database, '127.0.0.1', 0)
        self.portal.iniciar()
        self.addCleanup(self.portal.parar)
        self.base = f'http://127.0.0.1:{self.portal.porta}'
        self.provider_auth = auth.authenticate(
            self.database, 'provider@example.test', self.provider_password)
        self.employee_auth = auth.authenticate(
            self.database, 'employee@example.test', self.employee_password)
        self.client_auth = auth.authenticate(
            self.database, 'client@example.test', self.client_password)
        self.provider_cookie = self._cookie(self.provider_auth)
        self.employee_cookie = self._cookie(self.employee_auth)
        self.client_cookie = self._cookie(self.client_auth)

    def _cookie(self, result):
        credential = web_session.current_credential(
            self.database, result.source, result.account_id,
            result.identity)
        token, _session = web_session.create(
            self.database, result.account_id, result.identity,
            result.membership, result.principal, credential, result.source)
        return token

    def _request(self, path, *, cookie=None, method='GET', data=None,
                 headers=None):
        hdrs = dict(headers or {})
        if cookie:
            hdrs['Cookie'] = f'autosseg_unified={cookie}'
        body = None
        if data is not None:
            if isinstance(data, (dict, list)):
                body = json.dumps(data).encode('utf-8')
                hdrs.setdefault('Content-Type', 'application/json')
            else:
                body = data
        req = urllib.request.Request(self.base + path, body, hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                return response.status, response.headers, response.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read().decode('utf-8', 'replace')

    def _form(self, path, *, cookie, fields, page=None):
        status, headers, body = self._request(page or path, cookie=cookie)
        self.assertEqual(200, status, body[:400])
        match = re.search(r'name="csrf" value="([^"]+)"', body)
        self.assertIsNotNone(match)
        data = dict(fields)
        data['csrf'] = match.group(1)
        encoded = urllib.parse.urlencode(data).encode('utf-8')
        return self._request(path, cookie=cookie, method='POST', data=encoded,
                             headers={'Content-Type': 'application/x-www-form-urlencoded'})

    def _mcp(self, key, payload, *, headers=None):
        hdrs = {'Authorization': f'Bearer {key}'}
        hdrs.update(headers or {})
        status, response_headers, text = self._request(
            '/mcp', method='POST', data=payload, headers=hdrs)
        return status, response_headers, json.loads(text) if text else None

    def _create_provider_key(self, cookie, name='ChatGPT'):
        status, _headers, body = self._form(
            '/configuracoes/mcp/criar', cookie=cookie, fields={'nome': name},
            page='/configuracoes')
        self.assertEqual(200, status)
        token = re.search(r'autoseg_mcp_[A-Za-z0-9_-]+', body)
        self.assertIsNotNone(token)
        return token.group(0), body

    def _create_client_key(self, cookie, name='ChatGPT'):
        status, _headers, body = self._form(
            '/cliente/perfil/mcp/criar', cookie=cookie, fields={'nome': name},
            page='/cliente/perfil')
        self.assertEqual(200, status)
        token = re.search(r'autoseg_mcp_[A-Za-z0-9_-]+', body)
        self.assertIsNotNone(token)
        return token.group(0), body

    def test_route_auth_and_origin(self):
        status, headers, _body = self._request('/mcp', method='POST', data={},
                                                headers={'Content-Type': 'application/json'})
        self.assertEqual(401, status)
        self.assertIn('Bearer', headers.get('WWW-Authenticate', ''))
        status, _headers, _body = self._request('/mcp', method='GET')
        self.assertEqual(405, status)
        status, _headers, _body = self._request('/mcp', method='OPTIONS')
        self.assertEqual(204, status)
        key, _ = self._create_provider_key(self.provider_cookie)
        status, _headers, text = self._request(
            '/mcp', method='POST', data={'jsonrpc': '2.0', 'id': 1, 'method': 'ping'},
            headers={'Authorization': f'Bearer {key}', 'Content-Type': 'application/json',
                     'Origin': 'https://evil.example'})
        self.assertEqual(403, status)
        self.assertIn('Origem', text)

    def test_provider_key_ui_create_use_revoke_and_permissions(self):
        status, _headers, page = self._request('/configuracoes', cookie=self.provider_cookie)
        self.assertEqual(200, status)
        self.assertIn('MCP / ChatGPT', page)
        key, body = self._create_provider_key(self.provider_cookie)
        self.assertIn('Chave MCP criada', body)
        self.assertIn('data-mcp-key-dialog', body)
        self.assertIn('data-mcp-toggle', body)
        self.assertNotIn(f'value="{key}"', body.split('data-mcp-key-dialog', 1)[0])
        self.assertIn(f'value="{key}"', body)
        status, _headers, listed = self._request('/configuracoes', cookie=self.provider_cookie)
        self.assertIn('ChatGPT', listed)
        self.assertIn(key, listed)

        status, _headers, init = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
            'params': {'protocolVersion': '2025-06-18'}})
        self.assertEqual(200, status)
        self.assertEqual('2025-06-18', init['result']['protocolVersion'])

        status, _headers, tools = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})
        names = {item['name'] for item in tools['result']['tools']}
        self.assertIn('prestador_resumo', names)
        self.assertIn('prestador_listar_financeiro', names)
        self.assertNotIn('cliente_meus_dados', names)

        status, _headers, call = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
            'params': {'name': 'prestador_resumo', 'arguments': {}}})
        self.assertEqual(200, status)
        self.assertFalse(call['result']['isError'])

        status, _headers, created = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 30, 'method': 'tools/call',
            'params': {'name': 'prestador_criar_cliente', 'arguments': {
                'nome': 'Cliente MCP', 'tipo_pessoa': 'Física',
                'telefone': '51988887777', 'email': 'mcp@example.test',
                'endereco': 'Rua A', 'numero': '10', 'bairro': 'Centro',
                'cidade': 'Porto Alegre', 'uf': 'RS', 'cep': '90010000'}}})
        self.assertFalse(created['result']['isError'], created['result'])
        customer_id = int(created['result']['structuredContent']['id'])
        status, _headers, os_created = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 31, 'method': 'tools/call',
            'params': {'name': 'prestador_criar_os', 'arguments': {
                'cliente_id': customer_id, 'descricao': 'OS criada via MCP',
                'valor_mao_obra': 100}}})
        self.assertFalse(os_created['result']['isError'], os_created['result'])

        status, _headers, proposal = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 32, 'method': 'tools/call',
            'params': {'name': 'prestador_propor_melhoria', 'arguments': {
                'titulo': 'Corrigir margem do PDF',
                'area': 'PDF',
                'descricao': 'Ajustar a margem do relatório quando há muitos materiais.',
                'patch': '--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n'}}})
        self.assertFalse(proposal['result']['isError'], proposal['result'])
        proposal_id = int(proposal['result']['structuredContent']['id'])
        status, _headers, listed = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 33, 'method': 'tools/call',
            'params': {'name': 'prestador_listar_melhorias', 'arguments': {}}})
        self.assertIn('Corrigir margem do PDF', listed['result']['content'][0]['text'])
        status, _headers, detail = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 34, 'method': 'tools/call',
            'params': {'name': 'prestador_obter_melhoria',
                       'arguments': {'proposta_id': proposal_id}}})
        self.assertIn('--- a/x.py', detail['result']['content'][0]['text'])

        # Employee keys inherit live role permissions (no admin finance tool).
        emp_key, _ = self._create_provider_key(self.employee_cookie, name='Employee')
        status, _headers, tools = self._mcp(emp_key, {
            'jsonrpc': '2.0', 'id': 4, 'method': 'tools/list'})
        emp_names = {item['name'] for item in tools['result']['tools']}
        self.assertIn('prestador_resumo', emp_names)
        self.assertNotIn('prestador_listar_financeiro', emp_names)
        self.assertNotIn('prestador_propor_melhoria', emp_names)
        status, _headers, call = self._mcp(emp_key, {
            'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call',
            'params': {'name': 'prestador_listar_financeiro', 'arguments': {}}})
        self.assertTrue(call['result'].get('isError'))
        self.assertIn('permissão', call['result']['content'][0]['text'])

        # Revocation takes effect immediately for the legacy bearer key.
        tokens = mcp_api.list_tokens(
            self.database, mcp_api.owner_for_provider(self.database, self.provider_id))
        active = next(item for item in tokens if not item['revoked_at'])
        status, _headers, _body = self._form(
            f'/configuracoes/mcp/revogar/{active["id"]}',
            cookie=self.provider_cookie, fields={}, page='/configuracoes')
        self.assertEqual(200, status)
        status, _headers, _body = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 6, 'method': 'ping'})
        self.assertEqual(401, status)

    def test_client_key_ui_role_change_and_tool_scope(self):
        status, _headers, page = self._request('/cliente/perfil', cookie=self.client_cookie)
        self.assertEqual(200, status)
        self.assertIn('MCP / ChatGPT', page)
        key, body = self._create_client_key(self.client_cookie)
        self.assertIn('Chave MCP criada', body)
        self.assertIn('data-mcp-key-dialog', body)
        self.assertIn('data-mcp-toggle', body)
        self.assertIn(f'value="{key}"', body)
        status, _headers, listed = self._request('/cliente/perfil', cookie=self.client_cookie)
        self.assertIn(key, listed)

        status, _headers, tools = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        names = {item['name'] for item in tools['result']['tools']}
        self.assertIn('cliente_meus_dados', names)
        self.assertIn('cliente_abrir_solicitacao', names)
        self.assertNotIn('cliente_listar_organizacoes', names)
        self.assertNotIn('prestador_resumo', names)

        status, _headers, call = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
            'params': {'name': 'cliente_meus_dados', 'arguments': {}}})
        self.assertFalse(call['result']['isError'])

        self._form('/cliente/perfil', cookie=self.client_cookie, page='/cliente/perfil',
                   fields={'nome': 'Client Person', 'telefone': '51999999999',
                           'email': 'client@example.test', 'endereco': 'Rua Teste',
                           'numero': '100', 'bairro': 'Centro', 'cidade': 'Porto Alegre',
                           'uf': 'RS', 'cep': '90010000'})
        status, _headers, call = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 20, 'method': 'tools/call',
            'params': {'name': 'cliente_abrir_solicitacao',
                       'arguments': {'descricao': 'Solicitação criada via MCP',
                                     'urgencia': 'Normal'}}})
        self.assertFalse(call['result']['isError'], call['result'])
        status, _headers, listed = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 21, 'method': 'tools/call',
            'params': {'name': 'cliente_listar_os', 'arguments': {}}})
        self.assertFalse(listed['result']['isError'])
        self.assertIn('Solicitação criada via MCP',
                      listed['result']['content'][0]['text'])

        # Live role change grants organization tools without issuing a new key.
        accounts.set_client_role(
            self.database, int(self.client_auth.account_id), 'sindico')
        # The old browser session is invalidated by the role change; the MCP key
        # stays valid and inherits the new role immediately.
        self.client_auth = auth.authenticate(
            self.database, 'client@example.test', self.client_password)
        self.client_cookie = self._cookie(self.client_auth)
        status, _headers, tools = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 3, 'method': 'tools/list'})
        names = {item['name'] for item in tools['result']['tools']}
        self.assertIn('cliente_listar_organizacoes', names)

        owner = {'identity_kind': 'client',
                 'identity_id': int(self.client_auth.identity.id),
                 'account_id': int(self.client_auth.account_id),
                 'client_id': self.client_auth.principal.client_id,
                 'provider_id': None}
        token_row = mcp_api.list_tokens(self.database, owner)[0]
        status, _headers, _body = self._form(
            f'/cliente/perfil/mcp/revogar/{token_row["id"]}',
            cookie=self.client_cookie, fields={}, page='/cliente/perfil')
        self.assertEqual(200, status)
        status, _headers, _body = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 4, 'method': 'ping'})
        self.assertEqual(401, status)

    def test_modern_stateless_protocol(self):
        key, _ = self._create_provider_key(self.provider_cookie)
        meta = {
            'io.modelcontextprotocol/protocolVersion': '2026-07-28',
            'io.modelcontextprotocol/clientInfo': {'name': 'Test', 'version': '1.0'},
            'io.modelcontextprotocol/clientCapabilities': {},
        }
        discover = {
            'jsonrpc': '2.0', 'id': 'd1', 'method': 'server/discover',
            'params': {'_meta': meta}}
        headers = {'MCP-Protocol-Version': '2026-07-28',
                   'Mcp-Method': 'server/discover'}
        status, _headers, response = self._mcp(key, discover, headers=headers)
        self.assertEqual(200, status)
        self.assertEqual(['2026-07-28'], response['result']['supportedVersions'])
        self.assertEqual('complete', response['result']['resultType'])
        self.assertIn('io.modelcontextprotocol/serverInfo', response['result']['_meta'])

        listed = {
            'jsonrpc': '2.0', 'id': 't1', 'method': 'tools/list',
            'params': {'_meta': meta}}
        status, _headers, response = self._mcp(
            key, listed,
            headers={'MCP-Protocol-Version': '2026-07-28', 'Mcp-Method': 'tools/list'})
        self.assertEqual(200, status)
        self.assertEqual('complete', response['result']['resultType'])
        self.assertTrue(response['result']['tools'])

        call = {
            'jsonrpc': '2.0', 'id': 'c1', 'method': 'tools/call',
            'params': {'name': 'prestador_resumo', 'arguments': {}, '_meta': meta}}
        status, _headers, response = self._mcp(
            key, call,
            headers={'MCP-Protocol-Version': '2026-07-28',
                     'Mcp-Method': 'tools/call', 'Mcp-Name': 'prestador_resumo'})
        self.assertEqual(200, status)
        self.assertEqual('complete', response['result']['resultType'])
        self.assertFalse(response['result']['isError'])

        # Missing / mismatched headers are rejected with HeaderMismatch.
        status, _headers, response = self._mcp(key, listed)
        self.assertEqual(400, status)
        self.assertEqual(-32020, response['error']['code'])
        status, _headers, response = self._mcp(
            key, call,
            headers={'MCP-Protocol-Version': '2026-07-28',
                     'Mcp-Method': 'tools/call', 'Mcp-Name': 'other_tool'})
        self.assertEqual(400, status)
        self.assertEqual(-32020, response['error']['code'])

        bad_version = dict(discover)
        bad_version['params'] = {'_meta': dict(meta, **{
            'io.modelcontextprotocol/protocolVersion': '1900-01-01'})}
        status, _headers, response = self._mcp(
            key, bad_version,
            headers={'MCP-Protocol-Version': '1900-01-01',
                     'Mcp-Method': 'server/discover'})
        self.assertEqual(400, status)
        self.assertEqual(-32022, response['error']['code'])
        self.assertEqual(['2026-07-28'], response['error']['data']['supported'])

        # Unknown modern method is 404 with -32601.
        unknown = {
            'jsonrpc': '2.0', 'id': 'u1', 'method': 'does/not-exist',
            'params': {'_meta': meta}}
        status, _headers, response = self._mcp(
            key, unknown,
            headers={'MCP-Protocol-Version': '2026-07-28',
                     'Mcp-Method': 'does/not-exist'})
        self.assertEqual(404, status)
        self.assertEqual(-32601, response['error']['code'])


if __name__ == '__main__':
    unittest.main()
