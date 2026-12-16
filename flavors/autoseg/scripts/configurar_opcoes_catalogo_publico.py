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
            ('caixa-padrao', 'Caixa de passagem padrão', '0,00', False, 10),
            ('caixa-ip68', 'Caixa de passagem IP68', '30,00', False, 20),
            ('caixa-ip68-metalica', 'Caixa de passagem IP68 metálica', '70,00', False, 30),
        ],
        'remover': ['Caixa de passagem IP68 plástica'],
    },
    {
        'key': 'tipo-emenda',
        'label': 'Tipo de emenda',
        'kind': 'unica',
        'required': True,
        'sort_order': 20,
        'options': [
            ('emenda-padrao', 'Emenda padrão', '0,00', False, 10),
            ('solda', 'Solda', '10,00', False, 20),
            ('wago', 'Conector Wago', '20,00', False, 30),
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
            ('intelbras', 'Intelbras', '0,00', True, 10),
            ('hdl', 'HDL', '0,00', True, 20),
            ('agl', 'AGL', '0,00', True, 30),
            ('outro', 'Outro modelo', '0,00', True, 40),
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
    alterados = []
    lista_grupos = catalogo.listar_grupos(banco, sid, incluir_inativos=True)
    grupos = {str(g['key']): g for g in lista_grupos}
    grupos_por_label = {taxonomia.normalize_text_key(g['label']): g for g in lista_grupos}
    for definicao in definicoes:
        grupo = (grupos.get(definicao['key'])
                 or grupos_por_label.get(taxonomia.normalize_text_key(definicao['label'])))
        dados_grupo = {
            'label': definicao['label'],
            'kind': definicao['kind'],
            'required': '1' if definicao['required'] else '',
            'sort_order': str(definicao['sort_order']),
        }
        if grupo is None:
            gid = catalogo.salvar_grupo(banco, sid, dados_grupo)
            alterados.append(('grupo', servico['nome'], definicao['label']))
        else:
            gid = int(grupo['id'])
            catalogo.salvar_grupo(banco, sid, dados_grupo, gid)
        grupo = next((g for g in catalogo.listar_grupos(banco, sid, incluir_inativos=True)
                      if int(g['id']) == int(gid)), None)
        if grupo is None:
            continue
        existentes = {str(o['key']): o for o in grupo.get('options', [])}
        existentes_nomes = {taxonomia.normalize_text_key(o['label']): o
                            for o in grupo.get('options', [])}
        desejados = set()
        for chave, label, adicional, sob_orcamento, ordem in definicao['options']:
            desejados.add(taxonomia.normalize_text_key(label))
            atual = existentes.get(chave) or existentes_nomes.get(
                taxonomia.normalize_text_key(label))
            dados_opcao = {
                'label': label,
                'additional': adicional,
                'requires_quote': '1' if sob_orcamento else '',
                'sort_order': str(ordem),
            }
            if atual is None:
                catalogo.salvar_opcao(banco, sid, gid, dados_opcao)
                alterados.append(('opcao', servico['nome'], label))
            else:
                catalogo.salvar_opcao(banco, sid, gid, dados_opcao, int(atual['id']))
        for remover in definicao.get('remover', []):
            chave = taxonomia.normalize_text_key(remover)
            alvo = existentes_nomes.get(chave)
            if alvo and bool(alvo.get('active', 1)):
                catalogo.desativar_opcao(banco, sid, gid, int(alvo['id']))
                alterados.append(('removida', servico['nome'], remover))
        for opcao in grupo.get('options', []):
            chave_label = taxonomia.normalize_text_key(opcao['label'])
            if chave_label not in desejados and bool(opcao.get('active', 1)):
                if chave_label in {taxonomia.normalize_text_key(x)
                                   for x in definicao.get('remover', [])}:
                    continue
                catalogo.desativar_opcao(banco, sid, gid, int(opcao['id']))
                alterados.append(('removida', servico['nome'], opcao['label']))
    return alterados


def configurar(banco):
    alterados = []
    caixa = _servico_por_nome(banco, 'Instalação de caixa de passagem')
    if caixa is not None:
        catalogo.salvar(banco, {
            'nome': caixa['nome'],
            'descricao': ('Instalação de caixa de passagem com mão de obra inclusa, '
                          'fixação, passagem de cabos, acabamento e teste. Escolha o '
                          'modelo da caixa e o tipo de emenda.'),
            'preco_servico': '50,00',
            'materiais': '',
            'relatorio_padrao': caixa.get('relatorio_padrao') or '',
            'tempo_horas': str(caixa.get('tempo_horas') or 0).replace('.', ','),
        }, int(caixa['id']))
        caixa = catalogo.obter(banco, int(caixa['id']))
        alterados.extend(_aplicar(banco, caixa, CAIXA))
    interfone = _servico_por_nome(banco, 'Instalação de interfone')
    if interfone is not None:
        alterados.extend(_aplicar(banco, interfone, INTERFONE))
    return alterados


if __name__ == '__main__':
    import os
    banco = os.environ.get('GESTAO_BANCO') or os.environ.get('AUTOSEG_BANCO')
    if not banco:
        raise SystemExit('Defina GESTAO_BANCO para configurar as opções.')
    itens = configurar(banco)
    print('Opções configuradas:', len(itens), itens)
