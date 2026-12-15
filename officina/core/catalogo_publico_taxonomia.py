"""Taxonomia das áreas de atuação exibidas no catálogo público.

A categoria é opcional: serviços sem categoria continuam publicados no catálogo
completo. Aliases antigos são normalizados para as mesmas páginas de categoria.
"""
from __future__ import annotations

import re
import unicodedata

PUBLIC_CATEGORIES = (
    {
        'slug': 'portoes-eletronicos',
        'name': 'Portões eletrônicos',
        'image': 'portoes-eletronicos.jpg',
        'description': 'Automação e manutenção de portões de acesso.',
    },
    {
        'slug': 'cftv',
        'name': 'CFTV',
        'image': 'cftv.jpg',
        'description': 'Câmeras e monitoramento de ambientes.',
    },
    {
        'slug': 'cerca-eletrica',
        'name': 'Cerca elétrica',
        'image': 'cerca-eletrica.png',
        'description': 'Proteção elétrica de perímetros.',
    },
    {
        'slug': 'alarmes',
        'name': 'Alarmes',
        'image': 'alarmes.jpg',
        'description': 'Sistemas de alarme para ambientes.',
    },
    {
        'slug': 'portas-automaticas',
        'name': 'Portas automáticas',
        'image': 'portas-automaticas.jpg',
        'description': 'Automação de portas e acessos.',
    },
    {
        'slug': 'interfones',
        'name': 'Interfones',
        'image': 'interfones.png',
        'description': 'Comunicação e controle de entrada.',
    },
)

_BY_SLUG = {item['slug']: item for item in PUBLIC_CATEGORIES}

_ALIASES = {
    'portoes eletronicos': 'portoes-eletronicos',
    'portao eletronico': 'portoes-eletronicos',
    'portoes': 'portoes-eletronicos',
    'portao': 'portoes-eletronicos',
    'automacao de portoes': 'portoes-eletronicos',
    'cftv': 'cftv',
    'camera': 'cftv',
    'cameras': 'cftv',
    'monitoramento': 'cftv',
    'circuito fechado de televisao': 'cftv',
    'cerca eletrica': 'cerca-eletrica',
    'cercas eletricas': 'cerca-eletrica',
    'cerca': 'cerca-eletrica',
    'seguranca perimetral': 'cerca-eletrica',
    'alarme': 'alarmes',
    'alarmes': 'alarmes',
    'sistema de alarme': 'alarmes',
    'porta automatica': 'portas-automaticas',
    'portas automaticas': 'portas-automaticas',
    'porta de enrolar': 'portas-automaticas',
    'porta metalica de enrolar': 'portas-automaticas',
    'interfone': 'interfones',
    'interfones': 'interfones',
    'porteiro eletronico': 'interfones',
}


def normalize_text_key(value: object) -> str:
    text = unicodedata.normalize('NFD', str(value or ''))
    text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Mn')
    text = text.casefold().strip()
    text = re.sub(r'[^a-z0-9]+', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def public_categories() -> tuple[dict, ...]:
    return PUBLIC_CATEGORIES


def category_by_slug(slug: str) -> dict | None:
    return _BY_SLUG.get(str(slug or '').strip().casefold())


def category_for(value: object) -> dict | None:
    raw = str(value or '').strip()
    if not raw:
        return None
    by_slug = category_by_slug(raw)
    if by_slug is not None:
        return by_slug
    key = normalize_text_key(raw)
    if not key:
        return None
    for category in PUBLIC_CATEGORIES:
        if normalize_text_key(category['name']) == key:
            return category
    slug = _ALIASES.get(key)
    return _BY_SLUG.get(slug) if slug else None


def category_slug(value: object) -> str:
    category = category_for(value)
    return category['slug'] if category else ''


def canonical_category_name(value: object) -> str:
    raw = re.sub(r'\s+', ' ', str(value or '')).strip()
    if not raw or raw.casefold() in ('sem categoria', 'nenhuma', 'outros'):
        return ''
    category = category_for(raw)
    if category is not None:
        return category['name']
    return raw
