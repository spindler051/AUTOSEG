"""Casos de uso da conta pessoal e do atendimento PF (v9.4).

Sem dependência HTTP ou de interface gráfica. Preserva cliente legado/OS e não vincula
CPF informado na internet a OS históricas sem comprovação de titularidade.
"""
import re
import sqlite3
from officina.core import prestadores_ext as ext
from officina.core import cadastros_v9 as cad
def criar_conta(banco, cpf, senha):
    """Cadastro mínimo: CPF + senha; identidade pessoal compartilhada PF/PJ."""
    cpf = cad.digitos(cpf)
    if not cad.cpf_valido(cpf):
        raise ValueError('CPF inválido.')
    if len(senha) < 4:
        raise ValueError('A senha deve ter pelo menos 4 caracteres.')
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT id FROM v9_usuarios WHERE cpf=?',(cpf,)).fetchone():
            raise ValueError('CPF já cadastrado. Entre com sua senha.')
        if cad.cpf_used_by_provider(c, cpf):
            raise ValueError('CPF já cadastrado. Entre com sua senha.')
        cur=c.execute('''INSERT INTO v9_usuarios(nome,cpf,telefone,email,senha_hash,criado_em,perfil_completo)
                         VALUES(?,?,?,?,?,?,0)''',
                      ('Cadastro '+cpf[-4:],cpf,'','',ext.senha_hash(senha, min_length=4),ext.agora()))
        return cur.lastrowid


def obter_perfil(banco,uid):
    with ext.db(banco) as c:
        v=c.execute('SELECT * FROM v9_usuarios WHERE id=? AND ativo=1',(uid,)).fetchone()
    if not v:raise PermissionError('Conta não encontrada ou inativa.')
    return dict(v)


def perfil_pronto(p):
    p=dict(p)
    return bool(p.get('perfil_completo') and all(str(p.get(k) or '').strip() for k in
                ('nome','telefone','email','endereco','numero','cidade','uf')))


def atualizar_perfil(banco,uid,d):
    nome=str(d.get('nome','')).strip()
    telefone=cad.digitos(d.get('telefone',''))
    email=str(d.get('email','')).strip().lower()
    endereco=str(d.get('endereco','')).strip()
    numero=str(d.get('numero','')).strip()
    bairro=str(d.get('bairro','')).strip()
    cidade=str(d.get('cidade','')).strip()
    uf=str(d.get('uf','')).strip().upper()
    cep=cad.digitos(d.get('cep',''))
    if not 3 <= len(nome) <= 120:raise ValueError('Informe seu nome completo.')
    if not 10 <= len(telefone) <= 13:raise ValueError('Informe seu telefone com DDD.')
    if len(email)>180 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):
        raise ValueError('Informe um e-mail válido.')
    if not 4 <= len(endereco) <= 220:raise ValueError('Informe a rua e o endereço do atendimento.')
    if not 1 <= len(numero) <= 20:raise ValueError('Informe o número do endereço ou S/N.')
    if not 2 <= len(cidade) <= 100:raise ValueError('Informe a cidade.')
    if len(uf)!=2 or not uf.isalpha():raise ValueError('Informe a UF com duas letras.')
    if len(bairro)>100:raise ValueError('Bairro muito longo.')
    if cep and len(cep)!=8:raise ValueError('CEP deve ter 8 dígitos.')
    dados=(nome,telefone,email,endereco,numero,bairro,cidade,uf,cep)
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        p=c.execute('SELECT cliente_pf_id FROM v9_usuarios WHERE id=? AND ativo=1',(uid,)).fetchone()
        if not p:raise PermissionError('Conta não encontrada.')
        c.execute('''UPDATE v9_usuarios SET nome=?,telefone=?,email=?,endereco=?,numero=?,
                     bairro=?,cidade=?,uf=?,cep=?,perfil_completo=1 WHERE id=?''',(*dados,uid))
        if p['cliente_pf_id']:
            c.execute('''UPDATE clientes SET nome=?,telefone=?,email=?,endereco=?,numero=?,
                        bairro=?,cidade=?,uf=?,cep=? WHERE id=? AND tipo_pessoa='Física' ''',
                      (*dados,p['cliente_pf_id']))
    return obter_perfil(banco,uid)


def listar_os_pf(banco,uid):
    p=obter_perfil(banco,uid)
    if not p['cliente_pf_id']:return []
    with ext.db(banco) as c:
        return c.execute('''SELECT id,numero_os,status,descricao,data_abertura FROM ordens_servico
                            WHERE cliente_id=? ORDER BY id DESC LIMIT 100''',(p['cliente_pf_id'],)).fetchall()


def _garantir_perfil_pf_em_transacao(c, uid):
    p=c.execute('SELECT * FROM v9_usuarios WHERE id=? AND ativo=1',(uid,)).fetchone()
    if not p or not perfil_pronto(p):raise ValueError('Complete nome, telefone, e-mail e endereço antes de solicitar uma OS particular.')
    cid=p['cliente_pf_id']
    if cid:
        cl=c.execute("SELECT id FROM clientes WHERE id=? AND tipo_pessoa='Física' AND status!='Inativo'",(cid,)).fetchone()
        if not cl:raise ValueError('Seu cadastro PF está indisponível. Solicite atendimento à AUTOSEG.')
    else:
        cols={r['name'] for r in c.execute('PRAGMA table_info(clientes)')}
        valores={'tipo_pessoa':'Física','documento':p['cpf'],'nome':p['nome'],
                 'telefone':p['telefone'],'email':p['email'],'endereco':p['endereco'],
                 'numero':p['numero'],'bairro':p['bairro'],'cidade':p['cidade'],
                 'uf':p['uf'],'cep':p['cep'],'status':'Ativo','criado_em':ext.agora()}
        ks=[k for k in valores if k in cols]
        cur=c.execute(f'INSERT INTO clientes({",".join(ks)}) VALUES({",".join("?" for _ in ks)})',[valores[k] for k in ks])
        cid=cur.lastrowid
        c.execute('UPDATE v9_usuarios SET cliente_pf_id=? WHERE id=?',(cid,uid))
    return cid


def garantir_perfil_pf(banco, uid):
    """Ensure the caller's own PF profile without creating a work order."""
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        return _garantir_perfil_pf_em_transacao(c, uid)


def registrar_os_pf(banco,uid,descricao,urgencia='Normal'):
    """Primeiro cria cliente PF próprio; nunca associa automaticamente ao cadastro antigo por CPF."""
    from officina.core import atendimento_os as aten
    from officina.core.banco import proximo_numero_os
    descricao=str(descricao).strip()
    if not 10<=len(descricao)<=2000:raise ValueError('Descreva o serviço (10 a 2.000 caracteres).')
    if urgencia not in ('Normal','Alta','Baixa'):raise ValueError('Urgência inválida.')
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        cid=_garantir_perfil_pf_em_transacao(c, uid)
        numero_os=proximo_numero_os(c.cursor())
        dados={'numero_os':numero_os,'cliente_id':cid,'data_abertura':ext.agora(),
               'descricao':descricao,'valor_mao_obra':0,'valor_materiais':0,
               'valor_total':0,'forma_pagamento':'','status':'Aberta',
               'origem':'Portal','urgencia':urgencia,'criado_em':ext.agora(),
               'observacoes':'Solicitação PF pelo portal pessoal; perfil completo.', 'tecnico':''}
        cols={r['name'] for r in c.execute('PRAGMA table_info(ordens_servico)')}
        ks=[k for k in dados if k in cols]
        oid=c.execute(f'INSERT INTO ordens_servico({",".join(ks)}) VALUES({",".join("?" for _ in ks)})',
                      [dados[k] for k in ks]).lastrowid
        aten.registrar_solicitacao(c,oid,cid,descricao,dados['observacoes'],'Portal PF')
        ext.evento(c,oid,'Solicitação PF',f'Conta pessoal #{uid} solicitou atendimento. Urgência: {urgencia}',ator='Cliente')
        return oid


def obter_os_pf(banco,uid,os_id):
    """OS particular do próprio usuário (nunca de outro CPF)."""
    p=obter_perfil(banco,uid)
    if not p.get('cliente_pf_id'):return None
    with ext.db(banco) as c:
        return c.execute('''SELECT id,numero_os,status,descricao,data_abertura
                            FROM ordens_servico WHERE id=? AND cliente_id=?''',
                         (os_id,p['cliente_pf_id'])).fetchone()


def obter_chamado(banco,uid,chamado_id):
    """Chamado do próprio usuário, com a organização e a OS quando já convertida."""
    with ext.db(banco) as c:
        return c.execute('''SELECT h.id,h.status,h.descricao,h.unidade,h.papel,h.criado_em,h.os_id,
                                   h.solicitante_nome,o.nome organizacao,o.tipo,os.numero_os
                            FROM v9_chamados h JOIN v9_organizacoes o ON o.id=h.organizacao_id
                            LEFT JOIN ordens_servico os ON os.id=h.os_id
                            WHERE h.id=? AND h.usuario_id=?''',(chamado_id,uid)).fetchone()



def validar_senha_forte(senha):
    senha = str(senha or '')
    if len(senha) < 4:
        raise ValueError('A nova senha deve ter pelo menos 4 caracteres.')
    if len(senha) > 200:
        raise ValueError('A nova senha é longa demais.')
    return senha


def alterar_senha(banco, uid, senha_atual, nova_senha, confirmar):
    """Altera a senha do próprio usuário e retorna o novo hash.

    O hash novo invalida automaticamente as sessões antigas, pois a sessão
    guarda o hash vigente e é comparada a cada requisição em v9.sessao.
    """
    atual = str(senha_atual or '')
    nova = validar_senha_forte(nova_senha)
    if not atual:
        raise ValueError('Informe a senha atual.')
    if nova != str(confirmar or ''):
        raise ValueError('A confirmação da nova senha não corresponde.')
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        u = c.execute('SELECT senha_hash FROM v9_usuarios WHERE id=? AND ativo=1', (uid,)).fetchone()
        if not u:
            raise PermissionError('Conta não encontrada ou inativa.')
        if not ext.verificar_senha(atual, u['senha_hash']):
            raise ValueError('Senha atual incorreta.')
        if ext.verificar_senha(nova, u['senha_hash']):
            raise ValueError('A nova senha deve ser diferente da senha atual.')
        novo_hash = ext.senha_hash(nova, min_length=4)
        c.execute('UPDATE v9_usuarios SET senha_hash=? WHERE id=?', (novo_hash, uid))
        try:
            c.execute('''INSERT INTO v9_historico_clientes(cliente_id,origem_id,acao,descricao,autor,criado_em)
                         VALUES(NULL,?,?,?,?,?)''',
                      (uid, 'Senha alterada', 'Alteração feita pelo próprio cliente.', 'Conta PF', ext.agora()))
        except Exception:
            pass
    return novo_hash
