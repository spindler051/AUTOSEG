"""Database bootstrap for the generic Officina core."""
from __future__ import annotations

from officina.core.banco import BANCO, criar_banco
from officina.core import atendimento_os as aten
from officina.core import cadastros_v9 as cad9
from officina.core import catalogo_servicos as catalogo
from officina.core import composicao
from officina.core import empresa_financeiro as empresa
from officina.core import estoque_materiais as estoque
from officina.core import fluxo_os as fluxo
from officina.core import prestadores_ext as ext
from officina.core import produtividade_os as produtividade


def preparar_esquema_core(banco=None) -> str:
    """Install core tables and data migrations, without importing a flavor."""
    caminho = str(banco or BANCO)
    criar_banco(caminho)
    ext.instalar(caminho)
    fluxo.instalar(caminho)
    aten.instalar(caminho)
    cad9.instalar(caminho)
    estoque.instalar(caminho)
    empresa.instalar(caminho)
    catalogo.instalar(caminho)
    produtividade.instalar(caminho)
    composicao.instalar_banco(caminho)
    return caminho


def preparar_banco_local(banco=None) -> str:
    """Prepare a core-only local database and recover legacy report files."""
    caminho = preparar_esquema_core(banco)
    composicao.instalar()
    try:
        fluxo.recuperar_relatorios_antigos(caminho)
    except Exception as erro:
        print('Aviso: recuperação de PDFs anteriores:', erro)
    return caminho
