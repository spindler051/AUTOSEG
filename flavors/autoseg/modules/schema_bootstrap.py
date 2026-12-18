"""Canonical AUTOSEG schema owner and forward-only migration ledger."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from officina.application.bootstrap import preparar_esquema_core
from officina.core.banco import BANCO
from officina.core import prestadores_ext as ext
from officina.core import portal_negocios as negocios
from officina.core import composicao
from officina.core import catalogo_servicos
from flavors.autoseg.modules import api_financeiro
from flavors.autoseg.modules import feedback_portal
from flavors.autoseg.modules import prestador_auth
from flavors.autoseg.modules import solicitacoes_pj
from flavors.autoseg.modules import web_session
from flavors.autoseg.modules import public_accounts
from flavors.autoseg.modules import accounts
from flavors.autoseg.modules import service_locations
from flavors.autoseg.modules import mcp_api
from flavors.autoseg.modules import mcp_oauth
from officina.core import public_service_requests


SCHEMA_VERSION = 10


def _schema_version(banco: str) -> int:
    if not Path(banco).is_file():
        return 0
    with sqlite3.connect(banco, timeout=20) as connection:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])


def assert_schema_ready(banco=None) -> None:
    """Fail closed when an entry point was called without explicit bootstrap."""
    caminho = str(banco or BANCO)
    if not Path(caminho).is_file():
        raise RuntimeError(
            f"AUTOSEG database does not exist: {caminho}. Run "
            "preparar_esquema_compartilhado() before starting a server."
        )
    version = _schema_version(caminho)
    if version != SCHEMA_VERSION:
        raise RuntimeError(
            f"AUTOSEG database schema version {version}; "
            f"expected {SCHEMA_VERSION}. Run preparar_esquema_compartilhado() "
            "before starting a server or using application services."
        )


def _install_v1(banco: str) -> None:
    """Install the complete current schema before version 1 is recorded."""
    preparar_esquema_core(banco)
    accounts.install(banco)
    solicitacoes_pj.instalar(banco)
    prestador_auth.instalar(banco)
    api_financeiro.instalar(banco)
    feedback_portal.instalar(banco)
    web_session.install(banco)
    with ext.db(banco) as connection:
        negocios.criar_auditoria(connection)


def _install_v2(banco: str) -> None:
    """Install the additive public-catalog schema migration."""
    public_service_requests.install(banco)


def _install_v3(banco: str) -> None:
    """Install semi accounts, service photos and request/OS links."""
    public_accounts.install(banco)
    catalogo_servicos.garantir_coluna_imagem_publica(banco)
    public_service_requests.install(banco)


def _install_v4(banco: str) -> None:
    """Add payment timing and payment method to public service requests."""
    public_service_requests.install_payment_fields(banco)


def _install_v5(banco: str) -> None:
    """Drop the redundant public request protocol column."""
    public_service_requests.install_remove_protocol(banco)


def _install_v6(banco: str) -> None:
    """Install the customer service-location address book and condominium dedup."""
    service_locations.install(banco)
    service_locations.backfill_legacy(banco)


def _install_v7(banco: str) -> None:
    """Add per-option images and per-service visit-fee inclusion."""
    public_service_requests.install_option_media_and_visit_fee(banco)


def _install_v8(banco: str) -> None:
    """Install permission-aware MCP keys and access audit tables."""
    mcp_api.install(banco)


def _install_v9(banco: str) -> None:
    """Persist active MCP key secrets so the account UI can always show them."""
    mcp_api.install_secret_column(banco)


def _install_v10(banco: str) -> None:
    """Install OAuth 2.1 tables for ChatGPT MCP connections."""
    mcp_oauth.install(banco)


def _record_version(banco: str, version: int) -> None:
    with sqlite3.connect(banco, timeout=20, isolation_level=None) as connection:
        connection.execute("PRAGMA busy_timeout = 20000")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(f"PRAGMA user_version = {int(version)}")
        connection.commit()


def preparar_esquema_compartilhado(banco=None) -> str:
    """Run each forward migration once; publish its version only after success.

    Installers are deliberately outside request/service code. They are
    idempotent, so an interrupted installation can be retried while
    ``user_version`` remains at the previous completed migration.
    """
    caminho = str(banco or BANCO)
    version = _schema_version(caminho)
    if version > SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {version} is newer than this AUTOSEG "
            f"build supports ({SCHEMA_VERSION})."
        )

    migrations = {1: _install_v1, 2: _install_v2, 3: _install_v3, 4: _install_v4, 5: _install_v5, 6: _install_v6, 7: _install_v7, 8: _install_v8, 9: _install_v9, 10: _install_v10}
    while version < SCHEMA_VERSION:
        next_version = version + 1
        migration = migrations.get(next_version)
        if migration is None:
            raise RuntimeError(f"Missing forward migration {next_version}.")
        migration(caminho)
        _record_version(caminho, next_version)
        version = next_version

    composicao.instalar()
    return caminho


def preparar_banco_local(banco=None) -> str:
    """Prepare the AUTOSEG schema and perform local-only initialization."""
    caminho = preparar_esquema_compartilhado(banco)
    from officina.core import fluxo_os
    try:
        fluxo_os.recuperar_relatorios_antigos(caminho)
    except Exception as erro:
        print('Aviso: recuperação de PDFs anteriores:', erro)
    return caminho
