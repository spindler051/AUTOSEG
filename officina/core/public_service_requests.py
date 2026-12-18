"""Schema migration for the public service-catalog request workflow.

This module owns schema only. Its installer is invoked exclusively by the
canonical AUTOSEG schema bootstrap; request handling must never run DDL.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path


_CATALOG_COLUMNS = (
    (
        "published",
        "INTEGER NOT NULL DEFAULT 0 CHECK (published IN (0,1))",
        "INTEGER",
        1,
        "0",
        "CHECK (published IN (0,1))",
    ),
    (
        "public_category",
        "TEXT NOT NULL DEFAULT ''",
        "TEXT",
        1,
        "''",
        None,
    ),
    (
        "public_price_mode",
        "TEXT NOT NULL DEFAULT 'orcamento' CHECK (public_price_mode IN ('fixo','orcamento'))",
        "TEXT",
        1,
        "'orcamento'",
        "CHECK (public_price_mode IN ('fixo','orcamento'))",
    ),
    (
        "quantity_unit",
        "TEXT NOT NULL DEFAULT 'un'",
        "TEXT",
        1,
        "'un'",
        None,
    ),
    (
        "min_quantity",
        "INTEGER NOT NULL DEFAULT 1 CHECK (min_quantity >= 1)",
        "INTEGER",
        1,
        "1",
        "CHECK (min_quantity >= 1)",
    ),
    (
        "max_quantity",
        "INTEGER NOT NULL DEFAULT 1 CHECK (max_quantity >= min_quantity)",
        "INTEGER",
        1,
        "1",
        "CHECK (max_quantity >= min_quantity)",
    ),
    (
        "public_order",
        "INTEGER NOT NULL DEFAULT 100",
        "INTEGER",
        1,
        "100",
        None,
    ),
    (
        "public_visit_fee_included",
        "INTEGER NOT NULL DEFAULT 0 CHECK (public_visit_fee_included IN (0,1))",
        "INTEGER",
        1,
        "0",
        "CHECK (public_visit_fee_included IN (0,1))",
    ),
)

_TABLE_DDL = {
    "service_option_groups": """CREATE TABLE service_option_groups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        service_id INTEGER NOT NULL REFERENCES catalogo_servicos(id) ON DELETE CASCADE,
        key TEXT NOT NULL,
        label TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('unica','multipla','texto','inteiro')),
        required INTEGER NOT NULL DEFAULT 0 CHECK (required IN (0,1)),
        min_choices INTEGER NOT NULL DEFAULT 0 CHECK (min_choices >= 0),
        max_choices INTEGER NOT NULL DEFAULT 1 CHECK (max_choices >= 1),
        max_characters INTEGER NOT NULL DEFAULT 300 CHECK (max_characters BETWEEN 1 AND 1000),
        min_integer INTEGER NULL,
        max_integer INTEGER NULL,
        force_quote INTEGER NOT NULL DEFAULT 0 CHECK (force_quote IN (0,1)),
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
        sort_order INTEGER NOT NULL DEFAULT 100,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE(service_id, key)
    )""",
    "service_options": """CREATE TABLE service_options (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_id INTEGER NOT NULL REFERENCES service_option_groups(id) ON DELETE CASCADE,
        key TEXT NOT NULL,
        label TEXT NOT NULL,
        additional_cents INTEGER NOT NULL DEFAULT 0 CHECK (additional_cents >= 0),
        requires_quote INTEGER NOT NULL DEFAULT 0 CHECK (requires_quote IN (0,1)),
        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
        sort_order INTEGER NOT NULL DEFAULT 100,
        UNIQUE(group_id, key)
    )""",
    "service_option_media": """CREATE TABLE service_option_media (
        option_id INTEGER PRIMARY KEY REFERENCES service_options(id) ON DELETE CASCADE,
        image TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT ''
    )""",
    "public_catalog_settings": """CREATE TABLE public_catalog_settings (
        id INTEGER PRIMARY KEY CHECK (id=1),
        enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0,1)),
        updated_at TEXT NOT NULL,
        updated_by INTEGER NULL REFERENCES prestadores(id) ON DELETE SET NULL
    )""",
    "public_catalog_settings_events": """CREATE TABLE public_catalog_settings_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        provider_id INTEGER NULL,
        previous_enabled INTEGER NOT NULL CHECK (previous_enabled IN (0,1)),
        new_enabled INTEGER NOT NULL CHECK (new_enabled IN (0,1)),
        reason TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""",
    "public_service_requests": """CREATE TABLE public_service_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        idempotency_sha256 TEXT NOT NULL UNIQUE,
        payload_sha256 TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pendente'
            CHECK (status IN ('Pendente','Em análise','Atendida','Recusada','Expirada')),
        contact_name TEXT NOT NULL,
        contact_phone TEXT NOT NULL,
        street TEXT NOT NULL DEFAULT '',
        number TEXT NOT NULL DEFAULT '',
        complement TEXT NOT NULL DEFAULT '',
        neighborhood TEXT NOT NULL DEFAULT '',
        city TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL DEFAULT '',
        postal_code TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        known_subtotal_cents INTEGER NOT NULL DEFAULT 0
            CHECK (known_subtotal_cents >= 0),
        has_quote_item INTEGER NOT NULL DEFAULT 0 CHECK (has_quote_item IN (0,1)),
        consented_at TEXT NOT NULL,
        privacy_notice_version TEXT NOT NULL,
        pii_deletion_due_at TEXT NOT NULL,
        pii_erased_at TEXT NULL,
        decision_reason TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        closed_at TEXT NULL
    )""",
    "public_service_request_items": """CREATE TABLE public_service_request_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id INTEGER NOT NULL REFERENCES public_service_requests(id) ON DELETE CASCADE,
        service_id INTEGER NULL REFERENCES catalogo_servicos(id) ON DELETE SET NULL,
        name_snapshot TEXT NOT NULL,
        description_snapshot TEXT NOT NULL,
        unit_snapshot TEXT NOT NULL DEFAULT 'un',
        quantity INTEGER NOT NULL CHECK (quantity >= 1),
        price_mode_snapshot TEXT NOT NULL CHECK (price_mode_snapshot IN ('fixo','orcamento')),
        unit_price_cents INTEGER NULL,
        total_cents INTEGER NULL,
        options_snapshot_json TEXT NOT NULL DEFAULT '[]',
        details TEXT NOT NULL DEFAULT '',
        CHECK (
            (price_mode_snapshot = 'fixo'
                AND unit_price_cents IS NOT NULL AND unit_price_cents > 0
                AND total_cents IS NOT NULL AND total_cents > 0)
            OR
            (price_mode_snapshot = 'orcamento'
                AND unit_price_cents IS NULL AND total_cents IS NULL)
        )
    )""",
    "public_service_request_links": """CREATE TABLE public_service_request_links (
        request_id INTEGER PRIMARY KEY REFERENCES public_service_requests(id) ON DELETE CASCADE,
        client_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE RESTRICT,
        os_id INTEGER NOT NULL REFERENCES ordens_servico(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL
    )""",
    "public_service_request_events": """CREATE TABLE public_service_request_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id INTEGER NOT NULL REFERENCES public_service_requests(id) ON DELETE CASCADE,
        actor_kind TEXT NOT NULL CHECK (actor_kind IN ('public','provider','system')),
        actor_provider_id INTEGER NULL REFERENCES prestadores(id) ON DELETE SET NULL,
        action TEXT NOT NULL,
        previous_status TEXT NULL,
        new_status TEXT NULL,
        reason TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )""",
}

_INDEX_DDL = {
    "idx_service_option_groups_service_active_sort_order": (
        "CREATE INDEX idx_service_option_groups_service_active_sort_order "
        "ON service_option_groups(service_id, active, sort_order, id)"
    ),
    "idx_service_options_group_active_sort_order": (
        "CREATE INDEX idx_service_options_group_active_sort_order "
        "ON service_options(group_id, active, sort_order, id)"
    ),
    "idx_public_catalog_settings_events_created_at": (
        "CREATE INDEX idx_public_catalog_settings_events_created_at "
        "ON public_catalog_settings_events(created_at, id)"
    ),
    "idx_public_service_requests_status_created_at": (
        "CREATE INDEX idx_public_service_requests_status_created_at "
        "ON public_service_requests(status, created_at, id)"
    ),
    "idx_public_service_requests_status_pii_deletion_due_at": (
        "CREATE INDEX idx_public_service_requests_status_pii_deletion_due_at "
        "ON public_service_requests(status, pii_deletion_due_at, id)"
    ),
    "idx_public_service_request_items_request": (
        "CREATE INDEX idx_public_service_request_items_request "
        "ON public_service_request_items(request_id, id)"
    ),
    "idx_public_service_request_links_os": (
        "CREATE INDEX idx_public_service_request_links_os "
        "ON public_service_request_links(os_id)"
    ),
    "idx_public_service_request_links_client": (
        "CREATE INDEX idx_public_service_request_links_client "
        "ON public_service_request_links(client_id)"
    ),
    "idx_public_service_request_events_request_created_at": (
        "CREATE INDEX idx_public_service_request_events_request_created_at "
        "ON public_service_request_events(request_id, created_at, id)"
    ),
}


def _sql_normalizado(sql: str) -> str:
    return " ".join(str(sql or "").strip().rstrip(";").split()).casefold()


def _objeto(connection: sqlite3.Connection, nome: str):
    return connection.execute(
        "SELECT type, sql FROM sqlite_master WHERE name=?", (nome,)
    ).fetchone()


def _exigir_tabela_base(connection: sqlite3.Connection, nome: str, pk: str) -> None:
    objeto = _objeto(connection, nome)
    if objeto is None or objeto["type"] != "table":
        raise RuntimeError(
            f"Schema incompatível: tabela-base obrigatória {nome!r} ausente. "
            "Execute o bootstrap canônico antes da migração v2."
        )
    info = connection.execute(f'PRAGMA table_info("{nome}")').fetchall()
    coluna = next((row for row in info if row["name"] == pk), None)
    if coluna is None or coluna["type"].upper() != "INTEGER" or coluna["pk"] != 1:
        raise RuntimeError(
            f"Schema incompatível: {nome}.{pk} não é INTEGER PRIMARY KEY."
        )


def _adicionar_colunas_catalogo(connection: sqlite3.Connection) -> None:
    objeto = _objeto(connection, "catalogo_servicos")
    if objeto is None or objeto["type"] != "table":
        raise RuntimeError("Schema incompatível: tabela catalogo_servicos ausente.")

    for nome, declaracao, kind, notnull, default, check_sql in _CATALOG_COLUMNS:
        info = connection.execute("PRAGMA table_info(catalogo_servicos)").fetchall()
        existente = next((row for row in info if row["name"] == nome), None)
        if existente is None:
            connection.execute(
                f"ALTER TABLE catalogo_servicos ADD COLUMN {nome} {declaracao}"
            )
        else:
            if (
                existente["type"].upper() != kind
                or existente["notnull"] != notnull
                or _sql_normalizado(existente["dflt_value"] or "")
                != _sql_normalizado(default)
                or existente["pk"] != 0
            ):
                raise RuntimeError(
                    f"Schema incompatível: catalogo_servicos.{nome} já existe "
                    "com definição diferente da migração v2."
                )
            if check_sql:
                sql_atual = _sql_normalizado(objeto["sql"])
                if _sql_normalizado(check_sql) not in sql_atual:
                    raise RuntimeError(
                        f"Schema incompatível: CHECK ausente em catalogo_servicos.{nome}."
                    )

    # Validate all columns and CHECKs, including those added in this execution.
    objeto = _objeto(connection, "catalogo_servicos")
    sql_atual = _sql_normalizado(objeto["sql"])
    info = connection.execute("PRAGMA table_info(catalogo_servicos)").fetchall()
    por_nome = {row["name"]: row for row in info}
    for nome, _declaracao, kind, notnull, default, check_sql in _CATALOG_COLUMNS:
        row = por_nome.get(nome)
        if row is None or (
            row["type"].upper() != kind
            or row["notnull"] != notnull
            or _sql_normalizado(row["dflt_value"] or "") != _sql_normalizado(default)
            or row["pk"] != 0
        ):
            raise RuntimeError(
                f"Schema incompatível: definição inválida em catalogo_servicos.{nome}."
            )
        if check_sql and _sql_normalizado(check_sql) not in sql_atual:
            raise RuntimeError(
                f"Schema incompatível: CHECK ausente em catalogo_servicos.{nome}."
            )


def _criar_ou_validar(connection: sqlite3.Connection, nome: str, ddl: str,
                       tipo_esperado: str) -> None:
    objeto = _objeto(connection, nome)
    if objeto is None:
        connection.execute(ddl)
        objeto = _objeto(connection, nome)
    if (
        objeto is None
        or objeto["type"] != tipo_esperado
        or _sql_normalizado(objeto["sql"]) != _sql_normalizado(ddl)
    ):
        raise RuntimeError(
            f"Schema incompatível: objeto {nome!r} já existe com definição diferente."
        )


def install_payment_fields(banco) -> str:
    """Create the additive public request payment table (schema v4)."""
    caminho = str(banco)
    connection = sqlite3.connect(caminho, timeout=20, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA busy_timeout=20000")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """CREATE TABLE IF NOT EXISTS public_service_request_payments (
                request_id INTEGER PRIMARY KEY REFERENCES public_service_requests(id) ON DELETE CASCADE,
                timing TEXT NOT NULL DEFAULT 'depois',
                method TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )"""
        )
        connection.commit()
        return caminho
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()


def install_option_media_and_visit_fee(banco) -> str:
    """Add per-option images and the per-service visit-fee inclusion flag (v7)."""
    caminho = str(banco)
    if not Path(caminho).is_file():
        raise FileNotFoundError(
            f"Banco AUTOSEG inexistente: {caminho}. Execute o bootstrap canônico."
        )
    connection = sqlite3.connect(caminho, timeout=20, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA busy_timeout=20000")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN IMMEDIATE")
        _exigir_tabela_base(connection, "catalogo_servicos", "id")
        _exigir_tabela_base(connection, "service_options", "id")
        _adicionar_colunas_catalogo(connection)
        _criar_ou_validar(
            connection, "service_option_media",
            _TABLE_DDL["service_option_media"], "table")
        connection.commit()
        return caminho
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()


def install_remove_protocol(banco) -> str:
    """Rebuild public requests without the redundant public protocol column (v5)."""
    caminho = str(banco)
    connection = sqlite3.connect(caminho, timeout=20, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA busy_timeout=20000")
        connection.execute("PRAGMA foreign_keys=OFF")
        connection.execute("BEGIN IMMEDIATE")
        columns = [row["name"] for row in connection.execute(
            "PRAGMA table_info(public_service_requests)")]
        if "protocol" in columns:
            ddl = _TABLE_DDL["public_service_requests"].replace(
                "CREATE TABLE public_service_requests",
                "CREATE TABLE public_service_requests_new", 1)
            connection.execute(ddl)
            keep = [name for name in columns if name != "protocol"]
            quoted = ",".join(f'"{name}"' for name in keep)
            connection.execute(
                f"INSERT INTO public_service_requests_new ({quoted}) "
                f"SELECT {quoted} FROM public_service_requests")
            connection.execute("DROP TABLE public_service_requests")
            connection.execute(
                "ALTER TABLE public_service_requests_new RENAME TO public_service_requests")
            connection.execute(_INDEX_DDL["idx_public_service_requests_status_created_at"])
            connection.execute(_INDEX_DDL["idx_public_service_requests_status_pii_deletion_due_at"])
        connection.commit()
        return caminho
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        try:
            connection.execute("PRAGMA foreign_keys=ON")
        except Exception:
            pass
        connection.close()


def install(banco) -> str:
    """Install the v2 public-catalog schema atomically and idempotently.

    The seven catalogue columns are additive. Existing catalogue rows receive
    only the declared safe defaults; publication and fixed prices are never
    inferred from the legacy price fields.
    """
    caminho = str(banco)
    if not Path(caminho).is_file():
        raise FileNotFoundError(
            f"Banco AUTOSEG inexistente: {caminho}. Execute o bootstrap canônico."
        )

    connection = sqlite3.connect(caminho, timeout=20, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA busy_timeout=20000")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN IMMEDIATE")

        _exigir_tabela_base(connection, "catalogo_servicos", "id")
        _exigir_tabela_base(connection, "prestadores", "id")
        _adicionar_colunas_catalogo(connection)

        for nome, ddl in _TABLE_DDL.items():
            _criar_ou_validar(connection, nome, ddl, "table")
        for nome, ddl in _INDEX_DDL.items():
            _criar_ou_validar(connection, nome, ddl, "index")

        connection.execute(
            """INSERT INTO public_catalog_settings
               (id, enabled, updated_at, updated_by)
               VALUES (1, 0, ?, NULL)
               ON CONFLICT(id) DO NOTHING""",
            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"),),
        )
        configuracao = connection.execute(
            "SELECT id, enabled FROM public_catalog_settings WHERE id=1"
        ).fetchone()
        if configuracao is None or configuracao["enabled"] not in (0, 1):
            raise RuntimeError(
                "Configuração do catálogo público ausente ou inválida; o estado deve permanecer OFF."
            )

        connection.commit()
        return caminho
    except Exception:
        if connection.in_transaction:
            connection.rollback()
        raise
    finally:
        connection.close()
