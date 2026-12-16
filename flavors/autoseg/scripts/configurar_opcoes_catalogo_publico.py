"""Configura opções/variantes simples no catálogo público (idempotente)."""
from __future__ import annotations

from officina.core import catalogo_servicos as catalogo
from officina.core import catalogo_publico_taxonomia as taxonomia

CAIXA = [
    {
        'key': 'modelo-caixa',
        'label': 'Modelo da caixa',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('caixa-padrao', 'Caixa de passagem padrão', '0,00', False),
            ('caixa-ip68', 'Caixa de passagem IP68', '0,00', True),
            ('caixa-ip68-plastica', 'Caixa de passagem IP68 plástica', '0,00', True),
            ('caixa-ip68-metalica', 'Caixa de passagem IP68 metálica', '0,00', True),
        ],
    },
    {
        'key': 'tipo-emenda',
        'label': 'Tipo de emenda',
        'kind': 'unica',
        'required': True,
        'sort_order': 20,
        'options': [
            ('emenda-padrao', 'Emenda padrão', '0,00', False),
            ('solda', 'Solda', '10,00', False),
            ('wago', 'Conector Wago', '20,00', False),
        ],
    },
]

INTERFONE = [
    {
        'key': 'modelo-interfone',
        'label': 'Modelo do interfone',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('intelbras', 'Intelbras', '0,00', True),
            ('hdl', 'HDL', '0,00', True),
            ('agl', 'AGL', '0,00', True),
            ('outro', 'Outro modelo', '0,00', True),
        ],
    },
]


def _servico_por_nome(banco, trecho):
    alvo = taxonomia.normalize_text_key(trecho)
    achados = [item for item in catalogo.listar(banco)
               if taxonomia.normalize_text_key(item.get('nome')) == alvo]
    if not achados:
        achados = [item for item in catalogo.listar(banco)
                   if alvo in taxonomia.normalize_text_key(item.get('nome'))]
    return achados[0] if achados else None


def _aplicar(banco, servico, definicoes):
    sid = int(servico['id'])
    criados = []
    lista_grupos = catalogo.listar_grupos(banco, sid, incluir_inativos=True)
    grupos = {str(g['key']): g for g in lista_grupos}
    grupos_por_label = {taxonomia.normalize_text_key(g['label']): g for g in lista_grupos}
    for definicao in definicoes:
        grupo = (grupos.get(definicao['key'])
                 or grupos_por_label.get(taxonomia.normalize_text_key(definicao['label'])))
        if grupo is None:
            gid = catalogo.salvar_grupo(banco, sid, {
                'label': definicao['label'],
                'kind': definicao['kind'],
                'required': '1' if definicao['required'] else '',
                'sort_order': str(definicao['sort_order']),
            })
            criados.append(('grupo', servico['nome'], definicao['label']))
            grupo = next((g for g in catalogo.listar_grupos(banco, sid, incluir_inativos=True)
                          if int(g['id']) == int(gid)), None)
        if grupo is None:
            continue
        existentes = {str(o['key']): o for o in grupo.get('options', [])}
        existentes_nomes = {taxonomia.normalize_text_key(o['label']): o
                            for o in grupo.get('options', [])}
        for chave, label, adicional, sob_orcamento in definicao['options']:
            if chave in existentes or taxonomia.normalize_text_key(label) in existentes_nomes:
                continue
            catalogo.salvar_opcao(banco, sid, int(grupo['id']), {
                'label': label,
                'additional': adicional,
                'requires_quote': '1' if sob_orcamento else '',
                'sort_order': str(100 + len(existentes)),
            })
            existentes[chave] = {}
            existentes_nomes[taxonomia.normalize_text_key(label)] = {}
            criados.append(('opcao', servico['nome'], label))
    return criados


def configurar(banco):
    criados = []
    caixa = _servico_por_nome(banco, 'Instalação de caixa de passagem')
    if caixa is not None:
        criados.extend(_aplicar(banco, caixa, CAIXA))
    interfone = _servico_por_nome(banco, 'Instalação de interfone')
    if interfone is not None:
        criados.extend(_aplicar(banco, interfone, INTERFONE))
    return criados


if __name__ == '__main__':
    import os
    banco = os.environ.get('GESTAO_BANCO') or os.environ.get('AUTOSEG_BANCO')
    if not banco:
        raise SystemExit('Defina GESTAO_BANCO para configurar as opções.')
    itens = configurar(banco)
    print('Opções configuradas:', len(itens), itens)
