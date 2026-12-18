"""Client module fragments rendered through the one Officina Web shell."""
from __future__ import annotations

from html import escape

from flavors.autoseg.modules import client_service, officina_web, service_locations, web_cookie


def _e(value) -> str:
    return escape(str(value or ""), quote=True)


def _item_link(item) -> str:
    return f'<li><a href="/os/{item.id}">{_e(item.number)}</a> — {_e(item.status)}</li>'


def _call_link(call) -> str:
    return (f'<li><a href="/chamado/{call.id}">Chamado #{call.id}</a>'
            f' — {_e(call.status)}</li>')


def home(handler, banco, session) -> None:
    import time
    from flavors.autoseg.modules import home_overview, portal_prestador as pp
    from flavors.autoseg.modules import client_extended_web

    items = client_service.list_work_items(banco, session)
    calls = client_service.list_calls(banco, session)
    context = officina_web.context_for(session)
    can_request = any(item.href == '/solicitar' for item in context.navigation)

    counts = {'Aberta': 0, 'Iniciada': 0, 'Pendente': 0, 'Concluída': 0}
    for item in items:
        if item.status in counts:
            counts[item.status] += 1
    stats = (
        home_overview.OverviewStat('OS abertas', counts['Aberta'], '/os'),
        home_overview.OverviewStat('OS iniciadas', counts['Iniciada'], '/os'),
        home_overview.OverviewStat('OS pendentes', counts['Pendente'], '/os'),
        home_overview.OverviewStat('OS concluídas', counts['Concluída'], '/os'),
    )
    recent_rows = [
        (f'<a href="/os/{int(item.id)}">{pp.esc(item.number)}</a>',
         pp.chip_status(item.status),
         f'<span class="mono">{pp.esc(pp.data_curta(item.updated_at))}</span>',
         pp.esc(item.description))
        for item in items[:6]
    ]
    recent_body = pp.tabela(['OS', 'Status', 'Abertura', 'Descrição'], recent_rows)

    shortcuts = []
    for nav_item in context.navigation:
        if nav_item.id in ('client-home', 'client-store'):
            continue
        label = ('Minhas ordens de serviço' if nav_item.href == '/os'
                 else nav_item.label)
        shortcuts.append(home_overview.OverviewShortcut(
            label, nav_item.href, nav_item.icon))

    call_rows = ''.join(
        f'<p><a href="/chamado/{int(call.id)}">Chamado #{int(call.id)}</a>'
        f' — {pp.esc(call.status)}</p>'
        for call in calls[:5])
    if not call_rows:
        call_rows = '<p class="muted">Nenhum chamado.</p>'

    name = getattr(getattr(session, 'identity', None), 'display_name', '') or ''
    body = home_overview.render_overview(
        meta=f'{name} · {time.strftime("%d/%m/%Y")}',
        stats=stats,
        recent_title='Ordens recentes',
        recent_body=recent_body,
        recent_href='/os',
        actions_html=(pp.botao('+ Solicitar serviço', '/solicitar')
                      if can_request else ''),
        rail_panels=(home_overview.OverviewPanel('Meus chamados', call_rows),),
        shortcuts=shortcuts,
    )
    body += client_extended_web.extra_home(banco, session)
    officina_web.page(handler, "Painel", body, session)


def _client_customer_id(session) -> int:
    client_service._client_id(session)
    client_id = (getattr(getattr(session, "identity", None), "client_id", None)
                 or getattr(getattr(session, "membership", None), "client_id", None))
    if not client_id:
        raise PermissionError("Client access denied.")
    return int(client_id)


def _address_fields_html(location: dict | None = None) -> str:
    loc = location or {}

    def val(key, default=""):
        return _e(loc.get(key, default))

    def checked(key):
        return " checked" if loc.get(key) else ""

    condo_type = str(loc.get("location_type") or "Condomínio")
    type_options = "".join(
        f'<option value="{_e(option)}"{" selected" if option == condo_type else ""}>{_e(option)}</option>'
        for option in ("Condomínio", "Empresa"))
    return (
        '<div class="col2">'
        '<div><label for="end_label">Nome do endereço (opcional)</label>'
        f'<input id="end_label" name="label" maxlength="60" value="{val("label")}" placeholder="Casa, Apto, Condomínio..."></div>'
        '<div><label for="end_cep">CEP</label>'
        f'<input id="end_cep" name="cep" inputmode="numeric" maxlength="9" required value="{val("postal_code")}"></div>'
        '<div><label for="end_endereco">Endereço</label>'
        f'<input id="end_endereco" name="endereco" maxlength="220" required value="{val("street")}"></div>'
        '<div><label for="end_numero">Número</label>'
        f'<input id="end_numero" name="numero" maxlength="30" required value="{val("number")}"></div>'
        '<div><label for="end_complemento">Complemento (opcional)</label>'
        f'<input id="end_complemento" name="complemento" maxlength="100" value="{val("complement")}"></div>'
        '<div><label for="end_bairro">Bairro</label>'
        f'<input id="end_bairro" name="bairro" maxlength="100" required value="{val("neighborhood")}"></div>'
        '<div><label for="end_cidade">Cidade</label>'
        f'<input id="end_cidade" name="cidade" maxlength="100" required value="{val("city")}"></div>'
        '<div><label for="end_uf">UF</label>'
        f'<input id="end_uf" name="uf" maxlength="2" required value="{val("state")}"></div>'
        '</div>'
        '<label style="display:flex;align-items:center;gap:9px;margin-top:14px;font-weight:650">'
        f'<input type="checkbox" name="is_condominium" value="1"{checked("is_condominium")} '
        'style="width:18px;height:18px;min-height:0;margin:0">'
        'Este endereço é um condomínio ou empresa</label>'
        '<p class="muted" style="margin:4px 0 0">Marque somente se o atendimento é para um condomínio ou empresa. '
        'Os dados abaixo são opcionais e a AUTOSEG pode completar depois.</p>'
        '<details style="margin-top:12px"><summary>Dados do condomínio ou empresa (opcional)</summary>'
        '<div class="col2" style="margin-top:12px">'
        '<div><label for="end_condo_type">Tipo</label>'
        f'<select id="end_condo_type" name="condo_type">{type_options}</select></div>'
        '<div><label for="end_condo_name">Nome do condomínio ou empresa</label>'
        f'<input id="end_condo_name" name="condo_name" maxlength="160" value="{val("condominium_name")}"></div>'
        '<div><label for="end_condo_cnpj">CNPJ (opcional)</label>'
        f'<input id="end_condo_cnpj" name="condo_cnpj" maxlength="18" value="{_e(service_locations.cad.digitos(loc.get("cnpj")))}"></div>'
        '<div><label for="end_condo_email">E-mail da administradora/imobiliária (opcional)</label>'
        f'<input id="end_condo_email" name="condo_email" type="email" maxlength="180" value="{val("billing_email")}"></div>'
        '<div><label for="end_condo_contact_name">Contato do síndico/zelador (opcional)</label>'
        f'<input id="end_condo_contact_name" name="condo_contact_name" maxlength="120" value="{val("contact_name")}"></div>'
        '<div><label for="end_condo_contact_phone">Telefone do contato (opcional)</label>'
        f'<input id="end_condo_contact_phone" name="condo_contact_phone" maxlength="20" value="{val("contact_phone")}"></div>'
        '</div></details>'
    )


def _address_book_card(banco: str, session, error: str = "") -> str:
    client_id = _client_customer_id(session)
    locations = service_locations.list_for_client(banco, client_id)
    csrf = web_cookie.csrf_input(session)
    error_html = f'<p role="alert" class="bad">{_e(error)}</p>' if error else ''
    cards = []
    for loc in locations:
        label = loc.get("label") or (
            loc.get("condominium_name") if loc.get("is_condominium") else "") or "Casa"
        line1 = ", ".join(x for x in (loc.get("street"), loc.get("number")) if x)
        details = " · ".join(x for x in (
            loc.get("complement"), loc.get("neighborhood"),
            loc.get("city") + (("/" + loc["state"]) if loc.get("state") else ""),
            ("CEP " + loc["postal_code"]) if loc.get("postal_code") else "") if x)
        badge = ""
        if loc.get("is_condominium"):
            badge = (f' <span class="tag">{_e(loc.get("location_type") or "Condomínio")}</span>')
        extra = []
        if loc.get("is_condominium"):
            if loc.get("condominium_name"):
                extra.append(f'<p><strong>{_e(loc["condominium_name"])}</strong></p>')
            if loc.get("cnpj"):
                extra.append(f'<p class="muted">CNPJ: {_e(loc["cnpj"])}</p>')
            if loc.get("billing_email"):
                extra.append(f'<p class="muted">Administradora/imobiliária: {_e(loc["billing_email"])}</p>')
            if loc.get("contact_name") or loc.get("contact_phone"):
                extra.append(f'<p class="muted">Contato: {_e(loc.get("contact_name") or "")}'
                             f'{" · " if loc.get("contact_name") and loc.get("contact_phone") else ""}'
                             f'{_e(loc.get("contact_phone") or "")}</p>')
        can_edit = (int(loc["customer_id"]) == int(client_id)
                    or loc.get("created_by_client_id") == int(client_id))
        actions = ""
        if can_edit:
            actions = (
                f'<details><summary>Editar endereço</summary>'
                f'<form method="post" action="/os/enderecos/{int(loc["id"])}" style="margin-top:12px">'
                f'{csrf}{_address_fields_html(loc)}'
                '<button type="submit">Salvar endereço</button></form></details>')
        else:
            actions = '<p class="muted">Endereço compartilhado. Você pode solicitar serviços por ele; os dados cadastrais são mantidos pela AUTOSEG.</p>'
        remove = (
            f'<form method="post" action="/os/enderecos/{int(loc["id"])}/remover" style="margin-top:12px">'
            f'{csrf}<button type="submit" class="secondary">Remover dos meus endereços</button></form>')
        cards.append(
            f'<article class="card" style="margin:0 0 12px">'
            f'<p style="margin:0 0 4px"><strong>{_e(label)}</strong>{badge}</p>'
            f'<p style="margin:0 0 4px">{_e(line1)}</p>'
            + (f'<p class="muted" style="margin:0 0 6px">{_e(details)}</p>' if details else "")
            + "".join(extra) + actions + remove + '</article>')
    if not cards:
        cards.append('<p class="muted">Você ainda não tem endereços salvos. '
                     'Cadastre sua casa ou um condomínio para agilizar os próximos chamados.</p>')
    add_form = (
        f'<details style="margin-top:14px"{" open" if error else ""}><summary>Adicionar endereço</summary>'
        f'<form method="post" action="/os/enderecos" style="margin-top:14px">'
        f'{csrf}{_address_fields_html()}'
        '<button type="submit">Salvar endereço</button></form></details>')
    return (
        '<section class="card" id="enderecos"><h2>Meus endereços</h2>'
        '<p class="muted">Use um endereço para sua casa ou cadastre um condomínio/empresa pelo qual você é responsável. '
        'Você continua com a mesma conta.</p>'
        + error_html + "".join(cards) + add_form + '</section>')


def list_items(handler, banco, session, error: str = "", status: int = 200) -> None:
    items = client_service.list_work_items(banco, session)
    calls = client_service.list_calls(banco, session)
    body = ('<section class="card"><h2>Ordens particulares</h2><ul>'
            + ''.join(_item_link(item) for item in items) + '</ul></section>'
            '<section class="card"><h2>Chamados próprios</h2><ul>'
            + ''.join(_call_link(call) for call in calls) + '</ul></section>')
    body += _address_book_card(banco, session, error=error)
    officina_web.page(handler, "Minhas OS", body, session, status=status)


def item_detail(handler, banco, session, work_id: int) -> None:
    item = client_service.get_work_item(banco, session, work_id)
    if item is None:
        return handler.erro("Ordem de serviço não encontrada.", 404)
    body = (f'<section class="card"><p>{_e(item.number)} — {_e(item.status)}</p>'
            f'<p>{_e(item.description)}</p></section>')
    docs = client_service.list_documents(banco, session, work_id)
    if docs:
        body += '<section class="card"><h2>Documentos</h2>' + ''.join(
            f'<a href="/os/{item.id}/documento/{d.id}">{_e(d.name)}</a> '
            for d in docs) + '</section>'
    officina_web.page(handler, "Detalhes da OS", body, session)


def documents(handler, banco, session) -> None:
    groups = []
    for item in client_service.list_work_items(banco, session):
        docs = client_service.list_documents(banco, session, item.id)
        links = ''.join(
            f'<li><a href="/os/{item.id}/documento/{doc.id}">{_e(doc.name)}</a></li>'
            for doc in docs
        )
        if links:
            groups.append(f'<section class="card"><h2>{_e(item.number)}</h2><ul>{links}</ul></section>')
    for call in client_service.list_calls(banco, session):
        if call.work_id is None:
            continue
        docs = client_service.list_call_documents(banco, session, call.id)
        links = ''.join(
            f'<li><a href="/chamado/{call.id}/documento/{doc.id}">{_e(doc.name)}</a></li>'
            for doc in docs)
        if links:
            groups.append(f'<section class="card"><h2>Chamado #{call.id}</h2><ul>{links}</ul></section>')
    officina_web.page(handler, "Documentos", ''.join(groups) or
                      '<p>Nenhum documento disponível.</p>', session)


def request_form(handler, banco, session, error: str = "",
                 description: str = "", urgency: str = "") -> None:
    client_service.list_work_items(banco, session)
    msg = '<p role="alert" class="bad">Não foi possível enviar a solicitação.</p>' if error else ''
    options = ''.join(f'<option value="{v}" {"selected" if urgency == v else ""}>{v}</option>'
                      for v in ("Normal", "Alta", "Baixa"))
    body = ('<section class="card">' + msg +
            '<form method="post" action="/solicitar">'
            f'{web_cookie.csrf_input(session)}'
            '<label for="description">Descrição</label>'
            f'<textarea id="description" name="descricao" minlength="10" maxlength="2000" required>{_e(description)}</textarea>'
            f'<label for="urgency">Urgência</label><select id="urgency" name="urgencia">{options}</select>'
            '<button type="submit">Solicitar serviço</button></form></section>')
    officina_web.page(handler, "Solicitar serviço", body, session)


def _refresh_session_cookie(handler, banco, session) -> str | None:
    """Rotate only when the persisted PF identity/link outgrew this session."""
    from flavors.autoseg.modules import accounts, identity, web_session

    if session.source == "account":
        ident = accounts.identity_for_account(banco, session.account_id)
        membership = accounts.membership_for_account(banco, session.account_id)
    elif session.source == "legacy":
        ident = identity.load_identity(banco, "client", session.identity.id)
        memberships = identity.memberships(banco, ident) if ident else ()
        membership = memberships[0] if len(memberships) == 1 else None
    else:
        raise PermissionError("Client resource unavailable.")

    if (ident is None or membership is None or ident.kind != "client"
            or not ident.active or not membership.active
            or membership.identity_id != session.identity.id):
        raise PermissionError("Client resource unavailable.")
    if (session.membership.client_id == membership.client_id
            and session.identity.client_id == ident.client_id):
        return None
    if membership.client_id is None or ident.client_id is None:
        raise PermissionError("Client resource unavailable.")

    try:
        principal = identity.to_principal(ident, membership)
        credential = web_session.current_credential(
            banco, session.source, session.account_id, ident)
        if not principal.active or not credential:
            raise ValueError("Invalid client session")
        token, _new_session = web_session.create(
            banco, session.account_id, ident, membership, principal,
            credential, session.source)
    except (ValueError, TypeError):
        raise PermissionError("Client resource unavailable.") from None

    old = web_cookie.token_from_headers(handler.headers)
    if old:
        web_session.revoke(banco, old)
    return web_cookie.set_cookie(
        token, secure=web_cookie.secure_request(handler.headers))


def request_submit(handler, banco, session, data) -> None:
    if not isinstance(data, dict) or not web_cookie.csrf_valid(session, data.get('csrf', '')):
        return handler.erro("Formulário expirado ou sessão inválida.", 403)
    try:
        item = client_service.create_request(banco, session,
                                             str(data.get('descricao', '')),
                                             str(data.get('urgencia', 'Normal')))
    except (ValueError, PermissionError) as exc:
        # PF creation/link synchronization may have committed before the OS
        # operation failed. Rotate even on failure to avoid a stale session.
        cookie = _refresh_session_cookie(handler, banco, session)
        if cookie is not None:
            return handler.redir('/solicitar?erro=1', cookie)
        if isinstance(exc, PermissionError):
            raise
        return request_form(handler, banco, session, error='invalid',
                            description=str(data.get('descricao', ''))[:2000],
                            urgency=str(data.get('urgencia', '')))
    cookie = _refresh_session_cookie(handler, banco, session)
    return handler.redir(f'/os/{item.id}', cookie)


def download(handler, banco, session, work_id: int, document_id: int) -> None:
    try:
        contents, mime, filename = client_service.open_document(
            banco, session, work_id, document_id)
    except PermissionError:
        return handler.erro("Documento indisponível.", 404)
    return handler.send_bytes(contents, mime, filename=filename)


def call_detail(handler, banco, session, call_id: int) -> None:
    call = client_service.get_call(banco, session, call_id)
    if call is None:
        return handler.erro("Recurso indisponível.", 404)
    body = (f'<section class="card"><h2>Chamado #{call.id}</h2>'
            f'<p>{_e(call.status)}</p><p>{_e(call.organization)}</p>'
            f'<p>{_e(call.description)}</p></section>')
    if call.work_id is not None:
        body += f'<p>OS vinculada: {_e(call.work_number or call.work_id)}</p>'
        docs = client_service.list_call_documents(banco, session, call_id)
        body += '<section class="card"><h2>Documentos do chamado</h2>' + ''.join(
            f'<a href="/chamado/{call.id}/documento/{d.id}">{_e(d.name)}</a> '
            for d in docs) + '</section>'
    officina_web.page(handler, "Detalhe do chamado", body, session)


def download_call(handler, banco, session, call_id: int, document_id: int) -> None:
    try:
        contents, mime, filename = client_service.open_call_document(
            banco, session, call_id, document_id)
    except PermissionError:
        return handler.erro("Documento indisponível.", 404)
    return handler.send_bytes(contents, mime, filename=filename)


def en_route(handler, banco, session) -> None:
    """Client-only progress module: display only service-authorized own/organization OS."""
    items = client_service.list_work_items(banco, session)
    selected = [item for item in items if item.status in ('Em rota', 'Iniciada', 'Pendente')]
    content = ('<section class="card"><h2>Acompanhamento de atendimentos</h2>'
               '<p class="muted">Situação dos atendimentos disponíveis para sua conta.</p>'
               '<ul>' + ''.join(_item_link(item) for item in selected) + '</ul></section>')
    officina_web.page(handler, 'Em rota', content, session)


def dispatch_get(handler, banco, session, path: str) -> None:
    """One origin and shell; authorization stays in the service layer."""
    from flavors.autoseg.modules.autoseg_web_navigation import MIGRATED_GET
    if path in MIGRATED_GET or path.startswith('/cliente/nota/') or path.startswith('/cliente/os/') or path.startswith('/cliente/chamado/') or path.startswith('/cliente/organizacao/'):
        from flavors.autoseg.modules import client_extended_web
        return client_extended_web.dispatch_get(handler,banco,session,path)
    from flavors.autoseg.modules.autoseg_web_navigation import client_routes
    from officina.web.navigation import _allows
    routes = client_routes(home=home, list_items=list_items, documents=documents,
                           request_form=request_form, en_route=en_route)
    for route in routes:
        if route.path == path and 'client' in route.contexts:
            if route.permission:
                permissions = getattr(getattr(session, 'context', None), 'permissions', None)
                if permissions is not None and not _allows(frozenset(permissions), route.permission):
                    raise PermissionError('Unavailable.')
            if path == '/solicitar':
                from urllib.parse import parse_qs, urlparse
                failed = parse_qs(urlparse(handler.path).query).get('erro') == ['1']
                return request_form(handler, banco, session, error='invalid' if failed else '')
            return route.handler(handler, banco, session)
    parts = path.strip('/').split('/')
    if len(parts) == 2 and parts[0] == 'chamado' and parts[1].isdigit():
        return call_detail(handler, banco, session, int(parts[1]))
    if (len(parts) == 4 and parts[0] == 'chamado' and parts[1].isdigit()
            and parts[2] == 'documento' and parts[3].lstrip('-').isdigit()):
        return download_call(handler, banco, session, int(parts[1]), int(parts[3]))
    if len(parts) == 2 and parts[0] == 'os' and parts[1].isdigit():
        return item_detail(handler, banco, session, int(parts[1]))
    if (len(parts) == 4 and parts[0] == 'os' and parts[1].isdigit()
            and parts[2] == 'documento' and parts[3].lstrip('-').isdigit()):
        return download(handler, banco, session, int(parts[1]), int(parts[3]))
    return handler.erro('Página indisponível.', 404)


def dispatch_post(handler, banco, session, path: str, data: dict) -> None:
    from flavors.autoseg.modules.autoseg_web_navigation import MIGRATED_POST
    if path in MIGRATED_POST or path.startswith('/cliente/perfil/mcp/'):
        from flavors.autoseg.modules import client_extended_web
        return client_extended_web.dispatch_post(handler,banco,session,path,data)
    if path in ('/solicitar', '/cliente/solicitar'):
        return request_submit(handler, banco, session, data)
    if path == '/os/enderecos' or path.startswith('/os/enderecos/'):
        if not web_cookie.csrf_valid(session, str(data.get('csrf', ''))):
            return handler.erro("Formulário expirado ou sessão inválida.", 403)
        try:
            client_id = _client_customer_id(session)
            user_id = int(session.identity.id)
            if path == '/os/enderecos':
                from officina.core import prestadores_ext as ext
                with ext.db(banco) as connection:
                    connection.execute('BEGIN IMMEDIATE')
                    service_locations.resolve_or_create(
                        connection=connection, client_id=client_id, data=data,
                        user_id=user_id)
                return handler.redir('/os')
            parts = path.strip('/').split('/')
            if len(parts) == 3 and parts[2].isdigit():
                service_locations.update_for_client(banco, client_id, int(parts[2]), data)
                return handler.redir('/os')
            if (len(parts) == 4 and parts[2].isdigit() and parts[3] == 'remover'):
                service_locations.remove_for_client(banco, client_id, int(parts[2]))
                return handler.redir('/os')
            return handler.erro('Página indisponível.', 404)
        except PermissionError:
            return handler.erro('Endereço indisponível.', 403)
        except ValueError as error:
            return list_items(handler, banco, session, error=str(error), status=400)
    return handler.erro('Página indisponível.', 404)
