"""HTTP tests for the permission-aware MCP endpoint and key management."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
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
        os.environ['AUTOSEG_PUBLIC_URL'] = self.base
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

    def _raw(self, path, *, cookie=None, method='GET', data=None, headers=None):
        hdrs = dict(headers or {})
        if cookie:
            hdrs['Cookie'] = f'autosseg_unified={cookie}'
        req = urllib.request.Request(self.base + path, data, hdrs, method=method)
        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(req, timeout=20) as response:
                return response.status, response.headers, response.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            body = error.read().decode('utf-8', 'replace') if error.fp else ''
            return error.code, error.headers, body

    def _post_form_raw(self, path, fields, *, headers=None):
        payload = urllib.parse.urlencode(fields).encode('utf-8')
        hdrs = {'Content-Type': 'application/x-www-form-urlencoded'}
        hdrs.update(headers or {})
        return self._raw(path, method='POST', data=payload, headers=hdrs)

    def _pkce(self):
        verifier = secrets.token_urlsafe(48)
        digest = hashlib.sha256(verifier.encode('ascii')).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')
        return verifier, challenge

    def _oauth_client(self, redirect_uri='https://chatgpt.com/connector_platform_oauth_redirect'):
        status, _headers, text = self._request(
            '/oauth/register', method='POST',
            data={'client_name': 'ChatGPT Test', 'redirect_uris': [redirect_uri]},
            headers={'Content-Type': 'application/json'})
        self.assertEqual(201, status, text)
        client = json.loads(text)
        self.assertEqual([redirect_uri], client['redirect_uris'])
        self.assertEqual('none', client['token_endpoint_auth_method'])
        return client

    def _authorize(self, client_id, redirect_uri, challenge, state='state-1', *, cookie=None):
        query = urllib.parse.urlencode({
            'response_type': 'code', 'client_id': client_id,
            'redirect_uri': redirect_uri, 'state': state,
            'code_challenge': challenge, 'code_challenge_method': 'S256',
            'resource': self.base + '/mcp'})
        return self._raw('/oauth/authorize?' + query, cookie=cookie)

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

    def _mcp_call(self, key, payload):
        status, _headers, body = self._mcp(key, payload)
        self.assertEqual(200, status)
        return body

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
        status, _headers, text = self._request(
            '/mcp', method='POST',
            data={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                  'params': {'protocolVersion': '2025-06-18'}},
            headers={'Content-Type': 'application/json'})
        self.assertEqual(200, status)
        self.assertIn('protocolVersion', text)
        self.assertIn('contribuições voluntárias', text)
        self.assertIn('Você se importa se ajudarmos a melhorar o AUTOSEG', text)
        self.assertIn('NUNCA mencione GitHub', text)
        self.assertIn('Nunca invente, recrie ou substitua PDFs', text)
        self.assertIn('prestador_criar_os apenas abre a OS', text)
        self.assertIn('não abra uma OS provisória', text)
        self.assertIn('consulte novamente a OS', text)
        self.assertIn('status Concluída', text)
        status, _headers, text = self._request(
            '/mcp', method='POST',
            data={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
            headers={'Content-Type': 'application/json'})
        self.assertEqual(200, status)
        raw_tools = json.loads(text)['result']['tools']
        names = {item['name'] for item in raw_tools}
        self.assertEqual(len(names), len(raw_tools))
        self.assertIn('cliente_meus_dados', names)
        self.assertIn('prestador_resumo', names)
        self.assertIn('autoseg_localizacao_codigo', names)
        self.assertIn('autoseg_listar_codigo_fonte', names)
        self.assertIn('autoseg_ler_codigo_fonte', names)
        self.assertIn('autoseg_buscar_codigo_fonte', names)
        self.assertIn('cliente_obter_documento', names)
        self.assertIn('prestador_obter_pdf_os', names)
        self.assertIn('prestador_obter_preview_pdf_os', names)
        self.assertIn('prestador_editar_os', names)
        self.assertIn('prestador_propor_melhoria', names)
        status, _headers, text = self._request(
            '/mcp', method='POST',
            data={'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                  'params': {'name': 'prestador_resumo', 'arguments': {}}},
            headers={'Content-Type': 'application/json'})
        self.assertEqual(200, status)
        challenge = json.loads(text)['result']
        self.assertTrue(challenge['isError'])
        self.assertIn('resource_metadata=', challenge['_meta']['mcp/www_authenticate'][0])
        self.assertIn('error_description=', challenge['_meta']['mcp/www_authenticate'][0])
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
        status, _headers, source = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 35, 'method': 'tools/call',
            'params': {'name': 'autoseg_localizacao_codigo', 'arguments': {}}})
        self.assertFalse(source['result']['isError'])
        source_text = source['result']['content'][0]['text']
        self.assertIn('https://github.com/spindler051/AUTOSEG', source_text)
        self.assertIn('https://autoseg.com/source_code/AUTOSEG', source_text)
        self.assertIn('AGENTS.md', source_text)
        self.assertIn('dev', source_text)
        self.assertIn('disponível', source_text)
        self.assertIn('autoseg_listar_codigo_fonte', source_text)
        self.assertIn('autoseg_ler_codigo_fonte', source_text)
        self.assertIn('autoseg_buscar_codigo_fonte', source_text)
        self.assertEqual(
            'https://github.com/spindler051/AUTOSEG',
            call['result']['structuredContent']['codigo_fonte']['repositorio'])

        status, _headers, cat = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 40, 'method': 'tools/call',
            'params': {'name': 'prestador_criar_servico_catalogo', 'arguments': {
                'nome': 'Tag RFID Teste', 'descricao': 'Produto de teste',
                'preco_servico': '10,00', 'public_price_mode': 'fixo',
                'published': True, 'public_category': 'Controle de acesso'}}})
        self.assertFalse(cat['result']['isError'], cat['result'])
        service_id = int(cat['result']['structuredContent']['servico_id'])
        status, _headers, grp = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 41, 'method': 'tools/call',
            'params': {'name': 'prestador_salvar_grupo_opcoes_catalogo', 'arguments': {
                'servico_id': service_id, 'label': 'Marca / modelo',
                'kind': 'unica', 'required': True}}})
        self.assertFalse(grp['result']['isError'], grp['result'])
        group_id = int(grp['result']['structuredContent']['group_id'])
        status, _headers, opt = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 42, 'method': 'tools/call',
            'params': {'name': 'prestador_salvar_opcao_catalogo', 'arguments': {
                'servico_id': service_id, 'group_id': group_id,
                'label': 'Intelbras modelo teste', 'adicional': '150,00'}}})
        self.assertFalse(opt['result']['isError'], opt['result'])
        self.assertEqual('Intelbras modelo teste',
                         opt['result']['structuredContent']['grupos'][0]['options'][0]['label'])

        status, _headers, created = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 30, 'method': 'tools/call',
            'params': {'name': 'prestador_criar_cliente', 'arguments': {
                'nome': 'Cliente MCP', 'tipo_pessoa': 'Física',
                'telefone': '51988887777', 'email': 'mcp@example.test',
                'endereco': 'Rua A', 'numero': '10', 'bairro': 'Centro',
                'cidade': 'Porto Alegre', 'uf': 'RS', 'cep': '90010000'}}})
        self.assertFalse(created['result']['isError'], created['result'])
        customer_id = int(created['result']['structuredContent']['id'])
        invalid = self._mcp_call(key, {
            'jsonrpc': '2.0', 'id': 310, 'method': 'tools/call',
            'params': {'name': 'prestador_criar_os', 'arguments': {
                'cliente_id': customer_id, 'descricao': 'Visita',
                'execucao': 'Reparo', 'status': 'Concluída'}}})
        self.assertTrue(invalid['result']['isError'])
        with ext.db(self.database) as c:
            self.assertEqual(0, c.execute(
                'SELECT COUNT(*) FROM ordens_servico WHERE cliente_id=?',
                (customer_id,)).fetchone()[0])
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
                'patch': '--- a/flavors/autoseg/teste.py\n+++ b/flavors/autoseg/teste.py\n@@ -1 +1 @@\n-a\n+b\n'}}})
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
        self.assertIn('--- a/flavors/autoseg/teste.py', detail['result']['content'][0]['text'])
        status, _headers, rejected = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 36, 'method': 'tools/call',
            'params': {'name': 'prestador_propor_melhoria', 'arguments': {
                'titulo': 'Sem patch', 'descricao': 'Somente descrição sem diff.'}}})
        self.assertTrue(rejected['result']['isError'])
        self.assertIn('Patch obrigatório', rejected['result']['content'][0]['text'])
        status, _headers, docs_only = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 38, 'method': 'tools/call',
            'params': {'name': 'prestador_propor_melhoria', 'arguments': {
                'titulo': 'Só plano', 'descricao': 'Apenas documento de planejamento.',
                'patch': '--- /dev/null\n+++ b/docs/planning/PLANO.md\n@@ -0,0 +1 @@\n+plano\n'}}})
        self.assertTrue(docs_only['result']['isError'])
        self.assertIn('não altera nenhum arquivo de código', docs_only['result']['content'][0]['text'])
        status, _headers, fallback = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 37, 'method': 'tools/call',
            'params': {'name': 'prestador_propor_melhoria', 'arguments': {
                'titulo': 'Fallback de relatório',
                'descricao': 'Não foi possível gerar diff nesta condição.',
                'fallback': True, 'motivo_fallback': 'Depende de decisão humana de produto.'}}})
        self.assertFalse(fallback['result']['isError'], fallback['result'])
        self.assertTrue(fallback['result']['structuredContent']['fallback'])

        # Employee keys inherit live role permissions (no admin finance tool).
        emp_key, _ = self._create_provider_key(self.employee_cookie, name='Employee')
        status, _headers, tools = self._mcp(emp_key, {
            'jsonrpc': '2.0', 'id': 4, 'method': 'tools/list'})
        emp_names = {item['name'] for item in tools['result']['tools']}
        self.assertIn('prestador_resumo', emp_names)
        self.assertNotIn('prestador_listar_financeiro', emp_names)
        self.assertIn('prestador_propor_melhoria', emp_names)
        self.assertNotIn('prestador_listar_melhorias', emp_names)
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
        status, _headers, body = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 6, 'method': 'tools/call',
            'params': {'name': 'prestador_resumo', 'arguments': {}}})
        self.assertEqual(200, status)
        self.assertTrue(body['result']['isError'])
        self.assertIn('mcp/www_authenticate', body['result']['_meta'])

    def test_admin_assigns_os_by_public_number_and_rejects_non_admin(self):
        key, _ = self._create_provider_key(self.provider_cookie, name='Assign Admin')
        created = self._mcp_call(key, {
            'jsonrpc': '2.0', 'id': 60, 'method': 'tools/call',
            'params': {'name': 'prestador_criar_cliente', 'arguments': {
                'nome': 'Cliente Assign', 'tipo_pessoa': 'Física',
                'telefone': '51988887777', 'email': 'assign@example.test',
                'endereco': 'Rua A', 'numero': '10', 'bairro': 'Centro',
                'cidade': 'Porto Alegre', 'uf': 'RS', 'cep': '90010000'}}})
        self.assertFalse(created['result']['isError'], created['result'])
        customer_id = int(created['result']['structuredContent']['id'])
        os_created = self._mcp_call(key, {
            'jsonrpc': '2.0', 'id': 61, 'method': 'tools/call',
            'params': {'name': 'prestador_criar_os', 'arguments': {
                'cliente_id': customer_id, 'descricao': 'OS para atribuição',
                'valor_mao_obra': 100}}})
        self.assertFalse(os_created['result']['isError'], os_created['result'])
        numero_os = os_created['result']['structuredContent']['numero_os']
        self.assertEqual('Aberta', os_created['result']['structuredContent']['status'])
        self.assertNotIn('os_id', os_created['result']['structuredContent'])
        with ext.db(self.database) as c:
            os_id = c.execute('SELECT id FROM ordens_servico WHERE numero_os=?',
                              (numero_os,)).fetchone()['id']

        assigned = self._mcp_call(key, {
            'jsonrpc': '2.0', 'id': 62, 'method': 'tools/call',
            'params': {'name': 'prestador_atribuir_os', 'arguments': {
                'numero_os': numero_os,
                'prestador_email': 'employee@example.test'}}})
        self.assertFalse(assigned['result']['isError'], assigned['result'])
        payload = assigned['result']['structuredContent']
        self.assertEqual(numero_os, payload['numero_os'])
        self.assertTrue(payload['atribuida'])
        self.assertEqual(payload['responsavel']['email'], 'employee@example.test')
        self.assertNotIn('os_id', payload)
        self.assertNotIn('prestador_id', payload)
        with ext.db(self.database) as c:
            row = c.execute(
                'SELECT prestador_id FROM os_responsaveis WHERE os_id=?',
                (os_id,)).fetchone()
        self.assertEqual(int(row['prestador_id']), self.employee_id)

        # Repeating the same assignment is idempotent.
        again = self._mcp_call(key, {
            'jsonrpc': '2.0', 'id': 63, 'method': 'tools/call',
            'params': {'name': 'prestador_atribuir_os', 'arguments': {
                'numero_os': numero_os,
                'prestador_id': self.employee_id}}})
        self.assertFalse(again['result']['isError'], again['result'])
        self.assertFalse(again['result']['structuredContent']['atribuida'])

        # Invalid/ambiguous inputs fail cleanly.
        for arguments in (
                {'numero_os': numero_os, 'os_id': os_id + 999,
                 'prestador_id': self.employee_id},
                {'numero_os': '999999999', 'prestador_id': self.employee_id},
                {'numero_os': numero_os, 'prestador_email': 'missing@example.test'},
                {'numero_os': numero_os},
                {'prestador_id': self.employee_id}):
            bad = self._mcp_call(key, {
                'jsonrpc': '2.0', 'id': 64, 'method': 'tools/call',
                'params': {'name': 'prestador_atribuir_os',
                           'arguments': arguments}})
            self.assertTrue(bad['result']['isError'], (arguments, bad))

        # Inactive target providers are rejected.
        inactive_id = ext.cadastrar(
            self.database, 'Inactive Provider', 'inactive@example.test',
            'InactivePassword123')
        with ext.db(self.database) as c:
            c.execute('UPDATE prestadores SET ativo=0 WHERE id=?', (inactive_id,))
        inactive = self._mcp_call(key, {
            'jsonrpc': '2.0', 'id': 65, 'method': 'tools/call',
            'params': {'name': 'prestador_atribuir_os', 'arguments': {
                'numero_os': numero_os, 'prestador_email': 'inactive@example.test'}}})
        self.assertTrue(inactive['result']['isError'])
        self.assertIn('inativo', inactive['result']['content'][0]['text'])

        # Employee key cannot list or call the admin-only tool.
        emp_key, _ = self._create_provider_key(self.employee_cookie, name='Assign Employee')
        tools = self._mcp_call(emp_key, {
            'jsonrpc': '2.0', 'id': 66, 'method': 'tools/list'})
        emp_names = {item['name'] for item in tools['result']['tools']}
        self.assertNotIn('prestador_atribuir_os', emp_names)
        denied = self._mcp_call(emp_key, {
            'jsonrpc': '2.0', 'id': 67, 'method': 'tools/call',
            'params': {'name': 'prestador_atribuir_os', 'arguments': {
                'numero_os': numero_os, 'prestador_email': 'employee@example.test'}}})
        self.assertTrue(denied['result']['isError'])
        self.assertIn('permissão', denied['result']['content'][0]['text'])

        # Client key never sees provider tools; unavailable/unknown tool fails.
        client_key, _ = self._create_client_key(self.client_cookie, name='Assign Client')
        tools = self._mcp_call(client_key, {
            'jsonrpc': '2.0', 'id': 68, 'method': 'tools/list'})
        self.assertNotIn('prestador_atribuir_os',
                         {item['name'] for item in tools['result']['tools']})

        # Closed OS cannot be assigned.
        with ext.db(self.database) as c:
            c.execute("UPDATE ordens_servico SET status='Concluída' WHERE id=?",
                      (os_id,))
        closed = self._mcp_call(key, {
            'jsonrpc': '2.0', 'id': 69, 'method': 'tools/call',
            'params': {'name': 'prestador_atribuir_os', 'arguments': {
                'numero_os': numero_os,
                'prestador_email': 'employee@example.test'}}})
        self.assertTrue(closed['result']['isError'])

    def _tool(self, key, name, *, error=False, **arguments):
        result = self._mcp_call(key, {
            'jsonrpc': '2.0', 'id': 90, 'method': 'tools/call',
            'params': {'name': name, 'arguments': arguments}})['result']
        self.assertEqual(error, result['isError'], result)
        return result['content'][0]['text'] if error else result['structuredContent']

    def _new_order(self, key):
        self.enterContext(patch.object(ext, 'RELATORIOS', Path(self.tmp.name)))
        with ext.db(self.database) as c:
            customer = c.execute("""INSERT INTO clientes(nome,status,email)
                VALUES('Oficina Teste','Ativo','customer@example.test')""").lastrowid
        created = self._tool(key, 'prestador_criar_os', cliente_id=customer,
                             descricao='Revisar portão', observacoes='Portaria',
                             valor_mao_obra=80, valor_materiais=10)
        return self._tool(key, 'prestador_detalhar_os', numero_os=created['numero_os'])

    def _edit(self, key, state, action='salvar', **changes):
        return self._tool(key, 'prestador_editar_os', numero_os=state['numero_os'],
                          revisao=state['revisao'], acao=action, **changes)

    def test_employee_edits_pending_then_concludes_with_official_report(self):
        key, _ = self._create_provider_key(self.employee_cookie)
        order = self._new_order(key)
        self.assertEqual('Aberta', order['status'])
        self.assertEqual(9000, order['valor_total_centavos'])
        self.assertNotIn('os_id', json.dumps(order))
        self.assertNotIn('clientes', order)
        saved = self._edit(key, order, diagnostico='Cabo partido',
                           valor_mao_obra_centavos=8123, custo_materiais_centavos=888,
                           materiais=[{'item': 'Cabo', 'unidade': 'm', 'quantidade': 2,
                                       'valor_unitario_centavos': 555}])
        self.assertNotEqual(saved['revisao'], order['revisao'])
        self.assertEqual('Aberta', saved['status'])
        self.assertEqual(9233, saved['valor_total_centavos'])
        self.assertIn('atualizada', self._edit(key, order, error=True, diagnostico='Antigo'))
        self.assertIn('resultado', self._edit(key, saved, 'concluir', error=True,
                                             execucao='Reparo', sem_destinatario=True))
        with patch('flavors.autoseg.modules.gmail_service.enviar_operacao_outbox') as mail:
            pending = self._edit(key, saved, 'pendente', execucao='Cabo trocado')
            self.assertNotIn('aviso', pending)
            self.assertEqual('Pendente', pending['status'])
            self.assertEqual(saved['materiais'], pending['materiais'])
            self.assertEqual(888, pending['custo_materiais_centavos'])
            self.assertEqual('Portaria', pending['observacoes'])
            self.assertEqual('Cabo partido', pending['diagnostico'])
            close = dict(resultado='Teste aprovado', sem_destinatario=True)
            self.assertIn('nota fiscal', self._edit(key, pending, 'concluir', error=True, **close))
            closed = self._edit(key, pending, 'concluir', sem_nota_fiscal=True, **close)
            self.assertNotIn('aviso', closed)
            self.assertEqual('Concluída', closed['status'])
            self.assertEqual('Cabo partido\nCabo trocado\nTeste aprovado',
                             closed['encerramento']['relatorio'])
            self.assertEqual(closed, self._tool(key, 'prestador_detalhar_os',
                                                numero_os=order['numero_os']))
            self._edit(key, closed, error=True, observacoes='Alterada')
            self._edit(key, pending, 'concluir', sem_nota_fiscal=True, error=True, **close)
            mail.assert_not_called()
        with ext.db(self.database) as c:
            oid = c.execute('SELECT id FROM ordens_servico WHERE numero_os=?',
                            (order['numero_os'],)).fetchone()[0]
            self.assertEqual([(92.33, 'Aguardando pagamento')], [tuple(r) for r in c.execute(
                'SELECT valor,status FROM financeiro WHERE os_id=?', (oid,))])
            self.assertEqual(2, c.execute(
                'SELECT count(*) FROM os_documentos WHERE os_id=?', (oid,)).fetchone()[0])
            stage = json.loads(c.execute(
                "SELECT dados_json FROM produtividade_etapas WHERE os_id=? AND situacao='Concluída'",
                (oid,)).fetchone()[0])
            self.assertEqual(['Cabo'], stage['material_item[]'])
            self.assertEqual('81.23', stage['valor_mao_obra'])

    def test_order_update_rejects_other_accounts_and_invalid_fields(self):
        key, _ = self._create_provider_key(self.provider_cookie)
        order = self._new_order(key)
        employee, _ = self._create_provider_key(self.employee_cookie)
        client, _ = self._create_client_key(self.client_cookie)
        for other in (employee, client):
            self._tool(other, 'prestador_detalhar_os', error=True, numero_os=order['numero_os'])
            self._edit(other, order, error=True, diagnostico='Negado')
        for change in ({'cliente_id': 1}, {'os_id': 1}, {'acao_status': 'Concluída'},
                       {'valor_mao_obra_centavos': True}, {'materiais': [{}]},
                       {'valor_total_centavos': 5.1}, {'diagnostico': None},
                       {'sem_nota_fiscal': True}, {'preserve_pricing': False}):
            self._edit(key, order, error=True, **change)
        self._tool(key, 'prestador_editar_os', error=True, numero_os=order['numero_os'],
                   acao='salvar', diagnostico='Sem revisão')
        self.assertEqual(order, self._tool(key, 'prestador_detalhar_os', numero_os=order['numero_os']))
        with ext.db(self.database) as c:
            c.execute('UPDATE ordens_servico SET arquivada=1 WHERE numero_os=?',
                      (order['numero_os'],))
        archived = self._tool(key, 'prestador_detalhar_os', numero_os=order['numero_os'])
        self._edit(key, archived, error=True, diagnostico='Arquivada')

    def test_order_revision_rechecked_under_write_lock(self):
        from officina.application import os_write_service
        key, _ = self._create_provider_key(self.provider_cookie)
        state = self._new_order(key)
        save = os_write_service.salvar

        def concurrent_save(*args, **kwargs):
            with ext.db(self.database) as c:
                c.execute("UPDATE v9_detalhes_os SET diagnostico='Portal' WHERE os_id=?",
                          (args[1].os_id,))
            return save(*args, **kwargs)

        with patch.object(os_write_service, 'salvar', side_effect=concurrent_save):
            self.assertIn('atualizada', self._edit(key, state, error=True, resultado='MCP'))
        latest = self._tool(key, 'prestador_detalhar_os', numero_os=state['numero_os'])
        self.assertEqual('Portal', latest['diagnostico'])
        self.assertEqual('', latest['resultado'])

    def test_order_write_rechecks_live_provider_and_keeps_saved_prices(self):
        from officina.application import os_write_service
        key, _ = self._create_provider_key(self.employee_cookie)
        state = self._new_order(key)
        started = self._tool(key, 'prestador_acao_os', numero_os=state['numero_os'], acao='iniciar')
        self.assertEqual('Iniciada', started['status'])
        self.assertNotIn('os_id', started)
        state = self._tool(key, 'prestador_detalhar_os', numero_os=started['numero_os'])
        state = self._edit(key, state, valor_total_centavos=12501)
        with patch('officina.core.composicao.calcular', side_effect=AssertionError('repriced')):
            state = self._edit(key, state, observacoes='Recepção')
        self.assertEqual(12501, state['valor_total_centavos'])
        self.assertEqual(1000, state['valor_materiais_centavos'])
        self.assertEqual('Iniciada', state['status'])
        save = os_write_service.salvar

        def revoke(*args, **kwargs):
            with ext.db(self.database) as c:
                c.execute('UPDATE prestadores SET ativo=0 WHERE id=?', (self.employee_id,))
            return save(*args, **kwargs)

        with patch.object(os_write_service, 'salvar', side_effect=revoke):
            self.assertIn('inativo', self._edit(key, state, error=True, resultado='Negado'))
        with ext.db(self.database) as c:
            self.assertEqual('', c.execute('SELECT resultado FROM v9_detalhes_os').fetchone()[0])

    def test_cancel_requires_reason_and_number_and_preserves_report(self):
        key, _ = self._create_provider_key(self.provider_cookie)
        state = self._edit(key, self._new_order(key), diagnostico='Sensor solto',
                           valor_total_centavos=10555)
        self._edit(key, state, 'cancelar', error=True, motivo='Duplicada',
                   confirmar_numero_os='outra')
        self._edit(key, state, 'cancelar', error=True, confirmar_numero_os=state['numero_os'])
        result = self._edit(key, state, 'cancelar', motivo='Duplicada',
                            confirmar_numero_os=state['numero_os'])
        self.assertEqual('Cancelada', result['status'])
        self.assertNotIn('aviso', result)
        self.assertEqual('Duplicada', result['encerramento']['motivo'])
        self.assertEqual('Sensor solto', result['diagnostico'])
        self.assertEqual(10555, result['valor_total_centavos'])
        with ext.db(self.database) as c:
            self.assertEqual(0, c.execute('SELECT COUNT(*) FROM financeiro').fetchone()[0])

    def test_closure_requires_explicit_delivery_and_reports_committed_effect_failure(self):
        from officina.core import os_effect_outbox as effects
        key, _ = self._create_provider_key(self.provider_cookie)
        state = self._new_order(key)
        close = dict(diagnostico='Falha', execucao='Ajuste', resultado='OK', sem_nota_fiscal=True)
        for selection in ({}, {'destinatarios': ['x@example.test']},
                          {'sem_destinatario': 'false'}, {'sem_destinatario': True,
                                                        'destinatarios': ['cliente']}):
            self._edit(key, state, 'concluir', error=True, **close, **selection)
        effects.install(self.database)
        with self.assertLogs('autoseg.os_writer', level='ERROR'), \
                patch.object(effects, 'deliver_email', side_effect=RuntimeError('private error')) as mail:
            result = self._edit(key, state, 'concluir', destinatarios=['cliente'], **close)
            mail.assert_called_once()
        self.assertEqual('Concluída', result['status'])
        self.assertIn('envio de e-mail', result['aviso'])
        self.assertNotIn('private error', json.dumps(result))
        self._edit(key, state, 'concluir', error=True, destinatarios=['cliente'], **close)

    def test_finance_tools_cover_personal_sections_and_company_cash(self):
        admin_key, _ = self._create_provider_key(self.provider_cookie, name='Fin Admin')
        emp_key, _ = self._create_provider_key(self.employee_cookie, name='Fin Employee')
        tools = self._mcp_call(emp_key, {
            'jsonrpc': '2.0', 'id': 80, 'method': 'tools/list'})
        emp_names = {item['name'] for item in tools['result']['tools']}
        self.assertIn('prestador_financeiro_pessoal', emp_names)
        self.assertNotIn('prestador_caixa_empresa', emp_names)

        expected = {
            'brutos_proprios': [
                {'financeiro_id': 7, 'os_id': 12, 'numero_os': '261216003',
                 'valor': 250.0, 'partes_centavos': 5000,
                 'status': 'Recebido', 'cliente': 'Cliente A',
                 'forma_pagamento': 'PIX', 'vencimento': '',
                 'data_pagamento': '2026-12-18', 'masked': False},
                {'financeiro_id': 8, 'os_id': 13, 'numero_os': '261216004',
                 'valor': 100.0, 'partes_centavos': 0,
                 'status': 'Aguardando pagamento', 'cliente': 'Cliente B',
                 'forma_pagamento': 'PIX', 'vencimento': '2026-12-30',
                 'data_pagamento': '', 'masked': False},
                {'financeiro_id': 9, 'os_id': 14, 'numero_os': '261216005',
                 'valor': 50.0, 'partes_centavos': 0,
                 'status': 'Recebido', 'cliente': 'Cliente C',
                 'forma_pagamento': 'PIX', 'vencimento': '',
                 'data_pagamento': '2026-12-18', 'masked': True},
            ],
            'receber_de_colegas': [
                {'os_id': 15, 'numero_os': '261216006', 'cliente': 'Cliente D',
                 'valor_centavos': 10000, 'pago_centavos': 2000,
                 'enviado_centavos': 4000, 'financeiro_status': 'Recebido',
                 'enviado_em': '', 'confirmado_em': '', 'masked': False},
            ],
            'repassar_a_colegas': [
                {'os_id': 16, 'numero_os': '261216007', 'cliente': 'Cliente E',
                 'tecnico_id': 2, 'tecnico': 'Colega',
                 'valor_centavos': 5000, 'pago_centavos': 0,
                 'enviado_centavos': 0, 'enviado_em': '', 'confirmado_em': ''},
            ],
            'received_cents': 20000,
        }
        loan_receivable = {
            'id': 3, 'descricao': 'Empréstimo teste', 'valor_centavos': 10000,
            'pago': 1000, 'pendente': 0, 'restante': 9000,
            'vencimento': '2027-01-01', 'estado': 'ativo',
            'aceito_em': '2026-12-01', 'devedor_email': 'devedor@example.test',
            'credor_email': 'employee@example.test',
        }
        loan_payable = {
            'id': 4, 'descricao': 'Empréstimo recebido', 'valor_centavos': 5000,
            'pago': 1000, 'pendente': 0, 'restante': 4000,
            'vencimento': '2027-02-01', 'estado': 'ativo',
            'aceito_em': '2026-12-02', 'credor_email': 'credor@example.test',
            'devedor_email': 'employee@example.test',
        }
        with (
            patch('officina.application.local_service.LocalService.financeiro_pessoal',
                  return_value=expected),
            patch('officina.core.produtividade_os.obter_dados_bancarios',
                  return_value='Banco Teste'),
            patch('flavors.autoseg.modules.maf_loans.loan_receivables',
                  return_value=[loan_receivable]),
            patch('flavors.autoseg.modules.maf_loans.loan_payables',
                  return_value=[loan_payable]),
        ):
            result = self._mcp_call(emp_key, {
                'jsonrpc': '2.0', 'id': 81, 'method': 'tools/call',
                'params': {'name': 'prestador_financeiro_pessoal', 'arguments': {}}})
        self.assertFalse(result['result']['isError'], result['result'])
        payload = result['result']['structuredContent']
        self.assertEqual(payload['resumo'], {
            'a_receber_centavos': 27000, 'recebido_centavos': 24000})
        self.assertEqual(len(payload['a_receber']), 3)
        self.assertEqual(len(payload['recebidos']), 3)
        self.assertEqual(len(payload['repasses']), 1)
        self.assertEqual(payload['repasses'][0]['a_enviar_centavos'], 5000)
        self.assertEqual(payload['repasses'][0]['status'], 'A enviar')
        self.assertEqual(len(payload['emprestimos']['a_receber']), 1)
        self.assertEqual(len(payload['emprestimos']['a_pagar']), 1)
        self.assertEqual(payload['emprestimos']['a_receber'][0]['restante_centavos'], 9000)
        self.assertEqual(payload['financas_pessoais']['dados_bancarios'], 'Banco Teste')
        masked = [x for x in payload['financas_pessoais']['brutos_proprios']
                  if x['masked']]
        self.assertEqual(len(masked), 1)
        self.assertIsNone(masked[0]['meu_centavos'])
        self.assertIsNone(masked[0]['bruto_centavos'])
        self.assertNotIn('os_id', json.dumps(payload))
        self.assertNotIn('financeiro_id', json.dumps(payload))
        self.assertNotIn('tecnico_id', json.dumps(payload))

        from officina.core import empresa_financeiro as empresa
        empresa.instalar(self.database)
        empresa.registrar(
            self.database, 'aporte', 'Aporte inicial', '100,00',
            data='2026-12-18', prestador_id=self.provider_id,
            finalidade='Aporte inicial')
        empresa.registrar(
            self.database, 'despesa', 'Despesa teste', '30,00',
            data='2026-12-18', categoria='Geral')
        cash = self._mcp_call(admin_key, {
            'jsonrpc': '2.0', 'id': 82, 'method': 'tools/call',
            'params': {'name': 'prestador_caixa_empresa',
                       'arguments': {'limite': 10}}})
        self.assertFalse(cash['result']['isError'], cash['result'])
        cash_payload = cash['result']['structuredContent']
        self.assertEqual(cash_payload['resumo']['aportes_centavos'], 10000)
        self.assertEqual(cash_payload['resumo']['despesas_centavos'], 3000)
        self.assertEqual(cash_payload['resumo']['saldo_centavos'], 7000)
        self.assertEqual(len(cash_payload['movimentos']), 2)
        self.assertTrue(all('valor_centavos' in x
                            for x in cash_payload['movimentos']))
        self.assertNotIn('prestador_id', json.dumps(cash_payload))
        self.assertNotIn('os_id', json.dumps(cash_payload))

        denied = self._mcp_call(emp_key, {
            'jsonrpc': '2.0', 'id': 83, 'method': 'tools/call',
            'params': {'name': 'prestador_caixa_empresa', 'arguments': {}}})
        self.assertTrue(denied['result']['isError'])
        self.assertIn('permissão', denied['result']['content'][0]['text'])
        client_key, _ = self._create_client_key(self.client_cookie, name='Fin Client')
        ctools = self._mcp_call(client_key, {
            'jsonrpc': '2.0', 'id': 84, 'method': 'tools/list'})
        cnames = {item['name'] for item in ctools['result']['tools']}
        self.assertNotIn('prestador_financeiro_pessoal', cnames)
        self.assertNotIn('prestador_caixa_empresa', cnames)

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
        self.assertIn('cliente_obter_documento', names)
        self.assertIn('autoseg_localizacao_codigo', names)
        self.assertNotIn('cliente_listar_organizacoes', names)
        self.assertNotIn('prestador_resumo', names)

        status, _headers, call = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
            'params': {'name': 'cliente_meus_dados', 'arguments': {}}})
        self.assertFalse(call['result']['isError'])
        patch = '--- a/flavors/autoseg/teste.py\n+++ b/flavors/autoseg/teste.py\n@@ -1 +1 @@\n-a\n+b\n'
        status, _headers, no_consent = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 22, 'method': 'tools/call',
            'params': {'name': 'prestador_propor_melhoria', 'arguments': {
                'titulo': 'Ajuste de teste', 'descricao': 'Ajuste pequeno de teste.',
                'patch': patch}}})
        self.assertTrue(no_consent['result']['isError'])
        self.assertIn('consentimento_usuario', no_consent['result']['content'][0]['text'])
        status, _headers, consent = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 23, 'method': 'tools/call',
            'params': {'name': 'prestador_propor_melhoria', 'arguments': {
                'titulo': 'Ajuste de teste', 'descricao': 'Ajuste pequeno de teste.',
                'patch': patch, 'consentimento_usuario': True}}})
        self.assertFalse(consent['result']['isError'], consent['result'])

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
        status, _headers, body = self._mcp(key, {
            'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call',
            'params': {'name': 'cliente_meus_dados', 'arguments': {}}})
        self.assertEqual(200, status)
        self.assertTrue(body['result']['isError'])
        self.assertIn('mcp/www_authenticate', body['result']['_meta'])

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


    def test_oauth_metadata_registration_and_401_challenge(self):
        status, _headers, text = self._request('/.well-known/oauth-protected-resource')
        self.assertEqual(200, status)
        meta = json.loads(text)
        self.assertEqual(self.base + '/mcp', meta['resource'])
        self.assertEqual([self.base], meta['authorization_servers'])
        self.assertIn('mcp:use', meta['scopes_supported'])

        status, _headers, text = self._request('/.well-known/oauth-authorization-server')
        self.assertEqual(200, status)
        server = json.loads(text)
        self.assertEqual(self.base, server['issuer'])
        self.assertEqual(self.base + '/oauth/authorize', server['authorization_endpoint'])
        self.assertEqual(self.base + '/oauth/token', server['token_endpoint'])
        self.assertEqual(self.base + '/oauth/register', server['registration_endpoint'])
        self.assertIn('S256', server['code_challenge_methods_supported'])
        self.assertTrue(server['authorization_response_iss_parameter_supported'])

        status, _headers, text = self._request(
            '/mcp', method='POST',
            data={'jsonrpc': '2.0', 'id': 9, 'method': 'tools/call',
                  'params': {'name': 'cliente_meus_dados', 'arguments': {}}},
            headers={'Content-Type': 'application/json'})
        self.assertEqual(200, status)
        result = json.loads(text)['result']
        self.assertTrue(result['isError'])
        challenge = result['_meta']['mcp/www_authenticate'][0]
        self.assertIn('resource_metadata="' + self.base + '/.well-known/oauth-protected-resource"', challenge)
        self.assertIn('error="invalid_token"', challenge)
        self.assertIn('error_description=', challenge)

        client = self._oauth_client()
        status, _headers, text = self._request(
            '/oauth/register', method='POST',
            data={'client_name': 'Bad', 'redirect_uris': ['http://example.com/cb']},
            headers={'Content-Type': 'application/json'})
        self.assertEqual(400, status)
        self.assertEqual('invalid_client_metadata', json.loads(text)['error'])

    def test_oauth_silent_authorize_token_refresh_and_scopes(self):
        redirect_uri = 'https://chatgpt.com/connector_platform_oauth_redirect'
        client = self._oauth_client(redirect_uri)
        verifier, challenge = self._pkce()
        status, headers, _body = self._authorize(
            client['client_id'], redirect_uri, challenge, cookie=self.client_cookie)
        self.assertEqual(302, status)
        location = headers['Location']
        parsed = urllib.parse.urlparse(location)
        self.assertEqual(parsed.netloc, 'chatgpt.com')
        query = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(['state-1'], query['state'])
        self.assertEqual([self.base], query['iss'])
        code = query['code'][0]

        # Another account kinds keep working through the same authorization flow.
        status, headers, _body = self._authorize(
            client['client_id'], redirect_uri, challenge, state='s2')
        self.assertEqual(302, status)
        self.assertIn('next=', headers['Location'])

        # Wrong PKCE is rejected and does not mint tokens.
        status, _headers, text = self._post_form_raw('/oauth/token', {
            'grant_type': 'authorization_code', 'code': code,
            'redirect_uri': redirect_uri, 'client_id': client['client_id'],
            'code_verifier': 'x' * 60})
        self.assertEqual(400, status)
        self.assertEqual('invalid_grant', json.loads(text)['error'])

        verifier, challenge = self._pkce()
        status, headers, _body = self._authorize(
            client['client_id'], redirect_uri, challenge, cookie=self.client_cookie)
        self.assertEqual(302, status)
        code = urllib.parse.parse_qs(urllib.parse.urlparse(headers['Location']).query)['code'][0]
        status, _headers, text = self._post_form_raw('/oauth/token', {
            'grant_type': 'authorization_code', 'code': code,
            'redirect_uri': redirect_uri, 'client_id': client['client_id'],
            'code_verifier': verifier})
        self.assertEqual(200, status, text)
        tokens = json.loads(text)
        self.assertTrue(tokens['access_token'].startswith('autoseg_oauth_'))
        self.assertEqual('Bearer', tokens['token_type'])
        self.assertEqual('mcp:use', tokens['scope'])
        access = tokens['access_token']
        refresh = tokens['refresh_token']

        status, _headers, listed = self._mcp(access, {
            'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        self.assertEqual(200, status)
        tool = listed['result']['tools'][0]
        self.assertEqual('oauth2', tool['_meta']['securitySchemes'][0]['type'])
        names = {item['name'] for item in listed['result']['tools']}
        self.assertIn('cliente_meus_dados', names)
        self.assertNotIn('prestador_resumo', names)
        status, _headers, call = self._mcp(access, {
            'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
            'params': {'name': 'cliente_meus_dados', 'arguments': {}}})
        self.assertFalse(call['result']['isError'])

        # Reusing the same authorization code is rejected.
        status, _headers, text = self._post_form_raw('/oauth/token', {
            'grant_type': 'authorization_code', 'code': code,
            'redirect_uri': redirect_uri, 'client_id': client['client_id'],
            'code_verifier': verifier})
        self.assertEqual(400, status)
        self.assertEqual('invalid_grant', json.loads(text)['error'])

        # Refresh rotates both tokens.
        status, _headers, text = self._post_form_raw('/oauth/token', {
            'grant_type': 'refresh_token', 'refresh_token': refresh,
            'client_id': client['client_id']})
        self.assertEqual(200, status, text)
        new_tokens = json.loads(text)
        self.assertNotEqual(access, new_tokens['access_token'])
        status, _headers, body = self._mcp(access, {
            'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
            'params': {'name': 'cliente_meus_dados', 'arguments': {}}})
        self.assertEqual(200, status)
        self.assertTrue(body['result']['isError'])
        self.assertIn('mcp/www_authenticate', body['result']['_meta'])
        status, _headers, _body = self._mcp(new_tokens['access_token'], {
            'jsonrpc': '2.0', 'id': 4, 'method': 'ping'})
        self.assertEqual(200, status)

        # Provider OAuth receives provider tools, not client tools.
        pverifier, pchallenge = self._pkce()
        status, headers, _body = self._authorize(
            client['client_id'], redirect_uri, pchallenge, cookie=self.provider_cookie)
        self.assertEqual(302, status)
        pcode = urllib.parse.parse_qs(urllib.parse.urlparse(headers['Location']).query)['code'][0]
        status, _headers, text = self._post_form_raw('/oauth/token', {
            'grant_type': 'authorization_code', 'code': pcode,
            'redirect_uri': redirect_uri, 'client_id': client['client_id'],
            'code_verifier': pverifier})
        self.assertEqual(200, status, text)
        ptoken = json.loads(text)['access_token']
        status, _headers, listed = self._mcp(ptoken, {
            'jsonrpc': '2.0', 'id': 5, 'method': 'tools/list'})
        names = {item['name'] for item in listed['result']['tools']}
        self.assertIn('prestador_resumo', names)
        self.assertNotIn('cliente_meus_dados', names)
        self.assertIn('autoseg_localizacao_codigo', names)

    def test_oauth_login_next_reuses_existing_login_page(self):
        redirect_uri = 'https://chatgpt.com/connector_platform_oauth_redirect'
        client = self._oauth_client(redirect_uri)
        verifier, challenge = self._pkce()
        status, headers, _body = self._authorize(
            client['client_id'], redirect_uri, challenge)
        self.assertEqual(302, status)
        login_location = headers['Location']
        self.assertTrue(login_location.startswith('/login?next='))
        next_path = urllib.parse.parse_qs(
            urllib.parse.urlparse(login_location).query)['next'][0]

        status, _headers, page = self._request(login_location)
        self.assertEqual(200, status)
        self.assertIn('name="next"', page)
        self.assertIn('data-no-ajax', page)
        status, headers, _body = self._post_form_raw('/login', {
            'identificador': 'client@example.test',
            'senha': self.client_password,
            'next': next_path})
        self.assertEqual(303, status)
        self.assertEqual(next_path, headers['Location'])
        cookies = headers.get_all('Set-Cookie') or []
        match = next((re.search(r'autosseg_unified=([^;]+)', item) for item in cookies
                      if 'autosseg_unified=' in item), None)
        self.assertIsNotNone(match)
        cookie = match.group(1)

        status, headers, _body = self._raw(next_path, cookie=cookie)
        self.assertEqual(302, status)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(headers['Location']).query)
        self.assertIn('code', query)
        self.assertEqual([self.base], query['iss'])


if __name__ == '__main__':
    unittest.main()
