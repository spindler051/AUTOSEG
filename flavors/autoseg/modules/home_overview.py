"""Shared overview dashboard layout for provider and client home pages.

The provider and client portals must present the same visual structure and
interaction model. This module owns that markup once; callers only supply
already scoped data (statistics, recent rows, shortcuts and panels).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class OverviewStat:
    label: str
    value: object
    href: str


@dataclass(frozen=True)
class OverviewShortcut:
    label: str
    href: str
    icon: str


@dataclass(frozen=True)
class OverviewPanel:
    title: str
    body: str
    link_label: str = ''
    link_href: str = ''


def render_overview(*, meta: str, stats: Iterable[OverviewStat], recent_title: str,
                    recent_body: str, recent_href: str = '/os',
                    recent_link_label: str = 'Ver todas', actions_html: str = '',
                    rail_panels: Iterable[OverviewPanel] = (),
                    shortcuts: Iterable[OverviewShortcut] = (),
                    rail_note_html: str = '', note_html: str = '') -> str:
    """Render the common home dashboard using the portal's design tokens."""
    from flavors.autoseg.modules import portal_prestador as pp

    stats_html = ''.join(
        f'<a class="stat" href="{pp.esc(stat.href)}"><span>{pp.esc(stat.label)}</span>'
        f'<strong>{pp.esc(stat.value)}</strong></a>'
        for stat in stats
    )
    shortcuts_html = ''.join(
        f'<a class="shortcut" href="{pp.esc(shortcut.href)}">'
        f'<span>{pp.icone(shortcut.icon)} {pp.esc(shortcut.label)}</span>'
        f'{pp.icone("arrow-right")}</a>'
        for shortcut in shortcuts
    )
    panels_html = ''.join(
        f'<section class="panel"><div class="panel-head">'
        f'<h2>{pp.esc(panel.title)}</h2>'
        + (f'<a href="{pp.esc(panel.link_href)}">{pp.esc(panel.link_label)}</a>'
           if panel.link_href else '')
        + f'</div>{panel.body}</section>'
        for panel in rail_panels
    )
    if shortcuts_html:
        panels_html += (
            '<section class="panel"><div class="panel-head"><h2>Atalhos</h2></div>'
            + shortcuts_html + '</section>'
        )
    actions = (f'<div class="page-actions">{actions_html}</div>'
               if actions_html else '')
    recent_link = (f'<a href="{pp.esc(recent_href)}">{pp.esc(recent_link_label)}</a>'
                   if recent_href else '')
    return (
        f'<div class="home-toolbar"><p class="page-meta">{pp.esc(meta)}</p>'
        f'{actions}</div>'
        f'<div class="stat-grid">{stats_html}</div>'
        f'<div class="home-grid">'
        f'<section class="panel"><div class="panel-head">'
        f'<h2>{pp.esc(recent_title)}</h2>{recent_link}</div>{recent_body}</section>'
        f'<aside class="home-rail">{panels_html}{rail_note_html}</aside>'
        f'</div>'
        f'{note_html}'
    )
