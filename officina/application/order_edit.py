"""Revision-checked partial updates through the shared service-order writer."""
from __future__ import annotations

from decimal import Decimal
import hashlib
import json

from officina.application import live_provider, os_write_service as writer
from officina.application.work_item_access import require_work_item_locked
from officina.core import composicao, prestadores_ext as ext


REPORT = ('diagnostico', 'execucao', 'resultado')
HEADER = ('descricao', 'tecnico', 'observacoes', 'texto_adicional',
          'forma_pagamento', 'urgencia')
PRICES = ('valor_mao_obra', 'valor_materiais', 'custo_materiais', 'valor_total')
ACTION = {'salvar': 'salvar', 'pendente': 'Pendente',
          'concluir': 'Concluída', 'cancelar': 'Cancelada'}
DELIVERY = {'sem_nota_fiscal', 'sem_destinatario', 'destinatarios'}
CANCELLATION = {'motivo', 'confirmar_numero_os'}
PRICE_FIELDS = {f'{key}_centavos' for key in PRICES}
EDIT_FIELDS = set(HEADER + REPORT) | PRICE_FIELDS | {'materiais', 'tempo_horas'}
STALE = 'A OS foi atualizada. Consulte a OS novamente antes de salvar.'


def _snapshot(connection, actor, number):
    row = connection.execute('SELECT * FROM ordens_servico WHERE numero_os=?',
                             (number,)).fetchone()
    if row is None:
        raise PermissionError('OS indisponível.')
    oid = row['id']
    require_work_item_locked(connection, actor, oid, 'view')

    def one(query):
        return dict(connection.execute(query, (oid,)).fetchone() or {})

    details = one('SELECT diagnostico,execucao,resultado FROM v9_detalhes_os WHERE os_id=?')
    draft = one('SELECT rascunho FROM os_atendimentos WHERE os_id=?')
    closing = one('SELECT situacao,motivo,relatorio FROM os_encerramentos WHERE os_id=?')
    materials = [dict(item) for item in connection.execute(
        '''SELECT item,quantidade,unidade,valor_unitario,valor_total FROM materiais_os
           WHERE os_id=? ORDER BY id''', (oid,))]
    context = one('''SELECT c.nome AS cliente,p.nome AS responsavel,
        s.descricao_original AS solicitacao_original,
        (SELECT COUNT(*) FROM os_notas_fiscais WHERE os_id=o.id) AS notas_fiscais
        FROM ordens_servico o LEFT JOIN clientes c ON c.id=o.cliente_id
        LEFT JOIN os_responsaveis r ON r.os_id=o.id
        LEFT JOIN prestadores p ON p.id=r.prestador_id
        LEFT JOIN os_solicitacoes s ON s.os_id=o.id WHERE o.id=?''')
    # Portal autosaves can share a timestamp and emit no event. Include the
    # actual report, materials and header in the optimistic concurrency check.
    revision_data = [dict(row), details, draft, closing, materials, context,
                     writer._revision(connection, oid), ext.responsavel_atual(connection, oid),
                     one('SELECT versao FROM produtividade_rascunhos WHERE os_id=?'),
                     one('SELECT MAX(id) AS latest FROM os_notas_fiscais WHERE os_id=?')]
    revision = hashlib.sha256(json.dumps(revision_data, sort_keys=True).encode()).hexdigest()
    cents = composicao.centavos_de_reais
    public = {
        'numero_os': str(row['numero_os']), 'status': row['status'],
        'revisao': revision, 'arquivada': bool(row['arquivada']),
        **context, **{key: row[key] or '' for key in HEADER},
        **{key: details.get(key) or '' for key in REPORT},
        'rascunho': draft.get('rascunho') or '', 'encerramento': closing or None,
        **{f'{key}_centavos': cents(row[key]) for key in PRICES},
        'tempo_horas': row['tempo_horas'] or 0,
        'materiais': [
            {'item': m['item'], 'quantidade': m['quantidade'], 'unidade': m['unidade'] or '',
             'valor_unitario_centavos': cents(m['valor_unitario']),
             'valor_total_centavos': cents(m['valor_total'])} for m in materials],
    }
    return row, public


def _read(database, principal, number):
    if not isinstance(number, str) or not number.strip():
        raise ValueError('Informe o número público da OS.')
    with ext.db(database) as connection:
        connection.execute('BEGIN')
        actor = live_provider.resolve(database, principal, connection=connection)
        return _snapshot(connection, actor, number.strip())


def detail(database, principal, number):
    return _read(database, principal, number)[1]


def public_reference(database, principal, oid):
    with ext.db(database) as connection:
        connection.execute('BEGIN')
        actor = live_provider.resolve(database, principal, connection=connection)
        require_work_item_locked(connection, actor, oid, 'view')
        row = connection.execute('SELECT numero_os,status FROM ordens_servico WHERE id=?',
                                 (oid,)).fetchone()
        return {'numero_os': str(row['numero_os']), 'status': row['status']}


def _amount(value):
    if type(value) is not int or not 0 <= value <= 10_000_000_000:
        raise ValueError('Informe um valor inteiro em centavos dentro dos limites.')
    return f'{Decimal(value) / 100:.2f}'


def _quantity(value):
    if type(value) not in (int, float) or not 0 <= value <= 100_000_000:
        raise ValueError('Quantidade ou tempo inválido.')
    return str(value)


def _materials(items):
    if not isinstance(items, list) or len(items) > 100:
        raise ValueError('Informe uma lista de até 100 materiais.')
    fields = {'materiais_presentes': '1', 'material_item[]': [], 'material_unit[]': [],
              'material_qtd[]': [], 'material_unidade[]': []}
    for item in items:
        if (not isinstance(item, dict)
                or item.keys() - {'item', 'quantidade', 'unidade', 'valor_unitario_centavos'}
                or not isinstance(item.get('item'), str) or not item['item'].strip()
                or not isinstance(item.get('unidade', ''), str)
                or len(item.get('unidade', '')) > 40):
            raise ValueError('Material inválido. Informe item e valor unitário em centavos.')
        quantity = item.get('quantidade')
        fields['material_item[]'].append(item['item'])
        fields['material_qtd[]'].append('' if quantity is None else _quantity(quantity))
        fields['material_unidade[]'].append(item.get('unidade', ''))
        fields['material_unit[]'].append(_amount(item.get('valor_unitario_centavos')))
    return fields


def _prices(row, current, changes, fields):
    # The stage history needs the complete form even when the pricing writer
    # will retain the stored composition and material rows.
    preserve = changes.keys().isdisjoint(
        (PRICE_FIELDS - {'custo_materiais_centavos'}) | {'tempo_horas', 'materiais'})
    fields['custo_materiais'] = _amount(changes.get(
        'custo_materiais_centavos', current['custo_materiais_centavos']))
    items = changes.get('materiais', current['materiais'])
    if items and 'valor_materiais_centavos' in changes:
        raise ValueError('Use a lista de materiais ou o valor manual, sem combinar os dois.')
    if 'materiais' not in changes:
        items = [{k: v for k, v in item.items() if k != 'valor_total_centavos'}
                 for item in items]
    fields.update(_materials(items))
    fields['valor_materiais_manual'] = _amount(changes.get(
        'valor_materiais_centavos', 0 if 'materiais' in changes else current['valor_materiais_centavos']))
    fields['valor_mao_obra'] = _amount(changes.get(
        'valor_mao_obra_centavos', current['valor_mao_obra_centavos']))
    fields['tempo_horas'] = _quantity(changes.get('tempo_horas', current['tempo_horas']))
    fields['base_percentuais'] = row['base_percentuais'] or 'total'
    if not preserve:
        fields.update(writer.composition_fields(row['composicao_json']))
    saved = composicao.de_json(row['composicao_json']) or {}
    if 'valor_total_centavos' in changes:
        fields['valor_total_override'] = _amount(changes['valor_total_centavos'])
    elif 'valor_total_override' in saved:
        fields['valor_total_override'] = _amount(current['valor_total_centavos'])
    return preserve


def _delivery(changes):
    skip = changes.get('sem_destinatario', False)
    waive = changes.get('sem_nota_fiscal', False)
    if type(skip) is not bool or type(waive) is not bool:
        raise ValueError('Use verdadeiro ou falso para as dispensas.')
    refs = changes.get('destinatarios')
    if skip:
        if 'destinatarios' in changes:
            raise ValueError('Não combine destinatários com a dispensa de envio.')
    elif (not isinstance(refs, list) or not refs
          or any(ref not in ('cliente', 'sindico', 'administradora') for ref in refs)
          or len(set(refs)) != len(refs)):
        raise ValueError('Escolha os destinatários cadastrados ou confirme sem_destinatario.')
    fields = {'sem_destinatario': '1' if skip else '0', 'sem_nota_fiscal': '1' if waive else '0'}
    if not skip:
        fields.update({'destinatarios_presente': '1', 'destinatario_sel[]': refs})
    return fields


def update(database, principal, *, number, revision, action, changes):
    if not isinstance(action, str) or action not in ACTION:
        raise ValueError('Escolha salvar, pendente, concluir ou cancelar.')
    if not isinstance(revision, str) or not revision:
        raise ValueError('Consulte a OS e informe a revisão atual.')
    allowed = EDIT_FIELDS
    if action == 'concluir':
        allowed = EDIT_FIELDS | DELIVERY
    if action == 'cancelar':
        allowed = CANCELLATION
    if changes.keys() - allowed or (action == 'salvar' and not changes):
        raise ValueError('Campos ausentes ou incompatíveis com a ação escolhida.')
    row, current = _read(database, principal, number)
    if revision != current['revisao']:
        raise ValueError(STALE)
    fields = {'acao_status': ACTION[action], 'cliente_id': str(row['cliente_id']),
              '_versao_os': row['atualizado_em'] or '',
              'modo_envio': 'salvar' if action == 'salvar' else 'encerrar'}
    for key in HEADER + REPORT:
        value = changes.get(key, current[key])
        if not isinstance(value, str) or len(value) > 5000:
            raise ValueError(f'Campo inválido: {key}.')
        fields['v9_' + key if key in REPORT else key] = value.strip()
    if changes.keys().isdisjoint(REPORT) and current['rascunho'] and action != 'concluir':
        fields['relatorio_tecnico'] = current['rascunho']
    if action == 'concluir':
        if not all(fields['v9_' + key] for key in REPORT):
            raise ValueError('Informe diagnóstico, execução e resultado antes de concluir.')
        fields.update(_delivery(changes))
    if action == 'cancelar':
        if (not isinstance(changes.get('motivo'), str) or not changes['motivo'].strip()
                or changes.get('confirmar_numero_os') != current['numero_os']):
            raise ValueError('Informe o motivo e confirme o número da OS para cancelar.')
        fields.update(cancelar_os='1', confirmar_numero_os=changes['confirmar_numero_os'],
                      motivo_encerramento=changes['motivo'])
    preserve = _prices(row, current, changes, fields)

    def guard(connection):
        # Recheck under the writer lock, including edits combined with closure.
        require_work_item_locked(connection, principal, row['id'], 'edit')
        locked, state = _snapshot(connection, principal, current['numero_os'])
        if locked['id'] != row['id'] or state['revisao'] != revision:
            raise ValueError(STALE)

    command = writer.OSCommand.from_web(fields, principal.provider_id, row['id'])
    warning = ''
    try:
        writer.salvar(database, command, principal, authorize=guard, preserve_pricing=preserve)
    except writer.PostCommitEffectError as failure:
        warning = f'OS salva; {failure.effect} sem confirmação. Não repita a operação.'
    result = detail(database, principal, number)
    if warning:
        result['aviso'] = warning
    return result
