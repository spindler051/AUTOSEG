"""Sincroniza materiais usados em OS com o estoque/catálogo de materiais.

- Cria materiais que aparecem em ordens de serviço e ainda não existem no estoque.
- Preenche apenas preços de venda zerados usando o maior valor unitário não zero
  encontrado no histórico de OS. Não sobrescreve preços já cadastrados.
"""
from __future__ import annotations

from officina.core import estoque_materiais as estoque
from officina.core import prestadores_ext as ext


def _normalizado(nome):
    return estoque._chave(nome)


def sincronizar(banco):
    with ext.db(banco) as c:
        usados = c.execute(
            '''SELECT item, MAX(COALESCE(NULLIF(unidade,''), 'un')) AS unidade,
                      MAX(CASE WHEN COALESCE(valor_unitario,0) > 0
                               THEN valor_unitario
                               WHEN COALESCE(valor_total,0) > 0 THEN valor_total
                               ELSE 0 END) AS maior_valor
                 FROM materiais_os
                WHERE TRIM(COALESCE(item,'')) <> ''
                GROUP BY lower(trim(item))
                ORDER BY item''').fetchall()
        existentes = c.execute(
            'SELECT id,nome,unidade,venda_centavos FROM estoque_produtos ORDER BY id'
        ).fetchall()
        mapa = {_normalizado(row['nome']): row for row in existentes}
        criados, atualizados = [], []
        for row in usados:
            nome = str(row['item'] or '').strip()
            chave = _normalizado(nome)
            if not chave:
                continue
            alvo = mapa.get(chave)
            if alvo is None:
                for existente_chave, existente in mapa.items():
                    if existente_chave and (chave in existente_chave or existente_chave in chave):
                        alvo = existente
                        break
            valor = float(row['maior_valor'] or 0)
            if alvo is None:
                venda = int(round(valor * 100)) if valor > 0 else 0
                unidade = str(row['unidade'] or 'un').strip()[:15] or 'un'
                c.execute(
                    '''INSERT INTO estoque_produtos
                       (nome,chave,unidade,venda_centavos,criado_em,atualizado_em)
                       VALUES(?,?,?,?,?,?)''',
                    (nome, chave, unidade, venda, ext.agora(), ext.agora()))
                criados.append((nome, venda))
                mapa[chave] = {'id': c.lastrowid, 'nome': nome,
                               'unidade': unidade, 'venda_centavos': venda}
            elif int(alvo['venda_centavos'] or 0) == 0 and valor > 0:
                venda = int(round(valor * 100))
                c.execute(
                    'UPDATE estoque_produtos SET venda_centavos=?, atualizado_em=? WHERE id=?',
                    (venda, ext.agora(), int(alvo['id'])))
                atualizados.append((str(alvo['nome']), venda))
                mapa[chave] = dict(alvo, venda_centavos=venda)
    return {'criados': criados, 'atualizados': atualizados, 'materiais_os': len(usados)}


if __name__ == '__main__':
    import os
    banco = os.environ.get('GESTAO_BANCO') or os.environ.get('AUTOSEG_BANCO')
    if not banco:
        raise SystemExit('Defina GESTAO_BANCO para sincronizar os materiais.')
    resultado = sincronizar(banco)
    print(resultado)
