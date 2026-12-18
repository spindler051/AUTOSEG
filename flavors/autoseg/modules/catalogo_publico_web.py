"""Read-only public catalogue pages for AUTOSEG.

This module deliberately contains no schema management and no write paths.  It
uses only SELECT statements against the public catalogue contract supplied by
its owning migration.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import secrets
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urlparse, urlsplit

from officina.core import catalogo_servicos as catalogo
from officina.core import catalogo_publico_taxonomia as taxonomia
from officina.core import composicao
from officina.core import prestadores_ext as ext
from flavors.autoseg.modules import public_accounts, service_locations, web_cookie


PUBLIC_PATHS = frozenset(('/', '/loja', '/servicos', '/categorias', '/carrinho',
                         '/pedido/novo', '/pedido/recebido', '/acompanhar',
                         '/criar-conta', '/conta', '/sobre', '/privacidade',
                         '/termos'))
_WHATSAPP_DEFAULT_TEXT = 'ola gostaria de saber sobre os serviços disponiveis'


def _whatsapp_number() -> str:
    raw = str(os.environ.get('AUTOSEG_WHATSAPP') or '5500000000000')
    digits = re.sub(r'\D', '', raw)
    return digits or '5500000000000'


def _whatsapp_url(text: str | None = None) -> str:
    message = _WHATSAPP_DEFAULT_TEXT if text is None else str(text)
    return f'https://wa.me/{_whatsapp_number()}?text={quote(message)}'


def _whatsapp_icon() -> str:
    return (
        '<svg class="pub-whatsapp-icon" viewBox="0 0 32 32" fill="none" '
        'xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false">'
        '<path fill-rule="evenodd" clip-rule="evenodd" '
        'd="M16 31C23.732 31 30 24.732 30 17C30 9.26801 23.732 3 16 3C8.26801 3 2 9.26801 2 17C2 19.5109 2.661 21.8674 3.81847 23.905L2 31L9.31486 29.3038C11.3014 30.3854 13.5789 31 16 31ZM16 28.8462C22.5425 28.8462 27.8462 23.5425 27.8462 17C27.8462 10.4576 22.5425 5.15385 16 5.15385C9.45755 5.15385 4.15385 10.4576 4.15385 17C4.15385 19.5261 4.9445 21.8675 6.29184 23.7902L5.23077 27.7692L9.27993 26.7569C11.1894 28.0746 13.5046 28.8462 16 28.8462Z" '
        'fill="#BFC8D0"/>'
        '<path d="M28 16C28 22.6274 22.6274 28 16 28C13.4722 28 11.1269 27.2184 9.19266 25.8837L5.09091 26.9091L6.16576 22.8784C4.80092 20.9307 4 18.5589 4 16C4 9.37258 9.37258 4 16 4C22.6274 4 28 9.37258 28 16Z" '
        'fill="url(#paint0_linear_87_7264)"/>'
        '<path fill-rule="evenodd" clip-rule="evenodd" '
        'd="M16 30C23.732 30 30 23.732 30 16C30 8.26801 23.732 2 16 2C8.26801 2 2 8.26801 2 16C2 18.5109 2.661 20.8674 3.81847 22.905L2 30L9.31486 28.3038C11.3014 29.3854 13.5789 30 16 30ZM16 27.8462C22.5425 27.8462 27.8462 22.5425 27.8462 16C27.8462 9.45755 22.5425 4.15385 16 4.15385C9.45755 4.15385 4.15385 9.45755 4.15385 16C4.15385 18.5261 4.9445 20.8675 6.29184 22.7902L5.23077 26.7692L9.27993 25.7569C11.1894 27.0746 13.5046 27.8462 16 27.8462Z" '
        'fill="white"/>'
        '<path d="M12.5 9.49989C12.1672 8.83131 11.6565 8.8905 11.1407 8.8905C10.2188 8.8905 8.78125 9.99478 8.78125 12.05C8.78125 13.7343 9.52345 15.578 12.0244 18.3361C14.438 20.9979 17.6094 22.3748 20.2422 22.3279C22.875 22.2811 23.4167 20.0154 23.4167 19.2503C23.4167 18.9112 23.2062 18.742 23.0613 18.696C22.1641 18.2654 20.5093 17.4631 20.1328 17.3124C19.7563 17.1617 19.5597 17.3656 19.4375 17.4765C19.0961 17.8018 18.4193 18.7608 18.1875 18.9765C17.9558 19.1922 17.6103 19.083 17.4665 19.0015C16.9374 18.7892 15.5029 18.1511 14.3595 17.0426C12.9453 15.6718 12.8623 15.2001 12.5959 14.7803C12.3828 14.4444 12.5392 14.2384 12.6172 14.1483C12.9219 13.7968 13.3426 13.254 13.5313 12.9843C13.7199 12.7145 13.5702 12.305 13.4803 12.05C13.0938 10.953 12.7663 10.0347 12.5 9.49989Z" '
        'fill="white"/>'
        '<defs><linearGradient id="paint0_linear_87_7264" x1="26.5" y1="7" x2="4" y2="28" '
        'gradientUnits="userSpaceOnUse"><stop stop-color="#5BD066"/>'
        '<stop offset="1" stop-color="#27B43E"/></linearGradient></defs></svg>'
    )
_DETAIL_PATH = re.compile(r'^/servicos/([a-z0-9-]{1,120})$')
_LEGACY_DETAIL_PATH = re.compile(r'^/servicos/([0-9]{1,19})$')
_RESERVED_SERVICE_SLUGS = frozenset({'novo'})
_CATEGORY_PATH = re.compile(r'^/categorias/([a-z0-9-]{1,60})$')
_PUBLIC_UPLOAD_PATH = re.compile(
    r'^/catalogo-publico/(?:servico|opcao)-[0-9]{1,19}-[a-f0-9]{12}\.(jpg|png|webp)$')
_STATIC_OPTION_IMAGE = re.compile(
    r'^/catalogo-publico/opcoes/[a-z0-9][a-z0-9._-]{0,80}\.(jpg|jpeg|png|webp)$')
_ASSET_PATH = '/static/catalogo_publico.js'

# Exact, same-origin image allowlist.  Do not turn this into a generic static
# file handler: only the original AUTOSEG category photographs are public.
_PUBLIC_IMAGES = {
    '/catalogo-publico/portoes-eletronicos.jpg': ('portoes-eletronicos.jpg', 'image/jpeg'),
    '/catalogo-publico/interfones.png': ('interfones.png', 'image/png'),
    '/catalogo-publico/cerca-eletrica.png': ('cerca-eletrica.png', 'image/png'),
    '/catalogo-publico/cftv.jpg': ('cftv.jpg', 'image/jpeg'),
    '/catalogo-publico/alarmes.jpg': ('alarmes.jpg', 'image/jpeg'),
    '/catalogo-publico/portas-automaticas.jpg': ('portas-automaticas.jpg', 'image/jpeg'),
    '/catalogo-publico/hero-servicos.jpg': ('hero-servicos.jpg', 'image/jpeg'),
}


def is_detail_path(path: str) -> bool:
    match = _DETAIL_PATH.fullmatch(path)
    return match is not None and match.group(1) not in _RESERVED_SERVICE_SLUGS


def is_legacy_detail_path(path: str) -> bool:
    return _LEGACY_DETAIL_PATH.fullmatch(path) is not None


def is_category_path(path: str) -> bool:
    return _CATEGORY_PATH.fullmatch(path) is not None


def is_public_asset(path: str) -> bool:
    return (path in _PUBLIC_IMAGES
            or bool(_PUBLIC_UPLOAD_PATH.fullmatch(path))
            or bool(_STATIC_OPTION_IMAGE.fullmatch(path)))


def is_public_path(path: str) -> bool:
    return (path in PUBLIC_PATHS or is_detail_path(path)
            or is_legacy_detail_path(path)
            or is_category_path(path)
            or path == '/acompanhar/relatorio'
            or bool(re.fullmatch(r'/acompanhar/foto/[0-9]{1,19}', path))
            or is_public_asset(path))


def switch_enabled(banco: str) -> bool:
    """The database switch is fail-closed; missing or malformed means OFF."""
    try:
        with ext.db(banco) as connection:
            row = connection.execute(
                'SELECT enabled FROM public_catalog_settings WHERE id=1'
            ).fetchone()
        return bool(row is not None and type(row['enabled']) is int
                    and row['enabled'] == 1)
    except Exception:
        return False


def _option_image_url(image: str) -> str:
    texto = str(image or '').strip()
    if not texto:
        return ''
    if texto.startswith('opcoes/'):
        nome = texto.split('/', 1)[1]
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,80}\.(jpg|jpeg|png|webp)', nome):
            return ''
        caminho = (Path(__file__).resolve().parent.parent / 'web'
                   / 'catalogo_publico' / 'opcoes' / nome)
        return '/catalogo-publico/opcoes/' + nome if caminho.is_file() else ''
    if catalogo.caminho_imagem_opcao(texto) is not None:
        return '/catalogo-publico/' + texto
    return ''


def _public_groups(connection, service_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not service_ids:
        return {}
    markers = ','.join('?' for _ in service_ids)
    group_rows = connection.execute(
        f'''SELECT id, service_id, key, label, kind, required,
                   min_choices, max_choices, max_characters, min_integer,
                   max_integer, force_quote
              FROM service_option_groups
             WHERE active=1 AND service_id IN ({markers})
             ORDER BY sort_order, id''', service_ids
    ).fetchall()
    groups: dict[int, list[dict[str, Any]]] = {ident: [] for ident in service_ids}
    group_ids = [int(row['id']) for row in group_rows]
    option_map: dict[int, list[dict[str, Any]]] = {ident: [] for ident in group_ids}
    if group_ids:
        group_markers = ','.join('?' for _ in group_ids)
        option_rows = connection.execute(
            f'''SELECT o.id, o.group_id, o.key, o.label, o.additional_cents,
                       o.requires_quote, COALESCE(m.image, '') AS image
                  FROM service_options o
                  LEFT JOIN service_option_media m ON m.option_id=o.id
                 WHERE o.active=1 AND o.group_id IN ({group_markers})
                 ORDER BY o.sort_order, o.id''', group_ids
        ).fetchall()
        for option in option_rows:
            try:
                option_map[int(option['group_id'])].append({
                    'id': int(option['id']),
                    'key': str(option['key'] or ''),
                    'label': str(option['label'] or ''),
                    'additional_cents': int(option['additional_cents'] or 0),
                    'requires_quote': bool(option['requires_quote']),
                    'image_url': _option_image_url(option['image']),
                })
            except (TypeError, ValueError):
                continue
    for row in group_rows:
        try:
            group_id = int(row['id'])
            service_id = int(row['service_id'])
            kind = str(row['kind'] or '')
            if kind not in ('unica', 'multipla', 'texto', 'inteiro'):
                continue
            groups.setdefault(service_id, []).append({
                'id': group_id,
                'key': str(row['key'] or ''),
                'label': str(row['label'] or ''),
                'type': kind,
                'required': bool(row['required']),
                'min_choices': int(row['min_choices'] or 0),
                'max_choices': int(row['max_choices'] or 0),
                'max_characters': int(row['max_characters'] or 0),
                'min_integer': (int(row['min_integer'])
                                if row['min_integer'] is not None else None),
                'max_integer': (int(row['max_integer'])
                                if row['max_integer'] is not None else None),
                'force_quote': bool(row['force_quote']),
                'options': option_map.get(group_id, []),
            })
        except (TypeError, ValueError):
            continue
    return groups


def public_services(banco: str, identifier: int | None = None) -> list[dict[str, Any]]:
    """Return only active, published rows and their active public options."""
    try:
        with ext.db(banco) as connection:
            if identifier is None:
                rows = connection.execute(
                    '''SELECT id, nome, descricao, ativo, published, public_category,
                              public_price_mode, quantity_unit,
                              min_quantity, max_quantity, public_order,
                              public_image, public_visit_fee_included
                         FROM catalogo_servicos
                        WHERE ativo=1 AND published=1
                        ORDER BY public_order, nome COLLATE NOCASE, id
                        LIMIT 250'''
                ).fetchall()
            else:
                rows = connection.execute(
                    '''SELECT id, nome, descricao, ativo, published, public_category,
                              public_price_mode, quantity_unit,
                              min_quantity, max_quantity, public_order,
                              public_image, public_visit_fee_included
                         FROM catalogo_servicos
                        WHERE ativo=1 AND published=1 AND id=?
                        LIMIT 1''', (int(identifier),)
                ).fetchall()
            ids = [int(row['id']) for row in rows]
            groups = _public_groups(connection, ids)
        services = []
        for row in rows:
            try:
                service_id = int(row['id'])
                mode = str(row['public_price_mode'] or '')
                minimum = int(row['min_quantity'])
                maximum = int(row['max_quantity'])
                if (mode not in ('fixo', 'orcamento') or minimum < 1
                        or maximum < minimum or maximum > 10000):
                    continue
                price_cents = None
                if mode == 'fixo':
                    # This is the existing server-side catalogue calculation.
                    # The browser receives its result, never a submitted price.
                    quote = catalogo.valores_orcamento(banco, service_id, 1)
                    price_cents = int(quote['total'])
                    if price_cents < 0:
                        continue
                public_image = str(row['public_image'] or '') if 'public_image' in row.keys() else ''
                image_url = (_category_image_url(row['public_category'] or '', row['nome'] or '')
                             if not public_image
                             else '/catalogo-publico/' + public_image)
                if public_image and catalogo.caminho_imagem_publica(public_image) is None:
                    image_url = _category_image_url(row['public_category'] or '', row['nome'] or '')
                category_name = str(row['public_category'] or '').strip()
                service_groups = groups.get(service_id, [])
                service_image = image_url
                if not public_image:
                    for _group in service_groups:
                        found_option_image = False
                        for _option in _group.get('options') or []:
                            if _option.get('image_url'):
                                service_image = _option['image_url']
                                found_option_image = True
                                break
                        if found_option_image:
                            break
                services.append({
                    'id': service_id,
                    'name': str(row['nome'] or ''),
                    'category': category_name,
                    'category_slug': taxonomia.category_slug(category_name),
                    'mode': mode,
                    'unit': str(row['quantity_unit'] or 'un').strip() or 'un',
                    'min_quantity': minimum,
                    'max_quantity': maximum,
                    'price_cents': price_cents,
                    'groups': service_groups,
                    'image_url': service_image,
                    'visit_fee_included': bool(row['public_visit_fee_included'])
                        if 'public_visit_fee_included' in row.keys() else False,
                    'description': str(row['descricao'] or '').strip(),
                })
            except (KeyError, TypeError, ValueError, ArithmeticError):
                # Malformed catalogue rows are not exposed as public content.
                continue
        used_slugs = set()
        for item in services:
            base = taxonomia.normalize_text_key(item['name']).replace(' ', '-')[:80].strip('-')
            if not base or base in _RESERVED_SERVICE_SLUGS:
                base = f'servico-{item["id"]}'
            slug = base
            suffix = 2
            while slug in used_slugs:
                extra = f'-{suffix}'
                slug = base[:80 - len(extra)].rstrip('-') + extra
                suffix += 1
            used_slugs.add(slug)
            item['slug'] = slug
        return services
    except Exception:
        # Step 2 owns the schema.  An absent/unreadable contract exposes no data.
        return []


def _e(value: Any) -> str:
    return html.escape(str(value if value is not None else ''), quote=True)


def _money(cents: int | None) -> str:
    return 'Sob orçamento' if cents is None else catalogo.reais(int(cents))


_LOGO_DIR = Path(__file__).resolve().parent.parent / 'branding'


def _logo_group_fill(markup: str, group_id: str, color: str) -> str:
    def replace(match: re.Match[str]) -> str:
        tag = match.group(0)
        tag = re.sub(r'\s+fill="[^"]*"', '', tag)
        tag = re.sub(r'\s+style="[^"]*"', '', tag)
        tag = re.sub(r'\s+class="[^"]*"', '', tag)
        return tag[:-1] + f' class="logo-{group_id}" fill="{color}">'
    return re.sub(
        r'<g\b(?=[^>]*\bid="' + re.escape(group_id) + r'")[^>]*>',
        replace, markup)


def _logo_variant(filename: str, variant: str) -> str:
    """Load one authored logo SVG variant without external XML metadata."""
    try:
        markup = (_LOGO_DIR / filename).read_text(encoding='utf-8')
        start = markup.find('<svg')
        end = markup.rfind('</svg>')
        if start < 0 or end < start:
            raise ValueError('invalid logo SVG')
        markup = markup[start:end + len('</svg>')]
        markup = re.sub(r'<metadata\b.*?</metadata>', '', markup, flags=re.S)
        markup = re.sub(r'<sodipodi:namedview\b.*?/>', '', markup, flags=re.S)
        markup = re.sub(r'\s+style="fill:#000000;fill-opacity:1"', '', markup)
        markup = _logo_group_fill(markup, 'auto', '#ffffff')
        markup = _logo_group_fill(markup, 'seg', '#ffc701')
        detail = 'var(--u-muted)' if variant == 'light' else '#ffc701'
        markup = _logo_group_fill(markup, 'tagline', detail)
        markup = _logo_group_fill(markup, 'rules', detail)
        markup = re.sub(r'\s+id="[^"]*"', '', markup)
        markup = re.sub(r'<svg\b', f'<svg class="autoseg-logo autoseg-logo-{variant}"', markup, count=1)
        return markup
    except (OSError, ValueError):
        return f'<img src="/logo.png" alt="AUTOSEG — Automação e Segurança">'


def _logo_svg() -> str:
    """Return both authored logo variants; CSS displays the current theme one."""
    light = _logo_variant('autoseg-logo-light.svg', 'light')
    dark = _logo_variant('autoseg-logo-dark.svg', 'dark')
    return (
        f'<span class="pub-logo-light" aria-hidden="true">{light}</span>'
        f'<span class="pub-logo-dark" aria-hidden="true">{dark}</span>'
    )

_STYLE = r'''
<style>
/* The storefront uses the same AUTOSEG app tokens as the logged-in shell. */
body.ui-app .public-site {
  --pub-bg: var(--u-bg);
  --pub-surface: var(--u-card);
  --pub-surface-raised: var(--u-card-2);
  --pub-ink: var(--u-text);
  --pub-muted: var(--u-muted);
  --pub-line: var(--u-line-2);
  --pub-accent: var(--u-accent);
  --pub-accent-ink: var(--u-accent-ink);
  --pub-input: var(--u-input);
  --pub-note: var(--u-card-2);
  --pub-note-ink: var(--u-text);
  --pub-danger: var(--u-bad);
  width: 100%;
  max-width: 1160px;
  margin: 0 auto;
  padding: 4px 0 42px;
  color: var(--pub-ink);
  font-family: var(--u-font, "Avenir Next", "Segoe UI", system-ui, sans-serif);
  font-size: 14px;
  line-height: 1.55;
}
body.ui-app .public-site,
body.ui-app .public-site * { box-sizing: border-box; }
body.ui-app:has(.public-site) > footer { display: none; }
body.ui-app:has(.public-site) > header { display: none !important; }
body.ui-app .public-site:has(+ footer.pub-footer) { padding-bottom: 0; }
.pub-nav-icon { width: 17px; height: 17px; flex: 0 0 17px; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
body.ui-app .public-site .pub-nav-actions a.pub-nav-create { border-color: var(--pub-accent); background: var(--pub-accent); color: var(--pub-accent-ink); }
body.ui-app .public-site .pub-nav-actions a.pub-nav-create:hover { border-color: var(--u-hover); background: var(--u-hover); color: var(--pub-ink); }
body.ui-app .public-site h1,
body.ui-app .public-site h2,
body.ui-app .public-site h3,
body.ui-app .public-site h4 {
  color: var(--pub-ink);
  font-family: var(--u-font, "Avenir Next", "Segoe UI", system-ui, sans-serif);
  font-weight: 650;
  letter-spacing: -0.025em;
  text-transform: none;
}
body.ui-app .public-site h1 { margin: 0; font-size: clamp(34px, 5.2vw, 58px); line-height: 1.04; }
body.ui-app .public-site h2 { margin: 0; font-size: clamp(24px, 3vw, 34px); line-height: 1.12; }
body.ui-app .public-site h3 { margin: 0; font-size: 18px; line-height: 1.3; }
body.ui-app .public-site p { margin: 0; color: var(--pub-muted); line-height: 1.65; }
body.ui-app .public-site a { color: inherit; text-decoration: none; }
body.ui-app .public-site a:hover { color: var(--pub-ink); }
body.ui-app .public-site :focus-visible {
  outline: 3px solid var(--pub-accent);
  outline-offset: 3px;
}


.pub-nav { display: block; min-height: 0; margin: 0 0 28px; padding: 10px 0 14px; border-bottom: 1px solid var(--pub-line); }
.pub-nav-main { display: flex; min-height: 52px; align-items: center; justify-content: space-between; gap: 18px; }
.pub-brand { display: inline-flex; align-items: center; justify-content: flex-start; min-width: 0; min-height: 42px; padding: 4px 8px; border: 0; border-radius: 8px; background: transparent; }
.pub-brand svg { display: block; width: 172px; max-width: 100%; height: auto; }
.pub-nav-search, .pub-page-search { display: flex; align-items: center; flex: 1 1 260px; max-width: 430px; min-height: 39px; margin: 0 auto; padding: 0 12px; border: 1px solid var(--pub-line); border-radius: 9px; background: var(--pub-input); }
.pub-page-search { display: none; }
.pub-home-mobile-search { display: none; }
.pub-nav-search:focus-within, .pub-page-search:focus-within { border-color: var(--pub-accent); outline: 2px solid var(--pub-accent); outline-offset: 1px; }
body.ui-app .public-site .pub-nav-search button,
body.ui-app .public-site .pub-page-search button { display: grid; place-items: center; flex: 0 0 auto; width: 24px; height: 28px; min-height: 0; margin: 0; padding: 0; border: 0; border-radius: 0; background: transparent; color: var(--pub-muted); cursor: pointer; }
body.ui-app .public-site .pub-nav-search button:hover,
body.ui-app .public-site .pub-page-search button:hover { color: var(--pub-ink); background: transparent; transform: none; }
.pub-nav-search svg, .pub-page-search svg { width: 17px; height: 17px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
body.ui-app .public-site .pub-nav-search input,
body.ui-app .public-site .pub-page-search input { flex: 1 1 auto; width: 100%; height: 35px; min-height: 0; margin: 0; padding: 0 4px 0 8px; border: 0; border-radius: 0; background: transparent; color: var(--pub-ink); font: 500 13px/1.2 var(--u-font, "Segoe UI", system-ui, sans-serif); box-shadow: none; }
body.ui-app .public-site .pub-nav-search input:focus,
body.ui-app .public-site .pub-page-search input:focus { outline: none; }
body.ui-app .public-site .pub-nav-search input::placeholder,
body.ui-app .public-site .pub-page-search input::placeholder { color: var(--pub-muted); opacity: .85; }
.pub-nav-actions { display: flex; align-items: center; justify-content: flex-end; gap: 7px; }
body.ui-app .public-site .pub-nav-actions a,
body.ui-app .public-site .pub-nav-categories a,
body.ui-app .public-site .pub-theme-toggle {
  display: inline-flex; min-height: 39px; align-items: center; justify-content: center;
  gap: 7px; padding: 8px 12px; border: 1px solid var(--pub-line);
  border-radius: 9px; background: transparent; color: var(--pub-muted);
  font: 650 13px/1.2 var(--u-font, "Segoe UI", system-ui, sans-serif);
  text-decoration: none; white-space: nowrap; cursor: pointer;
}
body.ui-app .public-site .pub-nav-actions a:hover,
body.ui-app .public-site .pub-nav-actions a.pub-nav-current,
body.ui-app .public-site .pub-nav-categories a:hover,
body.ui-app .public-site .pub-theme-toggle:hover {
  border-color: var(--pub-line); background: var(--pub-surface); color: var(--pub-ink);
}
body.ui-app .public-site .pub-theme-toggle { color: var(--pub-ink); min-width: 76px; }
.pub-nav-categories { display: flex; min-height: 42px; align-items: center; justify-content: center; gap: 7px; overflow-x: auto; padding: 7px 2px 0; scrollbar-width: none; }
.pub-nav-categories::-webkit-scrollbar { display: none; }
.pub-mobile-tabs { display: none; }
.pub-cart-count { color: var(--pub-accent); font-variant-numeric: tabular-nums; }

.pub-benefits { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 16px 0 0; }
.pub-benefit { display: flex; min-height: 102px; align-items: center; gap: 15px; padding: 17px; border: 1px solid var(--pub-line); border-radius: 13px; background: var(--pub-surface); box-shadow: 0 5px 15px rgba(25,22,13,.035); }
.pub-benefit-icon { display: grid; width: 48px; height: 48px; flex: 0 0 48px; place-items: center; border-radius: 13px; background: var(--u-accent-soft); color: var(--u-accent); }
.pub-benefit-icon svg { width: 26px; height: 26px; fill: none; stroke: currentColor; stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
.pub-benefit strong { display: block; color: var(--pub-ink); font-size: 14px; line-height: 1.28; }
.pub-benefit small { display: block; margin-top: 4px; color: var(--pub-muted); font-size: 12px; line-height: 1.4; }
/* AUTOSEG public footer
   Put this AFTER your existing styles (or replace every .pub-footer* rule with it).

   Why it starts with "body.ui-app footer.pub-footer":
   the old app-shell rules `footer{text-align:center}` and
   `body.ui-app footer{font:… var(--u-mono); margin-left:264px}` were beating
   the old .pub-footer rules. That is what made the footer centered + monospace.
   The logo light/dark switch was also scoped to .public-site, so the footer
   (which sits outside it) showed both logos. Both are fixed below. */

body.ui-app footer.pub-footer {
  --f-bg: var(--u-side);
  --f-ink: var(--u-text);
  --f-muted: var(--u-text-2);
  --f-line: var(--u-line-2);
  --f-accent: var(--u-accent);
  --f-accent-ink: var(--u-accent-ink);

  width: 100%;
  max-width: none;
  margin: 64px 0 0;
  padding: 0;
  border: 0;
  border-top: 1px solid var(--f-line);
  border-radius: 0;
  background: var(--f-bg);
  color: var(--f-ink);
  font: 400 14px/1.5 var(--u-font);
  text-align: left;
}

body.ui-app footer.pub-footer * { box-sizing: border-box; }
body.ui-app footer.pub-footer a { color: inherit; text-decoration: none; }
body.ui-app footer.pub-footer :focus-visible { outline: 2px solid var(--f-accent); outline-offset: 3px; border-radius: 4px; }

/* same width and left edge as the page content above it */
body.ui-app footer.pub-footer .pub-footer-wrap { width: min(1160px, calc(100% - 28px)); max-width: none; margin-inline: auto; padding-inline: 0; }

/* logo: show only the variant for the current theme */
.pub-footer .pub-logo-light,
.pub-footer .pub-logo-dark { display: none; }
html[data-tema="claro"] .pub-footer .pub-logo-light,
html[data-tema="escuro"] .pub-footer .pub-logo-dark { display: block; }
/* the light logo file hardcodes the "AUTO" letters as white, invisible on a light background */
.pub-footer .autoseg-logo-light [fill="#ffffff"] { fill: var(--u-text); }

/* ---------- 1. call to action: the one loud thing ---------- */
.pub-footer-cta { border-bottom: 1px solid var(--f-line); }
.pub-footer-cta-inner {
  display: flex; align-items: center; justify-content: space-between;
  gap: 24px 48px; flex-wrap: wrap; padding-block: 44px;
}
body.ui-app .pub-footer-cta h2 {
  margin: 0; max-width: 18ch; color: var(--f-ink);
  font: 650 clamp(26px, 3.4vw, 38px)/1.1 var(--u-font); letter-spacing: -0.03em;
}
body.ui-app .pub-footer-cta p { margin: 10px 0 0; max-width: 56ch; color: var(--f-muted); font-size: 15px; }
.pub-footer-cta-actions { display: flex; gap: 10px; flex-wrap: wrap; }
.pub-whatsapp-icon { display: block; width: 18px; height: 18px; flex: 0 0 18px; }

body.ui-app footer.pub-footer a.pub-footer-btn {
  display: inline-flex; align-items: center; justify-content: center;
  gap: 9px;
  min-height: 48px; padding: 12px 22px;
  border: 1px solid var(--f-line); border-radius: 8px;
  background: transparent; color: var(--f-ink);
  font: 650 14px/1 var(--u-font);
  transition: background .15s ease, border-color .15s ease;
}
body.ui-app footer.pub-footer a.pub-footer-btn:hover { border-color: var(--f-ink); }
body.ui-app footer.pub-footer a.pub-footer-btn.primary {
  border-color: var(--f-accent); background: var(--f-accent); color: var(--f-accent-ink);
}
body.ui-app footer.pub-footer a.pub-footer-btn.primary:hover { filter: brightness(.94); }

/* ---------- 2. brand + link columns ---------- */
body.ui-app footer.pub-footer .pub-footer-inner {
  display: grid; grid-template-columns: minmax(240px, 1.1fr) minmax(0, 3fr);
  gap: 56px; padding-block: 56px 48px;
}
.pub-footer-brand-mark svg { display: block; width: 156px; height: auto; }
body.ui-app .pub-footer-brand p {
  max-width: 34ch; margin: 18px 0 0; color: var(--f-muted); font-size: 14px; line-height: 1.6;
}
body.ui-app .pub-footer-brand p.pub-footer-open-source {
  max-width: 38ch; margin-top: 14px; color: var(--f-muted); font-size: 12px; line-height: 1.6;
}

.pub-footer-cols { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 32px; }
body.ui-app .pub-footer-col h3 {
  margin: 0 0 14px; color: var(--f-ink);
  font: 650 14px/1.2 var(--u-font); letter-spacing: 0; text-transform: none;
}
body.ui-app footer.pub-footer .pub-footer-col a {
  display: block; width: fit-content; margin: 0; padding: 5px 0;
  color: var(--f-muted); font-size: 14px; line-height: 1.35;
  transition: color .15s ease;
}
body.ui-app footer.pub-footer .pub-footer-col a:hover { color: var(--f-ink); text-decoration: underline; text-underline-offset: 4px; }
body.ui-app footer.pub-footer .pub-footer-col a.pub-footer-all { margin-top: 8px; color: var(--f-ink); font-weight: 650; }

/* ---------- 3. bottom bar ---------- */
.pub-footer-bottom { border-top: 1px solid var(--f-line); }
.pub-footer-bottom-inner {
  display: flex; align-items: center; justify-content: space-between;
  gap: 12px; flex-wrap: wrap; padding-block: 18px; color: var(--f-muted); font-size: 13px;
}
.pub-footer-social { display: flex; gap: 8px; }
body.ui-app footer.pub-footer .pub-footer-social a {
  display: inline-flex; align-items: center; justify-content: center;
  width: 40px; height: 40px; border: 1px solid var(--f-line); border-radius: 8px; color: var(--f-muted);
  transition: color .15s ease, border-color .15s ease;
}
body.ui-app footer.pub-footer .pub-footer-social a:hover { color: var(--f-ink); border-color: var(--f-ink); }
.pub-footer-social svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }

/* ---------- tablet / mobile ---------- */
@media (max-width: 980px) {
  body.ui-app footer.pub-footer .pub-footer-inner { grid-template-columns: 1fr; gap: 40px; }
}
@media (max-width: 620px) {
  body.ui-app footer.pub-footer { margin-top: 48px; }
  .pub-footer-cta-inner { padding-block: 32px; }
  .pub-footer-cta-actions { width: 100%; }
  body.ui-app footer.pub-footer a.pub-footer-btn { flex: 1 1 100%; }
  body.ui-app footer.pub-footer .pub-footer-inner { padding-block: 36px 32px; }
  .pub-footer-cols { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 32px 20px; }
  /* leave room for the fixed bottom tab bar on phones */
  body.ui-app footer.pub-footer { padding-bottom: 72px; }
}
@media (prefers-reduced-motion: reduce) {
  body.ui-app footer.pub-footer * { transition: none !important; }
}


.pub-nav {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  min-height: 72px;
  margin: 0 0 28px;
  padding: 10px 0 16px;
  border-bottom: 1px solid var(--pub-line);
}
.pub-brand {
  display: inline-flex;
  align-items: center;
  min-width: 0;
  min-height: 42px;
  padding: 7px 12px;
  border: 0;
  border-radius: 8px;
  background: transparent;
}
.pub-brand img { display: block; width: 142px; max-width: 100%; height: auto; }
.pub-nav-links { display: flex; align-items: center; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
body.ui-app .public-site .pub-nav a:not(.pub-brand) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 42px;
  padding: 9px 13px;
  border: 1px solid transparent;
  border-radius: 6px;
  color: var(--pub-muted);
  font-size: 13px;
  font-weight: 650;
  transition: background .16s ease, color .16s ease, border-color .16s ease;
}
body.ui-app .public-site .pub-nav a:not(.pub-brand):hover,
body.ui-app .public-site .pub-nav a.pub-nav-current {
  border-color: var(--pub-line);
  background: var(--pub-surface);
  color: var(--pub-ink);
}
.pub-nav .pub-cart-count { color: var(--pub-accent); font-variant-numeric: tabular-nums; }

.pub-hero {
  --pub-hero-fade: linear-gradient(90deg, rgba(12,12,11,.92) 0%, rgba(12,12,11,.78) 40%, rgba(12,12,11,.18) 72%, rgba(12,12,11,.02) 100%);
  position: relative;
  isolation: isolate;
  display: flex;
  align-items: center;
  min-height: 360px;
  overflow: hidden;
  padding: clamp(30px, 5vw, 62px);
  border: 1px solid var(--pub-surface);
  border-radius: 10px;
  background: var(--pub-surface);
  color: var(--pub-ink);
}
.pub-hero::before {
  position: absolute;
  inset: -18px;
  z-index: 0;
  background: #111 url('/catalogo-publico/hero-servicos.jpg') center / cover no-repeat;
  filter: blur(1px);
  transform: scale(1.04);
  content: "";
  pointer-events: none;
}
.pub-hero::after {
  position: absolute;
  inset: -1px;
  z-index: 1;
  border-radius: inherit;
  background:
    linear-gradient(var(--pub-accent), var(--pub-accent)) left / 5px 100% no-repeat,
    var(--pub-hero-fade);
  content: "";
  pointer-events: none;
}
html[data-tema="claro"] body.ui-app .public-site .pub-hero {
  --pub-hero-fade: linear-gradient(90deg, rgba(255,254,250,.96) 0%, rgba(255,254,250,.84) 40%, rgba(255,254,250,.18) 72%, rgba(255,254,250,.02) 100%);
  border-color: #fff;
}
.pub-hero-copy { position: relative; z-index: 2; max-width: min(620px, 58%); }
@keyframes pub-hero-pan {
  from { background-position: 0% 50%; }
  to { background-position: 100% 50%; }
}
.pub-hero-copy { position: relative; min-width: 0; }
body.ui-app .public-site .pub-kicker {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  margin: 0 0 18px;
  color: var(--pub-accent);
  font-size: 11px;
  font-weight: 800;
  letter-spacing: .12em;
  text-transform: uppercase;
}
.pub-kicker::before { width: 20px; height: 2px; background: currentColor; content: ""; }
body.ui-app .public-site .pub-hero h1,
body.ui-app .public-site .pub-hero h2 { max-width: 14ch; margin: 0 0 18px; color: var(--pub-ink); font-size: clamp(35px, 5vw, 58px); line-height: 1.02; }
body.ui-app .public-site .pub-hero p:not(.pub-kicker) { max-width: 54ch; color: var(--u-text-2); font-size: 15px; line-height: 1.75; }
.pub-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 27px; }
body.ui-app .public-site .pub-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 9px;
  min-height: 46px;
  margin: 0;
  padding: 11px 17px;
  border: 1px solid var(--pub-accent);
  border-radius: 6px;
  background: var(--pub-accent);
  color: var(--pub-accent-ink);
  font: 750 13px/1.2 var(--u-font, "Segoe UI", system-ui, sans-serif);
  text-decoration: none;
  white-space: normal;
  cursor: pointer;
  transition: background .16s ease, border-color .16s ease, transform .16s ease;
}
body.ui-app .public-site .pub-button:hover { border-color: var(--pub-accent); background: var(--u-hover); color: var(--pub-ink); transform: translateY(-1px); }
body.ui-app .public-site .pub-button.secondary {
  border-color: var(--pub-line);
  background: transparent;
  color: var(--pub-ink);
}
body.ui-app .public-site .pub-button.secondary:hover { border-color: var(--pub-accent); background: var(--pub-surface-raised); color: var(--pub-ink); }


.pub-section { margin: clamp(38px, 5vw, 58px) 0 0; }
.pub-section-head { display: flex; align-items: end; justify-content: space-between; gap: 18px; flex-wrap: wrap; margin-bottom: 18px; }
.pub-section-head-copy { display: grid; gap: 7px; }
.pub-section-head-copy p { max-width: 60ch; }
body.ui-app .public-site .pub-section-head > a { color: var(--pub-ink); font-size: 13px; font-weight: 700; text-decoration: underline; text-decoration-color: var(--pub-accent); text-underline-offset: 5px; }
.pub-section-index { color: var(--pub-muted); font: 500 11px/1.4 var(--u-mono, ui-monospace, monospace); }
.pub-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.pub-family, .pub-card, .pub-panel {
  min-width: 0;
  border: 1px solid var(--pub-line);
  border-radius: 7px;
  background: var(--pub-surface);
}
.pub-family { display: flex; flex-direction: column; min-width: 0; min-height: 0; padding: 0; overflow: hidden; }
.pub-family-media { position: relative; overflow: hidden; aspect-ratio: 1.72 / 1; background: var(--pub-surface-raised); }
.pub-family-image { display: block; width: 100%; height: 100%; object-fit: cover; background: var(--pub-surface-raised); }
.pub-family-copy { display: grid; align-content: start; justify-items: center; gap: 7px; min-height: 108px; padding: 16px 17px 18px; text-align: center; }
.pub-family-top { display: flex; align-items: center; justify-content: center; gap: 9px; }
.pub-family-marker { width: 18px; height: 2px; flex: 0 0 18px; background: var(--pub-accent); }
body.ui-app .public-site .pub-family h3 { font-size: 16px; }
.pub-family p { max-width: 30ch; font-size: 12px; }
body.ui-app .public-site .pub-family-link { cursor: pointer; transition: border-color .16s ease, box-shadow .16s ease, transform .16s ease; }
body.ui-app .public-site .pub-family-link:hover { border-color: var(--pub-accent); box-shadow: 0 8px 22px rgba(25,22,13,.10); transform: translateY(-2px); color: var(--pub-ink); }
.pub-family-carousel { display: none; }
.pub-family-viewport { overflow: hidden; }
.pub-family-track { display: flex; will-change: transform; transition: transform .36s ease; touch-action: pan-y; user-select: none; -webkit-user-select: none; }
.pub-family-track > .pub-family { flex: 0 0 100%; width: 100%; min-width: 100%; }
.pub-family-track .pub-family-image { pointer-events: none; -webkit-user-drag: none; }
body.ui-app .public-site .pub-family-dots { display: flex; align-items: center; justify-content: center; gap: 9px; min-height: 12px; margin-top: 14px; }
body.ui-app .public-site .pub-family-dots button.pub-family-dot {
  all: unset;
  box-sizing: border-box;
  display: block;
  width: 6px;
  height: 6px;
  min-width: 0;
  min-height: 0;
  margin: 0;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: var(--pub-line);
  opacity: .7;
  cursor: pointer;
  transition: width .22s ease, height .22s ease, background .22s ease, opacity .22s ease, box-shadow .22s ease;
}
body.ui-app .public-site .pub-family-dots button.pub-family-dot.pub-family-dot-active {
  width: 8px;
  height: 8px;
  background: var(--pub-accent);
  opacity: 1;
  box-shadow: 0 0 0 3px var(--u-accent-soft);
}
body.ui-app .public-site .pub-family-dots button.pub-family-dot:hover { background: var(--pub-accent); opacity: 1; }
body.ui-app .public-site .pub-family-dots button.pub-family-dot:focus-visible { outline: 2px solid var(--pub-accent); outline-offset: 4px; }
.pub-category-hero { display: block; width: 100%; height: clamp(120px, 24vw, 180px); object-fit: cover; border: 1px solid var(--pub-line); border-radius: 10px; margin: 0 0 20px; background: var(--pub-surface-raised); }
.pub-category-links { display: flex; flex-wrap: wrap; gap: 7px; margin: 0 0 20px; }
body.ui-app .public-site .pub-category-links a { display: inline-flex; min-height: 36px; align-items: center; padding: 7px 11px; border: 1px solid var(--pub-line); border-radius: 999px; background: transparent; color: var(--pub-muted); font-size: 12px; font-weight: 650; text-decoration: none; }
body.ui-app .public-site .pub-category-links a:hover,
body.ui-app .public-site .pub-category-links a.pub-nav-current { border-color: var(--pub-accent); background: var(--pub-surface); color: var(--pub-ink); }
.pub-card { display: flex; flex-direction: column; min-height: 195px; padding: 0; gap: 0; overflow: hidden; }
.pub-card-image { display: block; width: 100%; aspect-ratio: 1.72 / 1; height: auto; object-fit: cover; background: var(--pub-surface-raised); border-bottom: 1px solid var(--pub-line); }
.pub-card-body { display: flex; flex: 1; flex-direction: column; padding: 20px; gap: 14px; }
.pub-detail-image { display: block; width: 100%; max-height: 360px; aspect-ratio: 1.72 / 1; object-fit: cover; border: 1px solid var(--pub-line); border-radius: 10px; margin: 0 0 20px; background: var(--pub-surface-raised); }
.pub-card-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.pub-category { color: var(--pub-muted); font-size: 10px; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; }
.pub-card-number { color: var(--pub-muted); font: 500 11px/1 var(--u-mono, ui-monospace, monospace); }
body.ui-app .public-site .pub-card h3 { max-width: 24ch; font-size: 19px; }
.pub-card-foot { display: flex; align-items: end; justify-content: space-between; gap: 14px; flex-wrap: wrap; margin-top: auto; padding-top: 14px; border-top: 1px solid var(--pub-line); }
.pub-card-actions { display: flex; align-items: center; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
body.ui-app .public-site .pub-price { display: block; color: var(--pub-accent); font-size: 16px; font-weight: 800; line-height: 1.3; font-variant-numeric: tabular-nums; }
.pub-price-caption { display: block; margin-top: 3px; color: var(--pub-muted); font-size: 11px; }
body.ui-app .public-site .pub-card .pub-button { min-height: 39px; padding: 9px 12px; font-size: 12px; }
body.ui-app .public-site .pub-card .pub-button.secondary { border-color: var(--pub-line); background: transparent; color: var(--pub-ink); }
body.ui-app .public-site .pub-card .pub-button.secondary:hover { border-color: var(--pub-accent); background: var(--pub-surface-raised); color: var(--pub-ink); }
body.ui-app .public-site .pub-note { margin: 16px 0; padding: 13px 15px; border-left: 3px solid var(--pub-accent); border-radius: 0 5px 5px 0; background: var(--pub-note); color: var(--pub-note-ink); font-size: 13px; line-height: 1.6; }
body.ui-app .public-site .pub-help { margin: 22px 0 0; color: var(--pub-muted); font-size: 12px; line-height: 1.65; }
.pub-empty-state { display: grid; justify-items: start; gap: 10px; padding: 30px; border: 1px dashed var(--pub-line); border-radius: 7px; background: var(--pub-surface); }
.pub-empty-state p { max-width: 58ch; }

.pub-page-heading { display: flex; align-items: end; justify-content: space-between; gap: 18px; margin: 6px 0 24px; }
.pub-page-heading-copy { display: grid; gap: 8px; }
.pub-page-heading-copy p { max-width: 62ch; }
.pub-page-kpi { display: flex; align-items: center; gap: 9px; padding: 8px 11px; border: 1px solid var(--pub-line); border-radius: 5px; color: var(--pub-muted); font-size: 12px; white-space: nowrap; }
.pub-page-kpi strong { color: var(--pub-ink); font-variant-numeric: tabular-nums; }

.pub-detail { max-width: 980px; margin: 0 auto; }
body.ui-app .public-site .pub-breadcrumb { margin: 0 0 18px; color: var(--pub-muted); font-size: 12px; }
body.ui-app .public-site .pub-breadcrumb a { color: var(--pub-ink); text-decoration: underline; text-decoration-color: var(--pub-accent); text-underline-offset: 4px; }
.pub-detail-shell { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(290px, .75fr); gap: 28px; align-items: start; }
.pub-detail-copy { min-width: 0; padding: 8px 0; }
body.ui-app .public-site .pub-detail-copy h1,
body.ui-app .public-site .pub-detail-copy h2 { max-width: 19ch; margin: 10px 0 15px; font-size: clamp(31px, 4vw, 46px); line-height: 1.05; }
.pub-detail-description { max-width: 64ch; margin: 0 0 16px; color: var(--u-text-2, var(--pub-muted)); font-size: 14px; line-height: 1.7; }
.pub-detail-meta { display: flex; gap: 8px; flex-wrap: wrap; color: var(--pub-muted); font-size: 12px; }
.pub-detail-meta span { display: inline-flex; align-items: center; min-height: 27px; padding: 4px 8px; border: 1px solid var(--pub-line); border-radius: 999px; }
.pub-detail-summary { position: sticky; top: 20px; display: grid; gap: 14px; padding: 20px; border: 1px solid var(--pub-line); border-radius: 14px; background: var(--pub-surface); box-shadow: 0 10px 30px rgba(25,22,13,.06); }
.pub-buybox-head { display: grid; gap: 4px; }
.pub-detail-summary-label { color: var(--pub-muted); font-size: 10px; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; }
body.ui-app .public-site .pub-price-large { margin: 0; color: var(--pub-accent); font-size: 32px; font-weight: 850; line-height: 1.1; font-variant-numeric: tabular-nums; }
.pub-detail-summary .pub-note { margin: 8px 0 0; padding: 10px 12px; font-size: 11px; }
.pub-options-inline { display: grid; gap: 14px; }
.pub-group { min-width: 0; margin: 0; padding: 0; border: 0; border-radius: 0; background: transparent; }
.pub-group legend { padding: 0; margin: 0 0 8px; color: var(--pub-ink); font: 700 12px/1.35 var(--u-font, "Segoe UI", system-ui, sans-serif); }
body.ui-app .public-site .pub-group-required { margin: 0 0 8px; color: var(--pub-muted); font-size: 11px; }
.pub-option-list { display: grid; gap: 7px; }
body.ui-app .public-site .pub-option { display: flex; align-items: center; gap: 10px; margin: 0; padding: 12px 13px; border: 1px solid var(--pub-line); border-radius: 10px; background: var(--pub-surface-raised); color: var(--pub-ink); font-size: 13px; line-height: 1.35; cursor: pointer; transition: border-color .15s ease, background .15s ease, box-shadow .15s ease; }
body.ui-app .public-site .pub-option:hover { border-color: var(--pub-accent); }
body.ui-app .public-site .pub-option:has(input:checked) { border-color: var(--pub-accent); background: var(--pub-note); box-shadow: inset 0 0 0 1px var(--pub-accent); }
body.ui-app .public-site .pub-option input { width: 16px; height: 16px; flex: 0 0 16px; margin: 0; accent-color: var(--pub-accent); }
body.ui-app .public-site .pub-option-thumb { width: 50px; height: 50px; flex: 0 0 50px; object-fit: contain; padding: 2px; border: 1px solid var(--pub-line); border-radius: 8px; background: #fff; }
body.ui-app .public-site .pub-option-label { min-width: 0; flex: 1 1 auto; color: var(--pub-ink); font-weight: 600; }
body.ui-app .public-site .pub-option-price { flex: 0 0 auto; color: var(--pub-muted); font-size: 11px; font-weight: 700; white-space: nowrap; }
body.ui-app .public-site .pub-option:has(input:checked) .pub-option-price { color: var(--pub-ink); }
.pub-buybox-quantity { padding-top: 2px; }
.pub-buybox-quantity label { display: block; margin-bottom: 7px; color: var(--pub-muted); font-size: 12px; font-weight: 700; }
.pub-quantity-row { display: flex; align-items: end; gap: 12px; flex-wrap: wrap; margin: 0; }
.pub-quantity-row label { display: block; margin-bottom: 7px; color: var(--pub-muted); font-size: 12px; font-weight: 700; }
body.ui-app .public-site .pub-quantity,
body.ui-app .public-site .pub-group input[type="text"],
body.ui-app .public-site .pub-group input[type="number"] {
  width: 100%;
  min-height: 44px;
  padding: 10px 12px;
  border: 1px solid var(--pub-line);
  border-radius: 9px;
  background: var(--pub-input);
  color: var(--pub-ink);
  font: 500 14px/1.2 var(--u-font, "Segoe UI", system-ui, sans-serif);
}
body.ui-app .public-site .pub-quantity { max-width: 120px; }
body.ui-app .public-site .pub-quantity:focus { border-color: var(--pub-accent); outline: 2px solid var(--pub-accent); outline-offset: 1px; }
.pub-detail-actions { display: grid; gap: 8px; margin-top: 0; }
body.ui-app .public-site .pub-detail-actions .pub-button { width: 100%; }
body.ui-app .public-site .pub-detail-actions .pub-button.secondary { border-color: var(--pub-line); color: var(--pub-ink); }
body.ui-app .public-site .pub-detail-actions .pub-button.secondary:hover { border-color: var(--pub-accent); background: var(--pub-surface-raised); color: var(--pub-ink); }
.pub-group input[type="text"], .pub-group input[type="number"] { max-width: 400px; }

.pub-cart { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
.pub-cart-empty { display: grid; justify-items: center; gap: 10px; padding: 42px 20px; border: 1px dashed var(--pub-line); border-radius: 7px; background: var(--pub-surface); text-align: center; }
body.ui-app .public-site .pub-cart-empty h3 { font-size: 20px; }
.pub-cart-empty p { max-width: 55ch; }
.pub-cart-lines { display: grid; gap: 9px; }
.pub-cart-line { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 18px; align-items: center; padding: 18px 20px; border: 1px solid var(--pub-line); border-radius: 7px; background: var(--pub-surface); }
body.ui-app .public-site .pub-cart-line h3 { margin: 0 0 6px; font-size: 17px; }
body.ui-app .public-site .pub-cart-line p { margin: 3px 0; font-size: 12px; }
body.ui-app .public-site .pub-cart-line .pub-price { margin-top: 10px; font-size: 14px; }
.pub-cart-controls { display: flex; align-items: center; justify-content: flex-end; gap: 9px; flex-wrap: wrap; }
body.ui-app .public-site .pub-cart-controls input { width: 82px; min-height: 41px; padding: 8px; border: 1px solid var(--pub-line); border-radius: 5px; background: var(--pub-input); color: var(--pub-ink); font: 600 14px/1.2 var(--u-font, "Segoe UI", system-ui, sans-serif); }
body.ui-app .public-site .pub-remove { min-height: 41px; padding: 8px 11px; border: 1px solid var(--pub-line); border-radius: 5px; background: transparent; color: var(--pub-danger); font: 650 12px/1.2 var(--u-font, "Segoe UI", system-ui, sans-serif); cursor: pointer; }
body.ui-app .public-site .pub-remove:hover { border-color: var(--pub-danger); background: rgba(180,70,60,.08); }
.pub-cart-summary { display: grid; grid-template-columns: 1fr auto; gap: 9px 20px; align-items: center; padding: 20px; border: 1px solid var(--pub-line); border-left: 4px solid var(--pub-accent); border-radius: 7px; background: var(--pub-surface-raised); }
body.ui-app .public-site .pub-cart-summary h3 { font-size: 15px; }
.pub-cart-summary strong { color: var(--pub-ink); font-size: 25px; font-weight: 800; font-variant-numeric: tabular-nums; }
.pub-cart-summary p { grid-column: 1 / -1; max-width: 75ch; font-size: 12px; }

@media (max-width: 900px) {
  .pub-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pub-detail-shell { grid-template-columns: minmax(0, 1fr) minmax(220px, .72fr); gap: 18px; }
  .pub-nav-search { display: none; }
  .pub-page-search { display: flex; max-width: none; min-height: 44px; margin: 0 0 18px; }
}

@media (max-width: 620px) {
  body.ui-app .public-site { padding-bottom: 96px; }
  .pub-nav { margin-bottom: 18px; padding: 7px 0 10px; }
  .pub-nav-main { justify-content: center; min-height: 0; }
  .pub-brand { justify-content: center; min-height: 0; padding: 5px 0 0; transform: translateY(5px); }
  .pub-brand svg { width: min(280px, 92vw); }
  .pub-nav-actions, .pub-nav-categories { display: none; }
  .pub-home-mobile-search {
    display: flex; align-items: center; width: 100%; min-height: 44px;
    margin: 0 0 16px; padding: 0 12px; border: 1px solid var(--pub-line);
    border-radius: 10px; background: var(--pub-input);
  }
  .pub-home-mobile-search:focus-within { border-color: var(--pub-accent); outline: 2px solid var(--pub-accent); outline-offset: 1px; }
  body.ui-app .public-site .pub-home-mobile-search button {
    display: grid; place-items: center; flex: 0 0 auto; width: 24px; height: 32px;
    min-height: 0; margin: 0; padding: 0; border: 0; border-radius: 0;
    background: transparent; color: var(--pub-muted); cursor: pointer;
  }
  body.ui-app .public-site .pub-home-mobile-search button:hover { color: var(--pub-ink); background: transparent; transform: none; }
  .pub-home-mobile-search svg { width: 17px; height: 17px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
  body.ui-app .public-site .pub-home-mobile-search input {
    flex: 1 1 auto; width: 100%; height: 42px; min-height: 0; margin: 0;
    padding: 0 4px 0 8px; border: 0; border-radius: 0; background: transparent;
    color: var(--pub-ink); font: 500 13px/1.2 var(--u-font, "Segoe UI", system-ui, sans-serif);
    box-shadow: none;
  }
  body.ui-app .public-site .pub-home-mobile-search input:focus { outline: none; }
  body.ui-app .public-site .pub-home-mobile-search input::placeholder { color: var(--pub-muted); opacity: .85; }
  .pub-benefits { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
  .pub-benefit { min-height: 86px; gap: 10px; padding: 12px 11px; border-radius: 11px; }
  .pub-benefit-icon { width: 36px; height: 36px; flex-basis: 36px; border-radius: 10px; }
  .pub-benefit-icon svg { width: 21px; height: 21px; }
  .pub-benefit strong { font-size: 11px; }
  .pub-benefit small { font-size: 9px; }
  .pub-mobile-tabs { position: fixed; z-index: 1000; right: 0; bottom: 0; left: 0; display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 2px; padding: 7px 10px calc(7px + env(safe-area-inset-bottom)); border-top: 1px solid var(--pub-line); background: var(--pub-surface); }
  body.ui-app .public-site .pub-mobile-tabs a { display: grid; justify-items: center; gap: 3px; min-height: 48px; padding: 4px 2px; border-radius: 8px; color: var(--pub-muted); font-size: 10px; font-weight: 650; text-decoration: none; }
  .pub-mobile-tabs svg { width: 19px; height: 19px; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
    html[data-tema="escuro"] body.ui-app .public-site .pub-mobile-tabs a.pub-tab-current { color: var(--pub-accent); }
}

@media (max-width: 620px) {
  body.ui-app .public-site { padding: 0 14px 28px; }
  .pub-nav { min-height: 0; align-items: center; gap: 10px; margin-bottom: 18px; padding: 8px 0 13px; }
  .pub-brand { min-height: 38px; padding: 6px 9px; }
  .pub-brand img { width: 112px; }
  .pub-nav-links { gap: 3px; }
  body.ui-app .public-site .pub-nav a:not(.pub-brand) { min-height: 38px; padding: 8px 9px; font-size: 12px; }
  .pub-hero { min-height: 300px; padding: 27px 21px 21px 25px; border-radius: 7px; }
  .pub-hero::before { background-size: auto 100%; background-position: 0% 50%; transform: scale(1.02); animation: pub-hero-pan 22s ease-in-out infinite alternate; }
  .pub-hero-copy { max-width: 100%; }
  body.ui-app .public-site .pub-hero h1,
  body.ui-app .public-site .pub-hero h2 { max-width: 13ch; margin-bottom: 14px; font-size: clamp(36px, 10vw, 47px); }
  body.ui-app .public-site .pub-hero p:not(.pub-kicker) { font-size: 14px; }
  .pub-actions { gap: 8px; margin-top: 20px; }
  body.ui-app .public-site .pub-actions .pub-button { flex: 1 1 150px; }
  body.ui-app .public-site .pub-hero .pub-actions .pub-button { flex: 0 0 auto; min-height: 44px; padding: 0 13px; gap: 7px; }
  .pub-section { margin-top: 34px; }
  .pub-grid { grid-template-columns: minmax(0, 1fr); gap: 9px; }
  .pub-family-grid { display: none; }
  .pub-family-carousel { display: block; }
  .pub-family-carousel .pub-family-media { aspect-ratio: 16 / 10; background: var(--pub-surface-raised); }
  .pub-family-carousel .pub-family-media::before {
    position: absolute; inset: -22px; z-index: 0; content: "";
    background: var(--family-media) center / cover no-repeat;
    filter: blur(20px) saturate(1.18);
    opacity: .78;
    transform: scale(1.14);
  }
  .pub-family-carousel .pub-family-media::after {
    position: absolute; inset: 0; z-index: 1; content: ""; pointer-events: none;
    background: linear-gradient(180deg, rgba(0,0,0,.20) 0%, rgba(0,0,0,0) 23%, rgba(0,0,0,0) 72%, var(--pub-surface) 100%);
  }
  .pub-family-carousel .pub-family-image {
    position: relative; z-index: 2; width: 100%; height: 100%;
    aspect-ratio: auto; object-fit: contain; background: transparent;
    filter: drop-shadow(0 8px 18px rgba(0,0,0,.22));
  }
  .pub-family-copy { min-height: 0; padding: 14px 15px 16px; }
  .pub-card { min-height: 0; }
  .pub-card-body { padding: 17px; gap: 12px; }
  .pub-card-foot { align-items: center; }
  .pub-page-heading { align-items: flex-start; flex-direction: column; margin-bottom: 18px; }
  .pub-page-kpi { width: 100%; justify-content: space-between; }
  .pub-detail { max-width: none; }
  .pub-detail-shell { grid-template-columns: minmax(0, 1fr); gap: 18px; }
  .pub-detail-copy { padding: 8px 0 0; }
  body.ui-app .public-site .pub-detail-copy h1,
  body.ui-app .public-site .pub-detail-copy h2 { font-size: 36px; }
  .pub-detail-summary { position: static; }
  .pub-options { margin-top: 24px; }
  .pub-cart-line { grid-template-columns: minmax(0, 1fr); gap: 13px; padding: 16px; }
  .pub-cart-controls { justify-content: flex-start; }
  .pub-cart-summary { grid-template-columns: minmax(0, 1fr); gap: 8px; }
  .pub-cart-summary p { grid-column: auto; }
  .pub-cart-empty { padding: 34px 17px; }
}
@media (max-width: 380px) {
  .pub-nav { align-items: flex-start; flex-direction: column; }
  .pub-nav-links { width: 100%; justify-content: space-between; }
  body.ui-app .public-site .pub-nav a:not(.pub-brand) { flex: 1; }
  .pub-hero { padding-right: 17px; padding-left: 21px; }
  body.ui-app .public-site .pub-hero h1,
  body.ui-app .public-site .pub-hero h2 { font-size: 34px; }
}
@media (prefers-reduced-motion: reduce) {
  body.ui-app .public-site *, body.ui-app .public-site *::before, body.ui-app .public-site *::after {
    scroll-behavior: auto !important;
    animation-duration: .01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: .01ms !important;
  }
}

html[data-tema="claro"] body.ui-app .public-site .pub-button:not(.secondary) { border-color: var(--pub-accent); background: var(--pub-accent); color: var(--pub-accent-ink); }
html[data-tema="claro"] body.ui-app .public-site .pub-button.secondary { border-color: var(--pub-line); background: transparent; color: var(--pub-ink); }
/* V2 overrides: placed last to win over legacy shell/public selectors. */
body.ui-app .public-site { --pub-logo-auto: var(--u-text); }
body.ui-app .public-site .pub-nav {
  display: block; min-height: 0; margin: 0 0 28px; padding: 10px 0 14px;
  border-bottom: 1px solid var(--pub-line);
}
body.ui-app .public-site .pub-nav-main {
  display: flex; min-height: 52px; align-items: center; justify-content: space-between; gap: 18px;
}
body.ui-app .public-site .pub-brand {
  display: inline-flex; align-items: center; justify-content: flex-start;
  min-width: 0; min-height: 42px; padding: 4px 8px;
  border: 0; border-radius: 8px; background: transparent;
}
body.ui-app .public-site .pub-logo-light,
body.ui-app .public-site .pub-logo-dark { display: none; }
html[data-tema="claro"] body.ui-app .public-site .pub-logo-light,
html[data-tema="escuro"] body.ui-app .public-site .pub-logo-dark { display: block; }
body.ui-app .public-site .pub-brand svg { display: block; width: 172px; max-width: 100%; height: auto; filter: none; }
html[data-tema="claro"] body.ui-app .public-site .pub-brand svg { filter: none; }
html[data-tema="claro"] body.ui-app .public-site .pub-brand .logo-auto { filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.35)); }
html[data-tema="claro"] body.ui-app .public-site .pub-brand .logo-seg,
html[data-tema="claro"] body.ui-app .public-site .pub-brand .logo-tagline,
html[data-tema="claro"] body.ui-app .public-site .pub-brand .logo-rules { filter: drop-shadow(0 1px 2px rgba(0, 0, 0, 0.175)); }
.pub-nav-actions { display: flex; align-items: center; justify-content: flex-end; gap: 7px; }
body.ui-app .public-site .pub-nav .pub-nav-actions a,
body.ui-app .public-site .pub-nav .pub-nav-categories a,
body.ui-app .public-site .pub-nav .pub-theme-toggle {
  display: inline-flex; min-height: 39px; align-items: center; justify-content: center;
  gap: 7px; padding: 8px 12px; border: 1px solid var(--pub-line);
  border-radius: 9px; background: transparent; color: var(--pub-muted);
  font: 650 13px/1.2 var(--u-font, "Segoe UI", system-ui, sans-serif);
  text-decoration: none; white-space: nowrap; cursor: pointer;
}
body.ui-app .public-site .pub-nav .pub-nav-actions a:hover,
body.ui-app .public-site .pub-nav .pub-nav-actions a.pub-nav-current,
body.ui-app .public-site .pub-nav .pub-nav-categories a:hover,
body.ui-app .public-site .pub-nav .pub-theme-toggle:hover {
  border-color: var(--pub-line); background: var(--pub-surface); color: var(--pub-ink);
}
body.ui-app .public-site .pub-nav .pub-theme-toggle { color: var(--pub-ink); min-width: 76px; }
.pub-nav-categories {
  display: flex; min-height: 42px; align-items: center; justify-content: center;
  gap: 7px; overflow-x: auto; padding: 7px 2px 0; scrollbar-width: none;
}
.pub-nav-categories::-webkit-scrollbar { display: none; }
.pub-mobile-tabs { display: none; }
.pub-cart-count { color: var(--pub-accent); font-variant-numeric: tabular-nums; }
.pub-benefits { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin: 16px 0 0; }
.pub-benefit {
  display: flex; min-height: 102px; align-items: center; gap: 15px; padding: 17px;
  border: 1px solid var(--pub-line); border-radius: 13px; background: var(--pub-surface);
  box-shadow: 0 5px 15px rgba(25,22,13,.035);
}
.pub-benefit-icon {
  display: grid; width: 48px; height: 48px; flex: 0 0 48px; place-items: center;
  border-radius: 13px; background: var(--u-accent-soft); color: var(--u-accent);
}
.pub-benefit-icon svg { width: 26px; height: 26px; fill: none; stroke: currentColor; stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
.pub-benefit strong { display: block; color: var(--pub-ink); font-size: 14px; line-height: 1.28; }
.pub-benefit small { display: block; margin-top: 4px; color: var(--pub-muted); font-size: 12px; line-height: 1.4; }
@media (max-width: 620px) {
  body.ui-app .public-site { padding-bottom: 96px; }
  body.ui-app .public-site .pub-nav { display: block; margin-bottom: 18px; padding: 7px 0 10px; }
  body.ui-app .public-site .pub-nav-main { justify-content: center; min-height: 0; }
  body.ui-app .public-site .pub-brand {
    justify-content: center; min-height: 0; padding: 5px 0 0; transform: translateY(5px);
  }
  body.ui-app .public-site .pub-brand svg { width: min(280px, 92vw); }
  body.ui-app .public-site .pub-nav-actions,
  body.ui-app .public-site .pub-nav-categories { display: none; }
  .pub-benefits { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
  .pub-benefit { min-height: 86px; gap: 10px; padding: 12px 11px; border-radius: 11px; }
  .pub-benefit-icon { width: 36px; height: 36px; flex-basis: 36px; border-radius: 10px; }
  .pub-benefit-icon svg { width: 21px; height: 21px; }
  .pub-benefit strong { font-size: 11px; }
  .pub-benefit small { font-size: 9px; }
  .pub-mobile-tabs {
    position: fixed; z-index: 1000; right: 0; bottom: 0; left: 0;
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 2px;
    padding: 7px 10px calc(7px + env(safe-area-inset-bottom));
    border-top: 1px solid var(--pub-line); background: var(--pub-surface);
  }
  body.ui-app .public-site .pub-mobile-tabs a {
    display: grid; justify-items: center; gap: 3px; min-height: 48px; padding: 4px 2px;
    border-radius: 8px; color: var(--pub-muted); font-size: 10px; font-weight: 650; text-decoration: none;
  }
  .pub-mobile-tabs svg { width: 19px; height: 19px; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
    html[data-tema="escuro"] body.ui-app .public-site .pub-mobile-tabs a.pub-tab-current { color: var(--pub-accent); }
}

/* Home hero WhatsApp button keeps the platform green in both themes */
html[data-tema] body.ui-app .public-site .pub-button.pub-whatsapp-home[href*="wa.me"] { background: #26be63 !important; border-color: #26be63 !important; color: #0b1a0f !important; }
html[data-tema] body.ui-app .public-site .pub-button.pub-whatsapp-home[href*="wa.me"]:hover { background: #26be63 !important; border-color: #26be63 !important; color: #0b1a0f !important; filter: brightness(.94); }

/* Storefront confirmation dialog: same portal dialog shell + top-right close X */
body.ui-app .public-site .pub-confirm-dialog h2 { margin: 0 0 8px; padding-right: 36px; color: var(--u-text); font: 500 20px/1.2 var(--u-font); letter-spacing: 0; text-transform: none; }
body.ui-app .public-site .pub-confirm-dialog p { margin: 0 0 12px; color: var(--u-text-2); font-size: 13px; line-height: 1.55; }
.pub-confirm-dialog .feedback-actions { justify-content: flex-end; margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--u-line); }
.pub-confirm-dialog .cancel-step { position: relative; }
body.ui-app .public-site .pub-confirm-dialog .pub-confirm-close { position: absolute; top: 14px; right: 14px; display: grid; place-items: center; width: 32px; height: 32px; min-height: 0; margin: 0; padding: 0; border: 1px solid transparent; border-radius: 8px; background: transparent; color: var(--u-muted); font: inherit; cursor: pointer; }
body.ui-app .public-site .pub-confirm-dialog .pub-confirm-close:hover { color: var(--u-text); background: var(--u-card-2); border-color: var(--u-line-2); transform: none; }
body.ui-app .public-site .pub-confirm-dialog .pub-confirm-close:focus-visible { outline: 2px solid var(--u-accent); outline-offset: 1px; }
.pub-confirm-dialog .pub-confirm-close svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; }

/* Logged-in storefront: same top spacing as the public site, centered against the viewport, full-bleed footer. */
body.ui-app:not(.ui-login):has(.public-site) main {
  --loja-pad: 40px;
  max-width: none;
  padding: 0 var(--loja-pad);
}
body.ui-app:not(.ui-login):has(.public-site) main > h1 { display: none; }
body.ui-app:not(.ui-login):has(.public-site) .public-site {
  margin-left: max(0px, calc(50vw - 844px - var(--loja-pad)));
  margin-right: 0;
}
body.ui-app:not(.ui-login):has(.public-site) footer.pub-footer {
  width: calc(100% + 2 * var(--loja-pad));
  margin: 64px calc(-1 * var(--loja-pad)) 0;
}
body.ui-app:not(.ui-login):has(.public-site) footer.pub-footer .pub-footer-wrap {
  width: min(1160px, calc(100% - 2 * var(--loja-pad)));
  margin-left: max(var(--loja-pad), calc(50vw - 844px));
  margin-right: 0;
}
@media (max-width: 980px) {
  body.ui-app:not(.ui-login):has(.public-site) main { --loja-pad: 20px; }
}
@media (max-width: 620px) {
  body.ui-app:not(.ui-login):has(.public-site) main { --loja-pad: 14px; }
}

</style>'''


def _nav_icon(name: str) -> str:
    paths = {
        'services': '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
        'cart': '<path d="M3 4h2l2.2 11.2a2 2 0 0 0 2 1.6h8.9a2 2 0 0 0 1.9-1.4L22 8H6"/><circle cx="10" cy="20" r="1"/><circle cx="18" cy="20" r="1"/>',
        'login': '<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><path d="m10 17 5-5-5-5"/><path d="M15 12H3"/>',
        'theme': '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
        'create': '<circle cx="9" cy="7" r="4"/><path d="M2 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2"/><path d="M19 8v6M22 11h-6"/>',
    }
    return (f'<svg class="pub-nav-icon" viewBox="0 0 24 24" aria-hidden="true">'
            f'{paths[name]}</svg>')


def _is_provider_session(session) -> bool:
    """Provider portal sessions are dicts; client sessions are SessionData."""
    return isinstance(session, dict) and 'pid' in session


def _provider_continue_url(handler_path: str) -> str:
    parts = urlsplit(handler_path)
    params = [(key, value) for key, value in
              parse_qsl(parts.query, keep_blank_values=True)
              if key != 'provider_confirmed']
    params.append(('provider_confirmed', '1'))
    return parts.path + '?' + urlencode(params)


def _provider_request_dialog() -> str:
    return (
        '<dialog class="feedback-dialog cancel-dialog pub-confirm-dialog" '
        'data-provider-request-dialog aria-labelledby="pub-provider-request-title">'
        '<div class="cancel-step">'
        '<button class="pub-confirm-close" type="button" data-close-provider-request '
        'aria-label="Fechar"><svg viewBox="0 0 24 24" aria-hidden="true">'
        '<path d="M6 6l12 12M18 6 6 18"/></svg></button>'
        '<h2 id="pub-provider-request-title">Você está conectado como prestador de serviço</h2>'
        '<p class="muted">Abrir um chamado pela loja registra uma solicitação como cliente '
        'da AUTOSEG. Se você quer abrir uma OS para um cliente, use o painel do prestador '
        'em <strong>Ordens de serviço → Nova OS</strong>.</p>'
        '<p class="muted">Se você quer contratar a AUTOSEG para você mesmo, pode continuar '
        'normalmente.</p>'
        '<div class="feedback-actions">'
        '<a class="pub-button" href="/pedido/novo?provider_confirmed=1" '
        'data-provider-request-continue>Sim, abrir chamado como cliente</a>'
        '<a class="pub-button secondary" href="/os/rapida">Abrir OS para um cliente</a>'
        '</div></div></dialog>'
    )


def _provider_request_warning(*, continue_href: str, authenticated: bool = False,
                              semi: dict | None = None,
                              storefront_chrome: bool = False) -> str:
    content = (
        _REQUEST_CSS + '<div class="pub-request provider-request-warning">'
        '<section><p class="pub-kicker">Atenção</p>'
        '<h1>Você está conectado como prestador de serviço</h1>'
        '<p class="pub-request-help">Abrir um chamado pela loja registra uma solicitação '
        'como cliente da AUTOSEG. Se você quer abrir uma OS para um cliente, use o painel '
        'do prestador em <strong>Ordens de serviço → Nova OS</strong>.</p>'
        '<p class="pub-request-help">Se você quer contratar a AUTOSEG para você mesmo, '
        'pode continuar normalmente — o chamado será registrado como cliente.</p>'
        '<div class="pub-actions">'
        f'<a class="pub-button" href="{_e(continue_href)}">Sim, abrir chamado como cliente</a>'
        '<a class="pub-button secondary" href="/os/rapida">Abrir OS para um cliente</a>'
        '<a class="pub-button secondary" href="/">Voltar ao painel</a>'
        '</div></section></div>'
    )
    return _frame(content, 'home', authenticated, semi,
                  storefront_chrome=storefront_chrome,
                  provider_session=True, provider_dialog=False)


def _nav(active: str = '', semi: dict | None = None, search_query: str = '',
         authenticated: bool = False) -> str:
    account_href = '/conta'
    account_label = 'Minha conta' if semi is not None else 'Conta'
    if authenticated and semi is None:
        account_href = '/'
        account_label = 'Painel'
    services_class = 'pub-nav-current' if active == 'services' else ''
    cart_class = 'pub-nav-current' if active == 'cart' else ''
    home_class = 'pub-tab-current' if active == 'home' else ''
    services_tab = 'pub-tab-current' if active == 'services' else ''
    cart_tab = 'pub-tab-current' if active == 'cart' else ''
    account_tab = 'pub-tab-current' if active == 'account' else ''
    return (
        '<nav class="pub-nav" aria-label="Navegação principal">'
        '<div class="pub-nav-main">'
        '<a class="pub-brand" href="/" aria-label="AUTOSEG — página inicial">'
        + _logo_svg() + '</a>'
        '<form class="pub-nav-search" method="get" action="/servicos" role="search">'
        '<button type="submit" aria-label="Buscar serviços">'
        '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/>'
        '<path d="m20 20-3.5-3.5"/></svg></button>'
        f'<input type="search" name="q" value="{_e(search_query)}" placeholder="Buscar serviços" '
        'aria-label="Buscar serviços" autocomplete="off" maxlength="120">'
        '</form>'
        '<div class="pub-nav-actions">'
        '<button class="pub-theme-toggle" type="button" data-public-theme '
        'aria-label="Tema: Auto. Clique para alternar." title="Alternar tema">'
        + _nav_icon('theme')
        + '<span class="pub-theme-toggle-label" data-public-theme-label>Auto</span>'
        '</button>'
        f'<a class="{services_class}" href="/servicos">'
        + _nav_icon('services') + 'Serviços</a>'
        f'<a class="{cart_class}" href="/carrinho">'
        + _nav_icon('cart') + 'Carrinho '
        '<span class="pub-cart-count" aria-live="polite"></span></a>'
        + (f'<a class="pub-nav-account" href="{account_href}">' + _nav_icon('login')
           + _e(account_label) + '</a>' if semi is not None or authenticated else
           '<a href="/login">' + _nav_icon('login') + 'Entrar</a>'
           '<a class="pub-nav-create" href="/criar-conta">' + _nav_icon('create')
           + 'Criar conta</a>')
        + '</div></div></nav>'
        '<nav class="pub-mobile-tabs" aria-label="Navegação móvel">'
        f'<a class="{home_class}" href="/">'
        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/></svg>'
        '<span>Início</span></a>'
        f'<a class="{services_tab}" href="/servicos">'
        '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>'
        '<span>Serviços</span></a>'
        f'<a class="{cart_tab}" href="/carrinho">'
        '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 4h2l2.2 11.2a2 2 0 0 0 2 1.6h8.9a2 2 0 0 0 1.9-1.4L22 8H6"/><circle cx="10" cy="20" r="1"/><circle cx="18" cy="20" r="1"/></svg>'
        '<span>Carrinho</span></a>'
        f'<a class="{account_tab}" href="{account_href}">'
        '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg>'
        f'<span>{account_label}</span></a>'
        '</nav>'
    )


def _script() -> str:
    return f'<script src="{_ASSET_PATH}?v=40" defer></script>'


def _family_cards(services: list[dict[str, Any]] | None = None) -> str:
    # As seis áreas de atuação do site; cada card é um botão/link para a
    # página da categoria, onde ficam os serviços publicados daquela área.
    cards = []
    for category in taxonomia.public_categories():
        image_url = '/catalogo-publico/' + category['image']
        cards.append(
            f'<a class="pub-family pub-family-link" href="/categorias/{_e(category["slug"])}" '
            f'aria-label="Ver serviços de {_e(category["name"])}">'
            f'<div class="pub-family-media" style="--family-media:url(\'{image_url}\')">'
            f'<img class="pub-family-image" src="{image_url}" '
            f'alt="{_e(category["name"])}" loading="lazy" decoding="async" draggable="false">'
            '</div>'
            '<div class="pub-family-copy"><div class="pub-family-top">'
            '<span class="pub-family-marker" aria-hidden="true"></span>'
            f'<h3>{_e(category["name"])}</h3></div>'
            f'<p>{_e(category["description"])}</p>'
            '</div></a>'
        )
    return ''.join(cards)


def _family_section(services: list[dict[str, Any]] | None = None) -> str:
    cards = _family_cards(services)
    return (
        f'<div class="pub-grid pub-family-grid">{cards}</div>'
        '<div class="pub-family-carousel" data-family-carousel '
        'role="region" aria-roledescription="carrossel" aria-label="Áreas de atuação">'
        f'<div class="pub-family-viewport"><div class="pub-family-track" data-family-track>{cards}</div></div>'
        '<div class="pub-family-dots" data-family-dots '
        'aria-label="Escolher área de atuação"></div></div>'
    )


def _category_links(active_slug: str = '') -> str:
    links = [
        f'<a class="{"" if active_slug else "pub-nav-current"}" href="/servicos">'
        'Todos os serviços</a>'
    ]
    for category in taxonomia.public_categories():
        current = category['slug'] == active_slug
        attrs = ' class="pub-nav-current" aria-current="page"' if current else ''
        links.append(
            f'<a{attrs} href="/categorias/{_e(category["slug"])}">'
            f'{_e(category["name"])}</a>')
    return ('<nav class="pub-category-links" aria-label="Áreas de atuação">'
            + ''.join(links) + '</nav>')


def _service_card(service: dict[str, Any], index: int = 0, *,
                  action: str = 'details') -> str:
    price_label = _money(service['price_cents'])
    price_note = ('Valor de referência DEV' if service['price_cents'] is not None
                  and 'referência dev' in service['name'].casefold() else '')
    image = service.get('image_url') or _category_image_url(
        service.get('category') or '', service.get('name') or '')
    details_button = (f'<a class="pub-button secondary" href="/servicos/{_e(service["slug"])}">'
                      'Ver detalhes</a>')
    request_key = service.get('slug') or str(int(service['id']))
    request_button = (f'<a class="pub-button" href="/pedido/novo?item={_e(request_key)}">'
                      'Pedir <span aria-hidden="true">→</span></a>')
    actions = ('<div class="pub-card-actions">'
               + details_button + request_button + '</div>')
    category_name = service['category'] or 'Serviço'
    category_slug = service.get('category_slug') or ''
    category_label = (
        f'<a class="pub-category" href="/categorias/{_e(category_slug)}">'
        f'{_e(category_name)}</a>' if category_slug else
        f'<span class="pub-category">{_e(category_name)}</span>')
    return (
        f'<article class="pub-card" data-search-name="{_e(service["name"])}" '
        f'data-search-category="{_e(service.get("category") or "")}" '
        f'data-search-hint="{_e(service.get("description") or "")}">'
        f'<img class="pub-card-image" src="{_e(image)}" alt="" loading="lazy" decoding="async">'
        '<div class="pub-card-body">'
        '<div class="pub-card-top">'
        + category_label +
        f'<span class="pub-card-number">{index + 1:02d}</span></div>'
        f'<h3>{_e(service["name"])}</h3>'
        '<div class="pub-card-foot"><div>'
        f'<span class="pub-price">{_e(price_label)}</span>'
        f'<span class="pub-price-caption">{_e(price_note)}</span>'
        '</div>'
        + actions + '</div></div></article>'
    )


def _category_image_url(category: str, name: str = '') -> str:
    info = taxonomia.category_for(category)
    if info is not None:
        return '/catalogo-publico/' + info['image']
    category_key = taxonomia.normalize_text_key(category)
    name_key = taxonomia.normalize_text_key(name)
    for item in taxonomia.public_categories():
        label_key = taxonomia.normalize_text_key(item['name'])
        if label_key and (label_key in category_key or label_key in name_key):
            return '/catalogo-publico/' + item['image']
    return '/catalogo-publico/portoes-eletronicos.jpg'


def _frame(content: str, active: str, authenticated: bool,
           semi: dict | None = None, footer_cta: bool = False,
           search_query: str = '', storefront_chrome: bool = False,
           provider_session: bool = False, provider_dialog: bool = True) -> str:
    """Render storefront content; logged users keep sidebar and can retain storefront chrome."""
    show_chrome = (not authenticated) or storefront_chrome
    nav = _nav(active, semi, search_query, authenticated=authenticated) if show_chrome else ''
    footer = (_footer(semi, show_cta=footer_cta, authenticated=authenticated)
              if show_chrome else '')
    session_attr = ' data-provider-session="1"' if provider_session else ''
    dialog = (_provider_request_dialog()
              if provider_session and provider_dialog else '')
    return (_STYLE + f'<div class="public-site"{session_attr}>' + nav + content
            + dialog + '</div>' + footer + _script())


def _session_client_id(banco: str, session) -> int | None:
    if session is None or isinstance(session, dict):
        return None
    for obj in (getattr(session, 'identity', None),
                getattr(session, 'membership', None),
                getattr(session, 'principal', None)):
        cid = getattr(obj, 'client_id', None)
        if cid:
            return int(cid)
    account_id = getattr(session, 'account_id', None)
    if account_id is not None:
        try:
            from flavors.autoseg.modules import accounts
            ident = accounts.identity_for_account(banco, int(account_id))
            if ident is not None and ident.client_id:
                return int(ident.client_id)
        except Exception:
            pass
    return None


def _public_request_statuses(handler, banco: str, semi: dict | None) -> list[dict[str, str]]:
    if semi is None:
        return []
    try:
        with ext.db(banco) as connection:
            rows = connection.execute(
                """SELECT os.numero_os, os.status, r.contact_name
                     FROM public_service_request_links l
                     JOIN public_service_requests r ON r.id=l.request_id
                     JOIN ordens_servico os ON os.id=l.os_id
                    WHERE l.client_id=? ORDER BY os.id DESC LIMIT 20""",
                (int(semi['client_id']),)).fetchall()
        return [{'number': str(row['numero_os']), 'status': str(row['status'] or ''),
                 'contact_name': str(row['contact_name'] or '')}
                for row in rows if row['numero_os']]
    except Exception:
        return []


def _home(services: list[dict[str, Any]], authenticated: bool = False,
          semi: dict | None = None, has_request: bool = False,
          request_statuses: list[dict[str, str]] | None = None,
          storefront_chrome: bool = False,
          provider_session: bool = False) -> str:
    cards = ''.join(_service_card(item, index, action='request')
                    for index, item in enumerate(services[:6]))
    if not cards:
        cards = (
            '<div class="pub-empty-state"><h3>Catálogo em preparação</h3>'
            '<p>Não há serviços publicados no momento. Consulte os canais oficiais '
            'da AUTOSEG para obter informações.</p></div>'
        )
    statuses = request_statuses or []
    if has_request and statuses:
        first_status = statuses[0]
        heading = f'Status da {first_status["number"]}: {first_status["status"].strip().lower()}'
        status_attr = f' data-os-statuses="{_e(json.dumps(statuses, ensure_ascii=False))}"'
    else:
        heading = 'Abra seu chamado.'
        status_attr = ''
    hero_whatsapp = _whatsapp_url()
    if has_request and statuses:
        if len(statuses) == 1:
            hero_whatsapp = _whatsapp_tracking_url(statuses[0]['number'])
        else:
            client_name = ((semi or {}).get('display_name') or '').strip()
            if not client_name:
                client_name = next((str(item.get('contact_name') or '').strip()
                                    for item in statuses if item.get('contact_name')), '')
            message = (f'Olá, quero acompanhar as OSs de {client_name}'
                       if client_name else 'Olá, quero acompanhar as minhas OSs')
            hero_whatsapp = _whatsapp_url(message)
    mobile_search = (
        '<form class="pub-home-mobile-search" method="get" action="/servicos" role="search">'
        '<button type="submit" aria-label="Buscar serviços">'
        '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/>'
        '<path d="m20 20-3.5-3.5"/></svg></button>'
        '<input type="search" name="q" placeholder="Buscar serviços" '
        'aria-label="Buscar serviços" autocomplete="off" maxlength="120">'
        '</form>'
    )
    content = (
        mobile_search +
        '<section class="pub-hero" aria-labelledby="pub-home-title" aria-label="Segurança e automação">'
        '<div class="pub-hero-copy">'
        f'<h1 id="pub-home-title"{status_attr}>{_e(heading)}</h1>'
        '<p>Instalação e manutenção de portões eletrônicos, CFTV, cercas elétricas, '
        'alarmes, portas automáticas e interfones.</p>'
        '<div class="pub-actions">'
        + (('<a class="pub-button" href="/acompanhar">Acompanhar chamado '
            '<span aria-hidden="true">→</span></a>'
            '<a class="pub-button secondary" href="/pedido/novo" data-confirm-new-request>'
            'Abrir chamado</a>') if has_request and not authenticated else
           (('<a class="pub-button" href="/acompanhar">Acompanhar chamado '
             '<span aria-hidden="true">→</span></a>'
             '<a class="pub-button secondary" href="/pedido/novo">Abrir chamado</a>')
            if has_request and provider_session else
            ('<a class="pub-button" href="/pedido/novo">Abrir chamado '
             '<span aria-hidden="true">→</span></a>')))
        + f'<a class="pub-button secondary pub-whatsapp-home" href="{hero_whatsapp}" target="_blank" '
        'rel="noopener noreferrer">' + _whatsapp_icon() + 'WhatsApp</a></div></div>'
        '</section>'
        + (('<dialog class="feedback-dialog cancel-dialog pub-confirm-dialog" '
            'data-new-request-dialog aria-labelledby="pub-confirm-title">'
            '<div class="cancel-step">'
            '<button class="pub-confirm-close" type="button" data-close-new-request '
            'aria-label="Fechar"><svg viewBox="0 0 24 24" aria-hidden="true">'
            '<path d="M6 6l12 12M18 6 6 18"/></svg></button>'
            '<h2 id="pub-confirm-title">Você já tem um chamado aberto</h2>'
            '<p class="muted">Acompanhe o chamado existente ou abra mais um chamado.</p>'
            '<div class="feedback-actions">'
            '<a class="pub-button" href="/acompanhar">Acompanhar chamado</a>'
            '<a class="pub-button secondary" href="/pedido/novo">Abrir mais um chamado</a>'
            '</div></div></dialog>') if has_request and not authenticated else '')
        +
        '<section class="pub-benefits" aria-label="O que você encontra na AUTOSEG">'
        '<article class="pub-benefit"><span class="pub-benefit-icon" aria-hidden="true">'
        '<svg viewBox="0 0 24 24"><path d="M4 20V9l8-5 8 5v11M8 20v-7h8v7M2 20h20"/></svg>'
        '</span><span><strong>Instalação</strong><small>Soluções de acesso</small></span></article>'
        '<article class="pub-benefit"><span class="pub-benefit-icon" aria-hidden="true">'
        '<svg viewBox="0 0 24 24"><path d="M4 13a8 8 0 1 1 16 0M12 5v7l4 2M5 19h14"/></svg>'
        '</span><span><strong>Manutenção</strong><small>Equipamentos e sistemas</small></span></article>'
        '<article class="pub-benefit"><span class="pub-benefit-icon" aria-hidden="true">'
        '<svg viewBox="0 0 24 24"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>'
        '</span><span><strong>Catálogo público</strong><small>Serviços e opções</small></span></article>'
        '<article class="pub-benefit"><span class="pub-benefit-icon" aria-hidden="true">'
        '<svg viewBox="0 0 24 24"><path d="M5 5h14v11H8l-3 3zM9 9h6M9 12h6"/></svg>'
        '</span><span><strong>Carrinho</strong><small>Organize sua seleção</small></span></article>'
        '</section>'
        '<section class="pub-section" aria-labelledby="pub-families-title">'
        '<div class="pub-section-head"><div class="pub-section-head-copy">'
        '<p class="pub-kicker">Especialidades</p>'
        '<h2 id="pub-families-title">Áreas de atuação</h2>'
        '<p>Sistemas de acesso, monitoramento e proteção.</p></div></div>'
        f'{_family_section(services)}</section>'
        '<section class="pub-section" aria-labelledby="pub-featured-title">'
        '<div class="pub-section-head"><div class="pub-section-head-copy">'
        '<p class="pub-kicker">Catálogo</p>'
        '<h2 id="pub-featured-title">Serviços publicados</h2>'
        '<p>Consulte detalhes, opções e valores disponíveis.</p></div>'
        '<a href="/servicos">Ver catálogo completo →</a></div>'
        f'<div class="pub-grid">{cards}</div></section>'
        '<p class="pub-help">Adicionar itens ao carrinho mantém uma seleção local '
        'neste navegador. Nenhuma solicitação é enviada e valores sob orçamento serão '
        'confirmados posteriormente.</p>'
    )
    return _frame(content, 'home', authenticated, semi,
                  storefront_chrome=storefront_chrome,
                  provider_session=provider_session)


def _services_page(services: list[dict[str, Any]], authenticated: bool = False,
                   semi: dict | None = None, search_query: str = '',
                   storefront_chrome: bool = False,
                   provider_session: bool = False) -> str:
    cards = ''.join(_service_card(item, index)
                    for index, item in enumerate(services))
    if not cards:
        cards = (
            '<div class="pub-empty-state"><h3>Nenhum serviço publicado</h3>'
            '<p>O catálogo não possui serviços disponíveis no momento.</p></div>'
        )
    content = (
        '<div class="pub-page-heading"><div class="pub-page-heading-copy">'
        '<p class="pub-kicker">Catálogo AUTOSEG</p>'
        '</div></div>'
        '<form class="pub-page-search" method="get" action="/servicos" role="search">'
        '<button type="submit" aria-label="Buscar serviços">'
        '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/>'
        '<path d="m20 20-3.5-3.5"/></svg></button>'
        f'<input type="search" name="q" value="{_e(search_query)}" placeholder="Buscar serviços" '
        'aria-label="Buscar serviços" autocomplete="off" maxlength="120">'
        '</form>'
        + _category_links() +
        f'<div class="pub-grid" data-catalog-list>{cards}</div>'
        '<div class="pub-empty-state" data-catalog-empty hidden>'
        '<h3>Nenhum serviço encontrado</h3>'
        '<p>Tente outro termo ou descreva o serviço ao abrir um chamado.</p></div>'
        '<p class="pub-help">Serviços sob orçamento não exibem preço estimado. '
        'O carrinho permanece apenas nesta aba do navegador.</p>'
    )
    return _frame(content, 'services', authenticated, semi, search_query=search_query,
                  storefront_chrome=storefront_chrome,
                  provider_session=provider_session)


def _categories_index_page(services: list[dict[str, Any]], authenticated: bool = False,
                           semi: dict | None = None, storefront_chrome: bool = False,
                           provider_session: bool = False) -> str:
    uncategorized = [item for item in services if not item.get('category_slug')]
    extras = ''
    if uncategorized:
        extra_cards = ''.join(_service_card(item, index)
                              for index, item in enumerate(uncategorized))
        extras = (
            '<section class="pub-section" aria-labelledby="pub-other-title">'
            '<div class="pub-section-head"><div class="pub-section-head-copy">'
            '<p class="pub-kicker">Catálogo</p>'
            '<h2 id="pub-other-title">Outros serviços publicados</h2>'
            '<p>Serviços que ainda não foram vinculados a uma área de atuação.</p>'
            '</div><a href="/servicos">Ver catálogo completo →</a></div>'
            f'<div class="pub-grid">{extra_cards}</div></section>'
        )
    content = (
        '<div class="pub-page-heading"><div class="pub-page-heading-copy">'
        '<p class="pub-kicker">Especialidades</p>'
        '<h1>Áreas de atuação</h1>'
        '<p>Escolha uma área para ver os serviços publicados.</p></div>'
        '<a class="pub-button secondary" href="/servicos">Ver catálogo completo</a></div>'
        f'{_family_section(services)}'
        + extras
    )
    return _frame(content, 'services', authenticated, semi,
                  storefront_chrome=storefront_chrome,
                  provider_session=provider_session)


def _category_page(category: dict[str, Any], services: list[dict[str, Any]],
                   authenticated: bool = False, semi: dict | None = None,
                   storefront_chrome: bool = False,
                   provider_session: bool = False,
                   search_query: str = '') -> str:
    cards = ''.join(_service_card(item, index)
                    for index, item in enumerate(services))
    if cards:
        listing = (
            '<form class="pub-page-search" method="get" '
            f'action="/categorias/{_e(category["slug"])}" role="search">'
            '<button type="submit" aria-label="Buscar serviços desta área">'
            '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7"/>'
            '<path d="m20 20-3.5-3.5"/></svg></button>'
            f'<input type="search" name="q" value="{_e(search_query)}" '
            'placeholder="Buscar serviços desta área" aria-label="Buscar serviços desta área" '
            'autocomplete="off" maxlength="120"></form>'
            f'<div class="pub-grid" data-catalog-list>{cards}</div>'
            '<div class="pub-empty-state" data-catalog-empty hidden>'
            '<h3>Nenhum serviço encontrado</h3>'
            '<p>Tente outro termo ou descreva o serviço ao abrir um chamado.</p></div>'
            '<p class="pub-help">Serviços sob orçamento não exibem preço estimado. '
            'O carrinho permanece apenas nesta aba do navegador.</p>'
        )
    else:
        listing = (
            '<div class="pub-empty-state"><h3>Ainda não há serviços publicados nesta área</h3>'
            '<p>Descreva o que você precisa ao abrir um chamado ou fale com a AUTOSEG '
            'pelo WhatsApp para avaliarmos o atendimento.</p>'
            '<div class="pub-actions"><a class="pub-button" href="/pedido/novo">'
            'Abrir chamado <span aria-hidden="true">→</span></a>'
            f'<a class="pub-button secondary" href="{_whatsapp_url()}" target="_blank" '
            'rel="noopener noreferrer">' + _whatsapp_icon() + 'WhatsApp</a></div></div>'
        )
    content = (
        '<p class="pub-breadcrumb"><a href="/">Início</a> / '
        '<a href="/categorias">Áreas de atuação</a> / '
        f'{_e(category["name"])}</p>'
        '<div class="pub-page-heading"><div class="pub-page-heading-copy">'
        '<p class="pub-kicker">Área de atuação</p>'
        f'<h1>{_e(category["name"])}</h1>'
        f'<p>{_e(category["description"])}</p></div>'
        '<a class="pub-button secondary" href="/servicos">Ver catálogo completo</a></div>'
        f'<img class="pub-category-hero" src="/catalogo-publico/{_e(category["image"])}" '
        f'alt="{_e(category["name"])}" decoding="async">'
        + _category_links(category['slug']) + listing
    )
    return _frame(content, 'services', authenticated, semi,
                  search_query=search_query, storefront_chrome=storefront_chrome,
                  provider_session=provider_session)

def _option_group(group: dict[str, Any]) -> str:
    group_id = int(group['id'])
    kind = group['type']
    required = '1' if group['required'] else '0'
    force_quote = '1' if group['force_quote'] else '0'
    attrs = (f'data-public-group="{group_id}" data-group-type="{_e(kind)}" '
             f'data-required="{required}" data-force-quote="{force_quote}" '
             f'data-min-choices="{int(group["min_choices"])}" '
             f'data-max-choices="{int(group["max_choices"])}"')
    if kind in ('unica', 'multipla'):
        input_type = 'radio' if kind == 'unica' else 'checkbox'
        controls = []
        for index, option in enumerate(group['options']):
            checked = (' checked' if kind == 'unica' and group['required']
                       and index == 0 else '')
            if option['additional_cents']:
                price_text = f'+ {_e(_money(option["additional_cents"]))}'
            elif option['requires_quote']:
                price_text = 'Sob orçamento'
            else:
                price_text = 'Sem acréscimo'
            thumb = ''
            option_image = str(option.get('image_url') or '')
            if option_image:
                thumb = (f'<img class="pub-option-thumb" src="{_e(option_image)}" '
                         'alt="" loading="lazy" decoding="async">')
            controls.append(
                '<label class="pub-option">'
                f'<input type="{input_type}" name="pub-group-{group_id}" '
                f'data-public-option="{int(option["id"])}" '
                f'data-option-image="{_e(option_image)}" '
                f'data-additional-cents="{int(option["additional_cents"])}" '
                f'data-requires-quote="{1 if option["requires_quote"] else 0}"{checked}>'
                + thumb +
                f'<span class="pub-option-label">{_e(option["label"])}</span>'
                f'<small class="pub-option-price">{price_text}</small></label>')
        body = ('<div class="pub-option-list">'
                + (''.join(controls) or '<p class="pub-help">Nenhuma opção ativa.</p>')
                + '</div>')
    elif kind == 'texto':
        maximum = max(1, min(int(group['max_characters'] or 120), 500))
        body = ('<p class="pub-group-required">' + ('Preenchimento obrigatório.' if group['required'] else 'Preenchimento opcional.') + '</p>'
                + f'<input type="text" maxlength="{maximum}" aria-label="{_e(group["label"])}" '
                'data-public-free-input="text" autocomplete="off">')
    else:
        min_value = group['min_integer']
        max_value = group['max_integer']
        min_attr = f' min="{int(min_value)}"' if min_value is not None else ''
        max_attr = f' max="{int(max_value)}"' if max_value is not None else ''
        body = ('<p class="pub-group-required">' + ('Preenchimento obrigatório.' if group['required'] else 'Preenchimento opcional.') + '</p>'
                + f'<input type="number" step="1"{min_attr}{max_attr} aria-label="{_e(group["label"])}" '
                'data-public-free-input="integer">')
    return f'<fieldset class="pub-group" {attrs}><legend>{_e(group["label"])}</legend>{body}</fieldset>'


def _detail(service: dict[str, Any], authenticated: bool = False, semi: dict | None = None,
            storefront_chrome: bool = False,
            provider_session: bool = False) -> str:
    price_label = _money(service['price_cents'])
    warning = ''
    if 'referência dev' in service['name'].casefold():
        warning = (
            '<p class="pub-note"><strong>Referência DEV.</strong> Este valor é '
            'fictício e não é comercial. Não representa uma oferta.</p>'
        )
    groups = ''.join(_option_group(group) for group in service['groups'])
    options = ''
    if groups:
        options = ('<div class="pub-options-inline" aria-label="Opções do serviço">'
                   + groups + '</div>')
    description = str(service.get('description') or '').strip()
    description_html = (f'<p class="pub-detail-description">{_e(description)}</p>'
                        if description else '')
    quantity_min = int(service['min_quantity'])
    quantity_max = int(service['max_quantity'])
    category_slug = service.get('category_slug') or ''
    category_crumb = (
        f'<a href="/categorias/{_e(category_slug)}">{_e(service["category"])}</a> / '
        if category_slug else '')
    content = (
        f'<div class="pub-detail" data-public-service-form data-service-id="{service["id"]}" '
        f'data-service-name="{_e(service["name"])}" data-category="{_e(service["category"])}" '
        f'data-price-mode="{_e(service["mode"])}" '
        f'data-base-price-cents="{service["price_cents"] if service["price_cents"] is not None else ""}" '
        f'data-quantity-min="{quantity_min}" data-quantity-max="{quantity_max}" '
        f'data-unit="{_e(service["unit"])}"><p class="pub-breadcrumb">'
        '<a href="/servicos">Serviços</a> / ' + category_crumb + 'Detalhes</p>'
        '<div class="pub-detail-shell"><div class="pub-detail-copy">'
        f'<img class="pub-detail-image" data-public-main-image src="{_e(service.get("image_url") or _category_image_url(service.get("category") or "", service.get("name") or ""))}" data-default-src="{_e(service.get("image_url") or _category_image_url(service.get("category") or "", service.get("name") or ""))}" alt="" decoding="async">'
        f'<p class="pub-kicker">{_e(service["category"] or "Serviço")}</p>'
        f'<h1>{_e(service["name"])}</h1>'
        + description_html +
        '<div class="pub-detail-meta">'
        f'<span>Quantidade: {quantity_min}–{quantity_max} {_e(service["unit"])}</span>'
        + ('<span>Visita técnica inclusa no valor</span>'
           if service.get('visit_fee_included') else '')
        + '</div>'
        '<p class="pub-help">Escolha as opções e adicione ao carrinho ou peça o serviço.</p></div>'
        '<aside class="pub-detail-summary" aria-label="Resumo do serviço">'
        '<div class="pub-buybox-head"><p class="pub-detail-summary-label">Valor</p>'
        f'<p class="pub-price-large" data-public-price>{_e(price_label)}</p>{warning}</div>'
        + options +
        f'<div class="pub-buybox-quantity"><div><label for="pub-quantity">'
        f'Quantidade ({_e(service["unit"])})</label>'
        f'<input class="pub-quantity" id="pub-quantity" type="number" step="1" '
        f'min="{quantity_min}" max="{quantity_max}" value="{quantity_min}" '
        'inputmode="numeric"></div></div>'
        '<div class="pub-detail-actions">'
        f'<a class="pub-button" href="/pedido/novo?item={_e(service.get("slug") or str(int(service["id"])))}">'
        'Pedir <span aria-hidden="true">→</span></a>'
        '<button class="pub-button secondary" type="button" data-public-add>'
        'Adicionar ao carrinho</button>'
        '<a class="pub-button secondary" href="/carrinho">Ver carrinho</a></div>'
        '</aside></div>'
        '<p class="pub-help">O carrinho fica armazenado nesta aba do navegador. '
        'Nenhuma solicitação ou dado pessoal é enviado à AUTOSEG.</p></div>'
    )
    return _frame(content, 'services', authenticated, semi,
                  storefront_chrome=storefront_chrome,
                  provider_session=provider_session)


def _cart(authenticated: bool = False, semi: dict | None = None,
          storefront_chrome: bool = False,
          provider_session: bool = False) -> str:
    content = (
        '<div class="pub-page-heading"><div class="pub-page-heading-copy">'
        '<p class="pub-kicker">Sua seleção</p><h1>Carrinho</h1>'
        '<p>Revise os serviços que você adicionou ao carrinho nesta aba do navegador.</p>'
        '</div><a class="pub-button secondary" href="/servicos">'
        'Continuar escolhendo</a></div>'
        '<div class="pub-cart" data-public-cart aria-live="polite">'
        '<div class="pub-cart-empty">Carregando carrinho…</div></div>'
        '<p class="pub-help">Este carrinho é apenas uma referência local. Nenhuma solicitação '
        'é enviada, não há reserva de atendimento e nenhum dado pessoal é coletado.</p>'
    )
    return _frame(content, 'cart', authenticated, semi,
                  storefront_chrome=storefront_chrome,
                  provider_session=provider_session)


def _address_defaults(source: dict | None) -> dict:
    source = source or {}
    return {
        'nome': source.get('display_name') or source.get('nome') or '',
        'telefone': source.get('phone_normalized') or source.get('telefone') or '',
        'cep': source.get('postal_code') or source.get('cep') or '',
        'endereco': source.get('street') or source.get('endereco') or '',
        'numero': source.get('number') or source.get('numero') or '',
        'complemento': source.get('complement') or source.get('complemento') or '',
        'bairro': source.get('neighborhood') or source.get('bairro') or '',
        'cidade': source.get('city') or source.get('cidade') or '',
        'uf': source.get('state') or source.get('uf') or '',
    }


def _address_fields(values: dict, *, prefix: str = '') -> str:
    def val(key):
        return _e(values.get(key, ''))
    return (
        '<div class="pub-request-fields">'
        f'<label>CEP<input name="cep" inputmode="numeric" maxlength="9" autocomplete="postal-code" data-cep-input value="{val("cep")}"></label>'
        f'<label class="pub-request-wide">Endereço<input name="endereco" maxlength="220" autocomplete="street-address" value="{val("endereco")}"></label>'
        f'<label>Número<input name="numero" maxlength="30" value="{val("numero")}"></label>'
        f'<label>Complemento<input name="complemento" maxlength="100" value="{val("complemento")}"></label>'
        f'<label>Bairro<input name="bairro" maxlength="100" data-cep-neighborhood value="{val("bairro")}"></label>'
        f'<label>Cidade<input name="cidade" maxlength="100" autocomplete="address-level2" data-cep-city value="{val("cidade")}"></label>'
        '</div>'
    )


def _auth_card(*, kicker: str, title: str, lede: str, body: str,
               footer: str = '') -> str:
    return (
        '<div class="pub-auth"><section class="pub-auth-card">'
        f'<p class="pub-kicker">{_e(kicker)}</p>'
        f'<h1>{_e(title)}</h1>'
        f'<p class="pub-auth-lede">{_e(lede)}</p>'
        + body + footer +
        '</section></div>'
    )


def _account_chooser_page() -> str:
    options = (
        '<div class="pub-auth-options">'
        '<a class="pub-auth-option" href="/login">'
        '<span class="pub-auth-option-icon" aria-hidden="true">' + _nav_icon('login') + '</span>'
        '<span><strong>Entrar</strong>'
        '<small>Já tenho conta. Use e-mail, CPF ou telefone e senha.</small></span></a>'
        '<a class="pub-auth-option" href="/criar-conta">'
        '<span class="pub-auth-option-icon" aria-hidden="true">' + _nav_icon('create') + '</span>'
        '<span><strong>Criar conta</strong>'
        '<small>Conta simplificada com nome e telefone para abrir chamados.</small></span></a>'
        '</div>'
    )
    content = _auth_card(
        kicker='Conta AUTOSEG', title='Acesse sua conta',
        lede='Entre na sua conta ou crie uma conta simplificada para abrir chamados e acompanhar o atendimento.',
        body=options)
    return _frame(_REQUEST_CSS + content, 'account', False, None)


def login_page_markup(error: str = '', identifier: str = '', next: str = '') -> str:
    identifier = str(identifier or '')
    next_value = str(next or '')
    if (not next_value.startswith('/') or next_value.startswith('//')
            or urlparse(next_value).netloc or len(next_value) > 2000):
        next_value = ''
    next_input = (f'<input type="hidden" name="next" value="{_e(next_value)}">'
                  if next_value else '')
    message = str(error or '')
    error_html = (f'<p class="pub-request-error login-erro" id="login-erro" role="alert">'
                  f'{_e(message)}</p>' if message else
                  '<p class="pub-request-error login-erro" id="login-erro" role="alert" hidden></p>')
    form = (
        error_html +
        '<form method="post" action="/login" class="pub-auth-form" data-login-form="1" data-no-ajax>'
        + next_input +
        '<div class="pub-request-fields pub-auth-fields">'
        '<label for="c_identificador">E-mail, CPF ou telefone'
        '<input id="c_identificador" type="text" name="identificador" '
        f'autocomplete="username" value="{_e(identifier)}" required></label>'
        '<label for="c_senha">Senha'
        '<input id="c_senha" type="password" name="senha" '
        'autocomplete="current-password" required></label>'
        '</div>'
        '<button class="pub-button pub-auth-submit" type="submit">Entrar</button>'
        '</form>'
        '<p class="pub-auth-switch">Ainda não tem conta? '
        '<a href="/criar-conta">Criar conta</a></p>'
        '<p class="pub-auth-note">Prestadores e clientes usam a mesma entrada.</p>'
    )
    content = _auth_card(
        kicker='Conta AUTOSEG', title='Entrar',
        lede='Use seu e-mail, CPF ou telefone e senha.', body=form)
    return _frame(_REQUEST_CSS + content, 'account', False, None)


def _create_account_page(*, authenticated: bool = False, error: str = '',
                         data: dict | None = None, semi: dict | None = None) -> str:
    values = _address_defaults(data)
    error_html = f'<p class="pub-request-error" role="alert">{_e(error)}</p>' if error else ''
    form = (
        error_html +
        '<form method="post" action="/criar-conta" class="pub-auth-form" data-public-account-form>'
        '<div class="pub-request-fields pub-auth-fields">'
        '<label>Nome ou usuário<input name="nome" maxlength="120" autocomplete="name" '
        f'required value="{_e(values["nome"])}"></label>'
        '<label>Telefone com DDD<input name="telefone" inputmode="tel" maxlength="20" '
        f'autocomplete="tel" required value="{_e(values["telefone"])}"></label>'
        '</div>'
        '<button class="pub-button pub-auth-submit" type="submit">Criar conta</button>'
        '</form>'
        '<p class="pub-auth-switch">Já tem conta? <a href="/login">Entrar</a></p>'
        '<p class="pub-auth-note">Conta simplificada: sem senha e sem histórico. '
        'Você completa a conta com CPF, e-mail e senha depois.</p>'
    )
    content = _auth_card(
        kicker='Conta AUTOSEG', title='Criar conta',
        lede='Abra chamados e acompanhe o atendimento atual com nome e telefone.',
        body=form)
    return _frame(_REQUEST_CSS + content, 'account', authenticated, semi)


def _format_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", str(phone or ""))
    if len(digits) == 11:
        return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
    if len(digits) == 10:
        return f"({digits[:2]}) {digits[2:6]}-{digits[6:]}"
    return str(phone or "")


def _account_tracking(banco: str, semi: dict) -> list[dict[str, Any]]:
    entries = []
    with ext.db(banco) as connection:
        rows = connection.execute(
            """SELECT os.numero_os, os.status
                 FROM public_service_request_links l
                 JOIN ordens_servico os ON os.id=l.os_id
                WHERE l.client_id=? ORDER BY os.id DESC LIMIT 20""",
            (int(semi['client_id']),)).fetchall()
    for row in rows:
        numero_os = str(row['numero_os'] or '')
        if not numero_os:
            continue
        entries.append({
            'numero_os': numero_os,
            'status': str(row['status'] or ''),
            'details': _public_os_details(banco, numero_os) or {},
        })
    return entries


def _account_page(semi: dict, *, error: str = '', data: dict | None = None,
                  tracking: list[dict[str, Any]] | None = None,
                  provider_session: bool = False) -> str:
    values = data or {}
    error_html = f'<p class="pub-request-error" role="alert">{_e(error)}</p>' if error else ''
    full = semi.get("status") == "full"
    if full:
        card = (
            '<section class="account-card"><h2>Conta completa</h2>'
            '<p class="pub-request-help">Sua conta foi atualizada pela AUTOSEG. '
            'Entre com seu e-mail/CPF e senha; se ainda não tem senha, fale com a AUTOSEG pelo WhatsApp.</p>'
            '<div class="pub-actions"><a class="pub-button" href="/login">Entrar</a>'
            f'<a class="pub-button secondary" href="{_whatsapp_url()}" target="_blank" '
            'rel="noopener noreferrer">' + _whatsapp_icon() + 'WhatsApp</a></div></section>'
        )
    else:
        card = (
            '<section class="account-card"><h2>Completar conta</h2>'
            '<p class="pub-request-help">Adicione CPF, e-mail e uma senha para liberar '
            'histórico, documentos e o painel completo.</p>'
            '<p class="account-warning">Enquanto a conta estiver simplificada, qualquer pessoa '
            'que informar seu telefone pode entrar e ver os chamados, endereços, fotos e '
            'documentos vinculados a esse número. Complete a conta para bloquear esse acesso.</p>'
            '<form method="post" action="/conta" class="account-form" data-public-account-form data-account-draft>'
            '<div class="pub-request-fields">'
            f'<label>CPF<input name="cpf" inputmode="numeric" maxlength="14" placeholder="000.000.000-00" value="{_e(values.get("cpf", ""))}" required></label>'
            f'<label>E-mail<input name="email" type="email" maxlength="180" autocomplete="email" value="{_e(values.get("email", ""))}" required></label>'
            '<label>Senha<input name="senha" type="password" minlength="4" maxlength="200" autocomplete="new-password" required>'
            '<small class="account-hint">Mínimo 4 caracteres.</small></label>'
            '<label>Confirmar senha<input name="confirmar_senha" type="password" minlength="4" maxlength="200" autocomplete="new-password" required></label>'
            '</div>'
            '<div class="pub-actions"><button class="pub-button" type="submit">Completar conta</button></div>'
            '</form></section>'
        )
    status_label = 'Conta completa' if full else 'Conta simplificada'
    tracker_items = []
    for entry in tracking or []:
        numero = entry['numero_os']
        status_text = entry.get('status') or 'Pendente'
        tracker_items.append(
            f'<article class="account-track-item" data-account-os="{_e(numero)}">'
            + _tracking_detail_sections(numero, status_text, entry.get('details') or {})
            + '</article>')
    if tracker_items:
        tracker = (
            '<aside class="account-tracker" aria-label="Acompanhamento dos chamados">'
            '<div class="account-tracker-head"><h2>Acompanhamento</h2>'
            '<p class="pub-request-help">Status dos seus chamados.</p></div>'
            + ''.join(tracker_items) + '</aside>'
        )
    else:
        tracker = (
            '<aside class="account-tracker" aria-label="Acompanhamento dos chamados">'
            '<section class="account-track-empty"><h2>Acompanhamento</h2>'
            '<p class="pub-request-help">Você ainda não abriu nenhum chamado.</p>'
            '<div class="pub-actions"><a class="pub-button" href="/pedido/novo">Abrir chamado</a>'
            '</div></section></aside>'
        )
    content = (
        _REQUEST_CSS + '<div class="pub-request account-page">'
        '<div class="account-layout"><div class="account-main">'
        '<div class="account-head">'
        '<div><h1>' + _e(semi["display_name"]) + '</h1>'
        f'<p class="account-sub">{status_label} · {_e(_format_phone(semi["phone_normalized"]))}</p></div></div>'
        + error_html
        + card
        + '<div class="account-bottom-actions">'
        '<a class="pub-button" href="/pedido/novo">Abrir chamado</a>'
        '<a class="pub-button secondary" href="/acompanhar">Acompanhar chamado</a>'
        '</div>'
        + '<form method="post" action="/conta/sair" class="account-logout">'
        '<button class="pub-link-button" type="submit">Sair desta conta</button></form>'
        + '</div>' + tracker + '</div>'
        '</div>'
    )
    return _frame(content, 'home', False, semi, footer_cta=True,
                  provider_session=provider_session)


def _footer_icon(name: str) -> str:
    paths = {
        'github': '<path d="M9 19c-4.3 1.4-4.3-2.2-6-2.6m12 5v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.7-1.4 5.7-6.2a4.8 4.8 0 0 0-1.3-3.4 4.5 4.5 0 0 0-.1-3.4s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.4 0C6.5 2.6 5.4 2.9 5.4 2.9a4.5 4.5 0 0 0-.1 3.4A4.8 4.8 0 0 0 4 9.7c0 4.8 2.9 5.9 5.7 6.2-.6.6-.6 1.2-.5 2V21"/>',
        'whatsapp': '<path d="M21 11.5a8.5 8.5 0 0 1-12.6 7.4L3 20.5l1.6-5.2A8.5 8.5 0 1 1 21 11.5z"/><path d="M8.5 9.5c.5 3 2 4.5 4.8 5.2l1.2-1.2 1.7.8"/>',
    }
    return (f'<svg viewBox="0 0 24 24" aria-hidden="true">{paths[name]}</svg>')


def _footer(semi: dict | None = None, *, show_cta: bool = False,
            authenticated: bool = False) -> str:
    """Site footer; the request call-to-action appears only on Minha conta."""
    service_links = ''.join(
        f'<a href="/servicos">{name}</a>'
        for name in ('Portões eletrônicos', 'CFTV', 'Cerca elétrica',
                     'Alarmes', 'Portas automáticas', 'Interfones'))
    if semi is not None:
        account_link = '<a href="/conta">Minha conta</a>'
    elif authenticated:
        account_link = '<a href="/">Painel</a>'
    else:
        account_link = '<a href="/login">Entrar</a><a href="/criar-conta">Criar conta</a>'
    cta = ''
    if show_cta:
        cta = (
            '<div class="pub-footer-cta"><div class="pub-footer-wrap pub-footer-cta-inner">'
            '<div class="pub-footer-cta-copy">'
            '<h2>Precisa de instalação ou manutenção?</h2>'
            '<p>Abra um chamado ou fale direto com a gente pelo WhatsApp.</p></div>'
            '<div class="pub-footer-cta-actions">'
            '<a class="pub-footer-btn primary" href="/pedido/novo">Abrir chamado</a>'
            f'<a class="pub-footer-btn" href="{_whatsapp_url()}" target="_blank" '
            'rel="noopener noreferrer">' + _whatsapp_icon() + 'WhatsApp</a></div></div></div>'
        )
    return (
        '<footer class="pub-footer" aria-label="Rodapé AUTOSEG">'
        + cta +
        '<div class="pub-footer-wrap pub-footer-inner">'
        '<section class="pub-footer-brand">'
        '<div class="pub-footer-brand-mark">' + _logo_svg() + '</div>'
        '<p>Automação e segurança para portões, CFTV, cercas elétricas, alarmes, '
        'portas automáticas e interfones.</p>'
        '<p class="pub-footer-open-source">O Software AUTOSEG é gratuito e open source. '
        'Utilize, modifique e melhore-o, e compartilhe suas melhorias conosco apenas se quiser.</p></section>'
        '<div class="pub-footer-cols">'
        '<section class="pub-footer-col"><h3>Serviços</h3>'
        + service_links +
        '<a class="pub-footer-all" href="/servicos">Ver catálogo completo</a></section>'
        '<section class="pub-footer-col"><h3>Atendimento</h3>'
        '<a href="/pedido/novo">Abrir chamado</a>'
        '<a href="/acompanhar">Acompanhar chamado</a>'
        + account_link +
        '<a href="/carrinho">Carrinho</a></section>'
        '<section class="pub-footer-col"><h3>Empresa</h3>'
        '<a href="/sobre">Sobre</a>'
        f'<a href="{_whatsapp_url()}" target="_blank" rel="noopener noreferrer">Contato</a>'
        '<a href="/login">Área do prestador</a></section>'
        '<section class="pub-footer-col"><h3>Legal</h3>'
        '<a href="/privacidade">Privacidade</a>'
        '<a href="/termos">Termos de uso</a>'
        '<a href="/privacidade#lgpd">LGPD</a></section>'
        '</div></div>'
        '<div class="pub-footer-bottom"><div class="pub-footer-wrap pub-footer-bottom-inner">'
        '<span>© 2026 AUTOSEG</span>'
        '<div class="pub-footer-social">'
        '<a href="https://github.com/spindler051/AUTOSEG" target="_blank" '
        'rel="noopener noreferrer" aria-label="GitHub">' + _footer_icon('github') + '</a>'
        f'<a href="{_whatsapp_url()}" target="_blank" rel="noopener noreferrer" '
        'aria-label="WhatsApp">' + _footer_icon('whatsapp') + '</a>'
        '</div></div></div></footer>'
    )


_REQUEST_CSS = """
<style>
.pub-request { max-width: 980px; margin: 0 auto; }
.pub-request h1 { margin: 0 0 8px; }
.pub-request .pub-request-lede { max-width: 62ch; color: var(--pub-muted); margin: 0 0 26px; }
.pub-request-banner { border: 1px solid var(--pub-line); border-left: 4px solid var(--pub-accent); border-radius: 10px; background: var(--pub-surface-raised); color: var(--pub-ink); padding: 12px 14px; margin: 0 0 16px; font-size: 13px; line-height: 1.55; }
.pub-request section { border: 1px solid var(--pub-line); border-radius: 16px; background: var(--pub-surface); padding: 22px; margin: 0 0 14px; }
.pub-request h2 { display: flex; align-items: baseline; gap: 10px; margin: 0 0 6px; font-size: 18px; }
.pub-request .pub-request-help { color: var(--pub-muted); font-size: 12px; margin: 0 0 16px; }
body.ui-app .public-site .pub-request textarea { width: 100%; min-height: 116px; padding: 12px 14px; border: 1px solid var(--pub-line); border-radius: 10px; background: var(--pub-input); color: var(--pub-ink); font: inherit; resize: vertical; }
body.ui-app .public-site .pub-request textarea:focus { border-color: var(--pub-accent); outline: 2px solid var(--pub-accent); outline-offset: 1px; }
.pub-request-items { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; }
.pub-request-item { display: flex; align-items: center; gap: 12px; padding: 10px; border: 1px solid var(--pub-line); border-radius: 11px; background: var(--pub-surface-raised); cursor: pointer; }
.pub-request-item:has(input:checked) { border-color: var(--pub-accent); background: var(--pub-surface); }
body.ui-app .public-site .pub-request-item input[type=checkbox] { width: 18px; height: 18px; min-height: 0; flex: 0 0 18px; margin: 0; padding: 0; accent-color: var(--pub-accent); }
.pub-request-item img { width: 58px; height: 58px; flex: 0 0 58px; object-fit: cover; border-radius: 8px; }
.pub-request-item strong { display: block; font-size: 13px; line-height: 1.25; }
.pub-request-item small { display: block; margin-top: 3px; color: var(--pub-muted); font-size: 11px; }
.pub-request-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
body.ui-app .public-site .pub-request-fields label { display: block; color: var(--pub-muted); font-size: 12px; font-weight: 650; margin: 0; }
body.ui-app .public-site .pub-request-fields input,
body.ui-app .public-site .pub-request-fields select { width: 100%; min-height: 42px; margin-top: 5px; padding: 8px 11px; border: 1px solid var(--pub-line); border-radius: 9px; background: var(--pub-input); color: var(--pub-ink); font: inherit; }
body.ui-app .public-site .pub-request-fields input:focus,
body.ui-app .public-site .pub-request-fields select:focus { border-color: var(--pub-accent); outline: 2px solid var(--pub-accent); outline-offset: 1px; }
.pub-request-wide { grid-column: 1 / -1; }
.pub-address-fields { margin-top: 16px; }
.pub-identity-fields,
.pub-address-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.pub-address-details { display: contents; }
.pub-address-details[hidden] { display: none; }
.pub-address-grid > label { align-self: end; }
.pub-address-grid .pub-address-details > label { min-width: 0; }
.pub-field-optional { color: var(--pub-muted); font-weight: 400; font-size: 11px; }
.pub-request-condo-check { display: flex; align-items: flex-start; gap: 10px; margin: 16px 0 0; padding: 12px 14px; border: 1px solid var(--pub-line); border-radius: 10px; background: var(--pub-surface-raised); color: var(--pub-ink); font-size: 13px; font-weight: 650; cursor: pointer; }
body.ui-app .public-site .pub-request-condo-check input { width: 18px; height: 18px; min-height: 0; flex: 0 0 18px; margin: 1px 0 0; padding: 0; accent-color: var(--pub-accent); }
.pub-condo-fields { margin-top: 12px; padding: 14px; border: 1px solid var(--pub-line); border-radius: 10px; background: var(--pub-surface-raised); }
.pub-condo-fields[hidden], [data-condo-payment-hint][hidden] { display: none; }
.pub-location-action { margin-top: 16px; }
.pub-auth { display: flex; justify-content: center; margin: clamp(18px, 5vw, 48px) 0 8px; }
.pub-auth-card { width: 100%; max-width: 460px; padding: clamp(22px, 4vw, 34px); border: 1px solid var(--pub-line); border-radius: 16px; background: var(--pub-surface); box-shadow: 0 12px 32px rgba(25,22,13,.05); }
.pub-auth-card .pub-kicker { margin-bottom: 10px; }
.pub-auth-card h1 { margin: 0 0 8px; color: var(--pub-ink); font-size: clamp(28px, 4vw, 38px); line-height: 1.08; }
.pub-auth-lede { margin: 0 0 22px; color: var(--pub-muted); font-size: 13px; line-height: 1.6; }
.pub-auth-form { display: grid; gap: 18px; }
.pub-auth-fields { grid-template-columns: 1fr; }
.pub-auth-submit { width: 100%; cursor: pointer; }
.pub-auth-switch { margin: 18px 0 0; color: var(--pub-muted); font-size: 13px; text-align: center; }
.pub-auth-switch a { color: var(--pub-ink); font-weight: 700; text-decoration: underline; text-decoration-color: var(--pub-accent); text-underline-offset: 4px; }
.pub-auth-note { margin: 12px 0 0; color: var(--pub-muted); font-size: 11px; line-height: 1.55; text-align: center; }
.pub-auth-options { display: grid; gap: 10px; }
body.ui-app .public-site .pub-auth-option { display: flex; align-items: center; gap: 14px; padding: 16px; border: 1px solid var(--pub-line); border-radius: 12px; background: var(--pub-surface-raised); color: var(--pub-ink); transition: border-color .16s ease, background .16s ease, transform .16s ease; }
body.ui-app .public-site .pub-auth-option:hover { border-color: var(--pub-accent); background: var(--pub-surface); color: var(--pub-ink); transform: translateY(-1px); }
.pub-auth-option-icon { display: grid; width: 40px; height: 40px; flex: 0 0 40px; place-items: center; border-radius: 10px; background: var(--u-accent-soft); color: var(--pub-accent); }
.pub-auth-option-icon .pub-nav-icon { width: 20px; height: 20px; }
.pub-auth-option strong { display: block; font-size: 15px; line-height: 1.25; }
.pub-auth-option small { display: block; margin-top: 3px; color: var(--pub-muted); font-size: 12px; line-height: 1.45; }
.account-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(320px, .95fr); gap: 24px; align-items: start; }
.account-main { min-width: 0; }
.account-tracker { min-width: 0; display: grid; gap: 14px; }
.account-tracker-head h2 { margin: 0 0 4px; }
.account-track-item { padding: 18px; border: 1px solid var(--pub-line); border-radius: 14px; background: var(--pub-surface); }
.account-track-item > section { margin: 14px 0 0; padding: 0; border: 0; border-radius: 0; background: transparent; }
.account-track-item > .pub-request-success { margin: 0; padding: 0; text-align: left; }
.account-track-item .pub-request-success h1 { font-size: 24px; margin-bottom: 6px; }
.account-track-item .pub-actions { margin-top: 12px; }
.account-track-empty { padding: 20px; border: 1px solid var(--pub-line); border-radius: 14px; background: var(--pub-surface); }
.account-track-empty h2 { margin: 0 0 4px; }
.tracking-os-switcher { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 16px; }
body.ui-app .public-site .tracking-os-link { display: inline-flex; flex-direction: column; gap: 2px; padding: 8px 12px; border: 1px solid var(--pub-line); border-radius: 9px; background: var(--pub-surface); color: var(--pub-ink); font-size: 12px; }
body.ui-app .public-site .tracking-os-link span { color: var(--pub-muted); font-size: 11px; }
body.ui-app .public-site .tracking-os-link.active { border-color: var(--pub-accent); background: var(--pub-surface-raised); }
.account-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin: 0 0 22px; }
.account-head h1 { margin: 0 0 5px; font-size: clamp(28px, 4vw, 42px); }
.account-sub { margin: 0; color: var(--pub-muted); font-size: 12px; }
.account-bottom-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; max-width: 480px; margin: 18px 0 0; }
.account-card { max-width: 480px; }
.account-warning { margin: 0 0 16px; padding: 12px 14px; border-left: 3px solid var(--pub-accent); border-radius: 0 8px 8px 0; background: var(--pub-surface-raised); color: var(--pub-ink); font-size: 12px; line-height: 1.55; }
.account-form .pub-request-fields { grid-template-columns: 1fr; }
.account-hint { display: block; margin-top: 5px; color: var(--pub-muted); font-size: 11px; font-weight: 400; }
.account-logout { margin: 12px 0 0; }
body.ui-app .public-site .pub-link-button { min-height: 0; padding: 0; border: 0; border-radius: 0; background: transparent; color: var(--pub-muted); font: inherit; text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
body.ui-app .public-site .pub-link-button:hover { color: var(--pub-ink); background: transparent; transform: none; }

.pub-request-consent-text { margin: 16px 0 0; color: var(--pub-muted); font-size: 12px; line-height: 1.5; }
.payment-hint { margin: 10px 0 0; color: var(--pub-muted); font-size: 12px; line-height: 1.5; }
.pub-request-error { border-left: 4px solid var(--pub-danger); background: rgba(163,60,53,.08); color: var(--pub-danger); padding: 12px 14px; border-radius: 8px; margin: 0 0 16px; font-size: 13px; }
.pub-request .pub-actions { margin-top: 18px; }
.pub-request .pub-button { border: 1px solid var(--pub-accent); cursor: pointer; }
.pub-request .pub-button.secondary { cursor: pointer; }
.pub-service-picks { margin-top: 4px; }
.pub-request .pub-request-suggestions { margin: 30px 0 0; padding: 0; border: 0; background: transparent; }
.pub-request .request-selected { padding: 18px 20px; }
.request-selected-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 10px; }
.request-selected-card { display: block; padding: 10px; border: 1px solid var(--pub-line); border-radius: 10px; background: var(--pub-surface-raised); }
.request-selected-main { display: flex; align-items: center; gap: 12px; }
.request-selected-main img { width: 62px; height: 62px; flex: 0 0 62px; object-fit: cover; border-radius: 8px; }
.request-selected-copy { min-width: 0; flex: 1 1 auto; display: grid; gap: 2px; }
.request-selected-card strong { color: var(--pub-ink); font-size: 14px; line-height: 1.3; }
body.ui-app .public-site .request-selected-card .pub-price { color: var(--pub-muted); font-size: 12px; font-weight: 500; }
body.ui-app .public-site .request-selected-card .request-fee-note { color: var(--pub-muted); font-size: 11px; font-weight: 400; line-height: 1.35; }
.request-selected-total { display: grid; justify-items: end; gap: 2px; flex: 0 0 auto; padding-left: 8px; }
.request-selected-total small { color: var(--pub-muted); font-size: 10px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; }
body.ui-app .public-site .request-selected-total strong { color: var(--u-text); color: color-mix(in srgb, var(--u-text) 80%, var(--u-muted)); font-size: 18px; line-height: 1.15; font-variant-numeric: tabular-nums; white-space: nowrap; }
.request-selected-options { display: grid; gap: 8px; margin-top: 12px; }
.request-selected-options .pub-group { margin: 0; padding: 12px 14px; border: 1px solid var(--pub-line); border-radius: 10px; background: var(--pub-surface); }
.request-selected-options .pub-group legend { margin: 0 0 8px; font-size: 13px; }
body.ui-app .public-site .request-selected-remove { display: inline-flex; align-items: center; justify-content: center; flex: 0 0 28px; align-self: center; width: 28px; height: 28px; min-height: 0; margin: 0 10px 0 0; padding: 0; border: 1px solid transparent; border-radius: 8px; background: transparent; color: var(--pub-muted); opacity: .65; cursor: pointer; transition: opacity .15s ease, color .15s ease, background .15s ease, border-color .15s ease; }
body.ui-app .public-site .request-selected-remove:hover { opacity: 1; border-color: rgba(163, 60, 53, .25); background: rgba(163, 60, 53, .08); color: var(--pub-danger); transform: none; }
body.ui-app .public-site .request-selected-remove:focus-visible { opacity: 1; outline: 2px solid var(--pub-danger); outline-offset: 2px; }
.request-selected-remove svg { width: 13px; height: 13px; flex: 0 0 13px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; }
body.ui-app .public-site .request-description-head { align-items: center; gap: 10px; }
body.ui-app .public-site .pub-request-alter-check { display: inline-flex; align-items: center; margin: 0; padding: 0; cursor: pointer; }
body.ui-app .public-site .pub-request-alter-check input { width: 20px; height: 20px; min-height: 0; margin: 0; padding: 0; accent-color: var(--pub-accent); cursor: pointer; }
.request-addresses .pub-actions { margin-top: 14px; }
body.ui-app .public-site .pub-request textarea[readonly] { opacity: .72; cursor: default; }
.pub-service-pick { position: relative; cursor: pointer; transition: border-color .15s ease, box-shadow .15s ease; }
.pub-service-pick input { position: absolute; opacity: 0; pointer-events: none; }
.pub-service-pick:has(input:checked) { border-color: var(--pub-accent); box-shadow: 0 0 0 1px var(--pub-accent); }
.pub-service-pick:has(input:focus-visible) { outline: 2px solid var(--pub-accent); outline-offset: 2px; }
.pub-pick-action { display: inline-flex; align-items: center; justify-content: center; min-height: 36px; padding: 8px 12px; border: 1px solid var(--pub-line); border-radius: 6px; color: var(--pub-ink); font-size: 12px; font-weight: 700; }
.pub-service-pick:has(input:checked) .pub-pick-action { border-color: var(--pub-accent); background: var(--pub-accent); color: var(--pub-accent-ink); }
.payment-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.payment-option { display: flex; align-items: flex-start; gap: 11px; padding: 14px; border: 1px solid var(--pub-line); border-radius: 11px; background: var(--pub-surface); cursor: pointer; }
.payment-option:has(input:checked) { border-color: var(--pub-accent); background: var(--pub-surface-raised); }
.payment-option.is-disabled { opacity: .55; cursor: not-allowed; }
body.ui-app .public-site .payment-option input { width: 17px; height: 17px; min-height: 0; margin: 2px 0 0; padding: 0; accent-color: var(--pub-accent); }
.payment-option strong { display: block; font-size: 14px; line-height: 1.3; }
.payment-option small { display: block; margin-top: 3px; color: var(--pub-muted); font-size: 11px; line-height: 1.4; }
.pub-request-account-line { margin: 0 0 12px; color: var(--pub-ink); font-size: 13px; }
.request-status-head { text-align: left; padding: 28px; }
.request-meta { display: flex; flex-wrap: wrap; gap: 8px 18px; margin: 4px 0 18px; color: var(--pub-muted); font-size: 13px; }
.request-meta strong { color: var(--pub-ink); font-weight: 650; }
.request-items-list { list-style: none; padding: 0; margin: 14px 0 0; display: grid; gap: 8px; }
.request-items-list li { display: flex; justify-content: space-between; gap: 14px; padding: 10px 12px; border: 1px solid var(--pub-line); border-radius: 8px; background: var(--pub-surface-raised); font-size: 13px; }
.request-items-list li strong { white-space: nowrap; color: var(--pub-ink); }
.info-block { margin: 16px 0 0; }
.info-block > span { display: block; margin-bottom: 4px; color: var(--pub-muted); font-size: 11px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; }
.info-block p { margin: 0; color: var(--pub-ink); font-size: 14px; line-height: 1.6; white-space: pre-line; }
.request-photo-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(120px, 1fr)); gap: 10px; margin-top: 8px; }
.request-photo-grid img { display: block; width: 100%; aspect-ratio: 1 / 1; object-fit: cover; border-radius: 8px; border: 1px solid var(--pub-line); background: var(--pub-surface-raised); }
@media (max-width: 620px) { .payment-options { grid-template-columns: 1fr; } }
.pub-request-success { text-align: center; padding: 44px 24px; border: 1px solid var(--pub-line); border-radius: 16px; background: var(--pub-surface); }
.pub-request-success .pub-request-os { display: inline-block; margin: 12px 0 20px; padding: 10px 16px; border: 1px solid var(--pub-line); border-radius: 10px; font: 700 20px/1.2 var(--u-mono, monospace); letter-spacing: .06em; }
@media (max-width: 760px) {
  .account-layout { grid-template-columns: minmax(0, 1fr); }
  .account-tracker { order: -1; }
}
@media (max-width: 700px) {
  .pub-request section { padding: 17px; border-radius: 13px; }
  .pub-request-items { grid-template-columns: 1fr; }
  .pub-request-fields { grid-template-columns: 1fr; }
  .pub-identity-fields,
  .pub-address-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
"""


def _checked_items(data: dict) -> set[int]:
    raw = data.get('item[]') or []
    if isinstance(raw, str):
        raw = [raw]
    result = set()
    for value in raw:
        try:
            result.add(int(value))
        except (TypeError, ValueError):
            continue
    return result


def _request_address_fields(values: dict, *, unlocked: bool) -> str:
    def val(key):
        return _e(values.get(key, ''))
    def checked(key):
        return ' checked' if str(values.get(key) or '').lower() in ('1', 'on', 'true', 'sim') else ''
    disabled = '' if unlocked else ' disabled'
    hidden = '' if unlocked else ' hidden'
    return (
        '<div class="pub-request-fields pub-address-grid">'
        f'<label>CEP<input name="cep" inputmode="numeric" maxlength="9" autocomplete="postal-code" data-cep-input required value="{val("cep")}"></label>'
        f'<div class="pub-address-details" data-address-fields{hidden}>'
        f'<label>Endereço<input name="endereco" maxlength="220" autocomplete="street-address" data-cep-street required{disabled} value="{val("endereco")}"></label>'
        f'<label>Número<input name="numero" maxlength="30" required{disabled} value="{val("numero")}"></label>'
        f'<label>Complemento <span class="pub-field-optional">(opcional)</span><input name="complemento" maxlength="100"{disabled} value="{val("complemento")}"></label>'
        f'<label>Bairro<input name="bairro" maxlength="100" data-cep-neighborhood required{disabled} value="{val("bairro")}"></label>'
        f'<label>Cidade<input name="cidade" maxlength="100" autocomplete="address-level2" data-cep-city required{disabled} value="{val("cidade")}"></label>'
        '</div></div>'
        '<label class="pub-request-condo-check">'
        f'<input type="checkbox" name="is_condominium" value="1" data-condo-toggle{checked("is_condominium")}>'
        '<span>Este endereço é um condomínio ou empresa</span></label>'
    )


def _request_option_inputs(service: dict[str, Any], data: dict,
                           *, disabled: bool = False) -> str:
    sid = int(service['id'])
    disabled_attr = ' disabled' if disabled else ''
    blocks = []
    for group in service.get('groups') or []:
        gid = int(group['id'])
        name = f'option_{sid}_{gid}'
        raw = data.get(name, []) if data else []
        if isinstance(raw, str):
            raw = [raw]
        raw = [str(value) for value in raw if str(value).strip()]
        kind = str(group['type'])
        required_attr = ' required' if group['required'] else ''
        force_quote = '1' if group.get('force_quote') else '0'
        if kind in ('unica', 'multipla'):
            options_html = []
            option_ids = [str(int(option['id'])) for option in group['options']]
            selected_ids = [value for value in raw if value in option_ids]
            if kind == 'unica':
                if not selected_ids and group['required'] and option_ids:
                    selected_ids = [option_ids[0]]
                if not group['required']:
                    options_html.append(
                        f'<option value=""{" selected" if not selected_ids else ""}>'
                        'Selecione (opcional)</option>')
            for option in group['options']:
                oid = str(int(option['id']))
                suffix = ''
                if option['additional_cents']:
                    suffix = f' — + {_money(int(option["additional_cents"]))}'
                elif option['requires_quote']:
                    suffix = ' — Sob orçamento'
                options_html.append(
                    f'<option value="{oid}" '
                    f'data-additional-cents="{int(option["additional_cents"])}" '
                    f'data-requires-quote="{1 if option["requires_quote"] else 0}" '
                    f'data-option-image="{_e(option.get("image_url") or "")}"'
                    f'{" selected" if oid in selected_ids else ""}>'
                    f'{_e(option["label"])}{_e(suffix)}</option>')
            multiple_attr = ''
            if kind == 'multipla':
                size = max(2, min(len(group['options']), 4))
                multiple_attr = f' multiple size="{size}"'
            select_required = '' if kind == 'multipla' else required_attr
            blocks.append(
                f'<label>{_e(group["label"])}'
                f'<select name="{name}" data-request-option '
                f'data-force-quote="{force_quote}"{select_required}{multiple_attr}{disabled_attr}>'
                + ''.join(options_html) + '</select></label>')
        elif kind == 'texto':
            value = raw[0] if raw else ''
            maximum = max(1, min(int(group['max_characters'] or 120), 500))
            blocks.append(
                f'<label>{_e(group["label"])}'
                f'<input type="text" name="{name}" data-request-option '
                f'data-force-quote="{force_quote}" maxlength="{maximum}" '
                f'value="{_e(value)}" autocomplete="off"'
                f'{required_attr}{disabled_attr}></label>')
        else:
            value = raw[0] if raw else ''
            min_value = group['min_integer']
            max_value = group['max_integer']
            min_attr = f' min="{int(min_value)}"' if min_value is not None else ''
            max_attr = f' max="{int(max_value)}"' if max_value is not None else ''
            blocks.append(
                f'<label>{_e(group["label"])}'
                f'<input type="number" step="1"{min_attr}{max_attr} name="{name}" '
                f'data-request-option data-force-quote="{force_quote}" '
                f'value="{_e(value)}"{required_attr}{disabled_attr}></label>')
    return ('<div class="pub-request-fields request-option-selects">'
            + ''.join(blocks) + '</div>' if blocks else '')


def _request_service_card(service: dict[str, Any], index: int, checked: bool) -> str:
    label = _money(service['price_cents']) if service['mode'] == 'fixo' else 'Sob orçamento'
    image = service.get('image_url') or _category_image_url(
        service.get('category') or '', service.get('name') or '')
    mark = ' checked' if checked else ''
    return (
        '<label class="pub-card pub-service-pick">'
        f'<input type="checkbox" form="request-form" name="item[]" value="{int(service["id"])}" '
        f'data-pick-id="{int(service["id"])}" data-pick-name="{_e(service["name"])}" '
        f'data-pick-category="{_e(service["category"] or "")}" '
        f'data-pick-hint="{_e(service.get("description") or "")}"{mark}>'
        f'<img class="pub-card-image" src="{_e(image)}" alt="" loading="lazy" decoding="async">'
        '<div class="pub-card-body">'
        '<div class="pub-card-top">'
        f'<span class="pub-category">{_e(service["category"] or "Serviço")}</span>'
        f'<span class="pub-card-number">{index + 1:02d}</span></div>'
        f'<h3>{_e(service["name"])}</h3>'
        '<div class="pub-card-foot"><div>'
        f'<span class="pub-price">{_e(label)}</span></div>'
        '<span class="pub-pick-action">Adicionar</span></div></div></label>'
    )


def _request_selected_card(service: dict[str, Any], hidden: bool,
                           data: dict | None = None, *,
                           visit_fee_cents: int = 0,
                           visit_fee_included: bool = False) -> str:
    fixed = service['mode'] == 'fixo' and service['price_cents'] is not None
    base_cents = int(service['price_cents'] or 0) if fixed else None
    label = _money(base_cents) if fixed else 'Sob orçamento'
    effective_fee = 0 if visit_fee_included else int(visit_fee_cents or 0)
    total_label = (_money(base_cents + effective_fee)
                   if fixed else 'Sob orçamento')
    fee_note = ''
    if visit_fee_included:
        fee_note = '<span class="request-fee-note">Visita técnica inclusa no valor</span>'
    elif effective_fee:
        fee_note = ('<span class="request-fee-note">+ '
                    + _e(_money(effective_fee))
                    + ' taxa mínima de visita</span>')
    image = service.get('image_url') or _category_image_url(
        service.get('category') or '', service.get('name') or '')
    hidden_attr = ' hidden' if hidden else ''
    options = _request_option_inputs(service, data or {}, disabled=hidden)
    return (
        f'<article class="request-selected-card" data-selected-id="{int(service["id"])}" '
        f'data-request-mode="{_e(service["mode"])}" '
        f'data-request-base-cents="{base_cents if base_cents is not None else ""}" '
        f'data-request-visit-fee="{effective_fee}"'
        f'{hidden_attr}>'
        '<div class="request-selected-main">'
        f'<img src="{_e(image)}" data-default-src="{_e(image)}" alt="" loading="lazy" decoding="async">'
        '<div class="request-selected-copy"><span class="pub-category">'
        + _e(service['category'] or 'Serviço') + '</span>'
        f'<strong>{_e(service["name"])}</strong>'
        f'<span class="pub-price" data-request-price>{_e(label)}</span>'
        + fee_note + '</div>'
        '<div class="request-selected-total"><small>Total</small>'
        f'<strong data-request-total>{_e(total_label)}</strong></div>'
        f'<button class="request-selected-remove" type="button" '
        f'data-remove-selected="{int(service["id"])}" '
        f'aria-label="Remover {_e(service["name"])}" title="Remover">'
        '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
        '<path d="M6 6l12 12M18 6 6 18"/></svg></button></div>'
        + options + '</article>'
    )


def _saved_addresses(banco: str, client_id: int) -> list[dict[str, Any]]:
    return service_locations.list_for_client(banco, client_id)


def _request_actor(banco: str, session, semi: dict | None) -> dict | None:
    """Resolve the requesting customer for both semi cookies and full sessions."""
    if session is not None and not _is_provider_session(session):
        client_id = _session_client_id(banco, session)
        if not client_id:
            return None
        identity = getattr(session, 'identity', None)
        display_name = str(getattr(identity, 'display_name', '') or '')
        phone = ''
        user_id = getattr(identity, 'id', None)
        try:
            with ext.db(banco) as connection:
                row = None
                if user_id is not None:
                    row = connection.execute(
                        'SELECT nome,telefone FROM v9_usuarios WHERE id=?', (int(user_id),)).fetchone()
                if row is None:
                    row = connection.execute(
                        'SELECT nome,telefone FROM clientes WHERE id=?', (int(client_id),)).fetchone()
                if row is not None:
                    display_name = display_name or str(row['nome'] or '')
                    phone = re.sub(r'\D', '', str(row['telefone'] or ''))
        except Exception:
            phone = ''
        return {
            'source': 'client', 'client_id': int(client_id),
            'display_name': display_name, 'phone_normalized': phone or '',
            'user_id': int(user_id) if user_id is not None else None,
        }
    if semi is not None:
        return {
            'source': 'semi', 'client_id': int(semi['client_id']),
            'display_name': str(semi.get('display_name') or ''),
            'phone_normalized': str(semi.get('phone_normalized') or ''),
            'user_id': None, 'public_account_id': int(semi['id']),
        }
    return None


def _saved_address_html(address: dict[str, str]) -> tuple[str, str]:
    line1 = ', '.join(x for x in (address.get('street', ''), address.get('number', '')) if x)
    details = []
    complement = address.get('complement', '').strip()
    if complement:
        details.append(complement)
    neighborhood = address.get('neighborhood', '').strip()
    if neighborhood:
        details.append(neighborhood)
    city = address.get('city', '').strip()
    state = address.get('state', '').strip()
    if city:
        details.append(city + (f'/{state}' if state else ''))
    cep = address.get('postal_code', '').strip()
    if cep:
        details.append('CEP ' + cep)
    return line1, ' · '.join(details)


def _request_page(services: list[dict[str, Any]], *, authenticated: bool = False,
                  error: str = '', data: dict | None = None,
                  semi: dict | None = None, actor: dict | None = None,
                  saved_addresses: list[dict[str, Any]] | None = None,
                  provider_session: bool = False) -> str:
    data = data or {}
    saved_addresses = saved_addresses or []
    defaults = _address_defaults(actor or semi)
    for key in defaults:
        if data.get(key) not in (None, ''):
            defaults[key] = data.get(key)
    selected_address = 0
    if saved_addresses:
        try:
            selected_address = int(data.get('saved_address', 0))
        except (TypeError, ValueError):
            selected_address = 0
        if not 0 <= selected_address < len(saved_addresses):
            selected_address = 0
        chosen = saved_addresses[selected_address]
        address_values = {
            'cep': chosen['postal_code'], 'endereco': chosen['street'],
            'numero': chosen['number'], 'complemento': chosen['complement'],
            'bairro': chosen['neighborhood'], 'cidade': chosen['city'],
            'uf': chosen['state'],
        }
        if error and not any(data.get(key) for key in ('endereco', 'numero', 'bairro', 'cidade')):
            for key, value in address_values.items():
                if not defaults.get(key):
                    defaults[key] = value
        elif not error:
            defaults.update({key: value for key, value in address_values.items()
                             if data.get(key) in (None, '')})
        for key, value in address_values.items():
            if data.get(key) not in (None, ''):
                defaults[key] = data.get(key)
        if not error:
            for key, column in (('is_condominium', 'is_condominium'),
                                ('condo_type', 'location_type'),
                                ('condo_name', 'condominium_name'), ('condo_cnpj', 'cnpj'),
                                ('condo_email', 'billing_email'),
                                ('condo_contact_name', 'contact_name'),
                                ('condo_contact_phone', 'contact_phone')):
                if data.get(key) in (None, '') and chosen.get(column) not in (None, ''):
                    defaults[key] = chosen.get(column)
    visit_fee_cents = composicao.taxa_minima_visita()
    checked = _checked_items(data)
    selected_services = [s for s in services if int(s['id']) in checked]
    alter_checked = str(data.get('alterar_texto') or '').lower() in ('1', 'on', 'true')
    selected_names = ', '.join(str(s['name']) for s in selected_services)
    description = str(data.get('descricao') or '')
    if not description and selected_services:
        description = selected_names
    locked = bool(selected_services) and not alter_checked
    selected_urgency = str(data.get('urgencia') or 'Normal')
    selected_payment = str(data.get('payment_method') or '')
    request_key = str(data.get('request_key') or secrets.token_urlsafe(32))
    cards = ''.join(
        _request_service_card(service, index, int(service['id']) in checked)
        for index, service in enumerate(services)
    )
    if not cards:
        cards = ('<div class="pub-empty-state"><h3>Nenhum serviço publicado</h3>'
                 '<p>Descreva o que você precisa no campo acima.</p></div>')
    selected_cards = ''.join(
        _request_selected_card(service, int(service['id']) not in checked, data,
                               visit_fee_cents=visit_fee_cents,
                               visit_fee_included=bool(service.get('visit_fee_included')))
        for service in services
    )
    urgency_options = ''.join(
        f'<option value="{value}"{" selected" if selected_urgency == value else ""}>{value}</option>'
        for value in ('Baixa', 'Normal', 'Alta')
    )
    urgency_html = ('<div class="pub-request-fields urgency-field" data-urgency-field '
                    'style="margin-top:14px"><label>Urgência'
                    f'<select name="urgencia">{urgency_options}</select></label></div>')
    payment_options = ''.join(
        f'<option value="{_e(value)}"{" selected" if selected_payment == value else ""}>{_e(value)}</option>'
        for value in ('Proprietário ou imobiliária', 'PIX', 'Cartão de crédito',
                      'Transferência', 'Boleto')
    )
    error_html = f'<p class="pub-request-error" role="alert">{_e(error)}</p>' if error else ''
    provider_confirmed = (provider_session
                          and str(data.get('provider_confirmed') or '') == '1')
    provider_banner = ''
    provider_fields = ''
    if provider_confirmed:
        provider_banner = (
            '<p class="pub-request-banner">Você está abrindo este chamado como cliente '
            'da AUTOSEG. Para abrir uma OS de um cliente, use o painel do prestador em '
            '<strong>Ordens de serviço → Nova OS</strong>.</p>')
        provider_fields = '<input type="hidden" name="provider_confirmed" value="1">'
    saved_address_section = ''
    if saved_addresses:
        address_options = []
        for index, address in enumerate(saved_addresses):
            line1, line2 = _saved_address_html(address)
            label = line1 + (' — ' + line2 if line2 else '')
            selected_attr = ' selected' if index == selected_address else ''
            address_options.append(
                f'<option value="{index}"{selected_attr} data-saved-address'
                f' data-saved-id="{int(address.get("id") or address.get("location_id") or 0)}"'
                f' data-saved-label="{_e(address.get("label") or "")}"'
                f' data-saved-cep="{_e(address["postal_code"])}"'
                f' data-saved-street="{_e(address["street"])}"'
                f' data-saved-number="{_e(address["number"])}"'
                f' data-saved-complement="{_e(address["complement"])}"'
                f' data-saved-neighborhood="{_e(address["neighborhood"])}"'
                f' data-saved-city="{_e(address["city"])}"'
                f' data-saved-state="{_e(address["state"])}"'
                f' data-saved-is-condominium="{"1" if address.get("is_condominium") else "0"}"'
                f' data-saved-condo-type="{_e(address.get("location_type") or "Condomínio")}"'
                f' data-saved-condo-name="{_e(address.get("condominium_name") or "")}"'
                f' data-saved-condo-cnpj="{_e(address.get("cnpj") or "")}"'
                f' data-saved-condo-email="{_e(address.get("billing_email") or "")}"'
                f' data-saved-condo-contact-name="{_e(address.get("contact_name") or "")}"'
                f' data-saved-condo-contact-phone="{_e(address.get("contact_phone") or "")}">'
                f'{_e(label)}</option>')
        saved_address_section = (
            '<section class="request-addresses"><h2>Endereço</h2>'
            '<div class="pub-request-fields"><label>Selecione o endereço'
            '<select name="saved_address" data-saved-address-select>'
            + ''.join(address_options) + '</select></label></div>'
            '<div class="pub-actions">'
            '<button class="pub-button secondary" type="button" data-request-next '
            'data-request-new-address>Cadastrar endereço</button>'
            '</div></section>'
        )
    unlocked = len(_digitos(defaults.get('cep'))) == 8
    heading = 'Solicitar serviço' if selected_services else 'Olhe, o que você precisa?'
    lede = ('Confira o serviço selecionado e complete os dados do chamado.'
            if selected_services else
            'Descreva o serviço, informe a urgência e escolha os serviços sugeridos abaixo.')
    if actor is not None:
        identity = (
            '<p class="pub-request-account-line">Chamado para <strong>'
            + _e(actor.get('display_name') or '') + '</strong>'
            + (' · ' + _e(_format_phone(actor.get('phone_normalized') or ''))
               if actor.get('phone_normalized') else '')
            + '</p>'
        )
        account_note = ''
    else:
        identity = (
            '<div class="pub-request-fields pub-identity-fields">'
            f'<label>Nome completo<input name="nome" maxlength="120" autocomplete="name" value="{_e(defaults["nome"])}" required></label>'
            f'<label>Telefone com DDD<input name="telefone" inputmode="tel" maxlength="20" autocomplete="tel" value="{_e(defaults["telefone"])}" required></label>'
            '</div>'
        )
        account_note = ('<p class="pub-request-consent-text">Ao enviar, criamos uma conta '
                        'simplificada com seu nome e telefone para você acompanhar este chamado.</p>')
    step = 2 if error else 1
    content = (
        _REQUEST_CSS + '<div class="pub-request request-flow">'
        '<div class="pub-page-heading"><div class="pub-page-heading-copy">'
        '<p class="pub-kicker">Solicitação de serviço</p>'
        f'<h1 data-request-title>{heading}</h1>'
        f'<p data-request-lede>{lede}</p></div></div>'
        + error_html
        + provider_banner
        + '<form method="post" action="/pedido/novo" id="request-form" data-public-request-form>'
        f'<input type="hidden" name="request_key" value="{_e(request_key)}">'
        + provider_fields +
        f'<div data-request-step="1"{" hidden" if step == 2 else ""}>'
        '<section class="request-selected" data-selected-list'
        + ('' if selected_services else ' hidden')
        + '><h2>Serviço selecionado</h2>'
        '<p class="pub-request-help">Este serviço será incluído no chamado. '
        'Marque outro abaixo se precisar.</p>'
        f'<div class="request-selected-grid">{selected_cards}</div>'
        '<div data-urgency-slot="selected">'
        + (urgency_html if selected_services else '')
        + '</div></section>'
        '<section><h2 class="request-description-head">'
        '<span data-description-title>'
        + ('Texto livre' if locked else 'Descreva o que você precisa') + '</span>'
        '<label class="pub-request-alter-check" data-alter-wrap'
        + ('' if selected_services else ' hidden') + '>'
        '<input type="checkbox" name="alterar_texto" value="1" data-alter-text '
        'aria-label="Alterar texto"'
        + (' checked' if alter_checked else '') + '></label></h2>'
        '<p class="pub-request-help" data-description-help'
        + (' hidden' if locked else '') + '>Ao escrever, procure abaixo por serviços existentes.</p>'
        f'<textarea name="descricao" maxlength="2000" required '
        + ('hidden readonly ' if locked else '')
        + f'placeholder="Ex.: meu portão não abre, faz barulho e o controle não responde.">{_e(description)}</textarea>'
        + '<div data-urgency-slot="description">'
        + ('' if selected_services else urgency_html)
        + '</div></section>'
        '<section><h2>Pagamento</h2>'
        '<div class="pub-request-fields"><label>Forma de pagamento'
        '<select name="payment_method" data-payment-method required><option value="">Selecione</option>'
        + payment_options + '</select></label></div>'
        '<p class="payment-hint" data-payment-hint>Você não precisa pagar agora. '
        'Pode pagar no final do serviço. O QR code ou boleto será gerado conforme a forma escolhida.</p>'
        '</section>'
        + saved_address_section
        + '<div class="pub-actions"><button class="pub-button" type="button" data-request-next>'
        + ('Abrir chamado' if saved_addresses else 'Cadastrar endereço') + '</button>'
        '<a class="pub-button secondary" href="/servicos">Voltar ao catálogo</a></div>'
        '<section class="pub-request-suggestions"><h2>Serviços sugeridos</h2>'
        '<p class="pub-request-help">Opcional. Selecione abaixo para incluir um ou mais serviços no chamado.</p>'
        f'<div class="pub-grid pub-service-picks" data-suggestion-list>{cards}</div>'
        '<p class="pub-request-help" data-suggestion-empty hidden>Nenhum serviço encontrado para o texto. '
        'Você pode enviar o chamado mesmo assim.</p></section>'
        '</div>'
        f'<div data-request-step="2"{" hidden" if step == 1 else ""}>'
        '<section><h2>Seus dados</h2>'
        '<p class="pub-request-help">Nome, telefone e endereço do atendimento.</p>'
        + identity
        + _request_address_fields(defaults, unlocked=unlocked)
        + account_note
        + '<p class="pub-request-help" data-location-status role="status" aria-live="polite"></p>'
        + '<div class="pub-actions pub-location-action">'
        '<button class="pub-button secondary" type="button" data-use-location>Usar minha localização</button>'
        '</div>'
        + '<div class="pub-actions">'
        '<button class="pub-button secondary" type="button" data-request-back>Voltar</button>'
        '<button class="pub-button" type="submit">Enviar chamado</button>'
        '</div></section></div>'
        '</form></div>'
    )
    return _frame(content, 'home', authenticated, semi,
                  provider_session=provider_session)


def _whatsapp_tracking_url(numero_os: str) -> str:
    message = f'Olá, quero acompanhar a minha OS, número da OS {numero_os}'
    return _whatsapp_url(message)


def _public_os_details(banco: str, numero_os: str) -> dict | None:
    from officina.core import fluxo_os
    with ext.db(banco) as c:
        os_row = c.execute(
            """SELECT os.id, os.numero_os, os.status, os.descricao, os.urgencia,
                      os.data_abertura, os.data_conclusao, os.tecnico,
                      os.observacoes, os.texto_adicional, os.valor_total,
                      os.forma_pagamento, l.request_id, l.client_id
                 FROM ordens_servico os
                 JOIN public_service_request_links l ON l.os_id=os.id
                WHERE os.numero_os=? LIMIT 1""", (numero_os,)).fetchone()
        if os_row is None:
            return None
        os_id = int(os_row['id'])
        request = c.execute(
            'SELECT * FROM public_service_requests WHERE id=?',
            (int(os_row['request_id']),)).fetchone()
        items = c.execute(
            """SELECT name_snapshot, quantity, unit_snapshot, price_mode_snapshot,
                      total_cents, options_snapshot_json FROM public_service_request_items
                WHERE request_id=? ORDER BY id""",
            (int(os_row['request_id']),)).fetchall() if request else []
        payment = c.execute(
            'SELECT method FROM public_service_request_payments WHERE request_id=?',
            (int(os_row['request_id']),)).fetchone() if request else None
        solicitacao = c.execute(
            'SELECT descricao_original FROM os_solicitacoes WHERE os_id=?',
            (os_id,)).fetchone()
        atendimento = c.execute(
            'SELECT rascunho FROM os_atendimentos WHERE os_id=?',
            (os_id,)).fetchone()
        encerramento = c.execute(
            'SELECT situacao, motivo, relatorio, encerrado_em FROM os_encerramentos WHERE os_id=?',
            (os_id,)).fetchone()
        photos = c.execute(
            'SELECT id, nome_original FROM os_anexos WHERE os_id=? ORDER BY ordem, id',
            (os_id,)).fetchall()
    pdf = fluxo_os.ultimo_documento(banco, os_id)
    if pdf is not None and str(os_row['status'] or '') not in fluxo_os.PUBLICAVEIS:
        pdf = None
    return {
        'os': dict(os_row), 'request': dict(request) if request else {},
        'items': [dict(item) for item in items],
        'payment': str(payment['method'] or '') if payment else '',
        'solicitacao_original': str(solicitacao['descricao_original'] or '') if solicitacao else '',
        'rascunho': str(atendimento['rascunho'] or '') if atendimento else '',
        'encerramento': dict(encerramento) if encerramento else {},
        'photos': [dict(photo) for photo in photos],
        'pdf': bool(pdf),
    }


def _tracking_detail_sections(numero_os: str, status_text: str, info: dict) -> str:
    os_data = info.get('os') or {}
    request = info.get('request') or {}
    urgency = str(os_data.get('urgencia') or 'Normal')
    opened = str(os_data.get('data_abertura') or '')
    closed = str(os_data.get('data_conclusao') or '')
    description = str(request.get('notes') or os_data.get('descricao') or '')
    payment = info.get('payment') or ''
    items = info.get('items') or []
    item_rows = []
    for item in items:
        qty = int(item.get('quantity') or 1)
        unit = str(item.get('unit_snapshot') or 'un')
        name = str(item.get('name_snapshot') or '')
        if item.get('price_mode_snapshot') == 'fixo' and item.get('total_cents') is not None:
            price = _money(int(item['total_cents']))
        else:
            price = 'Sob orçamento'
        option_lines = []
        try:
            snapshot = json.loads(item.get('options_snapshot_json') or '[]')
        except (TypeError, ValueError):
            snapshot = []
        for entry in snapshot if isinstance(snapshot, list) else []:
            if not isinstance(entry, dict):
                continue
            values = []
            for value in entry.get('values') or []:
                if isinstance(value, dict):
                    label = str(value.get('label') or '').strip()
                else:
                    label = str(value or '').strip()
                if label:
                    values.append(label)
            group_label = str(entry.get('group_label') or '').strip()
            if values:
                option_lines.append(f'{group_label}: {", ".join(values)}'
                                    if group_label else ', '.join(values))
        options_html = ('<small class="muted" style="display:block">'
                        + ' · '.join(_e(line) for line in option_lines) + '</small>'
                        if option_lines else '')
        item_rows.append(
            f'<li><span>{qty} {_e(unit)} · {_e(name)}{options_html}</span>'
            f'<strong>{_e(price)}</strong></li>')
    request_items = (f'<ul class="request-items-list">{"".join(item_rows)}</ul>'
                     if item_rows else '')
    address_parts = []
    if request:
        street = ' '.join(x for x in (str(request.get('street') or '').strip(),
                                      str(request.get('number') or '').strip()) if x)
        if street:
            address_parts.append(street)
        extra = str(request.get('complement') or '').strip()
        if extra:
            address_parts.append(extra)
        district = str(request.get('neighborhood') or '').strip()
        if district:
            address_parts.append(district)
        city = str(request.get('city') or '').strip()
        state = str(request.get('state') or '').strip()
        if city:
            address_parts.append(city + (f'/{state}' if state else ''))
        cep = str(request.get('postal_code') or '').strip()
        if cep:
            address_parts.append('CEP ' + cep)
    address_text = ' · '.join(address_parts)
    meta = [f'<span>Urgência: <strong>{_e(urgency)}</strong></span>']
    if opened:
        meta.append(f'<span>Aberta em: <strong>{_e(opened[:16])}</strong></span>')
    if closed:
        meta.append(f'<span>Encerrada em: <strong>{_e(closed[:16])}</strong></span>')
    if payment:
        meta.append(f'<span>Pagamento: <strong>{_e(payment)}</strong></span>')
    followup = []
    original = info.get('solicitacao_original') or ''
    if original and original != description:
        followup.append(
            '<div class="info-block"><span>Solicitação original</span>'
            f'<p>{_e(original)}</p></div>')
    report = str((info.get('encerramento') or {}).get('relatorio') or '')
    draft = info.get('rascunho') or ''
    report_text = report or draft
    if report_text:
        label = 'Relatório técnico' if report else 'Relatório técnico em andamento'
        followup.append(
            f'<div class="info-block"><span>{label}</span>'
            f'<p>{_e(report_text)}</p></div>')
    reason = str((info.get('encerramento') or {}).get('motivo') or '')
    if reason:
        followup.append(
            '<div class="info-block"><span>Motivo</span>'
            f'<p>{_e(reason)}</p></div>')
    photos = info.get('photos') or []
    if photos:
        photo_links = ''.join(
            f'<a href="/acompanhar/foto/{int(photo["id"])}?os={quote(numero_os)}" target="_blank" '
            'rel="noopener noreferrer">'
            f'<img src="/acompanhar/foto/{int(photo["id"])}?os={quote(numero_os)}&thumb=1" '
            f'alt="{_e(photo.get("nome_original") or "Foto do atendimento")}" loading="lazy"></a>'
            for photo in photos)
        followup.append(
            '<div class="info-block"><span>Fotos</span>'
            f'<div class="request-photo-grid">{photo_links}</div></div>')
    if info.get('pdf'):
        followup.append(
            '<div class="info-block"><span>Relatório em PDF</span>'
            f'<a class="pub-button secondary" href="/acompanhar/relatorio?os={quote(numero_os)}" '
            'target="_blank" rel="noopener noreferrer">Abrir relatório PDF</a></div>')
    followup_html = ''
    if status_text != 'Aberta' or followup:
        followup_html = (
            '<section><h2>Atendimento</h2>'
            + (''.join(followup) if followup else
               '<p class="pub-request-help">Ainda não há relatório ou documentos disponíveis.</p>')
            + '</section>'
        )
    return (
        '<section class="pub-request-success request-status-head">'
        '<p class="pub-kicker">Acompanhar chamado</p>'
        f'<h1>{_e(status_text)}</h1>'
        f'<p class="pub-request-os">{_e(numero_os)}</p>'
        f'<div class="request-meta">{"".join(meta)}</div>'
        '<div class="pub-actions">'
        f'<a class="pub-button" href="{_whatsapp_tracking_url(numero_os)}" target="_blank" '
        'rel="noopener noreferrer">' + _whatsapp_icon() + 'Acompanhar no WhatsApp</a>'
        '<a class="pub-button secondary" href="/servicos">Voltar ao catálogo</a>'
        '</div></section>'
        '<section><h2>Solicitação</h2>'
        + (f'<div class="info-block"><span>Descrição</span><p>{_e(description)}</p></div>' if description else '')
        + (f'<div class="info-block"><span>Endereço de atendimento</span><p>{_e(address_text)}</p></div>'
           if address_text else '')
        + request_items
        + '</section>'
        + followup_html
    )


def _status_page(*, numero_os: str = '', status: str = '',
                 authenticated: bool = False, error: str = '',
                 semi: dict | None = None, details: dict | None = None,
                 os_list: list[dict[str, str]] | None = None,
                 provider_session: bool = False) -> str:
    error_html = f'<p class="pub-request-error" role="alert">{_e(error)}</p>' if error else ''
    if numero_os:
        info = details or {}
        os_data = info.get('os') or {}
        status_text = status or str(os_data.get('status') or 'Solicitação recebida')
        switcher = ''
        if os_list and len(os_list) > 1:
            links = ''.join(
                '<a class="tracking-os-link' +
                (' active' if str(row.get('numero_os')) == numero_os else '') +
                f'" href="/acompanhar?os={quote(str(row.get("numero_os") or ""))}">'
                f'<strong>{_e(row.get("numero_os"))}</strong>'
                f'<span>{_e(str(row.get("status") or "").lower())}</span></a>'
                for row in os_list)
            switcher = ('<nav class="tracking-os-switcher" aria-label="Seus chamados">'
                        + links + '</nav>')
        body = switcher + _tracking_detail_sections(numero_os, status_text, info)
    else:
        body = (
            '<section class="pub-request-success" data-public-status-empty>'
            '<p class="pub-kicker">Acompanhar chamado</p>'
            '<h1>Nenhum chamado neste navegador.</h1>'
            '<p class="pub-request-help">Abra um chamado ou use o mesmo navegador em que ele foi criado.</p>'
            + error_html
            + '<a class="pub-button" href="/pedido/novo">Abrir chamado</a> '
            '<a class="pub-button secondary" href="/servicos">Ver serviços</a>'
            '</section>'
        )
    content = (_REQUEST_CSS + '<div class="pub-request" data-public-status-page>'
               + body + '</div>')
    return _frame(content, 'home', authenticated, semi,
                  provider_session=provider_session)


def _receipt_page(numero_os: str, status: str = '',
                  authenticated: bool = False, semi: dict | None = None,
                  provider_session: bool = False,
                  address_reused: bool = False) -> str:
    content = (
        _REQUEST_CSS + '<div class="pub-request" data-public-receipt>'
        '<section class="pub-request-success">'
        '<p class="pub-kicker">Solicitação recebida</p>'
        '<h1>Recebemos seu chamado.</h1>'
        f'<p class="pub-request-os">{_e(numero_os)}</p>'
        + (f'<p class="pub-request-help">Situação: <strong>{_e(status)}</strong></p>' if status else '')
        + ('<p class="pub-request-help">O endereço informado já estava cadastrado; '
           'o chamado foi vinculado ao cadastro existente.</p>' if address_reused else '')
        + '<p class="pub-request-help">A AUTOSEG fará a análise. A abertura não confirma '
        'preço, prazo ou disponibilidade.</p>'
        '<a class="pub-button" href="/acompanhar">Acompanhar chamado</a> '
        '<a class="pub-button secondary" href="/servicos">Voltar ao catálogo</a>'
        '</section></div>'
    )
    return _frame(content, 'home', authenticated, semi,
                  provider_session=provider_session)


def _normalizar_texto(value: Any, limit: int) -> str:
    return ' '.join(str(value or '').split())[:limit]


def _digitos(value: Any) -> str:
    return re.sub(r'\D', '', str(value or ''))


def _request_options_for_service(service: dict[str, Any], data: dict):
    """Validate selected options from DB definitions and compute add-ons."""
    sid = int(service['id'])
    choices = []
    additional_cents = 0
    force_quote = service.get('mode') != 'fixo'
    detail_parts = []
    for group in service.get('groups') or []:
        gid = int(group['id'])
        kind = str(group['type'])
        label = str(group['label'] or '')
        field_name = f'option_{sid}_{gid}'
        raw = data.get(field_name, [])
        if isinstance(raw, str):
            raw = [raw]
        raw = [str(value).strip() for value in (raw if isinstance(raw, list) else [])
               if str(value).strip()]
        if group.get('force_quote'):
            force_quote = True
        if kind in ('unica', 'multipla'):
            options_by_id = {str(int(option['id'])): option
                             for option in group.get('options') or []}
            selected_ids = []
            for value in raw:
                if value in options_by_id and value not in selected_ids:
                    selected_ids.append(value)
            if len(selected_ids) != len(set(raw)):
                raise ValueError(f'Opção inválida em: {label}.')
            if group.get('required') and not selected_ids:
                raise ValueError(f'Selecione uma opção em: {label}.')
            minimum = int(group.get('min_choices') or 0)
            maximum = int(group.get('max_choices') or 0)
            if selected_ids and minimum > 0 and len(selected_ids) < minimum:
                raise ValueError(f'Selecione ao menos {minimum} opção(ões) em: {label}.')
            if selected_ids and maximum > 0 and len(selected_ids) > maximum:
                raise ValueError(f'Selecione no máximo {maximum} opção(ões) em: {label}.')
            if selected_ids:
                values = []
                for oid in selected_ids:
                    option = options_by_id[oid]
                    extra = int(option.get('additional_cents') or 0)
                    additional_cents += extra
                    needs_quote = bool(option.get('requires_quote'))
                    if needs_quote:
                        force_quote = True
                    values.append({
                        'option_id': int(option['id']),
                        'key': str(option.get('key') or ''),
                        'label': str(option.get('label') or ''),
                        'additional_cents': extra,
                        'requires_quote': needs_quote,
                    })
                choices.append({
                    'group_id': gid, 'group_key': str(group.get('key') or ''),
                    'group_label': label, 'type': kind, 'values': values,
                })
                detail_parts.append(label + ': ' + ', '.join(v['label'] for v in values))
        elif kind == 'texto':
            maximum = max(1, min(int(group.get('max_characters') or 120), 500))
            value = ' '.join((raw[0] if raw else '').split())[:maximum]
            if group.get('required') and not value:
                raise ValueError(f'Preencha: {label}.')
            if value:
                choices.append({
                    'group_id': gid, 'group_key': str(group.get('key') or ''),
                    'group_label': label, 'type': kind, 'values': [value],
                })
                detail_parts.append(f'{label}: {value}')
        else:
            value = raw[0] if raw else ''
            if not value and group.get('required'):
                raise ValueError(f'Preencha: {label}.')
            if value:
                try:
                    number = int(value)
                except (TypeError, ValueError):
                    raise ValueError(f'Informe um número válido para: {label}.') from None
                minimum = group.get('min_integer')
                maximum = group.get('max_integer')
                if minimum is not None and number < int(minimum):
                    raise ValueError(f'Valor mínimo de {label}: {int(minimum)}.')
                if maximum is not None and number > int(maximum):
                    raise ValueError(f'Valor máximo de {label}: {int(maximum)}.')
                choices.append({
                    'group_id': gid, 'group_key': str(group.get('key') or ''),
                    'group_label': label, 'type': kind, 'values': [str(number)],
                })
                detail_parts.append(f'{label}: {number}')
    return choices, additional_cents, force_quote, '; '.join(detail_parts)


def _create_request(banco: str, data: dict, customer: dict | None = None) -> dict:
    """Create one public request, provisional client and open OS atomically."""
    descricao = _normalizar_texto(data.get('descricao'), 2000)
    if customer is not None:
        nome = _normalizar_texto(customer.get('display_name'), 120)
        telefone = _digitos(customer.get('phone_normalized'))
    else:
        nome = _normalizar_texto(data.get('nome'), 120)
        telefone = _digitos(data.get('telefone'))
        if len(nome) < 3:
            raise ValueError('Informe seu nome completo.')
        if not 10 <= len(telefone) <= 13:
            raise ValueError('Informe um telefone com DDD.')
    address = public_accounts.validate_address(data)
    if not descricao:
        raise ValueError('Descreva o que você precisa.')
    urgencia = str(data.get('urgencia') or 'Normal')
    if urgencia not in ('Baixa', 'Normal', 'Alta'):
        raise ValueError('Urgência inválida.')
    payment_timing = 'depois'
    payment_method = str(data.get('payment_method') or '').strip()
    if not payment_method:
        raise ValueError('Selecione a forma de pagamento.')
    if payment_method not in ('Proprietário ou imobiliária', 'PIX', 'Cartão de crédito',
                              'Transferência', 'Boleto'):
        raise ValueError('Forma de pagamento inválida.')
    request_key = str(data.get('request_key') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,64}', request_key):
        raise ValueError('A sessão do pedido expirou. Atualize a página e tente novamente.')

    wanted = _checked_items(data)
    catalog = {int(item['id']): item for item in public_services(banco)}
    items = []
    subtotal = 0
    has_quote = False
    for service_id in sorted(wanted):
        service = catalog.get(service_id)
        if service is None:
            raise ValueError('Um dos serviços selecionados não está mais disponível.')
        choices, additional_cents, force_quote, option_details = (
            _request_options_for_service(service, data))
        mode = service['mode']
        if mode == 'fixo' and not force_quote:
            base_cents = int(service['price_cents'] or 0)
            if base_cents <= 0:
                raise ValueError('Um dos serviços selecionados precisa de orçamento.')
            unit_cents = base_cents + int(additional_cents)
            total_cents = unit_cents
            subtotal += total_cents
            price_mode = 'fixo'
        else:
            unit_cents = None
            total_cents = None
            price_mode = 'orcamento'
            has_quote = True
        items.append({
            'service_id': service_id,
            'name_snapshot': service['name'],
            'description_snapshot': service['category'],
            'unit_snapshot': service['unit'],
            'quantity': 1,
            'price_mode_snapshot': price_mode,
            'unit_price_cents': unit_cents,
            'total_cents': total_cents,
            'options_snapshot_json': json.dumps(choices, ensure_ascii=False),
            'details': option_details,
        })

    normalized = {
        'descricao': descricao,
        'items': sorted(wanted),
        'urgencia': urgencia,
        'nome': nome,
        'telefone': telefone,
        'address': address,
    }
    payload_hash = hashlib.sha256(
        json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    key_hash = hashlib.sha256(request_key.encode('utf-8')).hexdigest()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    due = (datetime.now() + timedelta(days=90)).strftime('%Y-%m-%d %H:%M:%S')
    with ext.db(banco) as connection:
        connection.execute('BEGIN IMMEDIATE')
        existing = connection.execute(
            """SELECT r.id, os.numero_os, os.status
                 FROM public_service_requests r
                 LEFT JOIN public_service_request_links l ON l.request_id=r.id
                 LEFT JOIN ordens_servico os ON os.id=l.os_id
                WHERE r.idempotency_sha256=?""",
            (key_hash,),
        ).fetchone()
        if existing:
            return {'numero_os': str(existing['numero_os'] or ''),
                    'status': existing['status'], 'duplicate': True,
                    'address_reused': False}
        from officina.core.banco import proximo_numero_os
        if customer is not None:
            requester_id = int(customer['client_id'])
        else:
            client_row = None
            for candidate in connection.execute(
                    'SELECT id,nome,telefone,dados_incompletos FROM clientes ORDER BY id'):
                if (_digitos(candidate['telefone']) == telefone
                        and candidate['dados_incompletos']):
                    client_row = candidate
                    break
            if client_row is None:
                client_cursor = connection.execute(
                    """INSERT INTO clientes
                       (tipo_pessoa,documento,nome,telefone,endereco,numero,complemento,
                        bairro,cep,cidade,uf,status,criado_em,dados_incompletos,
                        versao,atualizado_em)
                       VALUES('Física',NULL,?,?,'','','','','','','','Ativo',?,1,1,?)""",
                    (nome, telefone, now, now),
                )
                requester_id = int(client_cursor.lastrowid)
            else:
                requester_id = int(client_row['id'])
        saved_locations = service_locations.list_for_client(
            banco, requester_id, connection=connection)
        selected_location = None
        try:
            selected_index = int(data.get('saved_address', -1))
        except (TypeError, ValueError):
            selected_index = -1
        if 0 <= selected_index < len(saved_locations):
            candidate = saved_locations[selected_index]
            candidate_address = {
                'street': candidate['street'], 'number': candidate['number'],
                'complement': candidate['complement'],
                'neighborhood': candidate['neighborhood'], 'city': candidate['city'],
                'state': candidate['state'], 'postal_code': candidate['postal_code'],
            }
            if candidate_address == address:
                selected_location = candidate
        if selected_location is not None:
            location = dict(selected_location)
            address_reused = False
        else:
            location = service_locations.resolve_or_create(
                connection=connection, client_id=requester_id, data=data,
                user_id=(customer or {}).get('user_id'))
            address_reused = bool(location.get('matched'))
        location_address = {
            'street': location['street'], 'number': location['number'],
            'complement': location['complement'],
            'neighborhood': location['neighborhood'], 'city': location['city'],
            'state': location['state'], 'postal_code': location['postal_code'],
        }
        service_customer_id = int(location['customer_id'])
        if service_customer_id == requester_id:
            connection.execute(
                """UPDATE clientes SET nome=?,endereco=?,numero=?,complemento=?,
                   bairro=?,cep=?,cidade=?,uf=?,atualizado_em=?,
                   versao=COALESCE(versao,1)+1 WHERE id=?""",
                (nome, location_address['street'], location_address['number'],
                 location_address['complement'], location_address['neighborhood'],
                 location_address['postal_code'], location_address['city'],
                 location_address['state'], now, requester_id),
            )
        if customer is not None and customer.get('public_account_id'):
            connection.execute(
                """UPDATE public_accounts SET street=?,number=?,complement=?,neighborhood=?,
                   city=?,state=?,postal_code=?,updated_at=? WHERE id=?""",
                (location_address['street'], location_address['number'],
                 location_address['complement'], location_address['neighborhood'],
                 location_address['city'], location_address['state'],
                 location_address['postal_code'], now, int(customer['public_account_id'])),
            )
        numero_os = proximo_numero_os(connection.cursor())
        cursor = connection.execute(
            """INSERT INTO public_service_requests
               (idempotency_sha256,payload_sha256,status,contact_name,contact_phone,
                street,number,complement,neighborhood,city,state,postal_code,notes,
                known_subtotal_cents,has_quote_item,consented_at,privacy_notice_version,
                pii_deletion_due_at,created_at,updated_at)
               VALUES(?,?,'Pendente',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (key_hash, payload_hash, nome, telefone,
             location_address['street'], location_address['number'],
             location_address['complement'], location_address['neighborhood'],
             location_address['city'], location_address['state'],
             location_address['postal_code'], descricao, subtotal,
             1 if has_quote else 0, now, '2026-12-11', due, now, now),
        )
        request_id = int(cursor.lastrowid)
        connection.execute(
            """INSERT INTO public_service_request_payments
               (request_id,timing,method,created_at) VALUES(?,?,?,?)""",
            (request_id, payment_timing, payment_method, now),
        )
        os_cursor = connection.execute(
            """INSERT INTO ordens_servico
               (numero_os,cliente_id,data_abertura,tecnico,descricao,
                valor_mao_obra,valor_materiais,custo_materiais,valor_total,
                forma_pagamento,status,observacoes,urgencia,origem,criado_em,atualizado_em)
               VALUES(?,?,?,?,?,0,0,0,0,'Outro','Aberta',?,?,'Site',?,?)""",
            (numero_os, service_customer_id, now, '', descricao,
             'Solicitação pública ' + numero_os, urgencia, now, now),
        )
        os_id = int(os_cursor.lastrowid)
        connection.execute(
            """INSERT INTO public_service_request_links
               (request_id,client_id,os_id,created_at) VALUES(?,?,?,?)""",
            (request_id, requester_id, os_id, now),
        )
        connection.execute(
            """INSERT INTO service_location_requests(request_id,location_id,created_at)
               VALUES(?,?,?)""",
            (request_id, int(location['id']), now),
        )
        for item in items:
            connection.execute(
                """INSERT INTO public_service_request_items
                   (request_id,service_id,name_snapshot,description_snapshot,unit_snapshot,
                    quantity,price_mode_snapshot,unit_price_cents,total_cents,options_snapshot_json,details)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (request_id, item['service_id'], item['name_snapshot'], item['description_snapshot'],
                 item['unit_snapshot'], item['quantity'], item['price_mode_snapshot'],
                 item['unit_price_cents'], item['total_cents'], item['options_snapshot_json'], item['details']),
            )
        connection.execute(
            """INSERT INTO public_service_request_events
               (request_id,actor_kind,actor_provider_id,action,previous_status,new_status,reason,created_at)
               VALUES(?,'public',NULL,'created',NULL,'Pendente','',?)""",
            (request_id, now),
        )
    return {'numero_os': numero_os, 'status': 'Pendente', 'duplicate': False,
            'address_reused': bool(address_reused)}


def dispatch_post(handler, banco: str, path: str, data: dict, session=None) -> None:
    authenticated = session is not None
    provider_session = _is_provider_session(session)
    semi = public_accounts.from_request(handler, banco)
    secure = public_accounts.secure_request(handler.headers)
    if not switch_enabled(banco):
        return handler.erro('Página não encontrada.', 404, session)
    if path == '/criar-conta':
        try:
            _account, token = public_accounts.create_or_resume_semi(banco, data)
        except ValueError as error:
            return handler.pagina(
                'Criar conta',
                _create_account_page(authenticated=authenticated,
                                     error=str(error), data=data, semi=semi),
                session, status=400)
        return handler.redir('/conta', public_accounts.set_cookie(token, secure))
    if path == '/conta':
        if semi is None:
            return handler.redir('/criar-conta')
        if semi['status'] != 'semi':
            return handler.redir('/conta')
        if str(data.get('senha') or '') != str(data.get('confirmar_senha') or ''):
            return handler.pagina(
                'Minha conta',
                _account_page(semi, error='A confirmação da senha não corresponde.', data=data,
                              tracking=_account_tracking(banco, semi)),
                session, status=400)
        try:
            result = public_accounts.upgrade_self(banco, semi, data)
        except ValueError as error:
            return handler.pagina(
                'Minha conta', _account_page(semi, error=str(error), data=data,
                              tracking=_account_tracking(banco, semi)),
                session, status=400)
        token = public_accounts.full_session_token(banco, result['public_account_id'])
        if token is None:
            return handler.pagina(
                'Minha conta',
                _account_page(public_accounts.by_id(banco, semi['id']),
                              error='Conta atualizada, mas não foi possível iniciar a sessão. Entre pelo login.',
                              tracking=_account_tracking(banco, semi)),
                session, status=400)
        cookies = (
            public_accounts.clear_cookie(secure),
            web_cookie.set_cookie(token, secure=secure),
        )
        return handler.redir('/', cookies)
    if path == '/conta/sair':
        if semi is not None:
            public_accounts.logout(banco, semi['id'])
        return handler.redir('/', (
            public_accounts.clear_cookie(secure),
            web_cookie.clear_cookie(secure),
        ))
    if path != '/pedido/novo':
        return handler.erro('Página não encontrada.', 404, session)
    if provider_session and str(data.get('provider_confirmed') or '') != '1':
        return handler.redir('/pedido/novo')
    actor = _request_actor(banco, session, semi)
    try:
        result = _create_request(banco, data, customer=actor)
    except ValueError as error:
        saved_addresses = _saved_addresses(banco, actor['client_id']) if actor is not None else []
        return handler.pagina(
            'Abrir chamado',
            _request_page(public_services(banco), authenticated=authenticated,
                          error=str(error), data=data, semi=semi, actor=actor,
                          saved_addresses=saved_addresses,
                          provider_session=provider_session),
            session, status=400)
    request_cookie = (f'autoseg_public_os={result["numero_os"]}; Path=/; HttpOnly; '
                      f'SameSite=Lax; Max-Age=2592000;{" Secure;" if secure else ""}')
    if actor is None:
        try:
            _account, account_token = public_accounts.create_or_resume_semi(banco, {
                'nome': data.get('nome'), 'telefone': data.get('telefone')})
        except ValueError:
            account_token = None
        if account_token:
            cookies = (request_cookie, public_accounts.set_cookie(account_token, secure))
        else:
            cookies = request_cookie
    else:
        cookies = request_cookie
    target = '/pedido/recebido?os=' + quote(result['numero_os'])
    if result.get('address_reused'):
        target += '&endereco=existente'
    return handler.redir(target, cookies)


def _info_page(title: str, kicker: str, body: str, *,
               authenticated: bool = False, semi: dict | None = None,
               provider_session: bool = False) -> str:
    content = (
        _REQUEST_CSS + '<div class="pub-request info-page">'
        f'<div class="pub-page-heading"><div class="pub-page-heading-copy">'
        f'<p class="pub-kicker">{_e(kicker)}</p><h1>{_e(title)}</h1></div></div>'
        '<section>' + body + '</section></div>'
    )
    return _frame(content, 'home', authenticated, semi,
                  provider_session=provider_session)


def _about_page(**kwargs) -> str:
    body = (
        '<p>A AUTOSEG atua em instalação e manutenção de portões eletrônicos, '
        'CFTV, cercas elétricas, alarmes, portas automáticas e interfones.</p>'
        '<p>O catálogo público permite conhecer os serviços e abrir um chamado sem '
        'criar conta. O chamado vira uma ordem de serviço para análise da AUTOSEG.</p>'
        '<p>Valores e prazos são confirmados pelo WhatsApp antes da execução.</p>'
        '<div class="pub-actions">'
        '<a class="pub-button" href="/pedido/novo">Abrir chamado</a> '
        f'<a class="pub-button secondary" href="{_whatsapp_url()}" target="_blank" '
        'rel="noopener noreferrer">' + _whatsapp_icon() + 'WhatsApp</a></div>'
    )
    return _info_page('Sobre a AUTOSEG', 'Empresa', body, **kwargs)


def _privacy_page(**kwargs) -> str:
    body = (
        '<p>Esta página explica quais dados o site da AUTOSEG coleta e para quê.</p>'
        '<p><strong>Chamados:</strong> nome, telefone e endereço informados ao abrir '
        'um chamado são usados para responder, organizar e executar o atendimento.</p>'
        '<p><strong>Conta simplificada:</strong> nome e telefone ficam vinculados a um '
        'cookie de acesso deste navegador. Ao completar a conta, CPF, e-mail e senha '
        'passam a integrar o cadastro de cliente.</p>'
        '<p><strong>Compartilhamento:</strong> os dados não são vendidos. O CEP pode ser '
        'consultado em serviço público de endereço e a localização aproximada, quando '
        'autorizada no navegador, é usada apenas para preencher o endereço do chamado.</p>'
        '<h2 id="lgpd">Seus direitos (LGPD)</h2>'
        '<p>Você pode solicitar acesso, correção ou exclusão dos seus dados pelo '
        'WhatsApp da AUTOSEG.</p>'
        '<div class="pub-actions">'
        f'<a class="pub-button" href="{_whatsapp_url()}" target="_blank" '
        'rel="noopener noreferrer">' + _whatsapp_icon() + 'Falar no WhatsApp</a></div>'
    )
    return _info_page('Privacidade', 'Legal', body, **kwargs)


def _terms_page(**kwargs) -> str:
    body = (
        '<p>O uso deste site e dos chamados abertos pelo catálogo segue as condições abaixo.</p>'
        '<p><strong>Catálogo:</strong> preços fixos e valores estimados são referências. '
        'Serviços sob orçamento dependem de avaliação. A confirmação de valor, prazo e '
        'disponibilidade acontece pelo WhatsApp.</p>'
        '<p><strong>Chamado:</strong> abrir um chamado não garante execução imediata; '
        'a AUTOSEG analisa a solicitação e entra em contato pelo telefone informado.</p>'
        '<p><strong>Conta:</strong> a conta simplificada permite acompanhar o chamado '
        'atual. O histórico completo e os documentos ficam disponíveis após completar '
        'a conta com CPF, e-mail e senha.</p>'
        '<div class="pub-actions">'
        '<a class="pub-button" href="/pedido/novo">Abrir chamado</a> '
        '<a class="pub-button secondary" href="/servicos">Ver serviços</a></div>'
    )
    return _info_page('Termos de uso', 'Legal', body, **kwargs)


def _linked_os(connection, request_id):
    return connection.execute(
        """SELECT os.numero_os, os.status
             FROM public_service_request_links l
             JOIN ordens_servico os ON os.id=l.os_id
            WHERE l.request_id=?""", (request_id,)).fetchone()


def dispatch(handler, banco: str, path: str, session=None) -> None:
    """Render public pages and explicitly allowlisted category images."""
    authenticated = session is not None
    provider_session = _is_provider_session(session)
    image = _PUBLIC_IMAGES.get(path)
    if image is not None:
        image_path = (Path(__file__).resolve().parent.parent / 'web'
                      / 'catalogo_publico' / image[0])
        try:
            return handler.send_bytes(image_path.read_bytes(), image[1])
        except OSError:
            return handler.erro('Imagem não encontrada.', 404, None)
    if _STATIC_OPTION_IMAGE.fullmatch(path):
        nome = path.rsplit('/', 1)[-1]
        arquivo = (Path(__file__).resolve().parent.parent / 'web'
                   / 'catalogo_publico' / 'opcoes' / nome)
        tipo = {'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
                'webp': 'image/webp'}[arquivo.suffix.lstrip('.').lower()]
        try:
            return handler.send_bytes(arquivo.read_bytes(), tipo)
        except OSError:
            return handler.erro('Imagem não encontrada.', 404, None)
    if _PUBLIC_UPLOAD_PATH.fullmatch(path):
        nome = path.rsplit('/', 1)[-1]
        arquivo = (catalogo.caminho_imagem_opcao(nome)
                   if nome.startswith('opcao-')
                   else catalogo.caminho_imagem_publica(nome))
        if arquivo is not None:
            tipo = {'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}[
                arquivo.suffix.lstrip('.').lower()]
            try:
                return handler.send_bytes(arquivo.read_bytes(), tipo)
            except OSError:
                pass
        return handler.erro('Imagem não encontrada.', 404, None)
    semi = (public_accounts.from_request(handler, banco)
            if not authenticated or provider_session else None)
    if path == '/criar-conta':
        if semi is not None and semi['status'] == 'semi':
            return handler.redir('/conta')
        return handler.pagina('Criar conta', _create_account_page(authenticated=authenticated, semi=semi), session)
    if path == '/conta':
        if semi is None:
            return handler.pagina('Minha conta', _account_chooser_page(), session)
        return handler.pagina('Minha conta',
            _account_page(semi, tracking=_account_tracking(banco, semi),
                          provider_session=provider_session), session)
    if path == '/pedido/novo':
        query = parse_qs(urlsplit(handler.path).query)
        if provider_session and str(query.get('provider_confirmed', [''])[0]) != '1':
            return handler.pagina('Abrir chamado',
                _provider_request_warning(
                    continue_href=_provider_continue_url(handler.path),
                    authenticated=authenticated, semi=semi),
                session)
        request_services = public_services(banco)
        by_slug = {item['slug']: str(int(item['id'])) for item in request_services}
        selected = []
        for raw_value in query.get('item', []):
            value = str(raw_value).strip()[:120]
            if value in by_slug:
                selected.append(by_slug[value])
            elif value.isdigit():
                selected.append(int(value))
        preselect = {'item[]': selected} if selected else None
        if provider_session and str(query.get('provider_confirmed', [''])[0]) == '1':
            preselect = dict(preselect or {})
            preselect['provider_confirmed'] = '1'
        actor = _request_actor(banco, session, semi)
        saved_addresses = _saved_addresses(banco, actor['client_id']) if actor is not None else []
        return handler.pagina('Abrir chamado',
            _request_page(request_services, authenticated=authenticated,
                          semi=semi, actor=actor, data=preselect,
                          saved_addresses=saved_addresses,
                          provider_session=provider_session),
            session)
    if path == '/pedido/recebido':
        receipt_query = parse_qs(urlsplit(handler.path).query)
        if (set(receipt_query) - {'os', 'endereco'}
                or ('endereco' in receipt_query
                    and receipt_query.get('endereco') != ['existente'])):
            return handler.erro('Solicitação não encontrada.', 404, session)
        used_existing_address = receipt_query.get('endereco') == ['existente']
        numero_os = receipt_query.get('os', [''])[0][:40]
        with ext.db(banco) as connection:
            row = connection.execute(
                """SELECT os.numero_os, os.status, l.client_id
                     FROM ordens_servico os
                     JOIN public_service_request_links l ON l.os_id=os.id
                    WHERE os.numero_os=? LIMIT 1""", (numero_os,)).fetchone()
        if row is None:
            return handler.erro('Solicitação não encontrada.', 404, session)
        return handler.pagina('Solicitação recebida', _receipt_page(
            str(row['numero_os']), str(row['status']), authenticated, semi,
            provider_session=provider_session,
            address_reused=used_existing_address), session)
    if path == '/acompanhar':
        track_query = parse_qs(urlsplit(handler.path).query)
        if 'protocol' in track_query or set(track_query) - {'os'}:
            return handler.pagina('Acompanhar chamado',
                _status_page(authenticated=authenticated,
                             error='Chamado não encontrado.', semi=semi,
                             provider_session=provider_session),
                session, status=404)
        query = track_query
        wanted_os = str(query.get('os', [''])[0])[:40]
        owner_client_id = (int(semi['client_id']) if semi is not None
                           else _session_client_id(banco, session))
        if owner_client_id is not None:
            with ext.db(banco) as connection:
                rows = connection.execute(
                    """SELECT os.numero_os, os.status
                         FROM public_service_request_links l
                         JOIN ordens_servico os ON os.id=l.os_id
                        WHERE l.client_id=? ORDER BY os.id DESC LIMIT 20""",
                    (owner_client_id,)).fetchall()
            os_list = [{'numero_os': str(row['numero_os']), 'status': str(row['status'] or '')}
                       for row in rows]
            if not os_list:
                if wanted_os:
                    return handler.pagina('Acompanhar chamado',
                        _status_page(authenticated=authenticated,
                                     error='Chamado não encontrado.', semi=semi,
                                     provider_session=provider_session),
                        session, status=404)
                return handler.pagina('Acompanhar chamado',
                    _status_page(authenticated=authenticated, semi=semi,
                                 provider_session=provider_session), session)
            selected = next((row for row in os_list if row['numero_os'] == wanted_os),
                            None)
            if selected is None:
                if wanted_os:
                    return handler.pagina('Acompanhar chamado',
                        _status_page(authenticated=authenticated,
                                     error='Chamado não encontrado.', semi=semi,
                                     provider_session=provider_session),
                        session, status=404)
                selected = os_list[0]
            numero_os = selected['numero_os']
            return handler.pagina('Acompanhar chamado', _status_page(
                numero_os=numero_os, status=selected['status'],
                authenticated=authenticated, semi=semi,
                details=_public_os_details(banco, numero_os), os_list=os_list,
                provider_session=provider_session), session)
        if wanted_os:
            return handler.pagina('Acompanhar chamado',
                _status_page(authenticated=authenticated,
                             error='Chamado não encontrado.', semi=semi,
                             provider_session=provider_session),
                session, status=404)
        return handler.pagina('Acompanhar chamado',
            _status_page(authenticated=authenticated, semi=semi,
                         provider_session=provider_session), session)
    def _public_os_allowed(numero_os: str) -> bool:
        owner_client_id = (int(semi['client_id']) if semi is not None
                           else _session_client_id(banco, session))
        if owner_client_id is None:
            return False
        with ext.db(banco) as connection:
            row = connection.execute(
                """SELECT 1 FROM public_service_request_links l
                     JOIN ordens_servico os ON os.id=l.os_id
                    WHERE l.client_id=? AND os.numero_os=? LIMIT 1""",
                (owner_client_id, numero_os)).fetchone()
        return row is not None

    if path == '/acompanhar/relatorio':
        os_number = parse_qs(urlsplit(handler.path).query).get('os', [''])[0][:40]
        if not os_number or not _public_os_allowed(os_number):
            return handler.erro('Relatório não encontrado.', 404, session)
        with ext.db(banco) as connection:
            row = connection.execute(
                'SELECT id FROM ordens_servico WHERE numero_os=?', (os_number,)).fetchone()
        if row is None:
            return handler.erro('Relatório não encontrado.', 404, session)
        from officina.core import fluxo_os
        documento = fluxo_os.ultimo_documento(banco, int(row['id']))
        try:
            if documento is None:
                raise ValueError('Relatório não encontrado.')
            from pathlib import Path as _Path
            filename = _Path(fluxo_os.validar_pdf_publicado(documento))
            return handler.send_bytes(filename.read_bytes(), 'application/pdf',
                                      filename='relatorio.pdf', inline=True)
        except Exception:
            return handler.erro('Relatório não encontrado.', 404, session)
    photo_match = re.fullmatch(r'/acompanhar/foto/([0-9]{1,19})', path)
    if photo_match:
        photo_id = int(photo_match.group(1))
        query = parse_qs(urlsplit(handler.path).query)
        os_number = query.get('os', [''])[0][:40]
        if not os_number or not _public_os_allowed(os_number):
            return handler.erro('Foto não encontrada.', 404, session)
        with ext.db(banco) as connection:
            photo = connection.execute(
                """SELECT a.caminho, a.nome_original FROM os_anexos a
                     JOIN ordens_servico os ON os.id=a.os_id
                    WHERE a.id=? AND os.numero_os=?""",
                (photo_id, os_number)).fetchone()
        if photo is None:
            return handler.erro('Foto não encontrada.', 404, session)
        try:
            if query.get('thumb') == ['1']:
                return handler.send_bytes(ext.thumb_imagem(photo['caminho']), 'image/jpeg')
            from pathlib import Path as _Path
            caminho = _Path(photo['caminho']).resolve()
            if not caminho.is_relative_to(ext.ANEXOS.resolve()) or not caminho.is_file():
                raise ValueError('not found')
            tipo = 'image/png' if caminho.suffix.lower() == '.png' else (
                'image/webp' if caminho.suffix.lower() == '.webp' else 'image/jpeg')
            return handler.send_bytes(caminho.read_bytes(), tipo)
        except Exception:
            return handler.erro('Foto não encontrada.', 404, session)
    if path == '/sobre':
        return handler.pagina('Sobre a AUTOSEG',
            _about_page(authenticated=authenticated, semi=semi,
                        provider_session=provider_session), session)
    if path == '/privacidade':
        return handler.pagina('Privacidade',
            _privacy_page(authenticated=authenticated, semi=semi,
                          provider_session=provider_session), session)
    if path == '/termos':
        return handler.pagina('Termos de uso',
            _terms_page(authenticated=authenticated, semi=semi,
                        provider_session=provider_session), session)
    if path == '/carrinho':
        return handler.pagina('Carrinho',
            _cart(authenticated, semi, storefront_chrome=True,
                  provider_session=provider_session), session)
    legacy_match = _LEGACY_DETAIL_PATH.fullmatch(path)
    if legacy_match:
        services = public_services(banco, int(legacy_match.group(1)))
        if not services:
            return handler.pagina(
                'Serviço não encontrado',
                _STYLE + '<div class="public-site"><section class="pub-cart-empty">'
                '<h2>Serviço não encontrado</h2><p>Este serviço não está disponível no catálogo público.</p>'
                '<a href="/servicos">Voltar ao catálogo</a></section></div>',
                session, status=404)
        return handler.redir('/servicos/' + quote(services[0]['slug'], safe='-'))
    match = _DETAIL_PATH.fullmatch(path)
    if match and is_detail_path(path):
        services = public_services(banco)
        service = next((item for item in services
                        if item.get('slug') == match.group(1)), None)
        if service is None:
            return handler.pagina(
                'Serviço não encontrado',
                _STYLE + '<div class="public-site"><section class="pub-cart-empty">'
                '<h2>Serviço não encontrado</h2><p>Este serviço não está disponível no catálogo público.</p>'
                '<a href="/servicos">Voltar ao catálogo</a></section></div>',
                session, status=404)
        return handler.pagina('Detalhes do serviço',
            _detail(service, authenticated, semi, storefront_chrome=True,
                    provider_session=provider_session), session)
    services = public_services(banco)
    if path == '/categorias' or _CATEGORY_PATH.fullmatch(path):
        if path == '/categorias':
            return handler.pagina('Áreas de atuação',
                _categories_index_page(services, authenticated=authenticated,
                                       semi=semi, storefront_chrome=True,
                                       provider_session=provider_session), session)
        category = taxonomia.category_by_slug(path.rsplit('/', 1)[-1])
        if category is None:
            return handler.erro('Categoria não encontrada.', 404, session)
        category_services = [item for item in services
                             if item.get('category_slug') == category['slug']]
        search_query = str(parse_qs(urlsplit(handler.path).query).get('q', [''])[0])[:120].strip()
        return handler.pagina(category['name'],
            _category_page(category, category_services, authenticated=authenticated,
                           semi=semi, storefront_chrome=True,
                           provider_session=provider_session,
                           search_query=search_query), session)
    if path == '/':
        statuses = _public_request_statuses(handler, banco, semi) if semi is not None else []
        return handler.pagina('Início',
            _home(services, authenticated, semi, has_request=bool(statuses),
                  request_statuses=statuses, storefront_chrome=True,
                  provider_session=provider_session), session)
    if path == '/loja':
        statuses = _public_request_statuses(handler, banco, semi) if semi is not None else []
        return handler.pagina('Loja',
            _home(services, authenticated, semi, has_request=bool(statuses),
                  request_statuses=statuses, storefront_chrome=True,
                  provider_session=provider_session), session)
    if path == '/servicos':
        search_query = str(parse_qs(urlsplit(handler.path).query).get('q', [''])[0])[:120].strip()
        return handler.pagina('Catálogo de serviços',
            _services_page(services, authenticated, semi, search_query=search_query,
                           storefront_chrome=True,
                           provider_session=provider_session), session)
    return handler.erro('Página não encontrada.', 404, None)
