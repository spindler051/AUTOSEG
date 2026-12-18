"""Read-only source-code access for MCP agents and the local source mirror.

The module reads tracked files from the deployed Git repository, never from
untracked files on disk. It backs both the MCP source tools and the public
``/source_code/AUTOSEG`` HTTP endpoints (including a dumb-Git fallback for
sandboxes that cannot resolve GitHub DNS).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

MAX_FILE_BYTES = 256 * 1024
MAX_TREE_ENTRIES = 3000
MAX_GREP_MATCHES = 80
MAX_GREP_BYTES = 64000


class SourceError(ValueError):
    pass


def repo_root() -> Path:
    configured = os.environ.get('AUTOSEG_SOURCE_ROOT')
    if configured:
        return Path(configured).resolve()
    return Path(__file__).resolve().parents[3]


def _run(args, *, timeout=15):
    root = repo_root()
    if not (root / '.git').exists():
        raise SourceError('Repositório de código não disponível.')
    env = dict(os.environ)
    env['GIT_TERMINAL_PROMPT'] = '0'
    try:
        proc = subprocess.run(
            ['git', '-C', str(root), *args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout, env=env, check=False)
    except FileNotFoundError:
        raise SourceError('git não está disponível no servidor.') from None
    except subprocess.TimeoutExpired:
        raise SourceError('Tempo limite ao consultar o repositório.') from None
    if proc.returncode != 0:
        detail = proc.stderr.decode('utf-8', 'replace').strip().splitlines()
        raise SourceError(detail[-1] if detail else 'Falha ao consultar o repositório.')
    return proc.stdout


def _valid_branch_name(value: str) -> bool:
    if not isinstance(value, str) or not value or len(value) > 120:
        return False
    if value.startswith('-') or value.startswith('/') or value.endswith('/'):
        return False
    if '..' in value or '//' in value or ' ' in value:
        return False
    return bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]*', value))


def branches() -> list[str]:
    raw = _run(['for-each-ref', '--format=%(refname:short)', 'refs/heads/'])
    values = []
    for line in raw.decode('utf-8', 'replace').splitlines():
        name = line.strip()
        if _valid_branch_name(name) and name not in values:
            values.append(name)
    return sorted(values, key=lambda name: (name not in ('main', 'dev'), name))


def _branch(branch: str | None) -> str:
    name = str(branch or 'main').strip() or 'main'
    if not _valid_branch_name(name):
        raise SourceError('Branch inválida.')
    if name not in branches():
        raise SourceError('Branch não encontrada no repositório local.')
    return name


def _path(path: str | None) -> str:
    raw = unquote(str(path or '')).strip().replace('\\', '/')
    while raw.startswith('/'):
        raw = raw[1:]
    if not raw or raw == '.':
        return ''
    if len(raw) > 500 or '\x00' in raw or ':' in raw:
        raise SourceError('Caminho inválido.')
    parts = []
    for part in raw.split('/'):
        if part in ('', '.'):
            continue
        if part == '..' or part == '.git' or len(part) > 200:
            raise SourceError('Caminho inválido.')
        parts.append(part)
    return '/'.join(parts)


def _files(branch: str) -> list[str]:
    raw = _run(['ls-tree', '-r', '-z', '--name-only', branch])
    return sorted(name for name in raw.decode('utf-8', 'replace').split('\x00') if name)


def _entries(branch: str, path: str, recursive: bool) -> list[dict]:
    files = _files(branch)
    prefix = (path + '/') if path else ''
    if path and path not in files and not any(name.startswith(prefix) for name in files):
        raise SourceError('Caminho não encontrado no repositório.')
    if recursive:
        found = [name for name in files if name.startswith(prefix)]
        return [{'nome': name.rsplit('/', 1)[-1], 'caminho': name, 'tipo': 'arquivo'}
                for name in found[:MAX_TREE_ENTRIES]]
    children = {}
    for name in files:
        if not name.startswith(prefix):
            continue
        rest = name[len(prefix):]
        if not rest:
            continue
        first = rest.split('/', 1)[0]
        child_path = prefix + first
        kind = 'diretorio' if '/' in rest else 'arquivo'
        if children.get(first) != 'diretorio':
            children[first] = kind
    return [{'nome': name, 'caminho': prefix + name, 'tipo': children[name]}
            for name in sorted(children, key=lambda item: (children[item] != 'diretorio', item))]


def tree(branch: str | None = None, path: str | None = None,
         recursive: bool = False) -> dict:
    name = _branch(branch)
    clean = _path(path)
    entries = _entries(name, clean, bool(recursive))
    return {
        'branch': name,
        'caminho': clean,
        'entradas': entries,
        'total_entradas': len(entries),
    }


def read_file(branch: str | None, path: str | None) -> dict:
    name = _branch(branch)
    clean = _path(path)
    if not clean:
        raise SourceError('Informe o caminho do arquivo.')
    files = _files(name)
    if clean not in files:
        raise SourceError('Arquivo não encontrado no repositório.')
    ref = f'{name}:{clean}'
    size_raw = _run(['cat-file', '-s', ref]).decode('ascii', 'replace').strip()
    try:
        size = int(size_raw)
    except ValueError:
        raise SourceError('Arquivo inválido.') from None
    if size > MAX_FILE_BYTES:
        raise SourceError('Arquivo maior que o limite de 256 KiB para leitura pelo MCP.')
    data = _run(['cat-file', '-p', ref])
    digest = hashlib.sha256(data).hexdigest()
    result = {'branch': name, 'caminho': clean, 'tamanho': len(data),
              'sha256': digest}
    if b'\x00' in data:
        result.update({'binario': True,
                       'base64': base64.b64encode(data).decode('ascii')})
    else:
        result.update({'binario': False,
                       'conteudo': data.decode('utf-8', 'replace')})
    return result


def raw_file(branch: str | None, path: str | None) -> tuple[bytes, str]:
    name = _branch(branch)
    clean = _path(path)
    files = _files(name)
    if clean not in files:
        raise SourceError('Arquivo não encontrado.')
    ref = f'{name}:{clean}'
    size = int(_run(['cat-file', '-s', ref]).decode('ascii', 'replace').strip())
    if size > 10 * 1024 * 1024:
        raise SourceError('Arquivo grande demais para o espelho HTTP.')
    data = _run(['cat-file', '-p', ref])
    mime = 'application/octet-stream' if b'\x00' in data else 'text/plain; charset=utf-8'
    return data, mime


def search(branch: str | None, term: str) -> list[dict]:
    name = _branch(branch)
    text = str(term or '')
    if not 2 <= len(text) <= 200 or '\x00' in text:
        raise SourceError('Informe um termo de busca entre 2 e 200 caracteres.')
    env = dict(os.environ)
    env['GIT_TERMINAL_PROMPT'] = '0'
    try:
        proc = subprocess.run(
            ['git', '-C', str(repo_root()), 'grep', '-n', '-I', '-F',
             '-e', text, name, '--'],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=15, env=env, check=False)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        raise SourceError('Busca indisponível no repositório local.') from None
    if proc.returncode not in (0, 1):
        raise SourceError('Falha ao buscar no repositório.')
    matches = []
    for line in proc.stdout[:MAX_GREP_BYTES].decode('utf-8', 'replace').splitlines():
        parts = line.split(':', 3)
        if len(parts) != 4:
            continue
        _branch_part, path, line_no, content = parts
        try:
            line_number = int(line_no)
        except ValueError:
            continue
        matches.append({'branch': name, 'caminho': path,
                        'linha': line_number, 'texto': content[:500]})
        if len(matches) >= MAX_GREP_MATCHES:
            break
    return matches


def archive(branch: str | None, fmt: str = 'tar.gz') -> tuple[bytes, str, str]:
    name = _branch(branch)
    if fmt == 'zip':
        data = _run(['archive', '--format=zip', name], timeout=60)
        return data, 'application/zip', f'AUTOSEG-{name.replace("/", "-")}.zip'
    data = _run(['archive', '--format=tar.gz', name], timeout=60)
    return data, 'application/gzip', f'AUTOSEG-{name.replace("/", "-")}.tar.gz'


def _git_dir() -> Path:
    raw = _run(['rev-parse', '--absolute-git-dir']).decode('utf-8', 'replace').strip()
    path = Path(raw)
    if not path.is_dir():
        raise SourceError('Diretório Git indisponível.')
    return path


def git_dumb_file(relative: str) -> tuple[bytes, str]:
    rel = unquote(str(relative or '')).strip().lstrip('/')
    if not rel or '..' in rel or '\x00' in rel or rel.startswith('.git'):
        raise SourceError('Arquivo Git inválido.')
    if rel == 'info/refs':
        try:
            _run(['update-server-info'], timeout=15)
        except SourceError:
            pass
    allowed = rel in ('HEAD', 'info/refs', 'objects/info/packs')
    if rel.startswith('objects/') and not allowed:
        allowed = bool(re.fullmatch(r'objects/(?:[0-9a-f]{2}/[0-9a-f]{38,64}|pack/pack-[0-9a-f]{40,64}\.(?:pack|idx))', rel))
    if not allowed:
        raise SourceError('Arquivo Git não exposto.')
    path = _git_dir() / rel
    if not path.is_file():
        raise SourceError('Arquivo Git não encontrado.')
    data = path.read_bytes()
    mime = 'application/octet-stream'
    if rel in ('HEAD', 'info/refs', 'objects/info/packs'):
        mime = 'text/plain; charset=utf-8'
    return data, mime


def _json_bytes(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')


def _match_branch(rest: str) -> tuple[str, str] | None:
    for name in sorted(branches(), key=len, reverse=True):
        if rest == name:
            return name, ''
        if rest.startswith(name + '/'):
            return name, rest[len(name) + 1:]
    return None


def serve_http(handler, path: str, *, mirror_url: str = '') -> bool:
    """Serve the public read-only source mirror. Returns False if not ours."""
    decoded = unquote(path)
    if decoded == '/source_code/AUTOSEG.git' or decoded.startswith('/source_code/AUTOSEG.git/'):
        rest = decoded[len('/source_code/AUTOSEG.git'):].lstrip('/')
        try:
            data, mime = git_dumb_file(rest)
        except SourceError:
            return False
        handler.send_bytes(data, mime)
        return True
    prefix = '/source_code/AUTOSEG'
    if decoded == prefix or decoded.startswith(prefix + '/'):
        rest = decoded[len(prefix):].lstrip('/')
        if not rest:
            available = branches()
            payload = {
                'repositorio': 'AUTOSEG',
                'branches': available,
                'padrao': 'main' if 'main' in available else (available[0] if available else ''),
                'layout': '/source_code/AUTOSEG/<branch>/<caminho>',
                'indice_json': '/source_code/AUTOSEG/<branch>/',
                'arquivos': '/source_code/AUTOSEG/<branch>/<caminho>',
                'downloads': ['/source_code/AUTOSEG/<branch>.tar.gz',
                              '/source_code/AUTOSEG/<branch>.zip'],
                'git_clone': '/source_code/AUTOSEG.git',
                'espelho': mirror_url or '/source_code/AUTOSEG',
            }
            handler.send_bytes(_json_bytes(payload), 'application/json; charset=utf-8')
            return True
        for suffix, fmt in (('.tar.gz', 'tar.gz'), ('.zip', 'zip')):
            if rest.endswith(suffix):
                candidate = rest[:-len(suffix)]
                if candidate in branches():
                    try:
                        data, mime, filename = archive(candidate, fmt)
                    except SourceError:
                        return False
                    handler.send_bytes(data, mime, filename=filename)
                    return True
        matched = _match_branch(rest)
        if matched is None:
            return False
        branch, sub = matched
        try:
            clean = _path(sub)
        except SourceError:
            return False
        if not clean:
            payload = tree(branch, '', False)
            handler.send_bytes(_json_bytes(payload), 'application/json; charset=utf-8')
            return True
        files = _files(branch)
        if clean in files:
            try:
                data, mime = raw_file(branch, clean)
            except SourceError:
                return False
            handler.send_bytes(data, mime)
            return True
        if any(name.startswith(clean + '/') for name in files):
            recursive = parse_qs(urlparse(handler.path).query).get('recursivo', ['0'])[0] in ('1', 'true')
            try:
                payload = tree(branch, clean, recursive)
            except SourceError:
                return False
            handler.send_bytes(_json_bytes(payload), 'application/json; charset=utf-8')
            return True
    return False
