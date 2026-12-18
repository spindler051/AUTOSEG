"""Testes da integração automática do Gmail na conclusão de OS.

Não envia e-mails reais: `enviar_email_gmail` é substituído por um mock.
"""
import os
import tempfile
import time
import unittest
from pathlib import Path

from officina.application.object_policy import Principal
from officina.core import os_effect_outbox as outbox
from officina.core import fluxo_os as fluxo
from officina.core import prestadores_ext as ext
from officina.core import portal_negocios as neg
from flavors.autoseg.modules import gmail_service
class GmailIntegracao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='autoseg_gmail_')
        self.banco = str(Path(self.tmp.name) / 'teste.db')
        self.dir = Path(self.tmp.name)
        ext.RELATORIOS = self.dir / 'relatorios'
        ext.ANEXOS = self.dir / 'anexos'
        ext.RASCUNHOS = self.dir / 'rascunhos'
        ext.NOTAS = self.dir / 'notas_fiscais'
        for pasta in (ext.RELATORIOS, ext.ANEXOS, ext.RASCUNHOS, ext.NOTAS):
            pasta.mkdir(parents=True, exist_ok=True)
        from flavors.autoseg.modules.schema_bootstrap import preparar_esquema_compartilhado
        preparar_esquema_compartilhado(self.banco)
        outbox.install(self.banco)
        self.env_anterior = os.environ.get('AUTOSEG_GMAIL_DESATIVADO')

    def tearDown(self):
        if self.env_anterior is None:
            os.environ.pop('AUTOSEG_GMAIL_DESATIVADO', None)
        else:
            os.environ['AUTOSEG_GMAIL_DESATIVADO'] = self.env_anterior
        self.tmp.cleanup()

    def _concluir_com_pdf(self):
        pid = ext.cadastrar(self.banco, 'Técnico Teste', 'tec@example.org', 'senha-bem-segura-2026')
        dados = {k: '' for k in neg.CLIENTE_CAMPOS}
        dados.update(nome='Cliente Email', tipo_pessoa='Física', status='Ativo',
                     email='cliente@example.org', cidade='Porto Alegre')
        actor = Principal(pid, 'employee', organization_id='autoseg', provider_id=pid)
        cid = neg.cliente_salvar(self.banco, dados, pid, principal=actor)
        d = {'cliente_id': str(cid), 'descricao': 'Serviço de teste Gmail',
             'tecnico': 'Técnico Teste', 'forma_pagamento': 'PIX',
             'valor_mao_obra': '100', 'valor_materiais_manual': '0',
             'relatorio_tecnico': 'Relatório técnico final.',
             'materiais_presentes': '1', 'acao_status': 'salvar'}
        oid = neg.os_salvar(self.banco, d, pid)
        ext.atribuir(self.banco, oid, pid)
        conclusao = dict(d)
        conclusao['acao_status'] = 'Concluída'
        neg.os_salvar(self.banco, conclusao, pid, oid)
        # publica o PDF para o envio ter um anexo
        fluxo.publicar_relatorio(self.banco, oid)
        return oid

    def _dispatch(self, oid, refs=None):
        refs = ['cliente'] if refs is None else refs
        with ext.db(self.banco) as c:
            c.execute('BEGIN IMMEDIATE')
            effect = outbox.enqueue_email(c, oid, f'integration-{len(refs)}-{oid}',
                                          'send', recipient_refs=refs)
        return outbox.deliver_email(
            self.banco, effect['operation_key'],
            lambda os_id, key: gmail_service.enviar_operacao_outbox(self.banco, os_id, key))

    def test_envio_automatico_registra_enviado(self):
        os.environ.pop('AUTOSEG_GMAIL_DESATIVADO', None)
        oid = self._concluir_com_pdf()
        original = gmail_service.enviar_email_gmail
        chamadas = []
        detalhes = {}
        def fake_enviar(destinatario, assunto, corpo_html, cc=None,
                        caminho_pdf_relatorio=None, caminho_pdf_nf=None, usar_bcc=False,
                        nome_pdf_relatorio=None, nome_pdf_nf=None,
                        operation_key=None, **kwargs):
            detalhes.update(destinatario=destinatario, corpo=corpo_html, nf=caminho_pdf_nf,
                            bcc=usar_bcc)
            chamadas.append((destinatario, assunto, caminho_pdf_relatorio))
            return 'msg-fake-123'
        gmail_service.enviar_email_gmail = fake_enviar
        try:
            self._dispatch(oid)
            from officina.core import produtividade_os as prod
            status = None
            for _ in range(50):
                with ext.db(self.banco) as c:
                    r = c.execute('SELECT status,message_id,destinatarios_json FROM produtividade_email WHERE os_id=?',
                                  (oid,)).fetchone()
                if r and r['status'] in ('enviado', 'falhou'):
                    status = r
                    break
                time.sleep(0.05)
            self.assertIsNotNone(status, 'envio não concluiu')
            self.assertEqual(status['status'], 'enviado')
            self.assertEqual(status['message_id'], 'msg-fake-123')
            self.assertIn('cliente@example.org', status['destinatarios_json'])
            self.assertEqual(len(chamadas), 1)
            self.assertIn('cliente@example.org', chamadas[0][0])
            self.assertTrue(chamadas[0][2].endswith('.pdf'))
        finally:
            gmail_service.enviar_email_gmail = original

    def test_falha_de_envio_nao_trava_e_registra_falhou(self):
        os.environ.pop('AUTOSEG_GMAIL_DESATIVADO', None)
        oid = self._concluir_com_pdf()
        original = gmail_service.enviar_email_gmail
        def fake_erro(*args, **kwargs):
            raise RuntimeError('sem conexão')
        gmail_service.enviar_email_gmail = fake_erro
        try:
            with self.assertRaises(outbox.DispatchUncertain):
                self._dispatch(oid)
            from officina.core import produtividade_os as prod
            status = None
            for _ in range(50):
                with ext.db(self.banco) as c:
                    r = c.execute('SELECT status,erro FROM produtividade_email WHERE os_id=?', (oid,)).fetchone()
                if r and r['status'] == 'unknown':
                    status = r
                    break
                time.sleep(0.05)
            self.assertIsNotNone(status)
            self.assertEqual(status['status'], 'unknown')
        finally:
            gmail_service.enviar_email_gmail = original

    def test_credencial_gmail_ausente_e_falha_pre_dispatch(self):
        from unittest.mock import patch
        os.environ.pop('AUTOSEG_GMAIL_DESATIVADO', None)
        oid = self._concluir_com_pdf()
        creds_error = RuntimeError(
            '[Gmail] Autenticação necessária. Nenhuma credencial válida ou '
            'refresh token disponível.')
        with (patch.object(gmail_service, '_google_libs',
                           return_value=(None, None, None, None)),
              patch.object(gmail_service, 'obter_credenciais',
                           side_effect=creds_error)):
            with self.assertRaises(outbox.PreDispatchError):
                self._dispatch(oid)
        with ext.db(self.banco) as c:
            row = c.execute(
                "SELECT state,last_error FROM os_effect_outbox "
                "WHERE effect_type='email' ORDER BY rowid DESC LIMIT 1").fetchone()
        self.assertEqual((row['state'], row['last_error']),
                         ('failed', 'PreDispatchError'))

    def test_modo_desativado_nao_envia(self):
        os.environ['AUTOSEG_GMAIL_DESATIVADO'] = '1'
        oid = self._concluir_com_pdf()
        original = gmail_service.enviar_email_gmail
        chamou = []
        def fake(*args, **kwargs):
            chamou.append(1)
            return 'x'
        gmail_service.enviar_email_gmail = fake
        try:
            with self.assertRaises(outbox.PreDispatchError):
                self._dispatch(oid)
            self.assertEqual(chamou, [])
            from officina.core import produtividade_os as prod
            with ext.db(self.banco) as c:
                r = c.execute('SELECT status FROM produtividade_email WHERE os_id=?', (oid,)).fetchone()
            self.assertIsNone(r)
            with ext.db(self.banco) as c:
                state = c.execute("SELECT state FROM os_effect_outbox WHERE effect_type='email'").fetchone()[0]
            self.assertEqual(state, 'failed')
        finally:
            gmail_service.enviar_email_gmail = original

    def test_multiplos_destinatarios_nota_fiscal_e_dados_bancarios(self):
        os.environ.pop('AUTOSEG_GMAIL_DESATIVADO', None)
        oid = self._concluir_com_pdf()
        from officina.core import produtividade_os as prod
        with ext.db(self.banco) as c:
            pid = c.execute('SELECT prestador_id FROM os_responsaveis WHERE os_id=?', (oid,)).fetchone()['prestador_id']
            c.execute('UPDATE clientes SET email=?,sindico_email=?,administradora_email=? WHERE id=(SELECT cliente_id FROM ordens_servico WHERE id=?)',
                      ('cliente@example.org', 'sindico@example.org', 'adm@example.org', oid))
        ext.salvar_config_prestador(self.banco, pid, {
            'banco_titular': 'Favorecido Teste', 'banco_nome': 'Banco Exemplo',
            'banco_agencia': '1234', 'banco_conta': '56789-0', 'chave_pix': 'pix-teste'})
        nf = b'%PDF-1.4\n% nota fiscal ficticia\n%%EOF\n'
        ext.salvar_nota_fiscal(self.banco, oid, pid, 'nf_teste.pdf', nf)
        original = gmail_service.enviar_email_gmail
        capturado = {}
        def fake(destinatario, assunto, corpo_html, cc=None, caminho_pdf_relatorio=None,
                 caminho_pdf_nf=None, usar_bcc=False, nome_pdf_relatorio=None, nome_pdf_nf=None,
                 operation_key=None, **kwargs):
            capturado.update(destinatario=destinatario, corpo=corpo_html,
                             nf=caminho_pdf_nf, bcc=usar_bcc)
            return 'msg-multi-1'
        gmail_service.enviar_email_gmail = fake
        try:
            self._dispatch(oid, ['cliente', 'sindico', 'administradora'])
            status = None
            for _ in range(50):
                with ext.db(self.banco) as c:
                    r = c.execute('SELECT status,message_id,destinatarios_json FROM produtividade_email WHERE os_id=?',
                                  (oid,)).fetchone()
                if r and r['status'] in ('enviado', 'falhou'):
                    status = r
                    break
                time.sleep(0.05)
            self.assertEqual(status['status'], 'enviado')
            self.assertEqual(status['message_id'], 'msg-multi-1')
            self.assertEqual(len(capturado['destinatario']), 3)
            self.assertFalse(capturado['bcc'])
            self.assertTrue(str(capturado['nf']).endswith('.pdf'))
            self.assertIn('Favorecido Teste', capturado['corpo'])
            self.assertIn('pix-teste', capturado['corpo'])
        finally:
            gmail_service.enviar_email_gmail = original

    def test_dev_nao_colapsa_destinatarios_em_um_unico_email(self):
        # Em DEV, a lista completa deve ser preservada (nenhum endereço de teste
        # substitui os destinatários selecionados).
        os.environ['AUTOSEG_DEV'] = '1'
        self.addCleanup(os.environ.pop, 'AUTOSEG_DEV', None)
        os.environ.pop('AUTOSEG_GMAIL_DESATIVADO', None)
        oid = self._concluir_com_pdf()
        from officina.core import produtividade_os as prod
        with ext.db(self.banco) as c:
            c.execute('UPDATE clientes SET email=?,sindico_email=?,administradora_email=? WHERE id=(SELECT cliente_id FROM ordens_servico WHERE id=?)',
                      ('cliente@example.org', 'sindico@example.org', 'adm@example.org', oid))
        original = gmail_service.enviar_email_gmail
        capturado = {}
        def fake(destinatario, *args, **kwargs):
            capturado['destinatario'] = destinatario
            return 'msg-dev-1'
        gmail_service.enviar_email_gmail = fake
        try:
            self._dispatch(oid, ['cliente', 'sindico', 'administradora'])
            for _ in range(50):
                with ext.db(self.banco) as c:
                    r = c.execute('SELECT status FROM produtividade_email WHERE os_id=?',
                                  (oid,)).fetchone()
                if r and r['status'] in ('enviado', 'falhou'):
                    break
                time.sleep(0.05)
            self.assertEqual(sorted(capturado['destinatario']),
                             sorted(['cliente@example.org', 'sindico@example.org',
                                     'adm@example.org']))
        finally:
            gmail_service.enviar_email_gmail = original

    def test_email_rascunho_inclui_nota_fiscal(self):
        import email
        oid = self._concluir_com_pdf()
        with ext.db(self.banco) as c:
            pid = c.execute('SELECT prestador_id FROM os_responsaveis WHERE os_id=?', (oid,)).fetchone()['prestador_id']
        ext.salvar_nota_fiscal(self.banco, oid, pid, 'nf_email.pdf',
                               b'%PDF-1.4\n% nota fiscal\n%%EOF\n')
        relatorio = Path(self.tmp.name) / 'relatorio.pdf'
        relatorio.write_bytes(b'%PDF-1.4\n% relatorio\n%%EOF\n')
        arq = Path(ext.criar_email_rascunho(self.banco, oid, str(relatorio)))
        msg = email.message_from_bytes(arq.read_bytes(), policy=email.policy.default)
        anexos = list(msg.iter_attachments())
        self.assertEqual(len(anexos), 2)
        nomes = {a.get_filename() for a in anexos}
        self.assertIn('nf_email.pdf', nomes)
        self.assertIn('relatorio.pdf', nomes)

    def test_nota_fiscal_com_arquivo_faltante_nao_envia_em_silencio(self):
        # Nota fiscal associada mas com arquivo ilegível deve registrar 'falhou',
        # nunca "sucesso" sem o anexo obrigatório.
        os.environ.pop('AUTOSEG_GMAIL_DESATIVADO', None)
        oid = self._concluir_com_pdf()
        with ext.db(self.banco) as c:
            pid = c.execute('SELECT prestador_id FROM os_responsaveis WHERE os_id=?', (oid,)).fetchone()['prestador_id']
        nota_id = ext.salvar_nota_fiscal(self.banco, oid, pid, 'nf.pdf',
                                         b'%PDF-1.4\n% nota\n%%EOF\n')
        with ext.db(self.banco) as c:
            caminho = c.execute('SELECT caminho FROM os_notas_fiscais WHERE id=?',
                                (nota_id,)).fetchone()['caminho']
        Path(caminho).unlink()  # simula arquivo físico ausente
        original = gmail_service.enviar_email_gmail
        chamado = []
        def fake(*args, **kwargs):
            chamado.append(1)
            return 'nao-deve-chegar'
        gmail_service.enviar_email_gmail = fake
        try:
            with self.assertRaises(outbox.PreDispatchError):
                self._dispatch(oid)
            self.assertEqual(chamado, [], 'não deveria enviar sem a nota fiscal')
            with ext.db(self.banco) as c:
                state = c.execute(
                    "SELECT state FROM os_effect_outbox WHERE effect_type='email'"
                ).fetchone()['state']
                projected = c.execute(
                    'SELECT COUNT(*) FROM produtividade_email WHERE os_id=?', (oid,)
                ).fetchone()[0]
            self.assertEqual(state, 'failed')
            self.assertEqual(projected, 0)
        finally:
            gmail_service.enviar_email_gmail = original


if __name__ == '__main__':
    unittest.main(verbosity=2)
