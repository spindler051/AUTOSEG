"""In-process application service backed by the existing SQLite modules.

This is the first migration slice: clients, dashboard and portal summary
reads. The adapter keeps current queries, validation and last-write-wins
behavior untouched while giving the GTK shell a transport-neutral contract.
"""
from __future__ import annotations

from datetime import datetime
from dataclasses import replace
from typing import Any, Mapping

from officina.core import atendimento_os as aten
from officina.core import cadastros_v9 as cad9
from officina.core import catalogo_servicos as catalogo
from officina.core import completude
from officina.core import composicao
from officina.core import empresa_financeiro as empresa
from officina.core import estoque_materiais as estoque
from officina.core import fluxo_os as fluxo
from officina.core import portal_negocios as neg
from officina.core import produtividade_os as prod
from officina.core import prestadores_ext as ext
from officina.core.banco import BANCO
from officina.integration import clientes as clientes_core
from officina.repositories import ordens as ordens_repo
from officina.core.versao_app import versao_local
from workaholic.domain.errors import ConflictError as WorkaholicConflictError
from workaholic.domain.errors import NotFoundError as WorkaholicNotFoundError

from officina.application.contracts import (
    ChamadoPJ,
    Cliente,
    ClienteOpcao,
    ClienteResumo,
    ConflitoError,
    Health,
    HistoricoOS,
    LancamentoFinanceiro,
    NaoEncontradoError,
    OrganizacaoPJ,
    OSInput,
    OSOpcao,
    OSResultado,
    OSResumo,
    PrestadorResumo,
    RelatorioOS,
    ResumoFinanceiro,
    ResumoHistorico,
    ResumoInicio,
    ResumoPortal,
    SindicoContato,
    SolicitacaoPortal,
    ValidacaoError,
    VinculoPJ,
)


class LocalService:
    """Application service that runs in the desktop process, without HTTP."""

    mode = 'local'

    def __init__(self, banco=None, *, principal=None):
        self.banco = str(banco or BANCO)
        self._principal = principal

    def health(self) -> Health:
        try:
            with ext.db(self.banco) as conexao:
                conexao.execute('SELECT 1').fetchone()
        except Exception as erro:
            return Health(
                status='degraded',
                version=versao_local(),
                mode=self.mode,
                database=self.banco,
                capabilities=self._capabilities(),
                detail=str(erro),
            )
        return Health(
            status='ok',
            version=versao_local(),
            mode=self.mode,
            database=self.banco,
            capabilities=self._capabilities(),
        )

    def resumo_inicio(self, *, principal=None) -> ResumoInicio:
        scope = self._os_read_scope(principal)
        clientes = (clientes_core.contar_ativos(self.banco) if scope is None
                    else ordens_repo.clientes_ativos_scoped(self.banco, scope))
        os_resumo = (ordens_repo.resumo(self.banco) if scope is None
                     else ordens_repo.resumo_scoped(self.banco, scope))
        financeiro = (ordens_repo.financeiro_resumo(self.banco) if scope is None
                     else ordens_repo.financeiro_resumo_scoped(self.banco, scope))
        return ResumoInicio(
            clientes_ativos=int(clientes),
            os_abertas=os_resumo['abertas'],
            os_iniciadas=os_resumo['iniciadas'],
            os_pendentes=os_resumo['pendentes'],
            financeiro_recebido=financeiro['recebido'],
            financeiro_a_receber=financeiro['a_receber'],
        )

    _SQL_OS_RESUMO = """SELECT os.id,os.numero_os,os.cliente_id,c.nome cliente,
                  os.data_abertura,os.valor_total,os.descricao,os.observacoes,
                  os.forma_pagamento,os.urgencia,os.origem,
                  (SELECT GROUP_CONCAT(p.nome, ', ') FROM os_prestadores op
                     JOIN prestadores p ON p.id=op.prestador_id
                     WHERE op.os_id=os.id AND op.ativo=1) prestadores,
                  resp.nome responsavel_atual,os.tecnico tecnico_legado,os.status,
                  os.dados_incompletos
           FROM ordens_servico os
           JOIN clientes c ON c.id=os.cliente_id
           LEFT JOIN os_responsaveis r ON r.os_id=os.id
           LEFT JOIN prestadores resp ON resp.id=r.prestador_id"""

    def _mapear_os(self, registros, termo: str = '') -> list[OSResumo]:
        busca = str(termo or '').casefold().strip()
        resultado = []
        for linha in registros:
            texto = ' '.join(str(linha[chave] or '') for chave in (
                'numero_os', 'cliente', 'prestadores', 'responsavel_atual', 'status',
                'forma_pagamento', 'tecnico_legado')).casefold()
            if busca and busca not in texto:
                continue
            responsavel = (str(linha['responsavel_atual']) + ' (atual)'
                           if linha['responsavel_atual'] else 'Não atribuído')
            if linha['prestadores']:
                responsavel += ' | Equipe: ' + str(linha['prestadores'])
            elif linha['tecnico_legado']:
                responsavel += ' | Técnico: ' + str(linha['tecnico_legado'])
            dados = dict(linha)
            dados['tecnico'] = linha['tecnico_legado']
            resultado.append(OSResumo(
                id=int(linha['id']),
                numero_os=str(linha['numero_os'] or ''),
                cliente=str(linha['cliente'] or ''),
                data_abertura=str(linha['data_abertura'] or ''),
                valor_total=float(linha['valor_total'] or 0),
                forma_pagamento=str(linha['forma_pagamento'] or ''),
                origem='Portal' if (linha['origem'] or 'App') == 'Portal' else 'App',
                responsavel=responsavel,
                status=str(linha['status'] or ''),
                incompleto=bool(completude.os_faltantes(dados)),
            ))
        return resultado

    def _os_filter(self, scope, alias='os'):
        if scope is None:
            return '', ()
        return (' AND ' + ordens_repo._INVOLVED.replace('o.id', alias + '.id'),
                (scope, scope))

    def listar_os_ativas(self, termo: str = '', *, principal=None) -> list[OSResumo]:
        scope = self._os_read_scope(principal)
        where, values = self._os_filter(scope)
        with ext.db(self.banco) as conexao:
            registros = conexao.execute(
                self._SQL_OS_RESUMO
                + " WHERE os.status IN ('Aberta','Iniciada','Pendente')"
                + where + ' ORDER BY os.id DESC', values).fetchall()
        return self._mapear_os(registros, termo)

    def listar_os_recentes(self, limite: int = 6, *, principal=None) -> list[OSResumo]:
        scope = self._os_read_scope(principal)
        where, values = self._os_filter(scope)
        with ext.db(self.banco) as conexao:
            registros = conexao.execute(self._SQL_OS_RESUMO
                + ' WHERE 1=1' + where + ' ORDER BY os.id DESC LIMIT ?',
                values + (int(limite),)).fetchall()
        return self._mapear_os(registros)

    def listar_os_para_escolha(self, limite: int = 250, *, principal=None) -> list[OSOpcao]:
        scope = self._os_read_scope(principal)
        where, values = self._os_filter(scope, 'o')
        with ext.db(self.banco) as conexao:
            linhas = conexao.execute(
                "SELECT o.id,o.numero_os,o.status FROM ordens_servico o WHERE 1=1"
                + where + ' ORDER BY o.id DESC LIMIT ?',
                values + (int(limite),)).fetchall()
        return [OSOpcao(
            id=int(linha['id']),
            numero_os=str(linha['numero_os'] or ''),
            status=str(linha['status'] or ''),
        ) for linha in linhas]

    def listar_os_para_atribuicao(self, *, principal=None) -> list[OSOpcao]:
        scope = self._os_read_scope(principal)
        where, values = self._os_filter(scope, 'o')
        with ext.db(self.banco) as conexao:
            linhas = conexao.execute(
                """SELECT o.id,o.numero_os,c.nome cliente,o.status FROM ordens_servico o
                   JOIN clientes c ON c.id=o.cliente_id
                   WHERE o.status IN ('Aberta','Iniciada','Pendente')"""
                + where + ' ORDER BY o.id DESC', values).fetchall()
        return [OSOpcao(
            id=int(linha['id']),
            numero_os=str(linha['numero_os'] or ''),
            cliente=str(linha['cliente'] or ''),
            status=str(linha['status'] or ''),
        ) for linha in linhas]

    def contar_os_cliente(self, cliente_id: int, *, principal=None) -> int:
        scope = self._os_read_scope(principal)
        where, values = self._os_filter(scope, 'o')
        with ext.db(self.banco) as conexao:
            return int(conexao.execute(
                'SELECT COUNT(*) FROM ordens_servico o WHERE o.cliente_id=?'
                + where, (int(cliente_id),) + values).fetchone()[0])

    def contar_clientes_ativos(self) -> int:
        return int(clientes_core.contar_ativos(self.banco))

    def listar_prestadores(self, *, principal=None) -> list[PrestadorResumo]:
        self._company_admin(principal)
        with ext.db(self.banco) as conexao:
            linhas = conexao.execute(
                "SELECT id,nome,documento,email,especialidade,ativo FROM prestadores "
                "WHERE excluido=0 ORDER BY nome").fetchall()
        return [PrestadorResumo(
            id=int(linha['id']),
            nome=str(linha['nome'] or ''),
            documento=str(linha['documento'] or ''),
            email=str(linha['email'] or ''),
            especialidade=str(linha['especialidade'] or ''),
            ativo=bool(linha['ativo']),
        ) for linha in linhas]

    def alternar_prestador(self, prestador_id: int, *, principal=None) -> None:
        self._company_admin(principal)
        with ext.db(self.banco) as conexao:
            conexao.execute(
                'UPDATE prestadores SET ativo=1-ativo WHERE id=?',
                (int(prestador_id),))

    def arquivar_prestador(self, prestador_id: int, *, principal=None) -> None:
        self._company_admin(principal)
        with ext.db(self.banco) as conexao:
            conexao.execute(
                'UPDATE prestadores SET ativo=0,excluido=1 WHERE id=?',
                (int(prestador_id),))

    def obter_contato_sindico(self, organizacao_id: int, *, principal=None) -> SindicoContato:
        self._company_admin(principal)
        with ext.db(self.banco) as conexao:
            linha = conexao.execute(
                'SELECT sindico_nome,sindico_telefone FROM v9_organizacoes WHERE id=?',
                (int(organizacao_id),)).fetchone()
        if not linha:
            raise NaoEncontradoError(
                'Organização não encontrada.', 'Síndico')
        return SindicoContato(
            nome=str(linha['sindico_nome'] or ''),
            telefone=str(linha['sindico_telefone'] or ''),
        )

    def _os_read_scope(self, principal):
        """Obtain the verified local identity, never trust a GTK admin flag."""
        if (principal is None or not principal.active
                or principal.organization_id != 'autoseg'
                or type(principal.provider_id) is not int
                or principal.provider_id <= 0):
            raise PermissionError('Contexto autenticado obrigatório.')
        with ext.db(self.banco) as connection:
            provider = connection.execute(
                'SELECT 1 FROM prestadores WHERE id=? AND ativo=1 AND excluido=0',
                (principal.provider_id,)).fetchone()
            if not provider:
                raise PermissionError('Prestador não encontrado ou inativo.')
            return (None if ext.administrador(connection, principal.provider_id)
                    else principal.provider_id)

    def _company_actor(self, principal=None, *, permission='provider.manage.all'):
        actor = self._local_actor(principal if principal is not None
                                  else self._principal)
        from officina.application.policy import load_policy
        if not load_policy().allows(actor.role, permission):
            raise PermissionError('Configuração restrita ao administrador.')
        return actor

    def _company_admin(self, principal=None):
        return self._company_actor(principal, permission='provider.manage.all')

    def listar_relatorios(self, termo: str = '', *, principal=None) -> list[RelatorioOS]:
        scope = self._os_read_scope(principal)
        busca = str(termo or '').casefold().strip()
        resultado = []
        rows = (ordens_repo.listar_relatorios(self.banco) if scope is None
                else ordens_repo.listar_relatorios_scoped(self.banco, scope))
        for linha in rows:
            texto = ' '.join(str(linha[chave] or '') for chave in (
                'numero_os', 'cliente', 'status')).casefold()
            if busca and busca not in texto:
                continue
            resultado.append(RelatorioOS(
                id=int(linha['id']),
                numero_os=str(linha['numero_os'] or ''),
                cliente=str(linha['cliente'] or ''),
                status=str(linha['status'] or ''),
                valor_total=float(linha['valor_total'] or 0),
            ))
        return resultado

    def listar_historico(self, termo: str = '', *, principal=None) -> list[HistoricoOS]:
        scope = self._os_read_scope(principal)
        filter_sql = ('' if scope is None else ' AND ' +
                      ordens_repo._INVOLVED.replace('o.id', 'os.id'))
        filter_params = () if scope is None else (scope, scope)
        busca = str(termo or '').strip()
        with ext.db(self.banco) as conexao:
            if busca:
                registros = conexao.execute(
                    """SELECT os.id,os.numero_os,c.nome cliente,os.data_conclusao,
                              os.valor_total,os.forma_pagamento,os.status,
                              (SELECT COUNT(*) FROM os_documentos d
                                 WHERE d.os_id=os.id AND d.tipo='relatorio_pdf') pdfs
                       FROM ordens_servico os JOIN clientes c ON c.id=os.cliente_id
                       WHERE os.status IN ('Concluída','Cancelada','Não realizada')
                         AND (os.numero_os LIKE ? OR c.nome LIKE ? OR os.descricao LIKE ?)
""" + filter_sql + " ORDER BY os.id DESC",
                    (f'%{busca}%', f'%{busca}%', f'%{busca}%') + filter_params).fetchall()
            else:
                registros = conexao.execute(
                    """SELECT os.id,os.numero_os,c.nome cliente,os.data_conclusao,
                              os.valor_total,os.forma_pagamento,os.status,
                              (SELECT COUNT(*) FROM os_documentos d
                                 WHERE d.os_id=os.id AND d.tipo='relatorio_pdf') pdfs
                       FROM ordens_servico os JOIN clientes c ON c.id=os.cliente_id
                       WHERE os.status IN ('Concluída','Cancelada','Não realizada')
""" + filter_sql + " ORDER BY os.id DESC", filter_params).fetchall()
        return [HistoricoOS(
            id=int(linha['id']),
            numero_os=str(linha['numero_os'] or ''),
            cliente=str(linha['cliente'] or ''),
            data_conclusao=str(linha['data_conclusao'] or ''),
            valor_total=float(linha['valor_total'] or 0),
            forma_pagamento=str(linha['forma_pagamento'] or ''),
            status=str(linha['status'] or ''),
            pdf_disponivel=bool(linha['pdfs']),
        ) for linha in registros]

    def resumo_historico(self, *, principal=None) -> ResumoHistorico:
        scope = self._os_read_scope(principal)
        where_sql = '' if scope is None else ' WHERE ' + ordens_repo._INVOLVED
        params = () if scope is None else (scope, scope)
        with ext.db(self.banco) as conexao:
            linha = conexao.execute(
                """SELECT COUNT(*) total,
                          COALESCE(SUM(status='Aberta'),0) abertas,
                          COALESCE(SUM(status='Iniciada'),0) iniciadas,
                          COALESCE(SUM(status='Pendente'),0) pendentes,
                          COALESCE(SUM(status='Concluída'),0) concluidas,
                          COALESCE(SUM(CASE WHEN status='Concluída' THEN valor_total ELSE 0 END),0) valor_concluido,
                          COALESCE(SUM(CASE WHEN status IN ('Aberta','Iniciada','Pendente') THEN valor_total ELSE 0 END),0) valor_aberto
                   FROM ordens_servico o""" + where_sql, params).fetchone()
        return ResumoHistorico(
            total=int(linha['total'] or 0),
            abertas=int(linha['abertas'] or 0),
            iniciadas=int(linha['iniciadas'] or 0),
            pendentes=int(linha['pendentes'] or 0),
            concluidas=int(linha['concluidas'] or 0),
            valor_concluido=float(linha['valor_concluido'] or 0),
            valor_aberto=float(linha['valor_aberto'] or 0),
        )

    def painel_pj(self, *, principal=None) -> tuple[list[ChamadoPJ], list[OrganizacaoPJ],
                                 list[VinculoPJ]]:
        self._company_admin(principal)
        with ext.db(self.banco) as conexao:
            chamados = conexao.execute(
                """SELECT h.id,h.os_id,o.nome organizacao,u.nome solicitante,h.status,h.descricao
                   FROM v9_chamados h JOIN v9_organizacoes o ON o.id=h.organizacao_id
                   JOIN v9_usuarios u ON u.id=h.usuario_id ORDER BY h.id DESC LIMIT 300""").fetchall()
            organizacoes = conexao.execute(
                "SELECT id,nome,tipo,situacao,cliente_id FROM v9_organizacoes "
                "WHERE mesclado_em IS NULL ORDER BY nome").fetchall()
            vinculos = conexao.execute(
                """SELECT v.id,o.nome organizacao,u.nome pessoa,v.papel
                   FROM v9_vinculos v JOIN v9_organizacoes o ON o.id=v.organizacao_id
                   JOIN v9_usuarios u ON u.id=v.usuario_id
                   WHERE v.situacao='Pendente' ORDER BY v.id DESC""").fetchall()
        return (
            [ChamadoPJ(
                id=int(linha['id']),
                os_id=int(linha['os_id']) if linha['os_id'] else None,
                organizacao=str(linha['organizacao'] or ''),
                solicitante=str(linha['solicitante'] or ''),
                status=str(linha['status'] or ''),
                descricao=str(linha['descricao'] or ''),
            ) for linha in chamados],
            [OrganizacaoPJ(
                id=int(linha['id']),
                nome=str(linha['nome'] or ''),
                tipo=str(linha['tipo'] or ''),
                situacao=str(linha['situacao'] or ''),
                cliente_id=int(linha['cliente_id']) if linha['cliente_id'] else None,
            ) for linha in organizacoes],
            [VinculoPJ(
                id=int(linha['id']),
                organizacao=str(linha['organizacao'] or ''),
                pessoa=str(linha['pessoa'] or ''),
                papel=str(linha['papel'] or ''),
            ) for linha in vinculos],
        )

    def _require_company_finance(self, principal):
        if self._os_read_scope(principal) is not None:
            raise PermissionError('Financeiro da empresa restrito aos administradores.')

    def financeiro_pessoal(self, *, principal=None) -> dict:
        from officina.application.finance_masks import personal_finance
        return personal_finance(self.banco, principal)

    def set_finance_mask(self, item_kind, item_key, masked, *, principal=None):
        from officina.application.finance_masks import set_mask
        set_mask(self.banco, principal, item_kind, item_key, masked)

    def resumo_financeiro(self, *, principal=None) -> ResumoFinanceiro:
        self._require_company_finance(principal)
        with ext.db(self.banco) as conexao:
            linha = conexao.execute(
                """SELECT COALESCE(SUM(CASE WHEN status='Aguardando pagamento' THEN valor ELSE 0 END),0) pendente,
                          COALESCE(SUM(CASE WHEN status='Recebido' THEN valor ELSE 0 END),0) recebido
                   FROM financeiro""").fetchone()
        return ResumoFinanceiro(
            a_receber=float(linha['pendente'] or 0),
            recebido=float(linha['recebido'] or 0),
        )

    def listar_financeiro(
        self, termo: str = '', *, principal=None
    ) -> list[LancamentoFinanceiro]:
        self._require_company_finance(principal)
        with ext.db(self.banco) as conexao:
            registros = conexao.execute(
                """SELECT f.id,os.numero_os,c.nome cliente,f.valor,f.forma_pagamento,
                          f.status,f.vencimento
                   FROM financeiro f JOIN ordens_servico os ON os.id=f.os_id
                   JOIN clientes c ON c.id=f.cliente_id ORDER BY f.id DESC""").fetchall()
        busca = str(termo or '').casefold().strip()
        resultado = []
        for linha in registros:
            texto = ' '.join(str(linha[chave] or '') for chave in (
                'numero_os', 'cliente', 'forma_pagamento', 'status', 'vencimento'
            )).casefold()
            if busca and busca not in texto:
                continue
            resultado.append(LancamentoFinanceiro(
                id=int(linha['id']),
                numero_os=str(linha['numero_os'] or ''),
                cliente=str(linha['cliente'] or ''),
                valor=float(linha['valor'] or 0),
                forma_pagamento=str(linha['forma_pagamento'] or ''),
                status=str(linha['status'] or ''),
                vencimento=str(linha['vencimento'] or ''),
            ))
        return resultado

    def marcar_recebido(self, lancamento_id: int, *, principal=None) -> None:
        self._os_read_scope(principal)
        neg.financeiro_receber(self.banco, int(lancamento_id),
                               principal.provider_id)

    def definir_vencimento(self, lancamento_id: int, vencimento: str,
                          *, principal=None) -> str:
        self._os_read_scope(principal)
        return neg.financeiro_definir_vencimento(
            self.banco, int(lancamento_id), principal.provider_id, vencimento)

    def resumo_portal(self, *, principal=None) -> ResumoPortal:
        self._company_admin(principal)
        dados = ordens_repo.resumo_portal(self.banco)
        return ResumoPortal(
            total=dados['total'],
            andamento=dados['andamento'],
            concluidas=dados['concluidas'],
        )

    def listar_solicitacoes_portal(
        self, limite: int = 50, *, principal=None
    ) -> list[SolicitacaoPortal]:
        self._company_admin(principal)
        return [
            SolicitacaoPortal(
                id=int(linha['id']),
                numero_os=str(linha.get('numero_os') or ''),
                cliente=str(linha.get('cliente') or ''),
                data_abertura=str(linha.get('data_abertura') or ''),
                urgencia=str(linha.get('urgencia') or 'Normal'),
                status=str(linha.get('status') or ''),
            )
            for linha in ordens_repo.listar_solicitacoes_portal(
                self.banco, limite=limite)
        ]

    def obter_cliente_ativo(self, cliente_id: int) -> ClienteOpcao | None:
        registro = clientes_core.obter(cliente_id, banco=self.banco)
        if registro is None:
            return None
        campos = dict(registro.get('fields') or {})
        if str(campos.get('status') or '') == 'Inativo':
            return None
        return ClienteOpcao(
            id=int(registro.get('id') or 0),
            nome=str(campos.get('nome') or ''),
        )

    def obter_cliente_ativo_por_documento(
        self, documento: str
    ) -> ClienteOpcao | None:
        digitos = cad9.digitos(documento)
        with ext.db(self.banco) as conexao:
            linha = conexao.execute(
                """SELECT id,nome FROM clientes
                   WHERE status!='Inativo' AND replace(
                       replace(replace(replace(documento,'.',''),'/',''),'-',''),' ','')=?
                   LIMIT 1""", (digitos,)).fetchone()
        if not linha:
            return None
        return ClienteOpcao(id=int(linha['id']), nome=str(linha['nome'] or ''))

    def url_whatsapp_chamado(self, chamado_id: int,
                             link_publico: str = '') -> dict:
        url, destino = cad9.url_whatsapp(
            self.banco, int(chamado_id), str(link_publico or ''))
        return {'url': url, 'destino': destino}

    def analisar_chamado(self, chamado_id: int, decisao: str,
                         observacao: str = '', *, principal=None) -> None:
        self._company_admin(principal)
        cad9.analisar(self.banco, int(chamado_id), 'Desktop AUTOSEG',
                      str(decisao), str(observacao or ''))

    def confirmar_chamado(self, chamado_id: int, confirmacao: str, *, principal=None) -> None:
        self._company_admin(principal)
        cad9.confirmar(self.banco, int(chamado_id),
                       'Desktop AUTOSEG — ' + str(confirmacao).strip(), True)

    def gerar_os_chamado(self, chamado_id: int, *, principal=None) -> int:
        self._company_admin(principal)
        return int(cad9.gerar_os(self.banco, int(chamado_id),
                                 'Desktop AUTOSEG'))

    def validar_organizacao(self, organizacao_id: int,
                            cliente_id: int, *, principal=None) -> None:
        self._company_admin(principal)
        cad9.validar_organizacao(
            self.banco, int(organizacao_id), int(cliente_id),
            'Desktop AUTOSEG')

    def atualizar_sindico(self, organizacao_id: int, nome: str,
                          telefone: str, *, principal=None) -> None:
        self._company_admin(principal)
        cad9.atualizar_sindico(
            self.banco, int(organizacao_id), str(nome or ''),
            str(telefone or ''), 'Desktop AUTOSEG')

    def mesclar_organizacoes(self, origem: int, destino: int, *, principal=None) -> None:
        self._company_admin(principal)
        cad9.mesclar_organizacoes(
            self.banco, int(origem), int(destino), 'Desktop AUTOSEG')

    def alterar_vinculo(self, vinculo_id: int, aprovar: bool, *, principal=None) -> None:
        self._company_admin(principal)
        cad9.alterar_vinculo(
            self.banco, int(vinculo_id), bool(aprovar), 'Desktop AUTOSEG')

    def _local_actor(self, principal):
        scope = self._os_read_scope(principal)
        return replace(principal, role='admin' if scope is None else 'employee')

    def _authorize_os(self, os_id, action, *, principal=None, authorize=None):
        if authorize is not None:
            return authorize
        actor = self._local_actor(principal)
        from officina.application import work_item_access as access
        def check(connection):
            access.require_work_item_locked(connection, actor, int(os_id), action)
        return check

    def _read_os(self, os_id, principal, action='view'):
        actor = self._local_actor(principal)
        from officina.application import work_item_access as access
        access.require_read_work_item(self.banco, actor, int(os_id))
        if action != 'view':
            access.require_work_item(self.banco, actor, int(os_id), action)

    def salvar_os(self, dados: OSInput, *, authorize=None, principal=None) -> OSResultado:
        from officina.application.os_write import salvar_os
        # The API supplies an authenticated principal and a transaction-local
        # callback. Defer its *live* provider check to the locked writer so a
        # post-preflight revocation is reported as a hidden resource (404).
        # Authorize-only local callers may use a bound identity, never an
        # unbound callback in place of a principal.
        if authorize is not None and principal is not None:
            actor = principal
        else:
            actor = self._local_actor(principal if principal is not None
                                      else self._principal)
        if authorize is None:
            if dados.os_id is None:
                from officina.application.work_item_access import require_create
                require_create(self.banco, actor)
            else:
                action = ('conclude' if dados.acao == 'Concluída'
                          else 'cancel' if dados.acao == 'Cancelada' else 'edit')
                authorize = self._authorize_os(dados.os_id, action, principal=actor)
        try:
            return salvar_os(self.banco, dados, authorize=authorize,
                             principal=actor)
        except ValidacaoError:
            raise
        except ValueError as erro:
            raise ValidacaoError(str(erro)) from erro

    def contexto_os(self, os_id: int | None = None, *, principal=None) -> dict:
        actor = self._local_actor(principal)
        if os_id is not None:
            self._read_os(os_id, actor)
        from officina.application.desktop_context import contexto_os
        payload = contexto_os(self.banco, os_id)
        if actor.role != 'admin':
            from officina.integration.clientes import buscar_para_criacao_os
            permitidos = buscar_para_criacao_os('', banco=self.banco,
                                                provider_id=actor.provider_id)
            ids = {int(row['id']) for row in permitidos}
            payload['clientes'] = [row for row in payload['clientes'] if int(row['id']) in ids]
        if os_id is not None:
            from officina.application.work_rateio_service import contexto as c2_contexto
            payload['c2'] = c2_contexto(self.banco, os_id, actor)
        return payload

    def definir_rateio_os(self, os_id: int, tecnico_id: int, valor: str,
                         *, principal=None, authorize=None) -> int:
        from officina.application.work_rateio_service import definir
        actor = principal if principal is not None else self._local_actor(self._principal)
        return definir(self.banco, actor, os_id, tecnico_id, valor,
                       authorize=authorize)

    def contar_anexos_os(self, os_id: int, *, principal=None) -> int:
        self._read_os(os_id, principal)
        from officina.application.desktop_context import contar_anexos_os
        return contar_anexos_os(self.banco, os_id)

    def contexto_atribuicao(self, os_id: int, *, principal=None) -> dict:
        self._read_os(os_id, principal, 'assign')
        from officina.application.desktop_context import contexto_atribuicao
        payload = contexto_atribuicao(self.banco, os_id)
        if self._os_read_scope(principal) is not None:
            payload['prestadores'] = [p for p in payload['prestadores']
                                      if p['id'] == principal.provider_id]
        return payload

    def documento_prestador(self, prestador_id: int) -> str:
        from officina.application.desktop_context import documento_prestador
        return documento_prestador(self.banco, prestador_id)

    def contexto_responsavel(self, *, principal=None) -> dict:
        self._company_admin(principal)
        from officina.application.desktop_context import contexto_responsavel
        return contexto_responsavel(self.banco)

    def contexto_os_rapida(self, *, principal=None) -> dict:
        actor = self._local_actor(principal if principal is not None else self._principal)
        from officina.application.desktop_context import contexto_os_rapida
        items = contexto_os_rapida(self.banco)
        if actor.role != 'admin':
            from officina.integration.clientes import buscar_para_criacao_os
            allowed = buscar_para_criacao_os('', banco=self.banco,
                                             provider_id=actor.provider_id)
            allowed_ids = {int(row['id']) for row in allowed}
            items['clientes'] = [row for row in items['clientes']
                                if row['id'] in allowed_ids]
            items['prestadores'] = [p for p in items['prestadores']
                                   if p['id'] == actor.provider_id]
        return items

    def contexto_movimento_empresa(self, *, principal=None) -> dict:
        self._company_admin(principal)
        from officina.application.desktop_context import contexto_movimento_empresa
        return contexto_movimento_empresa(self.banco)

    def listar_clientes(self, termo: str = '', *, principal=None) -> list[ClienteResumo]:
        from officina.application.customer_reads import listar_clientes_scoped
        return listar_clientes_scoped(self.banco, principal, termo)

    def obter_cliente(self, cliente_id: int, *, principal=None) -> Cliente | None:
        from officina.application.customer_reads import obter_cliente_scoped
        return obter_cliente_scoped(self.banco, principal, cliente_id)

    def desativar_cliente(self, cliente_id: int, motivo: str = '', *, principal=None) -> None:
        # `motivo` stays in the transport contract; the history records the
        # authenticated administrator, not a caller-supplied string.
        cad9.desativar_cliente(self.banco, int(cliente_id), principal=principal)

    def excluir_cliente(self, cliente_id: int, *, principal=None) -> None:
        neg.cliente_excluir(self.banco, int(cliente_id),
                            principal.provider_id if principal is not None else None,
                            principal=principal)

    def mesclar_clientes(self, origem_id: int, destino_id: int, *, principal=None) -> None:
        cad9.mesclar_clientes(self.banco, int(origem_id), int(destino_id),
                             principal=principal)

    def definir_senha_cliente(self, cliente_id: int, senha: str | None = None, *, principal=None) -> str:
        return fluxo.definir_senha_cliente(self.banco, int(cliente_id), senha, principal=principal)

    def atribuir_os(self, os_id: int, prestador_id: int, *, authorize=None, principal=None) -> bool:
        check = self._authorize_os(os_id, 'assign', principal=principal, authorize=authorize)
        return bool(ext.atribuir(self.banco, int(os_id), int(prestador_id),
                                 ator='Desktop AUTOSEG', authorize=check))

    def desatribuir_os(self, os_id: int, *, authorize=None, principal=None) -> bool:
        check = self._authorize_os(os_id, 'assign', principal=principal, authorize=authorize)
        return bool(ext.desatribuir(self.banco, int(os_id),
                                    ator='Desktop AUTOSEG', authorize=check))

    def iniciar_os(self, os_id: int, *, authorize=None, principal=None) -> None:
        authorize = self._authorize_os(os_id, 'start', principal=principal,
                                       authorize=authorize)
        with ext.db(self.banco) as connection:
            connection.execute('BEGIN IMMEDIATE')
            authorize(connection)
            return aten.iniciar(self.banco, int(os_id), connection=connection)

    def assumir_os(self, os_id: int, *, authorize=None, principal=None) -> bool:
        actor = self._local_actor(principal)
        check = self._authorize_os(os_id, 'assume', principal=actor,
                                   authorize=authorize)
        return bool(ext.assumir(self.banco, int(os_id), actor.provider_id,
                                authorize=check))

    def em_rota_os(self, os_id: int, *, authorize=None, principal=None) -> bool:
        actor = self._local_actor(principal)
        check = self._authorize_os(os_id, 'start', principal=actor,
                                   authorize=authorize)
        return bool(ext.marcar_em_rota(self.banco, int(os_id), actor.provider_id,
                                      authorize=check))

    def arquivar_os(self, os_id: int, *, authorize=None, principal=None) -> bool:
        actor = self._local_actor(principal)
        check = self._authorize_os(os_id, 'archive', principal=actor,
                                   authorize=authorize)
        return bool(ext.arquivar_os(self.banco, int(os_id), actor.provider_id,
                                    ator='Desktop AUTOSEG', authorize=check))

    def reabrir_os(self, os_id: int, *, authorize=None, principal=None) -> bool:
        actor = self._local_actor(principal)
        with ext.db(self.banco) as connection:
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute('SELECT status,arquivada,cliente_id FROM ordens_servico '
                                     'WHERE id=?', (int(os_id),)).fetchone()
            if (row is None or row['arquivada']
                    or row['status'] not in ('Concluída', 'Cancelada', 'Não realizada')):
                raise PermissionError('OS indisponível para reabertura.')
            check = self._authorize_os(os_id, 'reopen', principal=actor,
                                       authorize=authorize)
            check(connection)
            customer = connection.execute('SELECT status FROM clientes WHERE id=?',
                                          (row['cliente_id'],)).fetchone()
            if customer is None or customer['status'] in ('A definir', 'Inativo'):
                raise ValueError('Cliente da OS precisa estar ativo para reabrir.')
            connection.execute("UPDATE ordens_servico SET status='Aberta',data_conclusao=NULL,"
                               'atualizado_em=? WHERE id=?', (ext.agora(), int(os_id)))
            connection.execute('UPDATE os_atendimentos SET iniciado_em=NULL,'
                               "iniciado_por=NULL,ator_inicio='',atualizado_em=? "
                               'WHERE os_id=?', (ext.agora(), int(os_id)))
            connection.execute('DELETE FROM produtividade_deslocamentos WHERE os_id=?',
                               (int(os_id),))
            ext.evento(connection, int(os_id), 'OS reaberta',
                       'Situação alterada para Aberta.', actor.provider_id,
                       'Desktop AUTOSEG')
        return True

    def atribuir_responsavel(self, organizacao_id: int, usuario_id: int, *, principal=None) -> str:
        self._company_admin(principal)
        return cad9.atribuir_responsavel(
            self.banco, int(organizacao_id), int(usuario_id),
            'Desktop AUTOSEG')

    def remover_responsavel(self, organizacao_id: int, *, principal=None) -> None:
        self._company_admin(principal)
        cad9.remover_responsavel(self.banco, int(organizacao_id),
                                 'Desktop AUTOSEG')

    def criar_prestador(self, dados: Mapping[str, Any], *, principal=None) -> int:
        self._company_admin(principal)
        return int(ext.cadastrar(
            self.banco,
            nome=str(dados.get('nome') or ''),
            email=str(dados.get('email') or ''),
            senha=str(dados.get('senha') or ''),
            telefone=str(dados.get('telefone') or ''),
            documento=str(dados.get('documento') or ''),
            especialidade=str(dados.get('especialidade') or '')))

    def obter_cadastro_prestador(self, prestador_id: int, *, principal=None) -> dict:
        self._company_admin(principal)
        return ext.obter_cadastro_prestador(self.banco, int(prestador_id))

    def atualizar_prestador(self, prestador_id: int, dados: Mapping[str, Any],
                           *, principal=None) -> dict:
        self._company_admin(principal)
        return ext.atualizar_cadastro_prestador(self.banco, int(prestador_id), dict(dados))

    def redefinir_senha_prestador(self, prestador_id: int, senha: str, *, principal=None) -> None:
        self._company_admin(principal)
        ext.redefinir_senha_prestador_desktop(
            self.banco, int(prestador_id), str(senha))

    def obter_config_prestador(self, prestador_id: int, *, principal=None) -> dict:
        self._company_admin(principal)
        return dict(ext.obter_config_prestador(self.banco, int(prestador_id)))

    def salvar_config_prestador(self, prestador_id: int,
                                dados: Mapping[str, Any], *, principal=None) -> None:
        self._company_admin(principal)
        ext.salvar_config_prestador(self.banco, int(prestador_id), dict(dados))

    def definir_documento_prestador(self, prestador_id: int,
                                    documento: str, *, principal=None) -> str:
        self._company_admin(principal)
        return ext.definir_documento_prestador(
            self.banco, int(prestador_id), str(documento))

    def publicar_pdf(self, os_id: int, *, authorize=None, principal=None) -> str:
        check = self._authorize_os(os_id, 'publish', principal=principal, authorize=authorize)
        return str(fluxo.publicar_relatorio(self.banco, int(os_id),
                                           authorize=check))

    def preparar_email(self, os_id: int, *, authorize=None, principal=None) -> str:
        authorize = self._authorize_os(os_id, 'send', principal=principal, authorize=authorize)
        def prepare():
            publicado = fluxo.ultimo_documento(self.banco, int(os_id))
            if not publicado:
                raise ValueError('Esta OS não possui PDF publicado.')
            pdf = fluxo.validar_pdf_publicado(publicado)
            return str(ext.criar_email_rascunho(self.banco, int(os_id), pdf))
        if authorize is None:
            return prepare()
        with ext.db(self.banco) as connection:
            connection.execute('BEGIN IMMEDIATE')
            authorize(connection)
            return prepare()

    def preparar_nota(self, os_id: int, *, authorize=None, principal=None) -> str:
        authorize = self._authorize_os(os_id, 'send', principal=principal, authorize=authorize)
        with ext.db(self.banco) as connection:
            connection.execute('BEGIN IMMEDIATE')
            authorize(connection)
            return str(ext.criar_rascunho_fiscal(self.banco, int(os_id)))

    def pdf_publicado(self, os_id: int, *, principal=None) -> str:
        self._read_os(os_id, principal)
        publicado = fluxo.ultimo_documento(self.banco, int(os_id))
        if not publicado:
            fluxo.recuperar_relatorios_antigos(self.banco, os_id=int(os_id))
            publicado = fluxo.ultimo_documento(self.banco, int(os_id))
        if not publicado:
            raise ValueError('PDF ainda não encontrado. Use Republicar PDF.')
        return str(fluxo.validar_pdf_publicado(publicado))

    def listar_materiais_estoque(self, ativos: bool = False, *, principal=None) -> list[dict]:
        self._company_actor(principal, permission='stock.view')
        return [dict(item) for item in estoque.listar(
            self.banco, ativos=bool(ativos))]

    def catalogo_listar(self, ativos: bool = False) -> list[dict]:
        return [dict(item) for item in catalogo.listar(
            self.banco, ativos=bool(ativos))]

    def catalogo_obter(self, servico_id: int) -> dict | None:
        return catalogo.obter(self.banco, int(servico_id))

    def catalogo_salvar(self, dados: Mapping[str, Any],
                        servico_id: int | None = None, *, principal=None) -> int:
        self._company_admin(principal)
        return int(catalogo.salvar(
            self.banco, dict(dados),
            None if servico_id is None else int(servico_id)))

    def catalogo_excluir(self, servico_id: int, *, principal=None) -> None:
        self._company_admin(principal)
        catalogo.excluir(self.banco, int(servico_id))

    def catalogo_definir_ativo(self, servico_id: int, ativo: bool, *, principal=None) -> None:
        self._company_admin(principal)
        acao = catalogo.reativar if ativo else catalogo.arquivar
        acao(self.banco, int(servico_id))

    def catalogo_salvar_grupo(self, service_id: int, dados: Mapping[str, Any],
                              group_id: int | None = None, *, principal=None) -> int:
        self._company_admin(principal)
        return int(catalogo.salvar_grupo(
            self.banco, int(service_id), dict(dados),
            None if group_id is None else int(group_id)))

    def catalogo_salvar_opcao(self, service_id: int, group_id: int,
                              dados: Mapping[str, Any],
                              option_id: int | None = None, *, principal=None) -> int:
        self._company_admin(principal)
        return int(catalogo.salvar_opcao(
            self.banco, int(service_id), int(group_id), dict(dados),
            None if option_id is None else int(option_id)))

    def catalogo_desativar_grupo(self, service_id: int, group_id: int, *,
                                 principal=None) -> None:
        self._company_admin(principal)
        catalogo.desativar_grupo(self.banco, int(service_id), int(group_id))

    def catalogo_desativar_opcao(self, service_id: int, group_id: int,
                                 option_id: int, *, principal=None) -> None:
        self._company_admin(principal)
        catalogo.desativar_opcao(self.banco, int(service_id), int(group_id),
                                 int(option_id))

    def estoque_cadastrar(self, dados: Mapping[str, Any],
                          produto_id: int | None = None, *, principal=None) -> int:
        self._company_admin(principal)
        return int(estoque.cadastrar(
            self.banco,
            nome=str(dados.get('nome') or ''),
            sku=str(dados.get('sku') or ''),
            unidade=str(dados.get('unidade') or 'un'),
            custo=dados.get('custo', '0'),
            venda=dados.get('venda', '0'),
            minimo=dados.get('minimo', '0'),
            identificador=None if produto_id is None else int(produto_id)))

    def estoque_obter(self, produto_id: int, *, principal=None) -> dict | None:
        self._company_actor(principal, permission='stock.view')
        alvo = int(produto_id)
        return next((dict(item) for item in estoque.listar(self.banco)
                     if int(item['id']) == alvo), None)

    def estoque_ajuste(self, produto_id: int, delta, motivo: str, *, principal=None) -> None:
        self._company_admin(principal)
        estoque.ajuste(self.banco, int(produto_id), delta, str(motivo or ''),
                       ator='Desktop')

    def estoque_movimentos(self, produto_id: int,
                           limite: int = 300, *, principal=None) -> list[dict]:
        self._company_actor(principal, permission='stock.view')
        return [dict(item) for item in estoque.movimentos(
            self.banco, int(produto_id), int(limite))]

    def estoque_excluir(self, produto_id: int, *, principal=None) -> str:
        self._company_admin(principal)
        return estoque.excluir(self.banco, int(produto_id))

    def estoque_importar_lote(self, materiais: list[Mapping[str, Any]], *, principal=None) -> dict:
        self._company_admin(principal)
        ids = estoque.importar_lote(self.banco, list(materiais))
        return {'ids': list(ids or []), 'total': len(ids or [])}

    def empresa_resumo(self, *, principal=None) -> dict:
        self._company_admin(principal)
        return dict(empresa.resumo(self.banco))

    def empresa_listar(self, *, principal=None) -> list[dict]:
        self._company_admin(principal)
        return [dict(item) for item in empresa.listar(self.banco)]

    def empresa_registrar(self, dados: Mapping[str, Any], *, principal=None) -> int:
        self._company_admin(principal)
        return int(empresa.registrar(
            self.banco,
            tipo=dados.get('tipo', ''),
            descricao=dados.get('descricao', ''),
            valor=dados.get('valor', '0'),
            data=dados.get('data', ''),
            prestador_id=dados.get('prestador_id'),
            os_id=dados.get('os_id'),
            categoria=dados.get('categoria', ''),
            finalidade=dados.get('finalidade', ''),
            observacao=dados.get('observacao', ''),
            criado_por='Desktop AUTOSEG'))

    def empresa_arquivar(self, movimento_id: int, *, principal=None) -> None:
        self._company_admin(principal)
        empresa.arquivar(self.banco, int(movimento_id), ator='Desktop AUTOSEG')

    def composicao_config(self, *, principal=None) -> dict:
        self._company_admin(principal)
        composicao.instalar()
        return dict(composicao.carregar())

    def composicao_salvar(self, config: Mapping[str, Any], *, principal=None) -> None:
        self._company_admin(principal)
        composicao.salvar(dict(config))

    def composicao_recalcular(self, *, principal=None) -> dict:
        self._company_admin(principal)
        return dict(composicao.recalcular_tudo(self.banco))

    def prestador_admin(self, prestador_id: int, *, principal=None) -> bool:
        self._company_admin(principal)
        return bool(cad9.prestador_admin(self.banco, int(prestador_id)))

    def definir_admin(self, prestador_id: int, ativo: bool, *, principal=None) -> None:
        self._company_admin(principal)
        cad9.definir_admin(self.banco, int(prestador_id), bool(ativo))

    def salvar_cliente(
        self, cliente_id: int | None, dados: Mapping[str, Any], *, principal=None
    ) -> Cliente:
        try:
            if cliente_id is None:
                from officina.application.work_item_access import require_customer_create_locked
                with ext.db(self.banco) as connection:
                    connection.execute('BEGIN IMMEDIATE')
                    from officina.application.live_provider import resolve as live_provider
                    principal = live_provider(self.banco, principal, connection=connection)
                    require_customer_create_locked(connection, principal)
                    registro = clientes_core.salvar(
                        cliente_id, dict(dados), banco=self.banco, connection=connection)
            else:
                from officina.application import work_item_access as access
                with ext.db(self.banco) as connection:
                    connection.execute('BEGIN IMMEDIATE')
                    from officina.application.live_provider import resolve as live_provider
                    principal = live_provider(self.banco, principal, connection=connection)
                    access.require_customer_write_locked(connection, principal, int(cliente_id))
                    current = connection.execute('SELECT * FROM clientes WHERE id=?',
                                                 (int(cliente_id),)).fetchone()
                    if current is None:
                        raise ValueError('Cliente não encontrado.')
                    from officina.application.customer_form_security import safe_customer_edit
                    payload = safe_customer_edit(self.banco, principal, current, dict(dados),
                                                 connection=connection)
                    registro = clientes_core.salvar(
                        cliente_id, payload, banco=self.banco, connection=connection)
        except clientes_core.ErroCliente as erro:
            raise ValidacaoError(str(erro), erro.titulo) from erro
        except WorkaholicConflictError as erro:
            raise ConflitoError(
                str(erro), 'Cadastro alterado por outra sessão') from erro
        except WorkaholicNotFoundError as erro:
            raise NaoEncontradoError(str(erro), 'Cliente não encontrado') from erro
        except ValueError as erro:
            raise ValidacaoError(str(erro)) from erro
        return self._cliente(registro)

    @staticmethod
    def _capabilities() -> tuple[str, ...]:
        return ('health', 'resumo_inicio', 'os.listar_ativas', 'os.salvar',
                'os.escolha', 'os.atribuicao', 'clientes.contar',
                'prestadores.listar', 'prestadores.alternar',
                'prestadores.arquivar', 'sindico.contato',
                'clientes.ativo', 'clientes.ativo_documento',
                'desktop.contexto_os', 'desktop.contexto_atribuicao',
                'desktop.contexto_responsavel', 'desktop.contexto_os_rapida',
                'desktop.contexto_movimento',
                'historico.listar', 'historico.resumo', 'pj.painel',
                'resumo_financeiro', 'financeiro.listar', 'financeiro.receber',
                'resumo_portal', 'solicitacoes_portal',
                'clientes.listar', 'clientes.obter', 'clientes.salvar',
                'clientes.desativar', 'clientes.excluir', 'clientes.senha',
                'os.atribuir', 'os.desatribuir', 'os.iniciar',
                'responsavel.atribuir', 'responsavel.remover',
                'prestadores.criar', 'prestadores.senha',
                'prestadores.config', 'prestadores.documento',
                'os.pdf.publicar', 'os.pdf.abrir', 'os.email.preparar', 'os.nota.preparar',
                'relatorios.listar',
                'estoque.materiais', 'prestadores.admin',
                'pj.whatsapp', 'pj.analisar', 'pj.confirmar', 'pj.gerar_os',
                'pj.validar', 'pj.sindico', 'pj.mesclar', 'pj.vinculo',
                'catalogo.listar', 'catalogo.obter', 'catalogo.salvar',
                'catalogo.excluir', 'catalogo.ativo',
                'estoque.cadastrar', 'estoque.obter', 'estoque.ajuste',
                'estoque.movimentos', 'estoque.excluir', 'estoque.importar',
                'empresa.resumo', 'empresa.listar', 'empresa.registrar',
                'empresa.arquivar',
                'composicao.config', 'composicao.salvar',
                'composicao.recalcular')

    @staticmethod
    def _resumo(registro) -> ClienteResumo:
        campos = dict(registro.get('fields') or {})
        return ClienteResumo(
            id=int(registro.get('id') or 0),
            nome=str(campos.get('nome') or ''),
            documento=str(campos.get('documento') or ''),
            cidade=str(campos.get('cidade') or ''),
            telefone=str(campos.get('telefone') or ''),
            status=str(campos.get('status') or ''),
            incompleto=bool(campos.get('dados_incompletos'))
            or completude.cliente_faltantes(campos),
        )

    @staticmethod
    def _cliente(registro) -> Cliente:
        campos = dict(registro.get('fields') or {})
        return Cliente(
            id=int(registro.get('id') or 0),
            versao=int(registro.get('version') or 1),
            campos=campos,
            incompleto=bool(campos.get('dados_incompletos'))
            or completude.cliente_faltantes(campos),
        )
