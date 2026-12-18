from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flavors.autoseg.modules import schema_bootstrap
from officina.core import public_service_requests


class PublicServiceRequestsSchemaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="autoseg_public_schema_")
        self.database = str(Path(self.temp.name) / "autoseg.sqlite")

    def tearDown(self):
        self.temp.cleanup()

    def _version(self):
        with sqlite3.connect(self.database) as connection:
            return connection.execute("PRAGMA user_version").fetchone()[0]

    def _connect(self):
        connection = sqlite3.connect(self.database)
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _create_v1_database(self):
        # Construct a real PC-A1/v1 database through the canonical entry point.
        # The no-op v2 hook represents a build that predates this migration.
        with patch.object(schema_bootstrap, "_install_v2", return_value=None), \
             patch.object(schema_bootstrap, "_install_v3", return_value=None), \
             patch.object(schema_bootstrap, "_install_v4", return_value=None), \
             patch.object(schema_bootstrap, "_install_v5", return_value=None), \
             patch.object(schema_bootstrap, "_install_v6", return_value=None), \
             patch.object(schema_bootstrap, "_install_v7", return_value=None), \
             patch.object(schema_bootstrap, "_install_v8", return_value=None), \
             patch.object(schema_bootstrap, "_install_v9", return_value=None), \
             patch.object(schema_bootstrap, "_install_v10", return_value=None):
            schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with sqlite3.connect(self.database) as connection:
            connection.execute("PRAGMA user_version=1")

    def _insert_service(self, connection, name="Servico publico"):
        return connection.execute(
            """INSERT INTO catalogo_servicos
               (nome, descricao, preco_servico_centavos, materiais_json,
                relatorio_padrao, ativo, criado_em, atualizado_em)
               VALUES (?, '', 12500, '[]', '', 1, '2026-01-01', '2026-01-01')""",
            (name,),
        ).lastrowid

    def _insert_request(self, connection, *, idem="idem-1"):
        return connection.execute(
            """INSERT INTO public_service_requests
               (idempotency_sha256, payload_sha256,
                contact_name, contact_phone, consented_at,
                privacy_notice_version, pii_deletion_due_at, created_at,
                updated_at)
               VALUES (?, 'payload-hash', 'Contato', '51999990000',
                       '2026-01-01', 'v1', '2027-01-01', '2026-01-01', '2026-01-01')""",
            (idem,),
        ).lastrowid

    @staticmethod
    def _table_row_counts(connection):
        tables = [
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return {
            name: connection.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for name in tables
        }

    @staticmethod
    def _schema_snapshot(connection):
        return connection.execute(
            """SELECT type, name, tbl_name, sql FROM sqlite_master
               WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"""
        ).fetchall()

    def test_fresh_database_installs_v2_tables_columns_and_off_seed(self):
        schema_bootstrap.preparar_esquema_compartilhado(self.database)

        with self._connect() as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 10)
            columns = {
                row[1]: row for row in connection.execute("PRAGMA table_info(catalogo_servicos)")
            }
            self.assertEqual(
                set(columns) & {
                    "published", "public_category", "public_price_mode",
                    "quantity_unit", "min_quantity", "max_quantity",
                    "public_order", "public_visit_fee_included",
                },
                {
                    "published", "public_category", "public_price_mode",
                    "quantity_unit", "min_quantity", "max_quantity",
                    "public_order", "public_visit_fee_included",
                },
            )
            expected_tables = {
                "service_option_groups",
                "service_options",
                "public_catalog_settings",
                "public_catalog_settings_events",
                "public_service_requests",
                "public_service_request_items",
                "public_service_request_events",
                "public_service_request_links",
            }
            created_tables = {
                row[0] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            self.assertTrue(expected_tables.issubset(created_tables))
            config = connection.execute(
                "SELECT id, enabled, updated_at, updated_by "
                "FROM public_catalog_settings"
            ).fetchone()
            self.assertEqual(config[0:2], (1, 0))
            self.assertTrue(config[2])
            self.assertIsNone(config[3])

    def test_v1_catalogue_rows_are_preserved_with_only_safe_defaults(self):
        self._create_v1_database()
        with sqlite3.connect(self.database) as connection:
            service_id = self._insert_service(connection, "Preco legado")
            old_row = connection.execute(
                "SELECT id, nome, preco_servico_centavos FROM catalogo_servicos WHERE id=?",
                (service_id,),
            ).fetchone()
            before_counts = self._table_row_counts(connection)

        schema_bootstrap.preparar_esquema_compartilhado(self.database)

        with sqlite3.connect(self.database) as connection:
            migrated = connection.execute(
                """SELECT id, nome, preco_servico_centavos, published,
                          public_category, public_price_mode, quantity_unit,
                          min_quantity, max_quantity, public_order,
                          public_visit_fee_included
                   FROM catalogo_servicos WHERE id=?""",
                (service_id,),
            ).fetchone()
            self.assertEqual(migrated, (*old_row, 0, "", "orcamento", "un", 1, 1, 100, 0))
            after_counts = self._table_row_counts(connection)
            for name, count in before_counts.items():
                self.assertEqual(after_counts[name], count, name)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 10)

    def test_migration_is_idempotent_after_schema_commit_before_version_record(self):
        self._create_v1_database()
        schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with sqlite3.connect(self.database) as connection:
            connection.execute("PRAGMA user_version=1")
            before_schema = self._schema_snapshot(connection)
            before_counts = self._table_row_counts(connection)

        schema_bootstrap.preparar_esquema_compartilhado(self.database)

        with sqlite3.connect(self.database) as connection:
            self.assertEqual(self._schema_snapshot(connection), before_schema)
            self.assertEqual(self._table_row_counts(connection), before_counts)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 10)

    def test_failed_install_rolls_back_ddl_seed_and_leaves_version_one(self):
        self._create_v1_database()
        failing_datetime = SimpleNamespace(
            now=lambda: (_ for _ in ()).throw(RuntimeError("seed failure"))
        )
        with patch.object(public_service_requests, "datetime", failing_datetime):
            with self.assertRaisesRegex(RuntimeError, "seed failure"):
                schema_bootstrap.preparar_esquema_compartilhado(self.database)

        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
            catalog_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(catalogo_servicos)")
            }
            self.assertNotIn("published", catalog_columns)
            self.assertIsNone(connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='public_service_requests'"
            ).fetchone())
            self.assertIsNone(connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='public_catalog_settings'"
            ).fetchone())

        schema_bootstrap.preparar_esquema_compartilhado(self.database)
        self.assertEqual(self._version(), 10)

    def test_rejects_incompatible_existing_catalogue_column_without_partial_changes(self):
        self._create_v1_database()
        with sqlite3.connect(self.database) as connection:
            connection.execute("ALTER TABLE catalogo_servicos ADD COLUMN published TEXT")
            before = self._schema_snapshot(connection)
        with self.assertRaisesRegex(RuntimeError, "definição diferente"):
            schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(self._schema_snapshot(connection), before)

    def test_future_version_is_rejected_before_schema_is_touched(self):
        Path(self.database).touch()
        with sqlite3.connect(self.database) as connection:
            connection.execute("PRAGMA user_version=11")
            before = self._schema_snapshot(connection)
        with self.assertRaisesRegex(RuntimeError, "newer"):
            schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with sqlite3.connect(self.database) as connection:
            self.assertEqual(self._schema_snapshot(connection), before)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 11)

    def test_status_price_mode_and_fixed_quote_price_checks(self):
        schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with self._connect() as connection:
            request_id = self._insert_request(connection)
            service_id = self._insert_service(connection)
            item_base = (
                request_id, "Item", "Descrição", 1,
                "orcamento", None, None,
            )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE public_service_requests SET status='Desconhecida' WHERE id=?",
                    (request_id,),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE catalogo_servicos SET public_price_mode='invalido' WHERE id=?",
                    (service_id,),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE public_catalog_settings SET enabled=2 WHERE id=1"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """INSERT INTO public_service_request_items
                       (request_id, name_snapshot, description_snapshot, quantity,
                        price_mode_snapshot, unit_price_cents, total_cents)
                       VALUES (?, ?, ?, ?, 'valor-invalido', NULL, NULL)""",
                    item_base[:4],
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """INSERT INTO public_service_request_items
                       (request_id, name_snapshot, description_snapshot, quantity,
                        price_mode_snapshot, unit_price_cents, total_cents)
                       VALUES (?, ?, ?, ?, ?, 0, 0)""",
                    item_base[:5],
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """INSERT INTO public_service_request_items
                       (request_id, name_snapshot, description_snapshot, quantity,
                        price_mode_snapshot, unit_price_cents, total_cents)
                       VALUES (?, ?, ?, ?, 'fixo', NULL, NULL)""",
                    item_base[:4],
                )
            # A quote item with NULL prices is valid; fixed prices must be positive.
            connection.execute(
                """INSERT INTO public_service_request_items
                   (request_id, name_snapshot, description_snapshot, quantity,
                    price_mode_snapshot, unit_price_cents, total_cents)
                   VALUES (?, ?, ?, ?, 'orcamento', NULL, NULL)""",
                item_base[:4],
            )
            connection.execute(
                """INSERT INTO public_service_request_items
                   (request_id, name_snapshot, description_snapshot, quantity,
                    price_mode_snapshot, unit_price_cents, total_cents)
                   VALUES (?, 'Fixo', 'Descrição', 1, 'fixo', 100, 100)""",
                (request_id,),
            )

    def test_unique_idempotency_key_is_enforced(self):
        schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with self._connect() as connection:
            self._insert_request(connection, idem="same-key")
            with self.assertRaises(sqlite3.IntegrityError):
                self._insert_request(connection, idem="same-key")

    def test_foreign_key_cascade_and_set_null_behaviour(self):
        schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with self._connect() as connection:
            provider_id = connection.execute(
                """INSERT INTO prestadores
                   (nome, email, senha_hash, criado_em)
                   VALUES ('Prestador', 'prestador@example.test', 'hash', '2026-01-01')"""
            ).lastrowid
            service_id = self._insert_service(connection)
            connection.execute(
                "UPDATE public_catalog_settings SET updated_by=? WHERE id=1",
                (provider_id,),
            )
            group_id = connection.execute(
                """INSERT INTO service_option_groups
                   (service_id, key, label, kind, created_at, updated_at)
                   VALUES (?, 'tamanho', 'Tamanho', 'unica', '2026-01-01', '2026-01-01')""",
                (service_id,),
            ).lastrowid
            option_id = connection.execute(
                """INSERT INTO service_options
                   (group_id, key, label) VALUES (?, 'grande', 'Grande')""",
                (group_id,),
            ).lastrowid
            request_id = self._insert_request(connection)
            item_id = connection.execute(
                """INSERT INTO public_service_request_items
                   (request_id, service_id, name_snapshot, description_snapshot,
                    quantity, price_mode_snapshot, unit_price_cents,
                    total_cents)
                   VALUES (?, ?, 'Servico', 'Snapshot', 1, 'fixo', 100, 100)""",
                (request_id, service_id),
            ).lastrowid
            event_id = connection.execute(
                """INSERT INTO public_service_request_events
                   (request_id, actor_kind, actor_provider_id, action, created_at)
                   VALUES (?, 'provider', ?, 'analise', '2026-01-01')""",
                (request_id, provider_id),
            ).lastrowid
            connection.execute(
                """INSERT INTO public_catalog_settings_events
                   (provider_id, previous_enabled, new_enabled, created_at)
                   VALUES (?, 0, 1, '2026-01-01')""",
                (provider_id,),
            )

            connection.execute("DELETE FROM catalogo_servicos WHERE id=?", (service_id,))
            self.assertIsNone(connection.execute(
                "SELECT 1 FROM service_option_groups WHERE id=?", (group_id,)
            ).fetchone())
            self.assertIsNone(connection.execute(
                "SELECT 1 FROM service_options WHERE id=?", (option_id,)
            ).fetchone())
            self.assertIsNone(connection.execute(
                "SELECT service_id FROM public_service_request_items WHERE id=?", (item_id,)
            ).fetchone()[0])

            connection.execute("DELETE FROM prestadores WHERE id=?", (provider_id,))
            self.assertIsNone(connection.execute(
                "SELECT updated_by FROM public_catalog_settings WHERE id=1"
            ).fetchone()[0])
            self.assertIsNone(connection.execute(
                "SELECT actor_provider_id FROM public_service_request_events WHERE id=?",
                (event_id,),
            ).fetchone()[0])
            # This audit table deliberately keeps a historical numeric actor
            # reference without a foreign key, as specified by the schema.
            self.assertEqual(connection.execute(
                "SELECT provider_id FROM public_catalog_settings_events"
            ).fetchone()[0], provider_id)

            connection.execute("DELETE FROM public_service_requests WHERE id=?", (request_id,))
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM public_service_request_items WHERE request_id=?", (request_id,)
            ).fetchone()[0], 0)
            self.assertEqual(connection.execute(
                "SELECT COUNT(*) FROM public_service_request_events WHERE request_id=?", (request_id,)
            ).fetchone()[0], 0)
            self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_migration_adds_no_legacy_customer_os_or_finance_rows(self):
        self._create_v1_database()
        with sqlite3.connect(self.database) as connection:
            before_counts = self._table_row_counts(connection)
        schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with sqlite3.connect(self.database) as connection:
            after_counts = self._table_row_counts(connection)
            for table in (
                "clientes", "v9_usuarios", "v9_organizacoes", "ordens_servico",
                "financeiro", "financeiro_mascaras", "empresa_movimentos",
                "api_tokens", "api_acessos", "produtividade_repasses",
            ):
                if table in before_counts:
                    self.assertEqual(after_counts[table], before_counts[table], table)
            for table, count in before_counts.items():
                self.assertEqual(after_counts[table], count, table)

    def test_catalog_quantity_pair_check_is_enforced_by_this_sqlite(self):
        self.assertTrue(sqlite3.sqlite_version)
        schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with self._connect() as connection:
            service_id = self._insert_service(connection)
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE catalogo_servicos SET max_quantity=0 WHERE id=?",
                    (service_id,),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE catalogo_servicos SET min_quantity=2 WHERE id=?",
                    (service_id,),
                )


if __name__ == "__main__":
    unittest.main()
