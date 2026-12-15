"""Bound public HTTP work with independent per-IP budgets and active slots.

Budgets use a monotonic clock to avoid bypass when wall-clock time changes.
These defenses supplement (not replace) the authentication-specific limiter.
For direct connections only the peer socket address is used. When the peer is
loopback (Cloudflare Tunnel / local proxy), the validated client IP header is
used so one visitor cannot exhaust the whole installation budget.
"""
from __future__ import annotations

from collections import deque
import ipaddress
from math import ceil
from threading import BoundedSemaphore, Lock
import time


class PublicBudget:
    def __init__(self, *, clock=time.monotonic, period=60,
                 limits=None, max_concurrent=32):
        self.clock = clock
        self.period = float(period)
        self.limits = dict(limits or {'login': 40, 'public': 180, 'read': 480})
        self._requests = {}
        self._lock = Lock()
        self._slots = BoundedSemaphore(int(max_concurrent))

    def reserve(self, peer_ip: str, category: str) -> int:
        """Return zero when allowed, or integral seconds for Retry-After."""
        key = (str(peer_ip or 'unknown')[:128], str(category or 'public'))
        limit = max(1, int(self.limits.get(category, self.limits.get('public', 180))))
        now = self.clock()
        with self._lock:
            if len(self._requests) > 2048:
                self._requests = {k:v for k,v in self._requests.items()
                                  if v and now-v[-1] < self.period}
            history = self._requests.setdefault(key, deque())
            while history and now - history[0] >= self.period:
                history.popleft()
            if len(history) >= limit:
                return max(1, ceil(self.period-(now-history[0])))
            history.append(now)
            return 0

    def enter(self) -> bool:
        return self._slots.acquire(blocking=False)

    def leave(self) -> None:
        self._slots.release()


def category(method: str, path: str) -> str | None:
    """Treat only unauthenticated entry points and APIs as public work."""
    from urllib.parse import urlsplit
    clean = urlsplit(str(path or '')).path.rstrip('/') or '/'
    if (clean in ('/login', '/entrar', '/solicitar')
            or clean.endswith('/desktop/login')) and method == 'POST':
        return 'login' if clean != '/solicitar' else 'public'
    if (clean.startswith('/api/v1/') or clean == '/api/v1'
            or clean.startswith('/api/cep/') or clean.startswith('/api/localizacao/')
            or clean in ('/pj-publicas', '/solicitar', '/login', '/', '/loja', '/pedido/novo', '/pedido/recebido', '/acompanhar', '/acompanhar/relatorio', '/conta', '/criar-conta')
            or clean.startswith('/acompanhar/foto/')):
        return 'read' if method in ('GET', 'HEAD', 'OPTIONS') else 'public'
    return None


def client_ip(peer: str, headers) -> str:
    """Resolve the client IP, trusting proxy headers only from loopback peers."""
    socket_ip = str(peer or '').strip()
    if socket_ip in ('127.0.0.1', '::1'):
        candidate = str(headers.get('CF-Connecting-IP', '') or '').strip()
        if not candidate:
            forwarded = str(headers.get('X-Forwarded-For', '') or '').strip()
            candidate = forwarded.split(',')[0].strip() if forwarded else ''
        if candidate:
            try:
                return str(ipaddress.ip_address(candidate))
            except ValueError:
                pass
    return socket_ip


def reject_overload(handler, retry: int) -> None:
    """Return a complete 429 with retry advice without reading the request."""
    import json
    content = json.dumps({'error': {'code': 'rate_limited',
        'message': 'Limite temporário de solicitações. Tente novamente.'}}
    ).encode('utf-8')
    handler.send_response(429)
    handler.send_header('Retry-After', str(max(1, int(retry))))
    handler.send_header('Content-Type', 'application/json; charset=utf-8')
    handler.send_header('Cache-Control', 'no-store')
    handler.send_header('Content-Length', str(len(content)))
    handler.end_headers()
    handler.wfile.write(content)


def guarded(method, budget: PublicBudget, *, is_admin=None):
    """Wrap an HTTP handler without changing its routing or body-limit rules.

    Verified administrators are never rate-limited or held in public slots.
    ``is_admin`` is an optional read-only predicate supplied by the host app.
    """
    from functools import wraps
    @wraps(method)
    def wrapper(handler, *args, **kwargs):
        if is_admin is not None:
            try:
                if is_admin(handler):
                    return method(handler, *args, **kwargs)
            except Exception:
                pass
        kind = category(str(handler.command), str(handler.path))
        if kind is None:
            return method(handler, *args, **kwargs)
        if not budget.enter():
            return reject_overload(handler, 2)
        try:
            peer = handler.client_address[0] if handler.client_address else ''
            retry = budget.reserve(client_ip(peer, handler.headers), kind)
            if retry:
                return reject_overload(handler, retry)
            return method(handler, *args, **kwargs)
        finally:
            budget.leave()
    return wrapper
