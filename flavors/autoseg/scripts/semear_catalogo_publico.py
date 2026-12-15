"""Catálogo público inicial da AUTOSEG, baseado nos serviços já executados.

A semeadura é idempotente: só cria serviços cujo nome ainda não existe no
catálogo. Serviços novos entram publicados, com categoria definida e preço
"Sob orçamento" (o valor é confirmado depois da avaliação). Serviços sem
categoria continuam permitidos e aparecem apenas no catálogo completo.
"""
from __future__ import annotations

from officina.core import catalogo_servicos as catalogo
from officina.core import catalogo_publico_taxonomia as taxonomia

# (nome, categoria, descrição, ordem pública)
SERVICOS_INICIAIS = (
    # Portões eletrônicos
    ('Manutenção de portão eletrônico', 'Portões eletrônicos',
     'Diagnóstico e manutenção corretiva de portão eletrônico: motor, placa, '
     'fim de curso, controles, sensores e ajustes de funcionamento.', 110),
    ('Troca de cabo de aço de portão', 'Portões eletrônicos',
     'Substituição do cabo de aço rompido ou desgastado, regulagem de tensão '
     'e teste de abertura e fechamento do portão.', 120),
    ('Cadastro de controle de portão eletrônico', 'Portões eletrônicos',
     'Cadastro e programação de controles remotos no receptor ou na placa do '
     'portão eletrônico, com teste de acionamento.', 130),
    ('Revisão de portão eletrônico', 'Portões eletrônicos',
     'Revisão preventiva do portão eletrônico: limpeza, lubrificação, ajustes '
     'mecânicos, verificação de sensores e regulagem da programação.', 140),
    ('Instalação de portão eletrônico', 'Portões eletrônicos',
     'Instalação de motorização em portão existente, com fixação, ajuste de '
     'fim de curso, configuração de controles e teste de ciclo.', 150),
    ('Reparo de placa eletrônica de portão', 'Portões eletrônicos',
     'Avaliação e reparo de placa eletrônica de portão automático, com testes '
     'de acionamento e funcionamento.', 160),
    # CFTV
    ('Instalação de CFTV', 'CFTV',
     'Instalação de sistema de câmeras, DVR ou NVR, cabeamento, configuração '
     'de canais e teste de imagem.', 210),
    ('Manutenção de CFTV', 'CFTV',
     'Manutenção de câmeras, DVR ou NVR, fontes, cabeamento e canais com '
     'falha, incluindo limpeza, ajustes e teste de imagem.', 220),
    ('Revisão de CFTV', 'CFTV',
     'Revisão geral do sistema de monitoramento: conferência de canais, '
     'gravação, fontes, conectores e organização dos equipamentos.', 230),
    ('Instalação de câmera CFTV', 'CFTV',
     'Instalação de câmera CFTV com passagem de cabo, fixação, configuração '
     'no gravador e teste de imagem.', 240),
    ('Manutenção de nobreak', 'CFTV',
     'Diagnóstico e manutenção de nobreak, incluindo troca de fonte ou '
     'baterias e teste de carga e autonomia do sistema.', 250),
    # Cerca elétrica
    ('Instalação de cerca elétrica', 'Cerca elétrica',
     'Avaliação do perímetro, infraestrutura existente e condições do local '
     'para instalação de cerca elétrica, com testes de funcionamento.', 310),
    ('Manutenção de cerca elétrica', 'Cerca elétrica',
     'Revisão da cerca elétrica com identificação de estalos, curtos e pontos '
     'de fuga, ajuste de isoladores e teste do perímetro.', 320),
    ('Revisão de cerca elétrica', 'Cerca elétrica',
     'Revisão preventiva da cerca elétrica, com verificação da central, '
     'cabeamento, isoladores, tensão e funcionamento dos setores.', 330),
    # Alarmes
    ('Instalação de alarme', 'Alarmes',
     'Instalação de sistema de alarme com central, sensores, acionamento e '
     'configuração dos setores conforme a necessidade do local.', 410),
    ('Manutenção de alarme', 'Alarmes',
     'Manutenção de central de alarme, sensores e acionamento, com teste de '
     'setores e ajuste de configuração.', 420),
    ('Revisão de alarme', 'Alarmes',
     'Revisão preventiva do sistema de alarme: central, sensores, baterias, '
     'acionamentos e teste dos setores.', 430),
    # Portas automáticas
    ('Instalação de porta automática', 'Portas automáticas',
     'Instalação de automação de porta, com fixação, ajustes de curso, '
     'configuração de acionamento e teste de funcionamento.', 510),
    ('Manutenção de porta automática', 'Portas automáticas',
     'Manutenção corretiva de porta automática, incluindo motor, placa, '
     'fechadura, estrutura e ajustes de funcionamento.', 520),
    ('Revisão de porta automática', 'Portas automáticas',
     'Revisão preventiva de porta automática: ajustes, lubrificação, '
     'regulagem de sensores e teste de ciclo.', 530),
    # Interfones e portaria
    ('Instalação de interfone', 'Interfones',
     'Instalação de interfone ou porteiro eletrônico, com passagem de '
     'cabeamento, fixação, configuração e teste de chamada e áudio.', 610),
    ('Manutenção de interfone', 'Interfones',
     'Diagnóstico e manutenção de interfone: ramal, aparelho, áudio, campainha '
     'e conexões, com teste de chamada.', 620),
    ('Troca de fiação de interfone', 'Interfones',
     'Substituição ou recuperação da fiação do interfone, com identificação '
     'do ramal, conexões e teste de comunicação.', 630),
    ('Revisão de interfone', 'Interfones',
     'Revisão do interfone e do ramal, com limpeza, ajustes de volume, '
     'conferência de conexões e teste de chamada.', 640),
    ('Cadastro de telefones em porteiro eletrônico', 'Interfones',
     'Cadastro e organização de telefones no módulo de porteiro eletrônico, '
     'com teste de chamada para as unidades.', 650),
    ('Manutenção de porteiro eletrônico', 'Interfones',
     'Manutenção do porteiro eletrônico, com verificação de linha, áudio, '
     'fonte, módulos e ajustes de funcionamento.', 660),
)


def semear(banco: str) -> list[int]:
    existentes = {
        taxonomia.normalize_text_key(item.get('nome'))
        for item in catalogo.listar(banco)
    }
    criados = []
    for nome, categoria, descricao, ordem in SERVICOS_INICIAIS:
        chave = taxonomia.normalize_text_key(nome)
        if chave in existentes:
            continue
        servico_id = catalogo.salvar(banco, {
            'nome': nome,
            'descricao': descricao,
            'preco_servico': '0,00',
            'materiais': '',
            'relatorio_padrao': '',
            'tempo_horas': '0',
            'published': '1',
            'public_category': categoria,
            'public_price_mode': 'orcamento',
            'quantity_unit': 'un',
            'min_quantity': '1',
            'max_quantity': '10',
            'public_order': str(ordem),
        })
        existentes.add(chave)
        criados.append(int(servico_id))
    return criados


if __name__ == '__main__':
    import os
    banco = os.environ.get('GESTAO_BANCO') or os.environ.get('AUTOSEG_BANCO')
    if not banco:
        raise SystemExit('Defina GESTAO_BANCO para semear o catálogo público.')
    ids = semear(banco)
    print('Serviços criados:', len(ids), ids)
