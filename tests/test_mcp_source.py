"""Tests for MCP source access and the local `/source_code/AUTOSEG` mirror."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from flavors.autoseg.modules import accounts, mcp_source
from flavors.autoseg.modules.portal_prestador import PortalPrestador
from flavors.autoseg.modules.schema_bootstrap import preparar_esquema_compartilhado


class McpSourceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='autoseg_source_')
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.repo = root / 'repo'
        self.repo.mkdir()
        self._git('init', '-b', 'main')
        self._git('config', 'user.name', 'Test')
        self._git('config', 'user.email', 'test@example.invalid')
        (self.repo / 'README.md').write_text('main branch readme\n', encoding='utf-8')
        (self.repo / 'flavors' / 'autoseg').mkdir(parents=True)
        (self.repo / 'flavors' / 'autoseg' / 'mod.py').write_text(
            'def answer():\n    return 42\n', encoding='utf-8')
        self._git('add', '.')
        self._git('commit', '-m', 'main commit')
        self._git('branch', 'dev')
        self._git('checkout', 'dev')
        (self.repo / 'README.md').write_text('dev branch readme\n', encoding='utf-8')
        self._git('add', 'README.md')
        self._git('commit', '-m', 'dev commit')
        self._git('checkout', 'main')

        self.database = str(root / 'source.db')
        preparar_esquema_compartilhado(self.database)
        accounts.install(self.database)
        self.env = patch.dict(os.environ, {
            'AUTOSEG_SOURCE_ROOT': str(self.repo),
            'AUTOSEG_UNIFIED_LOGIN': '1',
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.portal = PortalPrestador(self.database, '127.0.0.1', 0)
        self.portal.iniciar()
        self.addCleanup(self.portal.parar)
        self.base = f'http://127.0.0.1:{self.portal.porta}'

    def _git(self, *args):
        subprocess.run(['git', '-C', str(self.repo), *args], check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def _get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=20) as response:
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()

    def test_source_module_tree_read_search_and_limits(self):
        self.assertIn('main', mcp_source.branches())
        self.assertIn('dev', mcp_source.branches())
        root = mcp_source.tree('main', '', recursive=False)
        names = {item['nome']: item['tipo'] for item in root['entradas']}
        self.assertEqual('arquivo', names['README.md'])
        self.assertEqual('diretorio', names['flavors'])
        recursive = mcp_source.tree('main', 'flavors', recursive=True)
        self.assertEqual(['flavors/autoseg/mod.py'],
                         [item['caminho'] for item in recursive['entradas']])
        file_main = mcp_source.read_file('main', 'README.md')
        self.assertIn('main branch readme', file_main['conteudo'])
        file_dev = mcp_source.read_file('dev', 'README.md')
        self.assertIn('dev branch readme', file_dev['conteudo'])
        found = mcp_source.search('main', 'return 42')
        self.assertEqual('flavors/autoseg/mod.py', found[0]['caminho'])
        with self.assertRaises(mcp_source.SourceError):
            mcp_source.read_file('main', '../README.md')
        with self.assertRaises(mcp_source.SourceError):
            mcp_source.read_file('main', '.git/config')
        with self.assertRaises(mcp_source.SourceError):
            mcp_source.read_file('main', 'missing.txt')
        with self.assertRaises(mcp_source.SourceError):
            mcp_source.tree('main', 'missing-dir')

    def test_http_mirror_files_tree_archive_and_git(self):
        status, headers, body = self._get('/source_code/AUTOSEG')
        self.assertEqual(200, status)
        self.assertIn('application/json', headers['Content-Type'])
        meta = json.loads(body)
        self.assertIn('main', meta['branches'])
        self.assertIn('dev', meta['branches'])

        status, headers, body = self._get('/source_code/AUTOSEG/main/README.md')
        self.assertEqual(200, status)
        self.assertIn('text/plain', headers['Content-Type'])
        self.assertIn(b'main branch readme', body)
        status, _headers, body = self._get('/source_code/AUTOSEG/dev/README.md')
        self.assertIn(b'dev branch readme', body)

        status, headers, body = self._get('/source_code/AUTOSEG/main/flavors')
        self.assertEqual(200, status)
        listing = json.loads(body)
        self.assertEqual(['flavors/autoseg'], [x['caminho'] for x in listing['entradas']])
        status, _headers, body = self._get('/source_code/AUTOSEG/main/flavors?recursivo=1')
        listing = json.loads(body)
        self.assertEqual(['flavors/autoseg/mod.py'],
                         [x['caminho'] for x in listing['entradas']])

        status, headers, body = self._get('/source_code/AUTOSEG/main.tar.gz')
        self.assertEqual(200, status)
        self.assertEqual('application/gzip', headers['Content-Type'])
        self.assertTrue(body.startswith(b'\x1f\x8b'))
        status, headers, body = self._get('/source_code/AUTOSEG/dev.zip')
        self.assertEqual(200, status)
        self.assertEqual('application/zip', headers['Content-Type'])
        self.assertTrue(body.startswith(b'PK'))

        status, _headers, _body = self._get('/source_code/AUTOSEG/main/.git/config')
        self.assertEqual(404, status)
        status, _headers, _body = self._get('/source_code/AUTOSEG/main/..%2fsecret')
        self.assertEqual(404, status)

        status, _headers, body = self._get('/source_code/AUTOSEG.git/HEAD')
        self.assertEqual(200, status)
        self.assertIn(b'ref:', body)
        status, _headers, body = self._get('/source_code/AUTOSEG.git/info/refs')
        self.assertEqual(200, status)
        self.assertIn(b'refs/heads/main', body)
        status, _headers, _body = self._get('/source_code/AUTOSEG.git/config')
        self.assertEqual(404, status)

        clone_dir = Path(self.tmp.name) / 'clone'
        proc = subprocess.run(
            ['git', 'clone', self.base + '/source_code/AUTOSEG.git', str(clone_dir)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(0, proc.returncode, proc.stderr.decode('utf-8', 'replace'))
        self.assertIn('main branch readme',
                      (clone_dir / 'README.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
