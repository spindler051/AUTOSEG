"""Provider organization-responsibility administration.

The old standalone PF/PJ portal UI was retired. Only the authenticated provider
route to appoint or revoke a síndico/gestor remains, and it always renders
through the current shared shell supplied by the portal handler.
"""
import secrets
from urllib.parse import parse_qs, urlsplit

from officina.core import cadastros_v9 as cad
from officina.core import prestadores_ext as ext


def _ui():
    from flavors.autoseg.modules.portal_prestador import (
        botao, campos_escuros, card, esc, select, tabela, textarea)
    return card, campos_escuros, textarea, select, esc, botao, tabela


def formulario_csrf(s):
    return f'<input type="hidden" name="csrf" value="{s["csrf"]}">'


def verificar_csrf(s, d):
    if not s or not secrets.compare_digest(s['csrf'], str(d.get('csrf', ''))):
        raise PermissionError('Sessão ou formulário inválido.')


def administrar_responsaveis(h, banco, s):
    """Appoint/revoke an explicitly named PF responsible for an organization."""
    card, campos, _textarea, select, esc, botao, tabela = _ui()
    params = parse_qs(urlsplit(h.path).query)
    org_q = str(params.get('org', [''])[0]).strip()[:100]
    pf_q = str(params.get('pf', [''])[0]).strip()[:100]
    with ext.db(banco) as c:
        pid = int(s.get('pid') or 0)
        valid = c.execute(
            'SELECT 1 FROM prestadores WHERE id=? AND ativo=1 AND excluido=0',
            (pid,)).fetchone()
        if not valid:
            raise PermissionError('Prestador autenticado obrigatório.')
        is_admin = bool(ext.administrador(c, pid))
        membership = ''' AND EXISTS (
            SELECT 1 FROM ordens_servico os WHERE os.cliente_id=o.cliente_id
            AND (EXISTS (SELECT 1 FROM os_responsaveis x WHERE x.os_id=os.id
                         AND x.prestador_id=?)
            OR EXISTS (SELECT 1 FROM os_prestadores x WHERE x.os_id=os.id
                       AND x.prestador_id=? AND x.ativo=1)))'''
        query_params = (
            org_q, '%' + org_q + '%',
            '%' + cad.digitos(org_q) + '%' if cad.digitos(org_q) else '\0')
        if not is_admin:
            query_params = query_params + (pid, pid)
        orgs = c.execute(
            '''SELECT o.id,o.nome,o.tipo,o.cnpj,r.usuario_id,u.nome responsavel
               FROM v9_organizacoes o
               LEFT JOIN v9_responsaveis r ON r.organizacao_id=o.id
               LEFT JOIN v9_usuarios u ON u.id=r.usuario_id
               WHERE o.mesclado_em IS NULL
                 AND (?='' OR o.nome LIKE ? OR o.cnpj LIKE ?)'''
            + ('' if is_admin else membership)
            + ' ORDER BY o.nome LIMIT 100', query_params).fetchall()
        pessoas = (c.execute(
            '''SELECT u.id,u.nome,u.cpf,u.cliente_pf_id
               FROM v9_usuarios u WHERE u.ativo=1 AND
               (?='' OR u.nome LIKE ? OR u.cpf LIKE ?)
               ORDER BY u.nome LIMIT 100''',
            (pf_q, '%' + pf_q + '%',
             '%' + cad.digitos(pf_q) + '%' if cad.digitos(pf_q) else '\0')).fetchall()
            if is_admin else ())
    if not is_admin:
        linhas = [(str(x['id']), esc(x['nome']), esc(x['tipo']),
                   esc(x['responsavel'] or 'Não atribuído')) for x in orgs]
        corpo = card('Organizações vinculadas', tabela(
            ['ID', 'Condomínio / Empresa', 'Tipo', 'PF nomeada'], linhas))
        return h.pagina('Responsáveis das organizações vinculadas', corpo, s)
    buscar = (f'<form method="get" action="/organizacoes/responsaveis">'
              + campos('Buscar organização (nome ou CNPJ)', 'org', org_q)
              + campos('Buscar pessoa física (nome ou CPF)', 'pf', pf_q)
              + '<button>Pesquisar</button></form>')
    token = formulario_csrf(s)
    form = (f'<form method="post" action="/organizacoes/responsavel/atribuir" '
            'data-confirm="Confirma esta nomeação? O responsável poderá ver todas as OS da organização.">'
            + token
            + select('Condomínio / empresa', 'org_id',
                     [(x['id'], f'#{x["id"]} {x["nome"]} ({x["tipo"]})') for x in orgs],
                     required=True)
            + select('Pessoa física com login CPF ativo', 'usuario_id',
                     [(x['id'], f'#{x["id"]} {x["nome"]} — CPF final {x["cpf"][-4:]}')
                      for x in pessoas], required=True)
            + '<p class="notice">Somente contas PF com CPF e senha próprios podem receber acesso. '
              'Solicitações feitas pelo cliente nunca concedem o papel automaticamente.</p>'
            + '<button>Nomear síndico / gestor</button></form>')
    linhas = []
    for x in orgs:
        papel = 'Síndico' if x['tipo'] == 'Condomínio' else 'Gestor'
        acao = (
            f'<form method="post" action="/organizacoes/responsavel/remover" '
            'data-confirm="Revogar o acesso a TODAS as OS deste local?">' + token
            + f'<input type="hidden" name="org_id" value="{x["id"]}">'
            + '<button class="danger">Revogar acesso</button></form>'
        ) if x['usuario_id'] else '—'
        linhas.append((str(x['id']), esc(x['nome']), esc(x['tipo']),
                       esc(x['responsavel'] or 'Não atribuído'), papel, acao))
    corpo = card('1. Pesquisar cadastros', buscar) + card('2. Designar uma PF', form)
    corpo += card('3. Acessos atuais — somente nomeações explícitas',
                  tabela(['ID', 'Condomínio / Empresa', 'Tipo', 'PF nomeada',
                          'Papel', 'Revogar'], linhas))
    corpo += botao('Voltar aos clientes', '/clientes', 'secondary')
    return h.pagina('Responsáveis PF e PJ', corpo, s)


def get(h, path, banco, prestador):
    if not prestador:
        raise PermissionError('Prestador autenticado obrigatório.')
    if path in ('/organizacoes/responsaveis', '/clientes/responsaveis'):
        return administrar_responsaveis(h, banco, prestador)
    return None


def post(h, path, d, banco, prestador):
    if not prestador:
        raise PermissionError('Área do prestador restrita.')
    verificar_csrf(prestador, d)
    partes = path.strip('/').split('/')
    if path == '/organizacoes/responsavel/atribuir':
        cad.atribuir_responsavel(banco, int(d['org_id']), int(d['usuario_id']),
                                 'Prestador ' + prestador['nome'])
        return h.redir('/organizacoes/responsaveis')
    if path == '/organizacoes/responsavel/remover':
        cad.remover_responsavel(banco, int(d['org_id']),
                                'Prestador ' + prestador['nome'])
        return h.redir('/organizacoes/responsaveis')
    if len(partes) == 3 and partes[0] == 'clientes' and partes[1].isdigit() and partes[2] == 'desativar':
        from officina.application.object_policy import Principal
        pid = int(prestador['pid'])
        role = 'admin' if prestador.get('admin') else 'employee'
        actor = Principal(pid, role, organization_id='autoseg', provider_id=pid)
        cad.desativar_cliente(banco, int(partes[1]), principal=actor)
        return h.redir('/clientes')
    raise ValueError('Operação desconhecida.')
