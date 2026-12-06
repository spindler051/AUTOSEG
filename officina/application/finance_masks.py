"""Personal presentation preferences, isolated from the financial ledger."""
from decimal import Decimal, ROUND_HALF_UP

from officina.application.live_provider import resolve
from officina.application.policy import load_policy
from officina.core import prestadores_ext as ext, produtividade_os as prod


def _actor(banco, principal, connection):
    actor = resolve(banco, principal, connection=connection)
    if not load_policy().allows(actor.role, 'finance.view.own'):
        raise PermissionError('Financeiro pessoal indisponível.')
    return actor


def _received_rows(data):
    for row in data['brutos_proprios']:
        amount = int((Decimal(str(row['valor'] or 0)) * 100).quantize(
            Decimal('1'), rounding=ROUND_HALF_UP)) - row['partes_centavos']
        received = row['status'] == 'Recebido'
        yield 'finalizador', str(row['financeiro_id']), row, received, amount if received else 0
    for row in data['receber_de_colegas']:
        paid = row['pago_centavos']
        yield 'rateio', str(row['os_id']), row, paid >= row['valor_centavos'], paid


def personal_finance(banco, principal):
    with ext.db(banco) as connection:
        connection.execute('BEGIN')
        actor = _actor(banco, principal, connection)
        data = prod.financeiro_pessoal(banco, actor.provider_id, connection=connection)
        masks = {(row['item_kind'], row['item_key']) for row in connection.execute(
            'SELECT item_kind,item_key FROM financeiro_mascaras WHERE prestador_id=?',
            (actor.provider_id,))}
        total = 0
        for kind, key, row, received, cents in _received_rows(data):
            row['masked'] = received and (kind, key) in masks
            if not row['masked']:
                total += cents
        data['received_cents'] = total
        return data


def set_mask(banco, principal, item_kind, item_key, masked):
    if (item_kind not in ('finalizador', 'rateio') or type(masked) is not bool
            or not isinstance(item_key, str) or not item_key.isascii()
            or not item_key.isdecimal() or len(item_key) > 19
            or item_key.startswith('0') or int(item_key) > 2**63 - 1):
        raise ValueError('Preferência financeira inválida.')
    with ext.db(banco) as connection:
        connection.execute('BEGIN IMMEDIATE')
        actor = _actor(banco, principal, connection)
        data = prod.financeiro_pessoal(banco, actor.provider_id, connection=connection)
        if not any(kind == item_kind and key == item_key and received
                   for kind, key, _, received, _ in _received_rows(data)):
            raise PermissionError('Lançamento recebido indisponível.')
        params = (actor.provider_id, item_kind, item_key)
        if masked:
            connection.execute('''INSERT INTO financeiro_mascaras
                (prestador_id,item_kind,item_key,masked_em) VALUES(?,?,?,?)
                ON CONFLICT(prestador_id,item_kind,item_key) DO NOTHING''',
                (*params, ext.agora()))
        else:
            connection.execute('DELETE FROM financeiro_mascaras '
                               'WHERE prestador_id=? AND item_kind=? AND item_key=?', params)
