from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flavors.autoseg.modules import schema_bootstrap


class SharedSchemaBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="autoseg_schema_")
        self.database = str(Path(self.temp.name) / "autoseg.sqlite")

    def tearDown(self):
        self.temp.cleanup()

    def _version(self):
        with sqlite3.connect(self.database) as connection:
            return connection.execute("PRAGMA user_version").fetchone()[0]

    def test_version_is_recorded_after_the_complete_installation(self):
        original = schema_bootstrap.feedback_portal.instalar

        def fail_after_core_install(_database):
            self.assertEqual(self._version(), 0)
            raise RuntimeError("injected flavor migration failure")

        with patch.object(schema_bootstrap.feedback_portal, "instalar",
                          side_effect=fail_after_core_install):
            with self.assertRaisesRegex(RuntimeError, "injected flavor"):
                schema_bootstrap.preparar_esquema_compartilhado(self.database)

        self.assertEqual(self._version(), 0)
        self.assertTrue(Path(self.database).is_file())

        with patch.object(schema_bootstrap.feedback_portal, "instalar",
                          wraps=original) as install_feedback:
            schema_bootstrap.preparar_esquema_compartilhado(self.database)
        self.assertEqual(self._version(), schema_bootstrap.SCHEMA_VERSION)
        install_feedback.assert_called_once_with(self.database)
        schema_bootstrap.assert_schema_ready(self.database)

    def test_completed_migration_is_not_reinstalled(self):
        schema_bootstrap.preparar_esquema_compartilhado(self.database)
        with patch.object(schema_bootstrap, "_install_v1",
                          side_effect=AssertionError("migration repeated")):
            self.assertEqual(
                schema_bootstrap.preparar_esquema_compartilhado(self.database),
                self.database,
            )
        self.assertEqual(self._version(), schema_bootstrap.SCHEMA_VERSION)

    def test_newer_schema_is_rejected_before_any_installation(self):
        Path(self.database).touch()
        with sqlite3.connect(self.database) as connection:
            connection.execute("PRAGMA user_version = 11")

        with self.assertRaisesRegex(RuntimeError, "newer"):
            schema_bootstrap.preparar_esquema_compartilhado(self.database)

        with sqlite3.connect(self.database) as connection:
            table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='prestadores'"
            ).fetchone()
        self.assertIsNone(table)

    def test_server_readiness_requires_explicit_bootstrap(self):
        Path(self.database).touch()
        with self.assertRaisesRegex(RuntimeError, "expected 10"):
            schema_bootstrap.assert_schema_ready(self.database)


if __name__ == "__main__":
    unittest.main()
