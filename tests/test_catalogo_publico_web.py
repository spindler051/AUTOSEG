"""Real HTTP coverage for the read-only AUTOSEG public catalogue."""
from __future__ import annotations

import http.cookiejar
import os
import re
import shutil
import sqlite3
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import unittest
from pathlib import Path
from unittest.mock import patch

from flavors.autoseg.modules.schema_bootstrap import preparar_esquema_compartilhado
from officina.core import cadastros_v9 as cad
from officina.core import prestadores_ext as ext
from flavors.autoseg.modules import accounts, auth, web_session, public_accounts
from flavors.autoseg.modules.portal_prestador import PortalPrestador


CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; form-action 'self'; base-uri 'none'; "
       "frame-ancestors 'none'; img-src 'self' blob:; manifest-src 'self'")


def _insert_service(database: str, name: str, *, published: int = 1,
                    active: int = 1, mode: str = 'fixo', cents: int = 99999,
                    category: str = 'Interfones', minimum: int = 1,
                    maximum: int = 4, order: int = 100) -> int:
    with ext.db(database) as connection:
        cursor = connection.execute(
            '''INSERT INTO catalogo_servicos
               (nome, descricao, preco_servico_centavos, materiais_json,
                relatorio_padrao, ativo, criado_em, atualizado_em, tempo_horas,
                composicao_json, published, public_category, public_price_mode,
                quantity_unit, min_quantity, max_quantity, public_order)
               VALUES (?, '', ?, '[]', '', ?, '2026-12-10', '2026-12-10',
                       0, '', ?, ?, ?, 'un', ?, ?, ?)''',
            (name, cents, active, published, category, mode, minimum, maximum, order))
        return int(cursor.lastrowid)


ADDRESS = {
    'cep': '90010-000',
    'endereco': 'Rua Teste',
    'numero': '100',
    'complemento': 'Apto 1',
    'bairro': 'Centro',
    'cidade': 'Porto Alegre',
}


class CatalogoPublicoHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='autoseg_catalogo_publico_')
        self.addCleanup(self.tmp.cleanup)
        self.database = str(Path(self.tmp.name) / 'catalogue.db')
        preparar_esquema_compartilhado(self.database)
        with ext.db(self.database) as connection:
            connection.execute(
                "UPDATE public_catalog_settings SET enabled=1 WHERE id=1")
        accounts.install(self.database)

        self.fixed_id = _insert_service(
            self.database, 'Troca de interfone — referência DEV', cents=99999,
            category='Interfones', minimum=1, maximum=6)
        self.quote_id = _insert_service(
            self.database, 'Instalação de cerca elétrica — orçamento DEV',
            mode='orcamento', cents=0, category='Segurança perimetral')
        self.unpublished_id = _insert_service(
            self.database, 'Serviço sigiloso não publicado', published=0)
        self.inactive_id = _insert_service(
            self.database, 'Serviço arquivado', active=0)

        with ext.db(self.database) as connection:
            group = connection.execute(
                '''INSERT INTO service_option_groups
                   (service_id, key, label, kind, required, min_choices,
                    max_choices, force_quote, active, sort_order, created_at, updated_at)
                   VALUES (?, 'acabamento', 'Acabamento', 'unica', 0, 0, 1,
                           0, 1, 1, '2026-12-10', '2026-12-10')''',
                (self.fixed_id,)).lastrowid
            connection.execute(
                '''INSERT INTO service_options
                   (group_id, key, label, additional_cents, requires_quote,
                    active, sort_order)
                   VALUES (?, 'reforcado', 'Cabo reforçado', 2500, 0, 1, 1)''',
                (group,))
            connection.execute(
                '''INSERT INTO service_option_groups
                   (service_id, key, label, kind, required, min_choices,
                    max_choices, force_quote, active, sort_order, created_at, updated_at)
                   VALUES (?, 'medida', 'Extensão especial', 'texto', 0, 0, 1,
                           1, 1, 2, '2026-12-10', '2026-12-10')''',
                (self.quote_id,))

        self.provider_password = 'ProviderPassword123'
        self.client_password = 'ClientPassword123'
        self.provider_id = ext.cadastrar(
            self.database, 'Provider Private Name', 'provider@example.test',
            self.provider_password)
        cad.definir_admin(self.database, self.provider_id, True)
        self.client_id = cad.cadastrar_usuario(
            self.database, 'Client Private Name', '52998224725', '51999999999',
            self.client_password, 'client@example.test')
        accounts.migrate_legacy(self.database, dry_run=False)

        self.env = patch.dict(os.environ, {'AUTOSEG_UNIFIED_LOGIN': '1', 'AUTOSEG_WHATSAPP': '5551992692007'})
        self.env.start()
        self.addCleanup(self.env.stop)
        web_session.clear()
        self.addCleanup(web_session.clear)
        self.portal = PortalPrestador(self.database, '127.0.0.1', 0)
        self.portal.iniciar()
        self.addCleanup(self.portal.parar)
        self.base = f'http://127.0.0.1:{self.portal.porta}'
        self.provider_token = self._token(
            'provider@example.test', self.provider_password)
        self.client_token = self._token('client@example.test', self.client_password)

    def _token(self, identifier, password):
        result = auth.authenticate(self.database, identifier, password)
        credential = web_session.current_credential(
            self.database, result.source, result.account_id, result.identity)
        token, _session = web_session.create(
            self.database, result.account_id, result.identity, result.membership,
            result.principal, credential, result.source)
        return token

    def _service_detail_href(self, service_id):
        from flavors.autoseg.modules import catalogo_publico_web
        rows = catalogo_publico_web.public_services(self.database, service_id)
        self.assertTrue(rows)
        return f'/servicos/{rows[0]["slug"]}'

    def request(self, path, *, token=None, method='GET', data=None):
        headers = {}
        if token:
            headers['Cookie'] = f'autosseg_unified={token}'
        body = None
        if data is not None:
            body = urllib.parse.urlencode(data, doseq=True).encode()
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
        req = urllib.request.Request(self.base + path, body, headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as response:
                return response.status, response.headers, response.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read().decode('utf-8', 'replace')

    def test_anonymous_landing_and_switch_fail_closed(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        self.assertIn('Segurança e automação', body)
        self.assertIn('href="/login"', body)

        with ext.db(self.database) as connection:
            connection.execute(
                'UPDATE public_catalog_settings SET enabled=0 WHERE id=1')
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        self.assertIn('action="/login"', body)
        self.assertNotIn('Áreas de atuação', body)

        with ext.db(self.database) as connection:
            connection.execute('DELETE FROM public_catalog_settings WHERE id=1')
        status, _headers, body = self.request('/servicos')
        self.assertEqual(200, status)
        self.assertIn('action="/login"', body)

    def test_uploaded_logo_uses_light_and_dark_svg_variants(self):
        from flavors.autoseg.modules import catalogo_publico_web
        markup = catalogo_publico_web._logo_svg()
        self.assertIn('viewBox="0 0 512 134"', markup)
        self.assertIn('autoseg-logo-light', markup)
        self.assertIn('autoseg-logo-dark', markup)
        self.assertNotIn('<img src="/logo.png"', markup)
        light, dark = markup.split('class="autoseg-logo autoseg-logo-dark"', 1)
        self.assertIn('fill="#ffffff"', light)
        self.assertIn('fill="var(--u-muted)"', light)
        self.assertNotIn('fill="#000000"', light)
        self.assertIn('fill="#ffffff"', dark)
        self.assertIn('fill="#ffc701"', dark)
        self.assertNotIn('fill="#000000"', dark)
        self.assertNotIn('fill="var(--u-muted)"', dark)
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        self.assertIn('html[data-tema="claro"] body.ui-app .public-site .pub-brand .logo-auto { filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.35)); }', body)
        self.assertIn('html[data-tema="claro"] body.ui-app .public-site .pub-brand .logo-rules { filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.175)); }', body)
        self.assertIn('class="logo-tagline"', markup)
        self.assertIn('class="logo-rules"', markup)
        self.assertIn('filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.35));', body)

    def test_theme_bootstrap_is_loaded_before_deferred_portal_script(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        theme_script = '<script src="/static/theme-init.js?v=1"></script>'
        portal_script = '<script src="/static/portal.js?v='
        self.assertIn(theme_script, body)
        self.assertLess(body.index(theme_script), body.index(portal_script))

        status, headers, javascript = self.request('/static/theme-init.js')
        self.assertEqual(200, status)
        self.assertIn('application/javascript', headers['Content-Type'])
        self.assertIn('prefers-color-scheme: dark', javascript)
        self.assertIn('autoseg.public-catalogue.theme.v1', javascript)

    def test_home_uses_original_category_photos_and_images_are_same_origin(self):
        status, headers, body = self.request('/')
        self.assertEqual(200, status)
        self.assertEqual(CSP, headers['Content-Security-Policy'])
        for category, image in (
            ('Portões eletrônicos', 'portoes-eletronicos.jpg'),
            ('Interfones', 'interfones.png'),
            ('Cerca elétrica', 'cerca-eletrica.png'),
            ('CFTV', 'cftv.jpg'),
            ('Alarmes', 'alarmes.jpg'),
            ('Portas automáticas', 'portas-automaticas.jpg'),
        ):
            self.assertIn(category, body)
            self.assertIn(f'src="/catalogo-publico/{image}"', body)
            image_status, image_headers, _image_body = self.request(
                f'/catalogo-publico/{image}')
            self.assertEqual(200, image_status, image)
            self.assertTrue(image_headers['Content-Type'].startswith('image/'))
            self.assertEqual(CSP, image_headers['Content-Security-Policy'])

        self.assertNotIn('class="pub-hero-visual"', body)
        self.assertNotIn('Instalação · Manutenção', body)
        self.assertIn("url('/catalogo-publico/hero-servicos.jpg')", body)
        hero_status, hero_headers, _hero = self.request('/catalogo-publico/hero-servicos.jpg')
        self.assertEqual(200, hero_status)
        self.assertTrue(hero_headers['Content-Type'].startswith('image/'))
        # The image routes are an exact allowlist, not a directory server.
        from flavors.autoseg.modules import catalogo_publico_web
        self.assertFalse(catalogo_publico_web.is_public_path(
            '/catalogo-publico/../branding/logo.png'))
        self.assertFalse(catalogo_publico_web.is_public_path(
            '/catalogo-publico/unknown.png'))

    def test_featured_service_card_orders_prefilled_request(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        featured = body.split('Serviços publicados', 1)[1].split('</section>', 1)[0]
        self.assertIn('Pedir', featured)
        self.assertIn('Ver detalhes', featured)
        service_slug = self._service_detail_href(self.fixed_id).rsplit('/', 1)[-1]
        request_href = f'href="/pedido/novo?item={service_slug}"'
        self.assertIn(request_href, featured)
        detail_path = self._service_detail_href(self.fixed_id)
        self.assertIn(f'href="{detail_path}"', featured)
        self.assertLess(featured.index(f'href="{detail_path}"'),
                        featured.index(request_href))
        self.assertNotIn(f'href="/servicos/{self.fixed_id}"', featured)
        self.assertNotIn(f'href="/pedido/novo?item={self.fixed_id}"', featured)
        status, _headers, body = self.request(f'/pedido/novo?item={self.fixed_id}')
        self.assertEqual(200, status)
        self.assertRegex(
            body, rf'<input type="checkbox" form="request-form" name="item\[\]" value="{self.fixed_id}" '
                  rf'data-pick-id="{self.fixed_id}" data-pick-name="[^"]+"[^>]* checked>')
        page = body.split('class="pub-request request-flow"', 1)[1]
        self.assertIn('Solicitar serviço', page)
        self.assertIn('Serviço selecionado', page)
        self.assertIn('<span data-description-title>Texto livre</span>', page)
        self.assertIn('aria-label="Alterar texto"', page)
        self.assertNotIn('> Alterar texto<', page)
        self.assertIn('data-description-help hidden', page)
        self.assertNotIn('<h2><span>1</span>', page)
        selected_block = page.split('data-selected-list', 1)[1].split('<h2 data-description-title>', 1)[0]
        self.assertIn('name="urgencia"', selected_block)
        self.assertIn('data-urgency-slot="description"></div>', page)
        self.assertIn('name="alterar_texto"', page)
        self.assertRegex(page, r'<textarea name="descricao"[^>]*hidden readonly[^>]*>Troca de interfone')
        self.assertIn('initRequestSelection', self.request('/static/catalogo_publico.js')[2])

    def test_service_cards_offer_details_then_request_on_all_pages(self):
        detail_href = f'href="{self._service_detail_href(self.fixed_id)}"'
        service_slug = self._service_detail_href(self.fixed_id).rsplit('/', 1)[-1]
        request_href = f'href="/pedido/novo?item={service_slug}"'
        for path in ('/', '/servicos', '/servicos?q=interfone',
                     '/categorias/interfones'):
            status, _headers, body = self.request(path)
            self.assertEqual(200, status, path)
            self.assertIn(detail_href, body, path)
            self.assertIn(request_href, body, path)
            self.assertLess(body.index(detail_href), body.index(request_href), path)
            self.assertIn('Ver detalhes', body, path)
            self.assertIn('Pedir', body, path)

    def test_catalogue_only_lists_published_active_services(self):
        status, _headers, body = self.request('/servicos')
        self.assertEqual(200, status)
        self.assertIn('Troca de interfone', body)
        self.assertIn('Instalação de cerca elétrica', body)
        self.assertNotIn('Serviço sigiloso não publicado', body)
        self.assertNotIn('Serviço arquivado', body)
        self.assertIn('R$ 999,99', body)
        self.assertIn('Sob orçamento', body)
        self.assertNotIn('R$ 0,00', body)

    def test_detail_is_published_only_and_dev_fixed_price_has_warning(self):
        detail_path = self._service_detail_href(self.fixed_id)
        self.assertEqual(detail_path, '/servicos/troca-de-interfone-referencia-dev')
        status, _headers, body = self.request(detail_path)
        self.assertEqual(200, status)
        self.assertIn('R$ 999,99', body)
        self.assertIn('valor é fictício e não é comercial', body)
        self.assertIn('Cabo reforçado', body)
        self.assertIn('data-additional-cents="2500"', body)

        for identifier in (self.unpublished_id, 999999):
            status, _headers, body = self.request(f'/servicos/{identifier}')
            self.assertEqual(404, status)
            self.assertIn('Serviço não encontrado', body)
            self.assertNotIn('Serviço sigiloso não publicado', body)

        status, _headers, body = self.request(f'/servicos/{self.quote_id}')
        self.assertEqual(200, status)
        self.assertIn('Sob orçamento', body)
        self.assertNotIn('R$ 0,00', body)

    def test_service_cards_have_photos_with_fallback_and_provider_upload(self):
        status, _headers, body = self.request('/servicos')
        self.assertEqual(200, status)
        self.assertIn('class="pub-card-image"', body)
        self.assertIn('/catalogo-publico/interfones.png', body)
        self.assertIn('/catalogo-publico/cerca-eletrica.png', body)
        self.assertIn('Catálogo AUTOSEG', body)
        self.assertIn('class="pub-page-search"', body)
        self.assertNotIn('Serviços disponíveis', body)
        self.assertNotIn('Consulte os detalhes, opções e valores informados no catálogo.', body)
        self.assertNotIn('class="pub-page-kpi"', body)

        status, _headers, body = self.request(
            f'/servicos/{self.fixed_id}/editar', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('name="foto_publica"', body)
        self.assertIn('enctype="multipart/form-data"', body)

        from io import BytesIO
        from PIL import Image
        from officina.core import catalogo_servicos as catalogo
        buffer = BytesIO()
        Image.new('RGB', (320, 200), (255, 212, 0)).save(buffer, format='PNG')
        filename = catalogo.salvar_imagem_publica(
            self.database, self.fixed_id, ('foto.png', buffer.getvalue()))
        self.assertRegex(filename, r'^servico-[0-9]+-[a-f0-9]{12}\.png$')
        url = '/catalogo-publico/' + filename
        status, _headers, body = self.request('/servicos')
        self.assertEqual(200, status)
        self.assertIn(url, body)
        status, headers, image = self.request(url)
        self.assertEqual(200, status)
        self.assertEqual('image/png', headers['Content-Type'])
        self.assertGreater(len(image), 100)
        from flavors.autoseg.modules import catalogo_publico_web
        self.assertTrue(catalogo_publico_web.is_public_path(url))
        self.assertFalse(catalogo_publico_web.is_public_path(
            '/catalogo-publico/../branding/logo.png'))
        status, _headers, body = self.request(f'/servicos/{self.fixed_id}')
        self.assertEqual(200, status)
        self.assertIn('class="pub-detail-image"', body)
        self.assertIn(url, body)
        catalogo.remover_imagem_publica(self.database, self.fixed_id)
        status, _headers, body = self.request('/servicos')
        self.assertNotIn(url, body)
        self.assertIn('/catalogo-publico/interfones.png', body)

    def test_footer_links_open_real_pages(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        for path in ('/sobre', '/privacidade', '/termos'):
            page_status, _headers, page = self.request(path)
            self.assertEqual(200, page_status, path)
            self.assertIn('class="pub-footer"', page)
        for text in ('Privacidade', 'Termos de uso', 'LGPD', '© 2026 AUTOSEG'):
            self.assertIn(text, body)

    def test_cart_shell_and_same_origin_javascript_security_headers(self):
        status, headers, body = self.request('/carrinho')
        self.assertEqual(200, status)
        self.assertIn('data-public-cart', body)
        self.assertRegex(body, r'/static/catalogo_publico\.js\?v=[0-9]+')
        self.assertEqual(CSP, headers['Content-Security-Policy'])
        self.assertEqual('no-store, max-age=0', headers['Cache-Control'])
        self.assertNotRegex(body, r'<script(?![^>]*\bsrc=)[^>]*>')
        footer = body.split('<footer', 1)[1].split('</footer>', 1)[0]
        self.assertIn('https://wa.me/5551992692007', footer)
        self.assertIn('rel="noopener noreferrer"', footer)
        self.assertNotIn('pendente', footer)
        self.assertNotIn('configurar', footer)
        self.assertIn('pub-footer-cols', footer)
        self.assertIn('href="/sobre"', footer)
        self.assertIn('href="/privacidade"', footer)
        self.assertIn('href="/termos"', footer)
        self.assertIn('© 2026 AUTOSEG', footer)
        self.assertNotIn('Precisa de instalação ou manutenção?', body)
        self.assertNotRegex(body, r'(?:href|src)=\"http://')

        status, js_headers, javascript = self.request('/static/catalogo_publico.js')
        self.assertEqual(200, status)
        self.assertIn('application/javascript', js_headers['Content-Type'])
        self.assertIn('sessionStorage', javascript)
        self.assertIn('Subtotal conhecido', javascript)
        self.assertIn('Os itens sob orçamento não estão incluídos', javascript)
        self.assertIn('sessionStorage.setItem', javascript)
        self.assertNotRegex(javascript, r'(?:local|session)Storage\.setItem\([^)]*(?:telefone|endereco|nome)')
        self.assertIn('initCepLookup', javascript)

    def test_client_context_gets_public_catalogue_but_keeps_dashboard_and_request(self):
        status, _headers, body = self.request('/servicos', token=self.client_token)
        self.assertEqual(200, status)
        self.assertIn('Catálogo AUTOSEG', body)
        self.assertIn('Troca de interfone', body)
        self.assertIn('class="app-side"', body)
        self.assertIn('Client Private Name', body)
        self.assertIn('<nav class="pub-nav"', body)
        self.assertIn('class="pub-nav-search"', body)

        status, _headers, body = self.request('/', token=self.client_token)
        self.assertEqual(200, status)
        self.assertNotIn('Catálogo AUTOSEG', body)
        self.assertIn('Client Private Name', body)

        image_status, image_headers, _image_body = self.request(
            '/catalogo-publico/interfones.png', token=self.client_token)
        self.assertEqual(200, image_status)
        self.assertEqual('image/png', image_headers['Content-Type'])

        status, _headers, body = self.request('/solicitar', token=self.client_token)
        self.assertNotEqual(404, status)
        self.assertNotIn('Catálogo AUTOSEG', body)

    def test_authenticated_storefront_route_shows_sidebar_and_loja_item(self):
        for token in (self.provider_token, self.client_token):
            status, _headers, body = self.request('/loja', token=token)
            self.assertEqual(200, status)
            self.assertIn('class="app-side"', body)
            self.assertIn('Abra seu chamado.', body)
            self.assertIn('<span>Loja</span>', body)
            self.assertIn('<nav class="pub-nav"', body)
            self.assertIn('class="pub-nav-search"', body)
            self.assertIn('class="pub-mobile-tabs"', body)
            nav = body.split('<nav class="side-nav"', 1)[1].split('</nav>', 1)[0]
            self.assertIn('href="/loja"', nav)
            if token == self.provider_token:
                self.assertLess(nav.index('href="/loja"'), nav.index('href="/"'))
            else:
                self.assertIn('href="/painel"', nav)
                self.assertIn('<span>Painel</span>', nav)
                self.assertLess(nav.index('href="/loja"'), nav.index('href="/painel"'))

        status, _headers, body = self.request('/loja', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('href="/servicos"', body)
        for token in (self.provider_token, self.client_token):
            image_status, _image_headers, _image_body = self.request(
                '/catalogo-publico/interfones.png', token=token)
            self.assertEqual(200, image_status)

        status, _headers, root_body = self.request('/', token=self.client_token)
        self.assertEqual(200, status)
        self.assertIn('<nav class="pub-nav"', root_body)
        self.assertIn('Abra seu chamado.', root_body)
        self.assertNotIn('Painel do cliente', root_body)
        status, _headers, body = self.request('/loja', token=self.client_token)
        self.assertEqual(200, status)
        self.assertIn('href="/os"', body)
        side = body.split('<nav class="side-nav"', 1)[1].split('</nav>', 1)[0]
        self.assertIn('href="/painel"', side)
        self.assertIn('>Painel<', side)

        status, _headers, body = self.request('/loja')
        self.assertEqual(200, status)
        self.assertIn('<nav class="pub-nav"', body)

    def test_client_dashboard_matches_provider_home_without_finance_or_public_link(self):
        status, _headers, body = self.request('/painel', token=self.client_token)
        self.assertEqual(200, status)
        for text in ('OS abertas', 'OS iniciadas', 'OS pendentes', 'OS concluídas',
                     'Ordens recentes', 'Atalhos', 'Minhas ordens de serviço',
                     '+ Solicitar serviço', 'Meus chamados'):
            self.assertIn(text, body)
        self.assertNotIn('Financeiro', body)
        self.assertNotIn('href="/financeiro"', body)
        self.assertNotIn('Link público', body)
        self.assertIn('class="stat-grid"', body)
        self.assertIn('class="home-grid"', body)

        status, _headers, provider_body = self.request('/', token=self.provider_token)
        self.assertEqual(200, status)
        for text in ('OS abertas', 'Ordens recentes', 'Atalhos', 'Financeiro',
                     '+ Nova OS'):
            self.assertIn(text, provider_body)
        self.assertNotIn('Link público', provider_body)
        self.assertNotIn('barra_links', provider_body)

        status, headers, _body = self.request('/cliente/painel', token=self.client_token)
        self.assertEqual(200, status)
        self.assertIn('class="stat-grid"', _body)

    def test_provider_storefront_request_warns_but_allows_customer_request(self):
        # Storefront pages carry the warning dialog only for provider sessions.
        status, _headers, body = self.request('/loja', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('data-provider-session="1"', body)
        self.assertIn('data-provider-request-dialog', body)
        self.assertIn('Você está conectado como prestador de serviço', body)
        self.assertIn('Ordens de serviço → Nova OS', body)
        self.assertIn('Sim, abrir chamado como cliente', body)
        status, _headers, body = self.request('/loja', token=self.client_token)
        self.assertEqual(200, status)
        self.assertNotIn('data-provider-session="1"', body)
        self.assertNotIn('data-provider-request-dialog', body)

        # Direct access shows the interstitial warning and preserves the item.
        status, _headers, body = self.request(
            f'/pedido/novo?item={self.fixed_id}', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('Você está conectado como prestador de serviço', body)
        self.assertNotIn('data-public-request-form', body)
        self.assertIn('Abrir OS para um cliente', body)
        self.assertIn('provider_confirmed=1', body)
        self.assertIn(f'item={self.fixed_id}', body)

        # Confirmation renders the normal request form with a clear notice.
        status, _headers, body = self.request(
            f'/pedido/novo?item={self.fixed_id}&provider_confirmed=1',
            token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('data-public-request-form', body)
        self.assertIn('name="provider_confirmed" value="1"', body)
        self.assertIn('Você está abrindo este chamado como cliente', body)
        self.assertIn(f'value="{self.fixed_id}"', body)

        # A POST without the provider confirmation is bounced to the warning.
        payload = {
            'request_key': 'H' * 43,
            'descricao': 'Portão com defeito na casa do prestador.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_method': 'PIX',
            'nome': 'Prestador Cliente',
            'telefone': '51912345678',
            **ADDRESS,
        }
        status, _headers, body = self.request(
            '/pedido/novo', token=self.provider_token, method='POST', data=payload)
        self.assertEqual(200, status)
        self.assertIn('Você está conectado como prestador de serviço', body)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_service_requests').fetchone()[0], 0)

        # Confirmed provider request works exactly like a customer request and
        # the created semi account can track it alongside the provider session.
        opener, cookies = self._opener()
        from http.cookiejar import Cookie
        host = urllib.parse.urlsplit(self.base).hostname
        cookies.set_cookie(Cookie(
            version=0, name='autosseg_unified', value=self.provider_token,
            port=None, port_specified=False, domain=host,
            domain_specified=False, domain_initial_dot=False, path='/',
            path_specified=True, secure=False, expires=None, discard=False,
            comment=None, comment_url=None, rest={'HttpOnly': None},
            rfc2109=False))
        confirmed = dict(payload, provider_confirmed='1')
        status, _url, body = self._post(opener, '/pedido/novo', confirmed)
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        number = re.search(r'OS-[0-9A-Za-z-]+', body).group(0)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            request_row = connection.execute(
                'SELECT contact_name, contact_phone FROM public_service_requests'
            ).fetchone()
            self.assertEqual(request_row['contact_name'], 'Prestador Cliente')
            self.assertEqual(request_row['contact_phone'], '51912345678')
            semi = connection.execute(
                'SELECT status, client_id FROM public_accounts WHERE phone_normalized=?',
                ('51912345678',)).fetchone()
            self.assertEqual(semi['status'], 'semi')
        with opener.open(self.base + '/acompanhar', timeout=20) as response:
            tracking = response.read().decode('utf-8', 'replace')
        self.assertIn(number, tracking)
        self.assertIn('Aberta', tracking)
        with opener.open(self.base + '/loja', timeout=20) as response:
            home = response.read().decode('utf-8', 'replace')
        self.assertIn('data-provider-session="1"', home)
        self.assertIn('Acompanhar chamado', home)
        self.assertIn('<span>Prestador</span>', home)

    def test_request_total_adds_configured_visit_fee_dynamically(self):
        from officina.core import composicao
        with tempfile.TemporaryDirectory(prefix='autoseg_visita_') as base:
            with patch.dict(os.environ, {'AUTOSEG_BASE': base}):
                config = composicao.carregar()
                visita = next(item for item in config['componentes'] if item['id'] == 'visita')
                visita['valor'] = 27500
                composicao.salvar(config)
                service_slug = self._service_detail_href(self.fixed_id).rsplit('/', 1)[-1]
                status, _headers, body = self.request(f'/pedido/novo?item={service_slug}')
                self.assertEqual(200, status)
                card = body.split(f'data-selected-id="{self.fixed_id}"', 1)[1].split('</article>', 1)[0]
                self.assertIn('data-request-visit-fee="27500"', card)
                self.assertIn('R$ 275,00 taxa mínima de visita', card)
                self.assertIn('data-request-total>R$ 1.274,99', card)
                self.assertNotIn('data-request-total>R$ 1.249,99', card)
                self.assertIn('data-request-price', card)
                # Fee is read from runtime config, not hardcoded in the page.
                visita['valor'] = 30000
                composicao.salvar(config)
                status, _headers, body = self.request(f'/pedido/novo?item={service_slug}')
                self.assertEqual(200, status)
                card = body.split(f'data-selected-id="{self.fixed_id}"', 1)[1].split('</article>', 1)[0]
                self.assertIn('data-request-visit-fee="30000"', card)
                self.assertIn('data-request-total>R$ 1.299,99', card)

    def test_request_skips_visit_fee_when_service_price_includes_it(self):
        with ext.db(self.database) as connection:
            connection.execute(
                'UPDATE catalogo_servicos SET public_visit_fee_included=1 WHERE id=?',
                (self.fixed_id,))
        service_slug = self._service_detail_href(self.fixed_id).rsplit('/', 1)[-1]
        status, _headers, detail = self.request(f'/servicos/{service_slug}')
        self.assertEqual(200, status)
        self.assertIn('Visita técnica inclusa no valor', detail)
        status, _headers, body = self.request(f'/pedido/novo?item={service_slug}')
        self.assertEqual(200, status)
        card = body.split(f'data-selected-id="{self.fixed_id}"', 1)[1].split('</article>', 1)[0]
        self.assertIn('data-request-visit-fee="0"', card)
        self.assertIn('Visita técnica inclusa no valor', card)
        self.assertIn('data-request-total>R$ 999,99', card)
        self.assertNotIn('taxa mínima de visita', card)

    def test_option_image_renders_and_is_served(self):
        with ext.db(self.database) as connection:
            option = connection.execute(
                '''SELECT o.id FROM service_options o
                     JOIN service_option_groups g ON g.id=o.group_id
                    WHERE g.service_id=? AND o.key='reforcado' ''',
                (self.fixed_id,)).fetchone()
            connection.execute(
                '''INSERT INTO service_option_media(option_id,image,updated_at)
                   VALUES(?, 'opcoes/central-cerca-intelbras.webp', '2026-12-17')''',
                (int(option['id']),))
        service_slug = self._service_detail_href(self.fixed_id).rsplit('/', 1)[-1]
        status, headers, detail = self.request(f'/servicos/{service_slug}')
        self.assertEqual(200, status)
        self.assertIn('/catalogo-publico/opcoes/central-cerca-intelbras.webp', detail)
        self.assertIn('data-option-image="/catalogo-publico/opcoes/central-cerca-intelbras.webp"', detail)
        self.assertIn('pub-option-thumb', detail)
        status, headers, content = self.request('/catalogo-publico/opcoes/central-cerca-intelbras.webp')
        self.assertEqual(200, status)
        self.assertEqual(headers.get('Content-Type'), 'image/webp')
        self.assertTrue(content.startswith('RIFF'))

    def test_condo_checkbox_has_no_extra_fields_for_anonymous_or_client(self):
        for token, path in ((None, f'/pedido/novo?item={self.fixed_id}'),
                            (self.client_token, '/pedido/novo')):
            status, _headers, body = self.request(path, token=token)
            self.assertEqual(200, status)
            self.assertIn('name="is_condominium"', body)
            self.assertIn('Este endereço é um condomínio ou empresa', body)
            self.assertIn('data-condo-toggle', body)
            self.assertNotIn('data-condo-fields', body)
            for field in ('condo_type', 'condo_name', 'condo_cnpj', 'condo_email',
                          'condo_contact_name', 'condo_contact_phone'):
                self.assertNotIn(f'name="{field}"', body)
        opener, _cookies = self._opener()
        payload = {
            'request_key': 'X' * 43,
            'descricao': 'Portão do condomínio com defeito.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_method': 'PIX',
            'nome': 'Morador Condomínio',
            'telefone': '51911113333',
            'is_condominium': '1',
            **ADDRESS,
        }
        status, _url, body = self._post(opener, '/pedido/novo', payload)
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            location = connection.execute('SELECT * FROM service_locations').fetchone()
        self.assertEqual(location['is_condominium'], 1)
        self.assertEqual(location['location_type'], 'Condomínio')
        self.assertEqual(location['condominium_name'], '')

    def test_condominium_address_checkbox_dedup_and_provider_category(self):
        condo_address = {**ADDRESS, 'numero': '250', 'complemento': ''}
        opener, _cookies = self._opener()
        payload = {
            'request_key': 'J' * 43,
            'descricao': 'Portão do condomínio com defeito.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_method': 'Proprietário ou imobiliária',
            'nome': 'Morador Um',
            'telefone': '51911110000',
            'is_condominium': '1',
            'condo_type': 'Condomínio',
            'condo_name': 'Condomínio Bosque Teste',
            'condo_cnpj': '11222333000181',
            'condo_email': 'administradora@example.test',
            'condo_contact_name': 'Síndico Teste',
            'condo_contact_phone': '51988887777',
            **condo_address,
        }
        status, _url, body = self._post(opener, '/pedido/novo', payload)
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            location = connection.execute('SELECT * FROM service_locations').fetchone()
            location_id = int(location['id'])
            self.assertEqual(location['is_condominium'], 1)
            self.assertEqual(location['condominium_name'], 'Condomínio Bosque Teste')
            self.assertEqual(location['cnpj'], '11222333000181')
            self.assertEqual(location['billing_email'], 'administradora@example.test')
            condo_id = int(location['customer_id'])
            condo = connection.execute('SELECT * FROM clientes WHERE id=?', (condo_id,)).fetchone()
            self.assertEqual(condo['tipo_pessoa'], 'Jurídica')
            self.assertEqual(condo['nome'], 'Condomínio Bosque Teste')
            self.assertEqual(condo['documento'], '11222333000181')
            self.assertEqual(condo['administradora_email'], 'administradora@example.test')
            self.assertEqual(condo['sindico_nome'], 'Síndico Teste')
            org = connection.execute('SELECT * FROM v9_organizacoes WHERE id=?',
                                     (location['organization_id'],)).fetchone()
            self.assertEqual(int(org['cliente_id']), condo_id)
            self.assertEqual(org['tipo'], 'Condomínio')
            link_row = connection.execute(
                'SELECT l.client_id AS requester_id, l.os_id, os.cliente_id AS customer_id '
                'FROM public_service_request_links l '
                'JOIN ordens_servico os ON os.id=l.os_id').fetchone()
            first_requester = int(link_row['requester_id'])
            self.assertNotEqual(first_requester, condo_id)
            self.assertEqual(int(link_row['customer_id']), condo_id)
            request_loc = connection.execute(
                'SELECT location_id FROM service_location_requests').fetchone()
            self.assertEqual(int(request_loc['location_id']), int(location['id']))
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM service_location_links').fetchone()[0], 1)

        # A second resident typing the same address automatically reuses the condo.
        second, _cookies2 = self._opener()
        second_payload = dict(payload, request_key='K' * 43,
                              nome='Moradora Dois', telefone='51911112222')
        for key in ('condo_cnpj', 'condo_name', 'condo_email',
                    'condo_contact_name', 'condo_contact_phone'):
            second_payload.pop(key)
        status, _url, body = self._post(second, '/pedido/novo', second_payload)
        self.assertEqual(200, status)
        self.assertIn('já estava cadastrado', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM service_locations').fetchone()[0], 1)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM clientes WHERE tipo_pessoa='Jurídica'").fetchone()[0], 1)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM v9_organizacoes').fetchone()[0], 1)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM service_location_links').fetchone()[0], 2)
            rows = connection.execute(
                'SELECT l.client_id AS requester_id, os.cliente_id AS customer_id '
                'FROM public_service_request_links l '
                'JOIN ordens_servico os ON os.id=l.os_id ORDER BY l.request_id').fetchall()
            self.assertNotEqual(int(rows[0]['requester_id']), int(rows[1]['requester_id']))
            self.assertEqual(len({int(row['requester_id']) for row in rows}), 2)
            self.assertEqual({int(row['customer_id']) for row in rows}, {condo_id})

        # Provider /clientes remains one page with category filtering/badges.
        status, _headers, body = self.request('/clientes?tipo=condominio',
                                              token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('Condomínio Bosque Teste', body)
        self.assertIn('Condomínios', body)
        self.assertNotIn('Morador Um', body)
        status, _headers, body = self.request('/clientes?tipo=pessoa',
                                              token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('Morador Um', body)
        self.assertNotIn('Condomínio Bosque Teste', body)
        status, _headers, body = self.request(f'/clientes/{condo_id}',
                                              token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('Endereços e condomínios', body)
        self.assertIn('Condomínio Bosque Teste', body)
        csrf_provider = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
        status, _headers, body = self.request(
            f'/clientes/{condo_id}/enderecos/{location_id}',
            token=self.provider_token, method='POST', data={
                'csrf': csrf_provider,
                'cep': '90010-000', 'endereco': 'Rua Teste', 'numero': '250',
                'complemento': '', 'bairro': 'Centro',
                'cidade': 'Porto Alegre', 'uf': 'RS',
                'is_condominium': '1', 'condo_type': 'Condomínio',
                'condo_name': 'Condomínio Bosque Editado',
                'condo_cnpj': '11222333000181',
                'condo_email': 'novo@example.test',
                'condo_contact_name': 'Novo Síndico',
                'condo_contact_phone': '51977776666',
            })
        self.assertEqual(200, status)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            updated = connection.execute(
                'SELECT * FROM service_locations WHERE id=?', (location_id,)).fetchone()
            self.assertEqual(updated['condominium_name'], 'Condomínio Bosque Editado')
            self.assertEqual(updated['billing_email'], 'novo@example.test')
            self.assertEqual(updated['contact_name'], 'Novo Síndico')
            condo = connection.execute('SELECT * FROM clientes WHERE id=?',
                                       (condo_id,)).fetchone()
            self.assertEqual(condo['nome'], 'Condomínio Bosque Editado')
            self.assertEqual(condo['sindico_nome'], 'Novo Síndico')

    def test_full_client_address_book_lives_on_minhas_os_and_tracks_condo_request(self):
        opener, _cookies = self._opener()
        status, _url, _body = self._post(opener, '/criar-conta', {
            'nome': 'Cliente Condomínio', 'telefone': '51977770000', **ADDRESS,
        })
        self.assertEqual(200, status)
        status, _url, body = self._post(opener, '/conta', {
            'cpf': '111.444.777-35', 'email': 'sindico@example.test',
            'senha': 'abcd', 'confirmar_senha': 'abcd', **ADDRESS,
        })
        self.assertEqual(200, status)
        self.assertIn('class="app-side"', body)
        with opener.open(self.base + '/os', timeout=20) as response:
            page = response.read().decode('utf-8', 'replace')
        self.assertEqual(200, response.status)
        self.assertIn('Meus endereços', page)
        self.assertIn('action="/os/enderecos"', page)
        self.assertIn('Este endereço é um condomínio ou empresa', page)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        condo_address = {**ADDRESS, 'numero': '350', 'complemento': ''}
        status, _url, body = self._post(opener, '/os/enderecos', {
            'csrf': csrf, 'label': 'Condomínio da Minha Rua',
            'is_condominium': '1', 'condo_type': 'Condomínio',
            'condo_name': 'Condomínio da Minha Rua',
            'condo_email': 'sindico@example.test', **condo_address,
        })
        self.assertEqual(200, status)
        self.assertIn('Condomínio da Minha Rua', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            account = connection.execute(
                'SELECT * FROM public_accounts WHERE phone_normalized=?',
                ('51977770000',)).fetchone()
            self.assertEqual(account['status'], 'full')
            pf_id = int(account['client_id'])
            location = connection.execute(
                'SELECT * FROM service_locations WHERE condominium_name=?',
                ('Condomínio da Minha Rua',)).fetchone()
            self.assertIsNotNone(location)
            condo_id = int(location['customer_id'])
            self.assertNotEqual(condo_id, pf_id)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM service_location_links WHERE location_id=? AND client_id=?',
                (location['id'], pf_id)).fetchone()[0], 1)
        with opener.open(self.base + '/pedido/novo', timeout=20) as response:
            request_page = response.read().decode('utf-8', 'replace')
        self.assertIn('Chamado para <strong>Cliente Condomínio</strong>', request_page)
        self.assertIn('data-saved-address-select', request_page)
        self.assertIn('Condomínio da Minha Rua', request_page)
        self.assertIn('data-saved-condo-name="Condomínio da Minha Rua"', request_page)
        status, _url, body = self._post(opener, '/pedido/novo', {
            'request_key': 'L' * 43,
            'descricao': 'Troca do interfone do condomínio.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_method': 'PIX',
            'saved_address': '0',
            **condo_address,
        })
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        number = re.search(r'OS-[0-9A-Za-z-]+', body).group(0)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            link_row = connection.execute(
                'SELECT l.client_id AS requester_id, l.os_id, os.cliente_id AS customer_id, '
                'os.numero_os FROM public_service_request_links l '
                'JOIN ordens_servico os ON os.id=l.os_id ORDER BY os.id DESC LIMIT 1').fetchone()
            self.assertEqual(int(link_row['requester_id']), pf_id)
            self.assertEqual(int(link_row['customer_id']), condo_id)
            self.assertEqual(link_row['numero_os'], number)
        with opener.open(self.base + '/os', timeout=20) as response:
            my_os = response.read().decode('utf-8', 'replace')
        self.assertIn(number, my_os)
        # A different regular client cannot see the condominium request.
        from flavors.autoseg.scripts.CRIAR_CADASTROS_FICTICIOS_DEV import cpf_ficticio
        other, _other_cookies = self._opener()
        status, _url, _body = self._post(other, '/criar-conta', {
            'nome': 'Outro Cliente', 'telefone': '51977771111', **ADDRESS,
        })
        self.assertEqual(200, status)
        status, _url, _body = self._post(other, '/conta', {
            'cpf': cpf_ficticio('987654399'), 'email': 'outro@example.test',
            'senha': 'abcd', 'confirmar_senha': 'abcd', **ADDRESS,
        })
        self.assertEqual(200, status)
        with other.open(self.base + '/os', timeout=20) as response:
            other_os = response.read().decode('utf-8', 'replace')
        self.assertNotIn(number, other_os)
        with self.assertRaises(urllib.error.HTTPError) as denied:
            other.open(self.base + '/acompanhar?os=' + urllib.parse.quote(number),
                       timeout=20)
        self.assertEqual(404, denied.exception.code)

    def test_provider_catalogue_management_precedence_and_cart_denial(self):
        status, _headers, body = self.request('/servicos', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('Serviços e valores', body)
        self.assertNotIn('Catálogo AUTOSEG', body)

        status, _headers, body = self.request(
            f'/servicos/{self.fixed_id}/editar', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('form-servico', body)

        status, _headers, _body = self.request('/carrinho', token=self.provider_token)
        self.assertEqual(404, status)

    def test_public_nav_has_icons_theme_first_and_create_account(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        nav = body.split('<nav class="pub-nav"', 1)[1].split('</nav>', 1)[0]
        for label in ('Serviços', 'Carrinho', 'Entrar', 'Criar conta'):
            self.assertIn(label, nav)
        self.assertIn('href="/criar-conta"', nav)
        self.assertIn('class="pub-nav-search"', nav)
        self.assertIn('action="/servicos"', nav)
        self.assertIn('name="q"', nav)
        self.assertLess(nav.index('class="pub-brand"'), nav.index('class="pub-nav-search"'))
        self.assertLess(nav.index('class="pub-nav-search"'), nav.index('data-public-theme'))
        self.assertGreaterEqual(nav.count('class="pub-nav-icon"'), 5)
        self.assertLess(nav.index('data-public-theme'), nav.index('href="/servicos"'))
        status, _headers, body = self.request('/criar-conta')
        self.assertEqual(200, status)
        self.assertIn('Criar conta', body)
        self.assertIn('action="/criar-conta"', body)
        self.assertIn('pub-auth-card', body)
        form = body.split('action="/criar-conta"', 1)[1].split('</form>', 1)[0]
        self.assertIn('name="nome"', form)
        self.assertIn('name="telefone"', form)
        self.assertNotIn('name="cep"', form)
        self.assertNotIn('name="endereco"', form)
        self.assertNotIn('name="uf"', form)
        mobile = body.split('<nav class="pub-mobile-tabs"', 1)[1].split('</nav>', 1)[0]
        self.assertIn('href="/conta"', mobile)
        self.assertNotIn('href="/login"', mobile)
        status, _headers, chooser = self.request('/conta')
        self.assertEqual(200, status)
        self.assertIn('pub-auth-card', chooser)
        self.assertIn('href="/login"', chooser)
        self.assertIn('href="/criar-conta"', chooser)
        self.assertNotIn('action="/login"', chooser)
        status, _headers, login_body = self.request('/login')
        self.assertEqual(200, status)
        self.assertIn('pub-auth-card', login_body)
        self.assertIn('action="/login"', login_body)
        self.assertIn('href="/criar-conta"', login_body)
        self.assertNotIn('class="login-shell"', login_body)
        self.assertIn('class="pub-auth-card"', login_body)
        self.assertIn('initGeolocationAssist', self.request('/static/catalogo_publico.js')[2])
        loc_status, _loc_headers, loc_body = self.request('/api/localizacao/reverse?lat=abc&lon=1')
        self.assertEqual(400, loc_status)
        self.assertIn('Localiza', loc_body)

    def test_home_primary_cta_opens_request_and_secondary_is_whatsapp(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        self.assertIn('href="/pedido/novo"', body)
        self.assertIn('Abrir chamado', body)
        self.assertIn(
            'https://wa.me/5551992692007?text=ola%20gostaria%20de%20saber%20sobre%20os%20servi%C3%A7os%20disponiveis',
            body)
        self.assertIn('target="_blank"', body)
        self.assertIn('rel="noopener noreferrer"', body)
        self.assertIn('class="pub-whatsapp-icon"', body)
        self.assertIn('O Software AUTOSEG é gratuito e open source.', body)
        self.assertLess(body.index('href="/pedido/novo"'), body.index('https://wa.me/'))

    def test_public_request_creates_provisional_client_open_os_and_link(self):
        status, _headers, body = self.request('/pedido/novo')
        self.assertEqual(200, status)
        self.assertIn('data-public-request-form', body)
        self.assertIn('name="request_key"', body)
        request_html = body.split('class="pub-request request-flow"', 1)[1]
        description_block = request_html.split('Descreva o que você precisa', 1)[1].split('</section>', 1)[0]
        self.assertIn('name="urgencia"', description_block)
        self.assertIn('data-urgency-slot="selected"></div>', request_html)
        self.assertIn('Olhe, o que você precisa?', body)
        self.assertIn('name="payment_method"', body)
        self.assertIn('class="request-selected-remove"', body)
        self.assertNotIn('<span>Remover</span>', body)
        self.assertIn('data-remove-selected="', body)
        request_js = self.request('/static/catalogo_publico.js')[2]
        self.assertIn('data-remove-selected', request_js)
        self.assertIn('autoseg.public.request.draft.v1', request_js)
        self.assertIn('initRequestDraft', request_js)
        self.assertIn('initServiceSuggestionFilter', request_js)
        self.assertIn('syncUrl', request_js)
        self.assertIn('history.replaceState', request_js)
        self.assertIn('}, 2000);', request_js)
        self.assertIn('candidate.startsWith(token)', request_js)
        self.assertIn('fuzzyTokenSimilarity', request_js)
        self.assertIn('bestTokenSimilarity', request_js)
        self.assertIn('data-suggestion-list', body)
        self.assertIn('data-pick-hint', body)
        self.assertIn('Ao escrever, procure abaixo por serviços existentes.', body)
        self.assertNotIn('Texto livre. Não envie CPF, senha ou dados de cartão.', body)
        self.assertIn('Proprietário ou imobiliária', body)
        request_page = body.split('class="pub-request request-flow"', 1)[1]
        self.assertLess(request_page.index('Cadastrar endereço'),
                        request_page.index('pub-service-pick'))
        self.assertIn('Você não precisa pagar agora', body)
        self.assertNotIn('Pagar agora', body)
        self.assertNotIn('Pagar depois', body)
        self.assertIn('initPaymentHint', self.request('/static/catalogo_publico.js')[2])
        self.assertIn('pub-service-pick', body)
        form = body.split('data-public-request-form', 1)[1].split('</form>', 1)[0]
        self.assertIn('data-request-step="1"', form)
        self.assertIn('data-request-step="2" hidden', form)
        self.assertIn('data-request-next', form)
        self.assertIn('data-request-back', form)
        self.assertIn('initRequestSteps', self.request('/static/catalogo_publico.js')[2])
        step1 = form.split('data-request-step="2"', 1)[0]
        step2 = form.split('data-request-step="2"', 1)[1]
        self.assertNotIn('Seus dados', step1)
        self.assertIn('Seus dados', step2)
        self.assertIn('data-use-location', step2)
        self.assertIn('data-address-fields', step2)
        self.assertIn('pub-identity-fields', step2)
        self.assertIn('pub-address-grid', step2)
        self.assertIn('Complemento <span class="pub-field-optional">(opcional)</span>', step2)
        identity = step2.split('pub-identity-fields', 1)[1].split('pub-address-grid', 1)[0]
        self.assertLess(identity.index('name="nome"'), identity.index('name="telefone"'))
        address = step2.split('pub-address-grid', 1)[1].split('data-location-status', 1)[0]
        self.assertLess(address.index('name="cep"'), address.index('name="endereco"'))
        self.assertLess(address.index('name="bairro"'), address.index('name="cidade"'))
        self.assertLess(step2.index('name="cidade"'), step2.index('data-use-location'))
        self.assertLess(step2.index('data-use-location'), step2.index('data-request-back'))
        self.assertLess(step2.index('data-request-back'),
                        step2.index('Enviar chamado'))
        self.assertNotIn('name="uf"', form)

        data = {
            'request_key': 'A' * 43,
            'descricao': 'Meu portão não abre e o controle não responde.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Alta',
            'payment_timing': 'depois',
            'payment_method': 'Proprietário ou imobiliária',
            'nome': 'Cliente Teste',
            'telefone': '(51) 99999-9999',
            **ADDRESS,
        }
        status, headers, body = self.request('/pedido/novo', method='POST', data=data)
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        self.assertRegex(body, r'OS-[0-9A-Za-z-]+')
        self.assertNotIn('AS-', body)
        self.assertIn('Situação:', body)
        self.assertIn('Aberta', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_service_requests').fetchone()[0], 1)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_service_request_items').fetchone()[0], 1)
            request_row = connection.execute(
                'SELECT contact_phone, has_quote_item FROM public_service_requests'
            ).fetchone()
            self.assertEqual(request_row['contact_phone'], '51999999999')
            self.assertEqual(request_row['has_quote_item'], 0)
            client_row = connection.execute(
                'SELECT id, dados_incompletos, telefone FROM clientes').fetchone()
            self.assertEqual(client_row['dados_incompletos'], 1)
            self.assertEqual(client_row['telefone'], '51999999999')
            os_row = connection.execute(
                'SELECT id, numero_os, status, origem, urgencia, cliente_id FROM ordens_servico'
            ).fetchone()
            self.assertEqual(os_row['status'], 'Aberta')
            self.assertEqual(os_row['origem'], 'Site')
            self.assertEqual(os_row['urgencia'], 'Alta')
            self.assertEqual(os_row['cliente_id'], client_row['id'])
            link = connection.execute(
                'SELECT client_id, os_id FROM public_service_request_links').fetchone()
            self.assertEqual((link['client_id'], link['os_id']),
                             (client_row['id'], os_row['id']))

        # Same request key is idempotent; the cookie keeps this request visible.
        cookies = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))
        request = urllib.request.Request(
            self.base + '/pedido/novo',
            urllib.parse.urlencode(data).encode(),
            {'Content-Type': 'application/x-www-form-urlencoded'}, method='POST')
        with opener.open(request, timeout=20) as response:
            body = response.read().decode('utf-8', 'replace')
            self.assertEqual(200, response.status)
        status, _headers, status_body = self.request('/acompanhar')
        # New anonymous client without the cookie sees no request.
        self.assertEqual(200, status)
        self.assertIn('Nenhum chamado neste navegador.', status_body)
        with opener.open(self.base + '/acompanhar', timeout=20) as response:
            status_body = response.read().decode('utf-8', 'replace')
        self.assertRegex(status_body, r'OS-[0-9A-Za-z-]+')
        self.assertNotIn('AS-', status_body)
        self.assertIn('Aberta', status_body)
        # Same phone with a new request reuses the provisional client and opens a new OS.
        data['request_key'] = 'B' * 43
        status, _headers, body = self.request('/pedido/novo', method='POST', data=data)
        self.assertEqual(200, status)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_service_requests').fetchone()[0], 2)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM clientes').fetchone()[0], 1)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM ordens_servico').fetchone()[0], 2)

    def test_public_request_validation_and_acompanhar_current_request(self):
        bad = {
            'request_key': 'C' * 43,
            'descricao': '',
            'nome': 'Cliente Teste',
            'telefone': '51999999999',
            **ADDRESS,
        }
        status, _headers, body = self.request('/pedido/novo', method='POST', data=bad)
        self.assertEqual(400, status)
        self.assertIn('Descreva o que você precisa.', body)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_service_requests').fetchone()[0], 0)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM ordens_servico').fetchone()[0], 0)

        status, _headers, body = self.request('/acompanhar')
        self.assertEqual(200, status)
        self.assertIn('Nenhum chamado neste navegador.', body)

        data = {
            'request_key': 'D' * 43,
            'descricao': 'Cerca elétrica com estouro de tensão.',
            'item[]': str(self.quote_id),
            'payment_timing': 'depois',
            'payment_method': 'Proprietário ou imobiliária',
            'nome': 'Cliente Acompanhar',
            'telefone': '51988887777',
            **ADDRESS,
        }
        opener, _cookies = self._opener()
        status, _url, body = self._post(opener, '/pedido/novo', data)
        self.assertEqual(200, status)
        protocol = re.search(r'OS-[0-9A-Za-z-]+', body).group(0)
        # Unsigned OS cookie / public OS number is never an authorization token.
        forged = urllib.request.Request(
            self.base + f'/acompanhar?os={protocol}',
            headers={'Cookie': f'autoseg_public_os={protocol}'})
        try:
            urllib.request.urlopen(forged, timeout=20)
            self.fail('forged OS cookie must not read tracking details')
        except urllib.error.HTTPError as error:
            self.assertEqual(404, error.code)
            forged_body = error.read().decode('utf-8', 'replace')
        self.assertIn('Chamado não encontrado.', forged_body)
        self.assertNotIn('Cerca elétrica com estouro de tensão.', forged_body)
        receipt_forged = urllib.request.Request(
            self.base + f'/pedido/recebido?os={protocol}',
            headers={'Cookie': f'autoseg_public_os={protocol}'})
        with urllib.request.urlopen(receipt_forged, timeout=20) as response:
            set_cookies = response.headers.get_all('Set-Cookie') or []
        self.assertFalse(any('autoseg_public_account=' in value for value in set_cookies))
        with opener.open(self.base + f'/acompanhar?os={protocol}', timeout=20) as response:
            body = response.read().decode('utf-8', 'replace')
        self.assertIn(protocol, body)
        self.assertIn('Aberta', body)
        self.assertRegex(body, r'OS-[0-9A-Za-z-]+')
        self.assertNotIn('Cliente Acompanhar', body)
        self.assertIn('Cerca elétrica com estouro de tensão.', body)
        self.assertIn('Urgência:', body)
        self.assertIn('Sob orçamento', body)
        self.assertIn('Pagamento:', body)
        self.assertIn('Proprietário ou imobiliária', body)
        self.assertIn('Acompanhar no WhatsApp', body)
        self.assertNotIn('>Loja<', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            os_row = connection.execute(
                'SELECT id FROM ordens_servico WHERE numero_os=?', (protocol,)).fetchone()
            connection.execute(
                """INSERT INTO os_encerramentos
                   (os_id, situacao, motivo, relatorio, ator, prestador_id, encerrado_em)
                   VALUES (?, 'Pendente', '', 'Diagnóstico técnico: cabo rompido.', 'Prestador', 1, '2026-12-14')""",
                (os_row['id'],))
        with opener.open(self.base + f'/acompanhar?os={protocol}', timeout=20) as response:
            body = response.read().decode('utf-8', 'replace')
        self.assertIn('Atendimento', body)
        self.assertIn('Relatório técnico', body)
        self.assertIn('Diagnóstico técnico: cabo rompido.', body)
        status, _headers, body = self.request('/acompanhar?os=OS-999999')
        self.assertEqual(404, status)
        self.assertIn('Chamado não encontrado.', body)
        status, _headers, body = self.request('/acompanhar?protocol=AS-F1F18A374994986D')
        self.assertEqual(404, status)
        self.assertIn('Chamado não encontrado.', body)
        status, _headers, body = self.request('/pedido/recebido?protocol=AS-F1F18A374994986D')
        self.assertEqual(404, status)
        with sqlite3.connect(self.database) as connection:
            payment = connection.execute(
                'SELECT timing, method FROM public_service_request_payments').fetchone()
            self.assertEqual(payment, ('depois', 'Proprietário ou imobiliária'))

        pix_data = dict(data)
        pix_data['request_key'] = 'G' * 43
        pix_data['payment_method'] = 'PIX'
        status, _headers, body = self.request('/pedido/novo', method='POST', data=pix_data)
        self.assertEqual(200, status)
        with sqlite3.connect(self.database) as connection:
            methods = [row[0] for row in connection.execute(
                'SELECT method FROM public_service_request_payments ORDER BY request_id')]
            self.assertIn('PIX', methods)

    def _opener(self):
        cookies = http.cookiejar.CookieJar()
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies)), cookies

    def _post(self, opener, path, data):
        request = urllib.request.Request(
            self.base + path, urllib.parse.urlencode(data).encode(),
            {'Content-Type': 'application/x-www-form-urlencoded'}, method='POST')
        try:
            with opener.open(request, timeout=20) as response:
                return response.status, response.geturl(), response.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as error:
            return error.code, path, error.read().decode('utf-8', 'replace')

    def test_semi_account_creates_cookie_and_requests_without_sidebar(self):
        opener, _cookies = self._opener()
        status, _url, body = self._post(opener, '/criar-conta', {
            'nome': 'Cliente Semi', 'telefone': '(51) 98888-7777', **ADDRESS,
        })
        self.assertEqual(200, status)
        self.assertNotIn('<h1>Minha conta</h1>', body)
        self.assertIn('<h1>Cliente Semi</h1>', body)
        self.assertIn('Precisa de instalação ou manutenção?', body)
        self.assertIn('class="pub-footer-cta"', body)
        self.assertIn('Conta simplificada', body)
        self.assertIn('qualquer pessoa', body)
        self.assertIn('que informar seu telefone pode entrar e ver os chamados, endereços, fotos e documentos vinculados a esse número', body)
        self.assertNotIn('<h2>Endereço</h2>', body)
        account_page = body.split('class="pub-request account-page"', 1)[1]
        self.assertIn('class="account-bottom-actions"', account_page)
        self.assertLess(account_page.index('class="account-card"'),
                        account_page.index('account-bottom-actions'))
        self.assertIn('placeholder="000.000.000-00"', body)
        self.assertIn('Mínimo 4 caracteres.', body)
        self.assertIn('pub-link-button', body)
        self.assertNotIn('class="app-side"', body)
        self.assertNotIn('{"Minha conta"', body)
        self.assertIn('<span>Minha conta</span>', body)
        with opener.open(self.base + '/', timeout=20) as response:
            home = response.read().decode('utf-8', 'replace')
        home_nav = home.split('<nav class="pub-nav"', 1)[1].split('</nav>', 1)[0]
        self.assertIn('href="/conta"', home_nav)
        self.assertNotIn('href="/criar-conta"', home_nav)
        self.assertNotIn('href="/login"', home_nav)
        self.assertNotIn('Precisa de instalação ou manutenção?', home)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                'SELECT * FROM public_accounts WHERE phone_normalized=?',
                ('51988887777',)).fetchone()
            self.assertEqual(row['status'], 'semi')
            self.assertEqual(row['display_name'], 'Cliente Semi')
            client = connection.execute('SELECT * FROM clientes WHERE id=?',
                                        (row['client_id'],)).fetchone()
            self.assertEqual(client['dados_incompletos'], 1)
            self.assertIn(client['documento'], (None, ''))
            self.assertEqual(client['email'], '')
            self.assertEqual(client['endereco'], '')
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM accounts WHERE display_name='Cliente Semi'"
            ).fetchone()[0], 0)

        status, _url, body = self._post(opener, '/pedido/novo', {
            'request_key': 'E' * 43,
            'descricao': 'Preciso de troca de interfone.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_timing': 'depois',
            'payment_method': 'Proprietário ou imobiliária',
            'nome': 'Outro Nome',
            'telefone': '51900000000',
            **ADDRESS,
        })
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM clientes').fetchone()[0], 1)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM ordens_servico').fetchone()[0], 1)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_service_requests').fetchone()[0], 1)
            req = connection.execute(
                'SELECT street, number, neighborhood, city, state, postal_code '
                'FROM public_service_requests').fetchone()
            self.assertEqual((req['street'], req['number'], req['neighborhood'],
                              req['city'], req['state'], req['postal_code']),
                             ('Rua Teste', '100', 'Centro', 'Porto Alegre', 'RS', '90010000'))
            client = connection.execute('SELECT endereco FROM clientes').fetchone()
            self.assertEqual(client['endereco'], 'Rua Teste')

        status, _url, body = self._post(opener, '/acompanhar', {})
        # GET /acompanhar with the semi cookie shows its current request.
        with opener.open(self.base + '/acompanhar', timeout=20) as response:
            body = response.read().decode('utf-8', 'replace')
        self.assertRegex(body, r'OS-[0-9A-Za-z-]+')
        self.assertNotIn('AS-', body)
        self.assertIn('Aberta', body)
        self.assertNotIn('class="app-side"', body)

    def test_request_with_existing_semi_phone_resumes_its_account_cookie(self):
        first_opener, _cookies = self._opener()
        status, _url, _body = self._post(first_opener, '/criar-conta', {
            'nome': 'Cliente Existente', 'telefone': '51966665555', **ADDRESS,
        })
        self.assertEqual(200, status)
        second_opener, _cookies2 = self._opener()
        status, _url, body = self._post(second_opener, '/pedido/novo', {
            'request_key': 'F' * 43,
            'descricao': 'Portão não abre.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_method': 'PIX',
            'nome': 'Cliente Existente',
            'telefone': '51966665555',
            **ADDRESS,
        })
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        nav = body.split('<nav class="pub-nav"', 1)[1].split('</nav>', 1)[0]
        self.assertIn('href="/conta"', nav)
        self.assertIn('Minha conta', nav)
        self.assertNotIn('href="/login"', nav)
        self.assertNotIn('href="/criar-conta"', nav)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_accounts WHERE phone_normalized=?',
                ('51966665555',)).fetchone()[0], 1)

    def test_create_account_with_existing_semi_phone_resumes_account(self):
        first_opener, _cookies = self._opener()
        status, _url, _body = self._post(first_opener, '/criar-conta', {
            'nome': 'Cliente Recorrente', 'telefone': '51944443333', **ADDRESS,
        })
        self.assertEqual(200, status)
        second_opener, _cookies2 = self._opener()
        status, _url, body = self._post(second_opener, '/criar-conta', {
            'nome': 'Cliente Recorrente', 'telefone': '51944443333', **ADDRESS,
        })
        self.assertEqual(200, status)
        self.assertIn('<h1>Cliente Recorrente</h1>', body)
        self.assertIn('Conta simplificada', body)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_accounts WHERE phone_normalized=?',
                ('51944443333',)).fetchone()[0], 1)

    def test_semi_with_open_request_sees_tracking_cta_and_can_open_another(self):
        opener, _cookies = self._opener()
        status, _url, _body = self._post(opener, '/criar-conta', {
            'nome': 'Cliente Multi', 'telefone': '51955554444', **ADDRESS,
        })
        self.assertEqual(200, status)
        payload = {
            'request_key': 'G' * 43,
            'descricao': 'Portão não abre.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_method': 'PIX',
            **ADDRESS,
        }
        status, _url, body = self._post(opener, '/pedido/novo', payload)
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        with opener.open(self.base + '/', timeout=20) as response:
            home = response.read().decode('utf-8', 'replace')
        self.assertIn('Acompanhar chamado', home)
        self.assertIn('Você já tem um chamado aberto', home)
        self.assertIn('Abrir mais um chamado', home)
        self.assertIn('Status da OS-', home)
        self.assertIn('data-os-statuses=', home)
        self.assertIn('quero%20acompanhar%20a%20minha%20OS', home)
        self.assertIn('initHeroOsStatus', self.request('/static/catalogo_publico.js')[2])
        self.assertLess(home.index('href="/acompanhar"'), home.index('href="/pedido/novo"'))
        self.assertLess(home.index('href="/pedido/novo"'), home.index('https://wa.me/'))
        payload['request_key'] = 'H' * 43
        payload['descricao'] = 'Interfone sem áudio.'
        status, _url, body = self._post(opener, '/pedido/novo', payload)
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_service_requests').fetchone()[0], 2)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM ordens_servico').fetchone()[0], 2)
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_accounts WHERE phone_normalized=?',
                ('51955554444',)).fetchone()[0], 1)
            numbers = [row[0] for row in connection.execute(
                'SELECT numero_os FROM ordens_servico ORDER BY id')]
        with opener.open(self.base + '/', timeout=20) as response:
            home_multi = response.read().decode('utf-8', 'replace')
        self.assertIn('quero%20acompanhar%20as%20OSs%20de%20Cliente%20Multi', home_multi)
        with opener.open(self.base + '/pedido/novo', timeout=20) as response:
            request_page = response.read().decode('utf-8', 'replace')
        self.assertIn('<h2>Endereço</h2>', request_page)
        self.assertIn('data-saved-address-select', request_page)
        self.assertIn('<option value="0"', request_page)
        self.assertIn('Rua Teste, 100', request_page)
        self.assertIn('Abrir chamado', request_page)
        self.assertIn('data-request-new-address', request_page)
        self.assertIn('data-saved-address', request_page)
        saved_js = self.request('/static/catalogo_publico.js')[2]
        self.assertIn('initSavedAddresses', saved_js)
        self.assertIn('initAccountDraft', saved_js)
        self.assertIn('autoseg.public.account.draft.v1', saved_js)
        with opener.open(self.base + '/conta', timeout=20) as response:
            account_page = response.read().decode('utf-8', 'replace')
        self.assertIn('data-account-draft', account_page)
        self.assertIn('class="account-layout"', account_page)
        self.assertIn('class="account-tracker"', account_page)
        self.assertIn('Acompanhamento', account_page)
        self.assertIn('Interfone sem áudio.', account_page)
        for number in numbers:
            self.assertIn(number, account_page)
        with opener.open(self.base + '/acompanhar', timeout=20) as response:
            tracking_page = response.read().decode('utf-8', 'replace')
        self.assertIn('class="tracking-os-switcher"', tracking_page)
        for number in numbers:
            self.assertIn(f'/acompanhar?os={number}', tracking_page)

    def test_anonymous_request_does_not_attach_to_existing_complete_customer(self):
        with ext.db(self.database) as connection:
            existing_id = connection.execute(
                """INSERT INTO clientes
                   (tipo_pessoa,documento,nome,telefone,endereco,numero,complemento,
                    bairro,cep,cidade,uf,email,status,criado_em,dados_incompletos,
                    versao,atualizado_em)
                   VALUES('Física','52998224725','Cliente Completo','51911112222',
                          'Rua Existente','10','','Centro','90000000','Porto Alegre','RS',
                          'completo@example.test','Ativo','2026-12-14',0,1,'2026-12-14')""").lastrowid
        status, _headers, _body = self.request('/pedido/novo', method='POST', data={
            'request_key': 'I' * 43,
            'descricao': 'Chamado anônimo com telefone de cliente completo.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_method': 'PIX',
            'nome': 'Outro Nome',
            'telefone': '51911112222',
            **ADDRESS,
        })
        self.assertEqual(200, status)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            link = connection.execute(
                'SELECT client_id FROM public_service_request_links').fetchone()
            self.assertNotEqual(link['client_id'], existing_id)
            existing = connection.execute(
                'SELECT nome, telefone FROM clientes WHERE id=?', (existing_id,)).fetchone()
            self.assertEqual(existing['nome'], 'Cliente Completo')
            provisional = connection.execute(
                'SELECT dados_incompletos FROM clientes WHERE id=?',
                (link['client_id'],)).fetchone()
            self.assertEqual(provisional['dados_incompletos'], 1)

    def test_semi_account_upgrade_unlocks_full_client_sidebar(self):
        opener, cookies = self._opener()
        status, _url, _body = self._post(opener, '/criar-conta', {
            'nome': 'Cliente Upgrade', 'telefone': '51977776666', **ADDRESS,
        })
        self.assertEqual(200, status)
        old_token = next(c.value for c in cookies if c.name == 'autoseg_public_account')
        with ext.db(self.database) as connection:
            for table in ('account_identifiers', 'account_links', 'login_policy', 'accounts'):
                connection.execute(f'DROP TABLE IF EXISTS {table}')
        status, _url, body = self._post(opener, '/conta', {
            'cpf': '111.444.777-35', 'email': 'upgrade@example.test',
            'senha': 'abc', 'confirmar_senha': 'abc',
            **ADDRESS,
        })
        self.assertEqual(400, status)
        self.assertIn('no mínimo 4 caracteres', body)
        status, _url, body = self._post(opener, '/conta', {
            'cpf': '111.444.777-35', 'email': 'upgrade@example.test',
            'senha': 'abcd', 'confirmar_senha': 'abcd',
            **ADDRESS,
        })
        self.assertEqual(200, status)
        self.assertIn('class="app-side"', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                'SELECT * FROM public_accounts WHERE phone_normalized=?',
                ('51977776666',)).fetchone()
            self.assertEqual(row['status'], 'full')
            self.assertTrue(row['v9_usuario_id'])
            self.assertIsNone(row['cookie_token_hash'])
            self.assertIsNone(public_accounts.by_cookie_token(self.database, old_token))
            client = connection.execute('SELECT * FROM clientes WHERE id=?',
                                        (row['client_id'],)).fetchone()
            self.assertEqual(client['dados_incompletos'], 0)
            self.assertEqual(client['documento'], '11144477735')
            self.assertEqual(client['email'], 'upgrade@example.test')
            user = connection.execute('SELECT * FROM v9_usuarios WHERE id=?',
                                      (row['v9_usuario_id'],)).fetchone()
            self.assertEqual(user['cliente_pf_id'], row['client_id'])
        # Full login works with the new credentials and shows the sidebar.
        token = self._token('upgrade@example.test', 'abcd')
        status, _headers, body = self.request('/', token=token)
        self.assertEqual(200, status)
        self.assertIn('class="app-side"', body)

    def test_provider_upgrades_semi_account_and_os_conclusion_requires_full_account(self):
        opener, _cookies = self._opener()
        status, _url, _body = self._post(opener, '/criar-conta', {
            'nome': 'Cliente Provider', 'telefone': '51966665555', **ADDRESS,
        })
        self.assertEqual(200, status)
        status, _url, body = self._post(opener, '/pedido/novo', {
            'request_key': 'F' * 43,
            'descricao': 'Instalar cerca elétrica.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_timing': 'depois',
            'payment_method': 'Proprietário ou imobiliária',
            'nome': 'Cliente Provider',
            'telefone': '51966665555',
            **ADDRESS,
        })
        self.assertEqual(200, status)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            semi = connection.execute(
                'SELECT * FROM public_accounts WHERE phone_normalized=?',
                ('51966665555',)).fetchone()
            os_id = connection.execute(
                'SELECT os_id FROM public_service_request_links WHERE client_id=?',
                (semi['client_id'],)).fetchone()['os_id']
        from officina.core import portal_negocios as neg
        with self.assertRaisesRegex(ValueError, 'conta simplificada'):
            neg.os_salvar(self.database, {
                'cliente_id': str(semi['client_id']),
                'descricao': 'Instalar cerca elétrica.',
                'forma_pagamento': 'PIX', 'acao_status': 'Concluída',
                'relatorio_tecnico': 'Serviço concluído.', 'valor_mao_obra': '100',
                'valor_materiais_manual': '0', 'materiais_presentes': '1',
            }, self.provider_id, os_id)
        csrf = web_session.resolve(self.database, self.provider_token).csrf
        status, _headers, _body = self.request(
            f'/clientes/{semi["client_id"]}/upgrade-public-account', token=self.provider_token,
            method='POST', data={
                'csrf': csrf, 'cpf': '111.444.777-35',
                'email': 'provider-upgrade@example.test',
                'senha': 'SenhaMuitoSegura123',
            })
        self.assertIn(status, (200, 303))
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            upgraded = connection.execute(
                'SELECT * FROM public_accounts WHERE id=?', (semi['id'],)).fetchone()
            self.assertEqual(upgraded['status'], 'full')
            client = connection.execute('SELECT * FROM clientes WHERE id=?',
                                        (semi['client_id'],)).fetchone()
            self.assertEqual(client['dados_incompletos'], 0)
            self.assertEqual(client['documento'], '11144477735')
        token = self._token('provider-upgrade@example.test', 'SenhaMuitoSegura123')
        status, _headers, body = self.request('/', token=token)
        self.assertEqual(200, status)
        self.assertIn('class="app-side"', body)

    def test_no_public_post_route_is_added(self):
        status, _headers, _body = self.request(
            '/carrinho', method='POST', data={'item': 'ignored'})
        self.assertIn(status, (200, 302, 303, 404, 403))
        self.assertNotEqual(201, status)
        self.assertNotEqual(204, status)


    def test_browser_cart_mix_and_session_storage_survive_reload(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest('Playwright não instalado; cobertura HTTP continua ativa.')
        executable = shutil.which('chromium') or shutil.which('chromium-browser')
        if not executable:
            self.skipTest('Chromium não instalado; cobertura HTTP continua ativa.')
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=True, executable_path=executable, args=['--no-sandbox'])
            try:
                page = browser.new_page()
                page.on('dialog', lambda dialog: dialog.accept())
                try:
                    page.goto(f'{self.base}/servicos/{self.fixed_id}')
                except Exception as error:
                    if 'ERR_BLOCKED_BY_ADMINISTRATOR' in str(error):
                        self.skipTest('Chromium do ambiente bloqueia navegação loopback.')
                    raise
                page.locator(f'input[name="pub-group-1"]').check()
                page.locator('#pub-quantity').fill('2')
                page.locator('[data-public-add]').click()

                page.goto(f'{self.base}/servicos/{self.quote_id}')
                page.locator('[data-public-add]').click()
                page.goto(f'{self.base}/carrinho')
                page.locator('.pub-cart-summary').wait_for()
                cart_text = page.locator('[data-public-cart]').inner_text()
                self.assertIn('Subtotal conhecido', cart_text)
                self.assertIn('Sob orçamento', cart_text)
                self.assertIn('Os itens sob orçamento não estão incluídos', cart_text)
                self.assertRegex(cart_text.replace('\xa0', ' '), r'2\.049,98')

                stored = page.evaluate(
                    "sessionStorage.getItem('autoseg.public-catalogue.cart.v1')")
                self.assertIsNotNone(stored)
                self.assertNotIn('telefone', stored.lower())
                self.assertNotIn('endereco', stored.lower())
                self.assertNotIn('email', stored.lower())
                page.reload()
                page.locator('.pub-cart-summary').wait_for()
                reloaded = page.locator('[data-public-cart]').inner_text()
                self.assertIn('Subtotal conhecido', reloaded)
                self.assertIn('Troca de interfone', reloaded)
                self.assertIn('Instalação de cerca elétrica', reloaded)

                quantity = page.locator('.pub-cart-line input[type="number"]').first
                quantity.fill('3')
                quantity.dispatch_event('change')
                page.locator('.pub-cart-summary').wait_for()
                updated = page.locator('[data-public-cart]').inner_text()
                self.assertRegex(updated.replace('\xa0', ' '), r'3\.074,97')
            finally:
                browser.close()

    def test_home_area_cards_link_to_category_pages(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        self.assertIn('class="pub-family pub-family-link"', body)
        for slug in ('portoes-eletronicos', 'cftv', 'cerca-eletrica',
                     'alarmes', 'portas-automaticas', 'interfones'):
            self.assertIn(f'href="/categorias/{slug}"', body)
            self.assertIn(f'aria-label="Ver serviços de', body)

        status, _headers, page = self.request('/categorias/interfones')
        self.assertEqual(200, status)
        self.assertIn('<h1>Interfones</h1>', page)
        self.assertIn('/catalogo-publico/interfones.png', page)
        self.assertIn('Troca de interfone', page)
        self.assertNotIn('Instalação de cerca elétrica — orçamento DEV', page)
        self.assertNotIn('Serviço sigiloso não publicado', page)
        self.assertNotIn('Serviço arquivado', page)
        self.assertIn('href="/categorias/cerca-eletrica"', page)
        self.assertIn('href="/servicos"', page)

        # Categoria antiga "Segurança perimetral" é alias da mesma área.
        status, _headers, page = self.request('/categorias/cerca-eletrica')
        self.assertEqual(200, status)
        self.assertIn('<h1>Cerca elétrica</h1>', page)
        self.assertIn('Instalação de cerca elétrica — orçamento DEV', page)
        self.assertNotIn('Troca de interfone', page)

        status, _headers, page = self.request('/categorias/inexistente')
        self.assertEqual(404, status)

    def test_mobile_home_search_sits_under_logo_before_hero(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        self.assertIn('class="pub-home-mobile-search"', body)
        self.assertLess(body.index('<nav class="pub-nav"'),
                        body.index('class="pub-home-mobile-search"'))
        self.assertLess(body.index('class="pub-home-mobile-search"'),
                        body.index('class="pub-hero"'))
        form = body.split('class="pub-home-mobile-search"', 1)[1].split('</form>', 1)[0]
        self.assertIn('action="/servicos"', form)
        self.assertIn('name="q"', form)
        self.assertIn('aria-label="Buscar serviços"', form)
        self.assertIn('.pub-home-mobile-search { display: none; }', body)

    def test_mobile_family_carousel_markup_and_component(self):
        status, _headers, body = self.request('/')
        self.assertEqual(200, status)
        self.assertNotIn('pub-family-cta', body)
        self.assertIn('data-family-carousel', body)
        self.assertIn('data-family-track', body)
        self.assertIn('data-family-dots', body)
        self.assertEqual(body.count('class="pub-family pub-family-link"'), 12)
        self.assertIn('class="pub-family-media"', body)
        self.assertIn('--family-media:url(', body)
        self.assertIn('touch-action: pan-y', body)
        self.assertIn('class="pub-family-carousel"', body)
        self.assertIn('object-fit: contain', body)
        self.assertIn('border-radius: 50%', body)
        status, _headers, js = self.request('/static/catalogo_publico.js')
        self.assertEqual(200, status)
        self.assertIn('initFamilyCarousel', js)
        self.assertIn('CYCLE_MS = 2000', js)
        self.assertIn('PAUSE_MS = 15000', js)
        self.assertIn("Math.abs(dx) > Math.abs(dy)", js)
        status, _headers, page = self.request('/categorias')
        self.assertEqual(200, status)
        self.assertIn('data-family-carousel', page)
        self.assertNotIn('pub-family-cta', page)

    def test_uncategorized_service_stays_in_full_catalog(self):
        uncategorized = _insert_service(
            self.database, 'Serviço avulso sem categoria', category='', cents=5000)
        status, _headers, body = self.request('/servicos')
        self.assertEqual(200, status)
        self.assertIn('Serviço avulso sem categoria', body)
        self.assertIn('<span class="pub-category">Serviço</span>', body)
        status, _headers, body = self.request('/categorias')
        self.assertEqual(200, status)
        self.assertIn('Outros serviços publicados', body)
        self.assertIn('Serviço avulso sem categoria', body)
        status, _headers, page = self.request('/categorias/interfones')
        self.assertEqual(200, status)
        self.assertNotIn('Serviço avulso sem categoria', page)
        status, _headers, detail = self.request(f'/servicos/{uncategorized}')
        self.assertEqual(200, status)
        self.assertIn('Serviço avulso sem categoria', detail)

    def test_admin_sets_optional_category_and_publication_fields(self):
        status, _headers, form = self.request(
            f'/servicos/{self.fixed_id}/editar', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('name="public_category"', form)
        self.assertIn('name="published"', form)
        self.assertIn('name="public_price_mode"', form)
        self.assertIn('name="quantity_unit"', form)
        csrf = re.search(r'name="csrf" value="([^"]+)"', form).group(1)
        base = {
            'csrf': csrf, 'servico_id': str(self.fixed_id),
            'nome': 'Troca de interfone — referência DEV',
            'descricao': 'Descrição atualizada.',
            'preco_servico': '999,99', 'materiais': '',
            'relatorio_padrao': '', 'tempo_horas': '0',
            'published': '1', 'public_price_mode': 'orcamento',
            'quantity_unit': 'un', 'min_quantity': '1', 'max_quantity': '6',
            'public_order': '15',
        }
        status, _headers, body = self.request(
            '/servicos/salvar', token=self.provider_token, method='POST',
            data=dict(base, public_category='Portões eletrônicos'))
        self.assertEqual(200, status)
        self.assertIn('Troca de interfone', body)
        with ext.db(self.database) as connection:
            row = connection.execute(
                'SELECT published,public_category,public_price_mode,public_order '
                'FROM catalogo_servicos WHERE id=?', (self.fixed_id,)).fetchone()
        self.assertEqual((row['published'], row['public_category'],
                          row['public_price_mode'], row['public_order']),
                         (1, 'Portões eletrônicos', 'orcamento', 15))
        status, _headers, page = self.request('/categorias/portoes-eletronicos')
        self.assertEqual(200, status)
        self.assertIn('Troca de interfone', page)

        # Categoria é opcional: salvar em branco mantém o serviço publicado.
        status, _headers, _body = self.request(
            '/servicos/salvar', token=self.provider_token, method='POST',
            data=dict(base, public_category=''))
        self.assertEqual(200, status)
        with ext.db(self.database) as connection:
            row = connection.execute(
                'SELECT published,public_category FROM catalogo_servicos WHERE id=?',
                (self.fixed_id,)).fetchone()
        self.assertEqual((row['published'], row['public_category']), (1, ''))
        status, _headers, page = self.request('/servicos')
        self.assertEqual(200, status)
        self.assertIn('Troca de interfone', page)
        status, _headers, page = self.request('/categorias')
        self.assertEqual(200, status)
        self.assertIn('Outros serviços publicados', page)

    def test_readable_service_url_and_buy_box_actions(self):
        detail_path = self._service_detail_href(self.fixed_id)
        status, _headers, listing = self.request('/servicos')
        self.assertEqual(200, status)
        self.assertIn(f'href="{detail_path}"', listing)
        self.assertNotIn(f'href="/servicos/{self.fixed_id}"', listing)
        status, _headers, detail = self.request(detail_path)
        self.assertEqual(200, status)
        self.assertIn('data-public-price', detail)
        self.assertNotIn('>Configuração<', detail)
        self.assertNotIn('Adicionar à lista', detail)
        self.assertIn('Adicionar ao carrinho', detail)
        self.assertLess(detail.index('data-public-price'), detail.index('Pedir'))
        self.assertLess(detail.index('Pedir'), detail.index('Adicionar ao carrinho'))
        self.assertLess(detail.index('Adicionar ao carrinho'), detail.index('Ver carrinho'))
        self.assertIn('Pedir <span aria-hidden="true">→</span>', detail)
        service_slug = detail_path.rsplit('/', 1)[-1]
        self.assertIn(f'href="/pedido/novo?item={service_slug}"', detail)
        status, _headers, request_page = self.request(f'/pedido/novo?item={service_slug}')
        self.assertEqual(200, status)
        self.assertRegex(
            request_page,
            rf'<input type="checkbox" form="request-form" name="item\[\]" value="{self.fixed_id}" '
            rf'data-pick-id="{self.fixed_id}"[^>]* checked>')
        # Legacy numeric URLs keep working by redirecting to the readable slug.
        opener = urllib.request.build_opener()
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        no_redirect = urllib.request.build_opener(NoRedirect)
        try:
            no_redirect.open(self.base + f'/servicos/{self.fixed_id}', timeout=20)
            self.fail('numeric service URL should redirect')
        except urllib.error.HTTPError as error:
            self.assertIn(error.code, (301, 302, 303, 307, 308))
            self.assertEqual(error.headers.get('Location'), detail_path)
        status, _headers, cart = self.request('/carrinho')
        self.assertEqual(200, status)
        self.assertIn('<h1>Carrinho</h1>', cart)
        self.assertNotIn('Lista de interesse', cart)
        self.assertIn('updatePublicPrice', self.request('/static/catalogo_publico.js')[2])

    def test_request_requires_and_persists_option_with_additional_price(self):
        with ext.db(self.database) as connection:
            group = connection.execute(
                'SELECT id FROM service_option_groups WHERE service_id=? AND key=?',
                (self.fixed_id, 'acabamento')).fetchone()
            gid = int(group['id'])
            connection.execute(
                'UPDATE service_option_groups SET required=1,min_choices=1 WHERE id=?',
                (gid,))
            option = connection.execute(
                'SELECT id FROM service_options WHERE group_id=?', (gid,)).fetchone()
            option_id = int(option['id'])
        field = f'option_{self.fixed_id}_{gid}'
        status, _headers, body = self.request(f'/pedido/novo?item={self.fixed_id}')
        self.assertEqual(200, status)
        self.assertIn(f'<select name="{field}"', body)
        self.assertIn('data-request-option', body)
        self.assertIn('data-request-price', body)
        self.assertIn('Cabo reforçado — + R$ 25,00', body)
        self.assertIn('data-additional-cents="2500"', body)
        self.assertIn('updateRequestPrices', self.request('/static/catalogo_publico.js')[2])
        base = {
            'descricao': 'Troca de interfone com acabamento reforçado.',
            'item[]': str(self.fixed_id),
            'urgencia': 'Normal',
            'payment_method': 'PIX',
            'nome': 'Cliente Opções',
            'telefone': '51999998888',
            **ADDRESS,
        }
        missing = dict(base, request_key='M' * 43)
        status, _headers, body = self.request(
            '/pedido/novo', method='POST', data=missing)
        self.assertEqual(400, status)
        self.assertIn('Selecione uma opção em: Acabamento.', body)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute(
                'SELECT COUNT(*) FROM public_service_requests').fetchone()[0], 0)

        payload = dict(base, request_key='N' * 43, **{field: str(option_id)})
        status, _headers, body = self.request(
            '/pedido/novo', method='POST', data=payload)
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            request = connection.execute(
                'SELECT known_subtotal_cents,has_quote_item '
                'FROM public_service_requests').fetchone()
            item = connection.execute(
                'SELECT price_mode_snapshot,unit_price_cents,total_cents,'
                'options_snapshot_json,details FROM public_service_request_items').fetchone()
        self.assertEqual((request['known_subtotal_cents'], request['has_quote_item']),
                         (102499, 0))
        self.assertEqual((item['price_mode_snapshot'], item['unit_price_cents'],
                          item['total_cents']), ('fixo', 102499, 102499))
        self.assertIn('Cabo reforçado', item['options_snapshot_json'])
        self.assertIn('Acabamento: Cabo reforçado', item['details'])

    def test_request_option_requiring_quote_marks_item_as_quote(self):
        with ext.db(self.database) as connection:
            group = connection.execute(
                'SELECT id FROM service_option_groups WHERE service_id=? AND key=?',
                (self.fixed_id, 'acabamento')).fetchone()
            gid = int(group['id'])
            connection.execute(
                'UPDATE service_option_groups SET required=1,min_choices=1 WHERE id=?',
                (gid,))
            option = connection.execute(
                'SELECT id FROM service_options WHERE group_id=?', (gid,)).fetchone()
            connection.execute(
                'UPDATE service_options SET requires_quote=1 WHERE id=?', (option['id'],))
            option_id = int(option['id'])
        field = f'option_{self.fixed_id}_{gid}'
        payload = {
            'request_key': 'Q' * 43,
            'descricao': 'Interfone com opção sob orçamento.',
            'item[]': str(self.fixed_id),
            field: str(option_id),
            'urgencia': 'Normal',
            'payment_method': 'PIX',
            'nome': 'Cliente Orçamento',
            'telefone': '51999997777',
            **ADDRESS,
        }
        status, _headers, body = self.request(
            '/pedido/novo', method='POST', data=payload)
        self.assertEqual(200, status)
        self.assertIn('Recebemos seu chamado', body)
        with sqlite3.connect(self.database) as connection:
            connection.row_factory = sqlite3.Row
            request = connection.execute(
                'SELECT known_subtotal_cents,has_quote_item '
                'FROM public_service_requests').fetchone()
            item = connection.execute(
                'SELECT price_mode_snapshot,unit_price_cents,total_cents '
                'FROM public_service_request_items').fetchone()
        self.assertEqual((request['known_subtotal_cents'], request['has_quote_item']),
                         (0, 1))
        self.assertEqual((item['price_mode_snapshot'], item['unit_price_cents'],
                          item['total_cents']), ('orcamento', None, None))

    def test_client_editor_uses_ticket_tabs_summary_and_external_script(self):
        status, _headers, body = self.request(
            '/clientes/novo', token=self.provider_token)
        self.assertEqual(200, status)
        for marker in ('class="os-ticket cl-ticket"', 'id="cl-tabs"',
                       'id="cl-panel-1"', 'id="cl-panel-4"',
                       'class="card cl-sum"', 'id="sm-nome"',
                       'Importação assistida', '/static/cliente-editor.js',
                       'name="tipo_pessoa"', 'name="nome"', 'name="endereco"'):
            self.assertIn(marker, body)
        self.assertNotIn('id="cl-panel-5"', body)
        status, _headers, script = self.request('/static/cliente-editor.js')
        self.assertEqual(200, status)
        self.assertIn('autoseg:cl-aba:', script)
        self.assertIn("querySelectorAll('#cl-tabs .os-tab')", script)
        with ext.db(self.database) as connection:
            cols = {r['name'] for r in connection.execute('PRAGMA table_info(clientes)')}
            row = {k: v for k, v in {
                'nome': 'Cliente Redesign', 'tipo_pessoa': 'Física',
                'status': 'Ativo', 'documento': '', 'telefone': '51999999999',
                'cidade': 'Porto Alegre', 'uf': 'RS', 'endereco': 'Rua A',
                'numero': '10', 'bairro': 'Centro', 'cep': '90000-000',
                'criado_em': '2026-01-01', 'atualizado_em': '2026-01-01',
            }.items() if k in cols}
            cid = connection.execute(
                'INSERT INTO clientes(' + ','.join(row) + ') VALUES(' +
                ','.join('?' * len(row)) + ')', tuple(row.values())).lastrowid
            other = dict(row, nome='Destino Redesign')
            connection.execute(
                'INSERT INTO clientes(' + ','.join(other) + ') VALUES(' +
                ','.join('?' * len(other)) + ')', tuple(other.values()))
        status, _headers, edit = self.request(
            f'/clientes/{cid}', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('class="os-ticket cl-ticket"', edit)
        self.assertIn('id="cl-panel-5"', edit)
        self.assertIn('Mesclar cliente duplicado', edit)
        self.assertIn('Desativar cliente', edit)
        self.assertIn('Excluir cliente', edit)
        self.assertIn(f'/clientes/{cid}/desativar', edit)
        self.assertIn(f'/clientes/{cid}/mesclar', edit)

    def test_service_editor_uses_tabbed_ticket_redesign_and_keeps_new_fields(self):
        with ext.db(self.database) as connection:
            option = connection.execute(
                '''SELECT o.id FROM service_options o
                     JOIN service_option_groups g ON g.id=o.group_id
                    WHERE g.service_id=?''', (self.fixed_id,)).fetchone()
            connection.execute(
                '''INSERT OR REPLACE INTO service_option_media(option_id,image,updated_at)
                   VALUES(?, 'opcoes/central-cerca-intelbras.webp', '2026-12-18')''',
                (int(option['id']),))
        status, _headers, form = self.request(
            f'/servicos/{self.fixed_id}/editar', token=self.provider_token)
        self.assertEqual(200, status)
        for marker in ('class="os-ticket svc-ticket"', 'id="svc-tabs"',
                       'id="svc-panel-1"', 'id="svc-panel-5"', 'id="svc-layout"',
                       'Prévia na loja', 'id="pv-photo"', 'Pré-visualizar YAML',
                       'Arquivar serviço', '/static/servico-editor.js',
                       'Opções e variantes no site', 'name="foto_opcao"',
                       'name="remover_foto_opcao"', 'class="opcao-media"',
                       'id="c_public_visit_fee_included"',
                       'name="public_visit_fee_included"'):
            self.assertIn(marker, form)
        status, headers, script = self.request('/static/servico-editor.js')
        self.assertEqual(200, status)
        self.assertIn('autoseg:svc-aba:', script)
        self.assertIn("querySelectorAll('#svc-tabs .os-tab')", script)
        status, _headers, new_form = self.request(
            '/servicos/novo', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('class="os-ticket svc-ticket"', new_form)
        self.assertIn('#Novo', new_form)
        self.assertIn('Salve o serviço primeiro', new_form)

    def test_admin_opens_service_without_option_groups(self):
        # Regression: service editor must render even when the service has no groups yet.
        status, _headers, form = self.request(
            f'/servicos/{self.unpublished_id}/editar', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('Opções e variantes no site', form)
        self.assertIn('Adicionar grupo', form)
        self.assertIn('Novo grupo de opções', form)

    def test_admin_creates_option_group_and_choices_with_additions(self):
        status, _headers, form = self.request(
            f'/servicos/{self.fixed_id}/editar', token=self.provider_token)
        self.assertEqual(200, status)
        self.assertIn('Opções e variantes no site', form)
        self.assertIn('Adicionar grupo', form)
        csrf = re.search(r'name="csrf" value="([^"]+)"', form).group(1)
        status, _headers, _body = self.request(
            f'/servicos/{self.fixed_id}/opcoes/nova', token=self.provider_token,
            method='POST', data={
                'csrf': csrf, 'label': 'Modelo da caixa', 'kind': 'unica',
                'required': '1', 'sort_order': '10'})
        self.assertEqual(200, status)
        with ext.db(self.database) as connection:
            group = connection.execute(
                'SELECT * FROM service_option_groups WHERE service_id=? AND label=?',
                (self.fixed_id, 'Modelo da caixa')).fetchone()
        self.assertIsNotNone(group)
        gid = int(group['id'])
        self.assertEqual((group['kind'], group['required'], group['min_choices'],
                          group['max_choices']), ('unica', 1, 1, 1))
        for label, additional, quote, order in (
                ('Caixa padrão', '0,00', '', '10'),
                ('Solda', '10,00', '', '20'),
                ('Caixa IP68', '0,00', '1', '30')):
            status, _headers, _body = self.request(
                f'/servicos/{self.fixed_id}/opcoes/{gid}/opcoes/nova',
                token=self.provider_token, method='POST', data={
                    'csrf': csrf, 'label': label, 'additional': additional,
                    'requires_quote': quote, 'sort_order': order})
            self.assertEqual(200, status)
        with ext.db(self.database) as connection:
            rows = connection.execute(
                'SELECT label,additional_cents,requires_quote FROM service_options '
                'WHERE group_id=? ORDER BY sort_order,id', (gid,)).fetchall()
        self.assertEqual(
            [(r['label'], r['additional_cents'], r['requires_quote']) for r in rows],
            [('Caixa padrão', 0, 0), ('Solda', 1000, 0), ('Caixa IP68', 0, 1)])
        status, _headers, detail = self.request(f'/servicos/{self.fixed_id}')
        self.assertEqual(200, status)
        self.assertIn('Modelo da caixa', detail)
        self.assertIn('Solda', detail)
        self.assertIn('+ R$ 10,00', detail)
        self.assertIn('Sob orçamento', detail)
        status, _headers, request_page = self.request(
            f'/pedido/novo?item={self.fixed_id}')
        self.assertEqual(200, status)
        self.assertIn(f'name="option_{self.fixed_id}_{gid}"', request_page)

    def test_read_paths_do_not_start_a_writer_transaction(self):
        statements = []
        original_connect = sqlite3.connect

        def tracked_connect(*args, **kwargs):
            connection = original_connect(*args, **kwargs)
            connection.set_trace_callback(statements.append)
            return connection

        with patch.object(sqlite3, 'connect', side_effect=tracked_connect):
            status, _headers, body = self.request('/servicos')
        self.assertEqual(200, status)
        self.assertIn('Troca de interfone', body)
        begins = [sql for sql in statements
                  if sql.lstrip().upper().startswith('BEGIN')]
        self.assertEqual([], begins, statements)


if __name__ == '__main__':
    unittest.main()
