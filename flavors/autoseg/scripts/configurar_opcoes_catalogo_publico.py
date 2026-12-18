"""Configura opções/variantes, imagens e preços do catálogo público (idempotente)."""
from __future__ import annotations

from officina.core import catalogo_servicos as catalogo
from officina.core import catalogo_publico_taxonomia as taxonomia

CAIXA = [
    {
        'key': 'modelo-da-caixa',
        'label': 'Modelo da caixa',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('caixa-de-passagem-padrao', 'Caixa de passagem plástica padrão', '0,00', False, 10),
            ('caixa-de-passagem-ip68', 'Caixa de passagem plástica IP68', '30,00', False, 20),
            ('caixa-de-passagem-ip68-metalica', 'Caixa de passagem metálica IP68', '70,00', False, 30),
        ],
        'remover': ['Caixa de passagem IP68 plástica'],
    },
    {
        'key': 'tipo-de-emenda',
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
        'key': 'modelo-do-interfone',
        'label': 'Modelo do interfone',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('cliente-possui', 'Cliente já possui o aparelho', '0,00', False, 5),
            ('intelbras', 'Intelbras IPR 1010', '475,00', False, 10,
             'opcoes/interfone-intelbras-ipr1010.webp'),
            ('hikvision', 'Hikvision DS-KIS302-P', '1675,00', False, 20,
             'opcoes/interfone-hikvision-kis302.webp'),
            ('hdl', 'HDL (sob orçamento)', '0,00', True, 30),
            ('agl', 'AGL (sob orçamento)', '0,00', True, 40),
            ('outro-modelo', 'Outro modelo (orçamento)', '0,00', True, 50),
        ],
    },
]

CERCA = [
    {
        'key': 'metragem-cerca',
        'label': 'Metragem da cerca',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('metro-base', '1 metro (valor base)', '0,00', False, 10),
            ('ate-5m', 'Até 5 metros', '800,00', False, 20),
            ('ate-10m', 'Até 10 metros', '1800,00', False, 30),
            ('ate-20m', 'Até 20 metros', '3800,00', False, 40),
            ('ate-30m', 'Até 30 metros', '5800,00', False, 50),
            ('ate-50m', '31 a 50 metros', '9800,00', False, 60),
            ('acima-50m', 'Acima de 50 metros (orçamento)', '0,00', True, 70),
        ],
    },
    {
        'key': 'central-cerca',
        'label': 'Central de cerca elétrica',
        'kind': 'unica',
        'required': True,
        'sort_order': 20,
        'options': [
            ('cliente-possui', 'Cliente já possui a central', '0,00', False, 10),
            ('intelbras-elc-6012', 'Intelbras ELC 6012', '900,00', False, 20,
             'opcoes/central-cerca-intelbras.webp'),
            ('jfl-ecr-18-plus', 'JFL ECR-18 Plus', '900,00', False, 30,
             'opcoes/central-cerca-jfl.webp'),
            ('ppa', 'PPA (sob orçamento)', '0,00', True, 40),
            ('outra-central', 'Outra marca/modelo (orçamento)', '0,00', True, 50),
        ],
    },
]

CAMERA = [
    {
        'key': 'modelo-camera',
        'label': 'Câmera',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('cliente-possui', 'Cliente já possui a câmera', '0,00', False, 10),
            ('intelbras-vip-1230-b-g4', 'Intelbras VIP 1230 B G4', '875,00', False, 20,
             'opcoes/camera-intelbras-vip1230.webp'),
            ('hikvision-ds-2ce16d0t-lpts', 'Hikvision DS-2CE16D0T-LPTS', '475,00', False, 30,
             'opcoes/camera-hikvision-lpts.webp'),
            ('outra-camera', 'Outra marca/modelo (orçamento)', '0,00', True, 40),
        ],
    },
]

MOTOR_PORTAO = [
    {
        'key': 'motor-portao',
        'label': 'Motor / automação',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('cliente-possui', 'Cliente já possui o motor', '0,00', False, 10),
            ('intelbras-dr-400', 'Intelbras DR 400 (1/4 HP)', '1675,00', False, 20,
             'opcoes/motor-intelbras-dr400.webp'),
            ('ppa-dz-rio-400', 'PPA DZ Rio 400 (1/4 HP)', '975,00', False, 30,
             'opcoes/motor-ppa-dzrio400.webp'),
            ('agl-trino', 'AGL Trino (residencial)', '975,00', False, 40,
             'opcoes/motor-agl-trino.webp'),
            ('hdl', 'HDL (sob orçamento)', '0,00', True, 50),
            ('outro-motor', 'Outro motor (orçamento)', '0,00', True, 60),
        ],
    },
]

MARCA_MOTOR = [
    {
        'key': 'marca-motor',
        'label': 'Marca do motor / portão',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('nao-sei', 'Não sei / outra marca', '0,00', False, 10),
            ('intelbras', 'Intelbras', '0,00', False, 20,
             'opcoes/motor-intelbras-dr400.webp'),
            ('ppa', 'PPA', '0,00', False, 30,
             'opcoes/motor-ppa-dzrio400.webp'),
            ('agl', 'AGL', '0,00', False, 40,
             'opcoes/motor-agl-trino.webp'),
            ('hdl', 'HDL', '0,00', False, 50),
            ('outra', 'Outra marca', '0,00', False, 60),
        ],
    },
]

SISTEMA_CFTV = [
    {
        'key': 'marca-sistema',
        'label': 'Marca do sistema',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('cliente-possui', 'Cliente já possui os equipamentos', '0,00', False, 10),
            ('intelbras', 'Intelbras', '0,00', True, 20,
             'opcoes/camera-intelbras-vip1230.webp'),
            ('hikvision', 'Hikvision', '0,00', True, 30,
             'opcoes/camera-hikvision-lpts.webp'),
            ('outra', 'Outra marca (orçamento)', '0,00', True, 40),
        ],
    },
]

AUTOMACAO_PORTA = [
    {
        'key': 'marca-automacao',
        'label': 'Marca da automação',
        'kind': 'unica',
        'required': True,
        'sort_order': 10,
        'options': [
            ('cliente-possui', 'Cliente já possui o equipamento', '0,00', False, 10),
            ('agl', 'AGL', '0,00', True, 20, 'opcoes/motor-agl-trino.webp'),
            ('ppa', 'PPA', '0,00', True, 30, 'opcoes/motor-ppa-dzrio400.webp'),
            ('intelbras', 'Intelbras', '0,00', True, 40, 'opcoes/motor-intelbras-dr400.webp'),
            ('hdl', 'HDL (orçamento)', '0,00', True, 50),
            ('outra', 'Outra marca (orçamento)', '0,00', True, 60),
        ],
    },
]

# (nome, preço, ordem pública, taxa de visita inclusa, unidade, mínimo, máximo)
PRECOS_FIXOS = (
    ('Cadastro de controle de portão eletrônico', '50,00', 130, False, 'un', 1, 10),
    ('Manutenção de portão eletrônico', '100,00', 110, False, 'un', 1, 10),
    ('Troca de cabo de aço de portão', '400,00', 120, False, 'un', 1, 10),
    ('Revisão de portão eletrônico', '250,00', 140, False, 'un', 1, 10),
    ('Instalação de portão eletrônico', '600,00', 150, False, 'un', 1, 10),
    ('Manutenção de CFTV', '150,00', 220, False, 'un', 1, 10),
    ('Revisão de CFTV', '150,00', 230, False, 'un', 1, 10),
    ('Instalação de câmera CFTV', '250,00', 240, False, 'un', 1, 10),
    ('Instalação de cerca elétrica', '200,00', 310, False, 'm', 1, 500),
    ('Manutenção de cerca elétrica', '150,00', 320, False, 'un', 1, 10),
    ('Revisão de cerca elétrica', '150,00', 330, False, 'un', 1, 10),
    ('Instalação de alarme', '250,00', 410, False, 'un', 1, 10),
    ('Manutenção de alarme', '150,00', 420, False, 'un', 1, 10),
    ('Revisão de alarme', '150,00', 430, False, 'un', 1, 10),
    ('Manutenção de porta automática', '150,00', 520, False, 'un', 1, 10),
    ('Revisão de porta automática', '150,00', 530, False, 'un', 1, 10),
    ('Instalação de interfone', '250,00', 610, True, 'un', 1, 10),
    ('Manutenção de interfone', '250,00', 620, True, 'un', 1, 10),
    ('Troca de fiação de interfone', '250,00', 630, True, 'un', 1, 10),
    ('Revisão de interfone', '250,00', 640, True, 'un', 1, 10),
    ('Cadastro de telefones em porteiro eletrônico', '250,00', 650, True, 'un', 1, 10),
)

ARQUIVAR = (
    'Revisão de programação 3 portões automáticos',
)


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
        desejados_chaves = set()
        for item in definicao['options']:
            chave, label, adicional, sob_orcamento, ordem = item[:5]
            tem_imagem = len(item) > 5
            imagem = item[5] if tem_imagem else ''
            desejados.add(taxonomia.normalize_text_key(label))
            desejados_chaves.add(str(chave))
            atual = existentes.get(chave) or existentes_nomes.get(
                taxonomia.normalize_text_key(label))
            dados_opcao = {
                'label': label,
                'additional': adicional,
                'requires_quote': '1' if sob_orcamento else '',
                'sort_order': str(ordem),
            }
            if atual is None:
                oid = catalogo.salvar_opcao(banco, sid, gid, dados_opcao)
                alterados.append(('opcao', servico['nome'], label))
            else:
                oid = int(atual['id'])
                catalogo.salvar_opcao(banco, sid, gid, dados_opcao, oid)
            if tem_imagem:
                catalogo.definir_imagem_opcao(banco, oid, imagem)
        for remover in definicao.get('remover', []):
            chave = taxonomia.normalize_text_key(remover)
            alvo = existentes_nomes.get(chave)
            if alvo and bool(alvo.get('active', 1)):
                catalogo.desativar_opcao(banco, sid, gid, int(alvo['id']))
                alterados.append(('removida', servico['nome'], remover))
        for opcao in grupo.get('options', []):
            chave_label = taxonomia.normalize_text_key(opcao['label'])
            if (str(opcao.get('key') or '') in desejados_chaves
                    or chave_label in desejados):
                continue
            if bool(opcao.get('active', 1)):
                if chave_label in {taxonomia.normalize_text_key(x)
                                   for x in definicao.get('remover', [])}:
                    continue
                catalogo.desativar_opcao(banco, sid, gid, int(opcao['id']))
                alterados.append(('removida', servico['nome'], opcao['label']))
    return alterados


def _salvar_preco_fixo(banco, servico, preco, ordem, taxa_incluida,
                       unidade='un', minimo=1, maximo=10):
    dados = {
        'nome': servico['nome'],
        'descricao': servico.get('descricao') or '',
        'preco_servico': preco,
        'materiais': '',
        'relatorio_padrao': servico.get('relatorio_padrao') or '',
        'tempo_horas': str(servico.get('tempo_horas') or 0).replace('.', ','),
        'published': '1' if bool(servico.get('published', 1)) else '',
        'public_category': servico.get('public_category') or '',
        'public_price_mode': 'fixo',
        'quantity_unit': unidade,
        'min_quantity': str(minimo),
        'max_quantity': str(maximo),
        'public_order': str(ordem if ordem is not None else (servico.get('public_order') or 100)),
        'public_visit_fee_included': '1' if taxa_incluida else '',
    }
    catalogo.salvar(banco, dados, int(servico['id']))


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
            'published': '1',
            'public_category': caixa.get('public_category') or 'CFTV',
            'public_price_mode': 'fixo',
            'quantity_unit': caixa.get('quantity_unit') or 'un',
            'min_quantity': str(caixa.get('min_quantity') or 1),
            'max_quantity': str(caixa.get('max_quantity') or 10),
            'public_order': str(caixa.get('public_order') or 10),
            'public_visit_fee_included': '',
        }, int(caixa['id']))
        caixa = catalogo.obter(banco, int(caixa['id']))
        alterados.extend(_aplicar(banco, caixa, CAIXA))
    for nome, preco, ordem, taxa_incluida, unidade, minimo, maximo in PRECOS_FIXOS:
        servico = _servico_por_nome(banco, nome)
        if servico is not None:
            _salvar_preco_fixo(banco, servico, preco, ordem, taxa_incluida,
                               unidade, minimo, maximo)
            alterados.append(('preco', servico['nome'], preco))
    for nome, definicoes in (
        ('Instalação de cerca elétrica', CERCA),
        ('Instalação de interfone', INTERFONE),
        ('Instalação de câmera CFTV', CAMERA),
        ('Instalação de portão eletrônico', MOTOR_PORTAO),
        ('Manutenção de portão eletrônico', MARCA_MOTOR),
        ('Instalação de CFTV', SISTEMA_CFTV),
        ('Instalação de porta automática', AUTOMACAO_PORTA),
    ):
        servico = _servico_por_nome(banco, nome)
        if servico is not None:
            servico = catalogo.obter(banco, int(servico['id']))
            alterados.extend(_aplicar(banco, servico, definicoes))
    for nome in ARQUIVAR:
        servico = _servico_por_nome(banco, nome)
        if servico is not None and bool(servico.get('ativo', 1)):
            cents = int(servico.get('preco_servico_centavos') or 0)
            dados = {
                'nome': servico['nome'],
                'descricao': servico.get('descricao') or '',
                'preco_servico': '{},{:02d}'.format(cents // 100, cents % 100),
                'materiais': '',
                'relatorio_padrao': servico.get('relatorio_padrao') or '',
                'tempo_horas': str(servico.get('tempo_horas') or 0).replace('.', ','),
                'published': '',
                'public_category': servico.get('public_category') or '',
                'public_price_mode': servico.get('public_price_mode') or 'orcamento',
                'quantity_unit': servico.get('quantity_unit') or 'un',
                'min_quantity': str(servico.get('min_quantity') or 1),
                'max_quantity': str(servico.get('max_quantity') or 10),
                'public_order': str(servico.get('public_order') or 100),
                'public_visit_fee_included': '1' if servico.get('public_visit_fee_included') else '',
            }
            if dados['public_price_mode'] == 'fixo' and cents <= 0:
                dados['public_price_mode'] = 'orcamento'
            catalogo.salvar(banco, dados, int(servico['id']))
            catalogo.arquivar(banco, int(servico['id']))
            alterados.append(('arquivado', servico['nome']))
    return alterados


if __name__ == '__main__':
    import os
    banco = os.environ.get('GESTAO_BANCO') or os.environ.get('AUTOSEG_BANCO')
    if not banco:
        raise SystemExit('Defina GESTAO_BANCO para configurar as opções.')
    itens = configurar(banco)
    print('Opções configuradas:', len(itens), itens)
