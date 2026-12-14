"""Explicit red acceptance gate for the deferred installment feature.

Run separately with python -m unittest acceptance_fb0069; the production
regression suite remains independent of this not-yet-approved feature.
"""
import re
import tempfile
import unittest
from pathlib import Path

from flavors.autoseg.modules.portal_prestador import PortalPrestador
from officina.core import (banco, prestadores_ext as ext, fluxo_os,
                           cadastros_v9 as cad, produtividade_os as prod)
from officina.core import portal_negocios as neg
from test_rev12_correcoes import browser, req


class InstallmentAcceptance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='installment_acceptance_')
        self.addCleanup(tmp.cleanup)
        self.db = str(Path(tmp.name) / 'test.db')
        banco.criar_banco(self.db)
        from flavors.autoseg.modules.schema_bootstrap import preparar_esquema_compartilhado
        preparar_esquema_compartilhado(self.db)
        self.owner = ext.cadastrar(self.db, 'Owner', 'owner@example.invalid', 'Password12345!')
        self.other = ext.cadastrar(self.db, 'Other', 'other@example.invalid', 'Password12345!')
        with ext.db(self.db) as c:
            cid = c.execute("INSERT INTO clientes(nome,status) VALUES('Fixture','Ativo')").lastrowid
        self.server = PortalPrestador(self.db, '127.0.0.1', 0)
        self.server.iniciar()
        self.addCleanup(self.server.parar)
        self.base = f'http://127.0.0.1:{self.server.porta}'
        self.data = {'cliente_id': str(cid), 'descricao': 'Fixture',
                     'tecnico': 'Fixture', 'forma_pagamento': 'PIX',
                     'valor_mao_obra': '100,01', 'materiais_presentes': '1',
                     'relatorio_tecnico': 'Fixture', 'acao_status': 'salvar'}
        self.oid = neg.os_salvar(self.db, self.data, self.owner)
        ext.atribuir(self.db, self.oid, self.owner)
        self.client = self.login('owner')
        self.foreign = self.login('other')

    def login(self, name):
        client = browser()
        status, _ = req(client, self.base, '/login', {
            'email': f'{name}@example.invalid', 'senha': 'Password12345!'})
        self.assertEqual(status, 200)
        return client

    def page(self, client, path='/financeiro'):
        status, html = req(client, self.base, path)
        self.assertEqual(status, 200)
        return html

    def close(self, count=None):
        fields = dict(self.data, acao_status='Concluída', sem_nota_fiscal='1',
                      sem_destinatario='1')
        if count is not None:
            fields.update(installments_enabled='1', installment_count=str(count))
        neg.os_salvar(self.db, fields, self.owner, self.oid)
        with ext.db(self.db) as c:
            rows = c.execute('SELECT id FROM financeiro WHERE os_id=?', (self.oid,)).fetchall()
        self.assertEqual(len(rows), 1)
        return rows[0]['id']

    def test_form_exposes_installment_configuration(self):
        html = self.page(self.client, f'/os/{self.oid}')
        self.assertIn('name="installments_enabled"', html)
        self.assertIn('name="installment_count"', html)

    def test_only_one_installment_is_released_until_received(self):
        fid = self.close(3)
        for number in (1, 2, 3):
            html = self.page(self.client)
            csrf = re.search(r'name="csrf" value="([^"]+)"', html).group(1)
            actions = re.findall(r'action="(/financeiro/\d+/installments/\d+/receive)"', html)
            path = f'/financeiro/{fid}/installments/{number}/receive'
            self.assertEqual(actions, [path])
            self.assertIn(f'Parcela {number}', html)
            foreign_html = self.page(self.foreign)
            foreign_csrf = re.search(r'name="csrf" value="([^"]+)"', foreign_html).group(1)
            status, _ = req(self.foreign, self.base, path, {'csrf': foreign_csrf})
            self.assertIn(status, (403, 404))
            status, _ = req(self.client, self.base, path, {'csrf': csrf})
            self.assertEqual(status, 200)
            status, _ = req(self.client, self.base, path, {'csrf': csrf})
            self.assertIn(status, (400, 409))
            with ext.db(self.db) as c:
                rows = c.execute('SELECT status FROM financeiro WHERE os_id=?', (self.oid,)).fetchall()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['status'], 'Recebido' if number == 3 else 'Aguardando pagamento')
        self.assertNotIn('/installments/', self.page(self.client))

    def test_unconfigured_order_uses_existing_payment_flow(self):
        fid = self.close()
        html = self.page(self.client)
        self.assertIn(f'action="/financeiro/{fid}/receber"', html)
        self.assertNotIn('/installments/', html)


if __name__ == '__main__':
    unittest.main()
