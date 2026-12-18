"""Unified-shell presentation for authenticated customer profile/PJ/quotes.

Only renders content fragments; business rules and SQL remain in services.
"""
from __future__ import annotations
from html import escape
from urllib.parse import parse_qs, urlsplit

from flavors.autoseg.modules import client_features as features, client_service, officina_web
from flavors.autoseg.modules import web_cookie, web_session, mcp_api


def _e(value):
    return escape(str(value if value is not None else ''), quote=True)


def _field(label, name, value='', required=False, typ='text'):
    return (f'<label for="{_e(name)}">{_e(label)}</label>'
            f'<input id="{_e(name)}" name="{_e(name)}" type="{_e(typ)}" '
            f'value="{_e(value)}" {"required" if required else ""}>')


def _select(label, name, values):
    return f'<label for="{_e(name)}">{_e(label)}</label><select id="{_e(name)}" name="{_e(name)}">' + ''.join(
        f'<option value="{_e(a)}">{_e(b)}</option>' for a,b in values) + '</select>'


def _form(session, action, fields, button):
    return (f'<form method="post" action="{_e(action)}">{web_cookie.csrf_input(session)}'
            + fields + f'<button type="submit">{_e(button)}</button></form>')


def _page(handler, session, title, body, error=''):
    notice = f'<p role="alert" class="bad">{_e(error)}</p>' if error else ''
    return officina_web.page(handler, title, '<section class="card">'+notice+body+'</section>', session)


def _params(handler):
    return parse_qs(urlsplit(handler.path).query)


def _param(handler, name, default=''):
    return _params(handler).get(name,[default])[0]


def profile(handler, banco, session, error='', new_token=''):
    data=features.profile(banco, session)
    columns=(('Nome completo','nome',True),('Telefone com DDD','telefone',True),
             ('E-mail','email',True),('Rua / avenida / endereço','endereco',True),
             ('Número (ou S/N)','numero',True),('Bairro (opcional)','bairro',False),
             ('Cidade','cidade',True),('UF','uf',True),('CEP (opcional)','cep',False))
    inputs=''.join(_field(label,key,data.get(key,''),required,
                          'email' if key=='email' else 'text')
                   for label,key,required in columns)
    notice = f'<p role="alert" class="bad">{_e(error)}</p>' if error else ''
    body=(
        '<section class="card">'+notice+
        '<h2>Complete o perfil PF</h2><p>Antes de abrir uma OS particular, informe telefone, e-mail e endereço. '
        'Para chamados de condomínios e empresas, basta entrar com CPF e senha.</p>'
        +_form(session,'/cliente/perfil',inputs,'Salvar meus dados')
        +'<p><a href="/cliente/senha">Alterar minha senha</a></p></section>')
    try:
        owner=mcp_api.owner_from_session(banco, session)
        body+=mcp_api.render_card(banco, owner, action_base='/cliente/perfil/mcp',
                                  csrf_html=web_cookie.csrf_input(session),
                                  new_token=new_token)
    except PermissionError:
        pass
    return officina_web.page(handler,'Meus dados para atendimento particular',body,session)


def password(handler, banco, session, error=''):
    fields=''.join(_field(label,key,required=True,typ='password') for label,key in (
        ('Senha atual','senha_atual'),
        ('Nova senha (mínimo 4 caracteres)','nova_senha'),
        ('Confirmar nova senha','confirmar_senha')))
    return _page(handler,session,'Alterar minha senha',
        '<h2>Segurança da conta</h2><p>Você só pode alterar a senha da própria conta. '
        'As demais sessões serão encerradas após a mudança.</p>'
        +_form(session,'/cliente/senha',fields,'Alterar minha senha'),error)


def quote(handler,banco,session):
    services=features.quote_services(banco,session)
    if not services:return _page(handler,session,'Solicitar orçamento',
        '<h2>Serviços disponíveis</h2><p>Ainda não há serviços com valores cadastrados. Consulte a AUTOSEG.</p>')
    rows=''.join('<li>'+_e(s['nome'])+' — '+_e(v)+' (estimado por unidade)</li>'
                 for s,v in services)
    fields=(_select('Serviço','servico_id',((s['id'],s['nome']) for s,v in services))
       +_field('Quantidade (de 1 a 20)','quantidade','1',True))
    return _page(handler,session,'Orçamento estimativo',
        '<h2>Serviços e valores</h2><ul>'+rows+'</ul>'
        '<p>O valor é calculado com base no catálogo e pode mudar após vistoria.</p>'
        +_form(session,'/cliente/orcamento/pdf',fields,'Gerar orçamento em PDF'))


def responsible_history(handler,banco,session):
    org=int(_param(handler,'org','0'))
    data=features.organization_history(banco,session,org)
    rows=''.join('<tr><td>'+_e(item['numero_os'])+'</td><td>'+_e(item['descricao'])+
         '</td><td>'+_e(item['status'])+'</td><td>'+_e(item['solicitante'] or 'Abertura administrativa / prestador')+
         '</td><td><a href="/cliente/organizacao/'+str(org)+'/os/'+str(item['id'])+
         '/pdf">Relatório PDF</a></td></tr>' for item in data['os'])
    return _page(handler,session,'Histórico da organização',
        '<h2>Todas as ordens de serviço — '+_e(data['organizacao']['nome'])+'</h2>'
        '<p>Inclui solicitações do síndico, dos condôminos, dos funcionários e OS criadas pelo prestador.</p>'
        '<table><thead><tr><th>OS</th><th>Descrição</th><th>Situação</th><th>Solicitante</th><th>PDF</th></tr></thead><tbody>'+rows+'</tbody></table>')


def extra_home(banco,session):
    p=features.profile(banco,session)
    responsible=features.approved_organizations(banco,session)
    body='<section class="card"><h2>Minha conta</h2>'
    body+='<p>'+_e(p.get('nome') or 'Você está conectado(a)')+'</p>'
    for name,url in (('Editar meus dados','/cliente/perfil'),('Alterar minha senha','/cliente/senha'),
                     ('Orçamento estimativo em PDF','/cliente/orcamento')):
        body+=f'<p><a href="{url}">{_e(name)}</a></p>'
    for org in responsible:
        body+=f'<p><a href="/cliente/sindico?org={org["id"]}">Consultar todas as OS — {_e(org["nome"])}</a></p>'
    return body+'</section>'


_GET = {'/cliente/perfil': profile, '/cliente/senha': password,
        '/cliente/orcamento':quote,
        '/cliente/sindico':responsible_history,
        '/cliente/os/nova':lambda h,b,s: _page(h,s,'Nova OS particular',
              '<p>Para solicitar atendimento particular, complete primeiro seu perfil.</p>'
              '<p><a href="/solicitar">Solicitar serviço</a></p>')}


def dispatch_get(handler,banco,session,path):
    if path in _GET:
        return _GET[path](handler,banco,session)
    parts=path.strip('/').split('/')
    try:
        if len(parts)==4 and parts[:2]==['cliente','os'] and parts[2].isdigit() and parts[3]=='pdf':
            return _download(handler, features.report_for_work(banco,session,int(parts[2])))
        if len(parts)==3 and parts[:2]==['cliente','nota'] and parts[2].isdigit():
            return _download(handler, features.invoice_by_id(banco,session,int(parts[2])))
        if len(parts)==4 and parts[:2]==['cliente','chamado'] and parts[2].isdigit() and parts[3]=='pdf':
            return _download(handler, features.report_for_call(banco,session,int(parts[2])))
        if (len(parts)==6 and parts[:2]==['cliente','organizacao'] and parts[2].isdigit()
                and parts[3]=='os' and parts[4].isdigit() and parts[5]=='pdf'):
            return _download(handler, features.report_for_organization(banco,session,int(parts[2]),int(parts[4])))
    except (PermissionError,ValueError,TypeError):
        return handler.erro('Documento indisponível.',404)
    return handler.erro('Página indisponível.',404)


def _download(handler, result):
    content,mime,filename=result
    return handler.send_bytes(content,mime,filename=filename)


def dispatch_post(handler,banco,session,path,data):
    if not web_cookie.csrf_valid(session,str(data.get('csrf',''))):
        return handler.erro('Formulário expirado ou sessão inválida.',403)
    try:
        if path=='/cliente/perfil':
            features.update_profile(banco,session,data)
            return handler.redir('/cliente/perfil')
        if path=='/cliente/perfil/mcp/criar':
            try:
                owner=mcp_api.owner_from_session(banco, session)
                _key_id, token = mcp_api.create_token(banco, owner, str(data.get('nome','')))
            except (ValueError, PermissionError) as error:
                return profile(handler, banco, session, error=str(error))
            return profile(handler, banco, session, new_token=token)
        parts=path.strip('/').split('/')
        if (len(parts)==5 and parts[:4]==['cliente','perfil','mcp','revogar']
                and parts[4].isdigit()):
            try:
                owner=mcp_api.owner_from_session(banco, session)
                mcp_api.revoke_token(banco, owner, int(parts[4]))
            except (ValueError, PermissionError) as error:
                return profile(handler, banco, session, error=str(error))
            return handler.redir('/cliente/perfil')
        if path=='/cliente/senha':
            features.change_password(banco,session,data)
            # Sessions are invalidated by credential fingerprint on next use;
            # revoke the current token now for immediate consistency.
            web_session.revoke(banco,web_cookie.token_from_headers(handler.headers))
            return handler.redir('/login',web_cookie.clear_cookie(secure=web_cookie.secure_request(handler.headers)))
        if path=='/cliente/orcamento/pdf':
            return _download(handler,features.quote_pdf(banco,session,data))
        if path=='/cliente/os/nova':
            from flavors.autoseg.modules import client_web
            return client_web.request_submit(handler,banco,session,data)
    except ValueError as error:
        return handler.erro(str(error),409)
    except PermissionError:
        return handler.erro('Recurso indisponível.',403)
    return handler.erro('Página indisponível.',404)
