"""Simplified public accounts and promotion to normal client accounts.

A semi account is a provisional customer tied to a long-lived HttpOnly cookie.
It can open requests and see its current request, but never gets a sidebar or
history. Adding CPF, email and a password promotes it to the existing client
account model.
"""
from __future__ import annotations

import hashlib
import re
import secrets

from officina.core import cadastros_v9 as cad
from officina.core import prestadores_ext as ext
from flavors.autoseg.modules import accounts, auth, identity, web_session

COOKIE_NAME = "autoseg_public_account"
COOKIE_MAX_AGE = 90 * 24 * 3600
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,256}$")


def install(banco) -> None:
    with ext.db(banco) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS public_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            display_name TEXT NOT NULL,
            phone_normalized TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL DEFAULT '',
            street TEXT NOT NULL DEFAULT '',
            number TEXT NOT NULL DEFAULT '',
            complement TEXT NOT NULL DEFAULT '',
            neighborhood TEXT NOT NULL DEFAULT '',
            city TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT '',
            postal_code TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'semi' CHECK(status IN ('semi','full')),
            client_id INTEGER NOT NULL REFERENCES clientes(id),
            v9_usuario_id INTEGER NULL REFERENCES v9_usuarios(id),
            cookie_token_hash TEXT NULL UNIQUE,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            upgraded_at TEXT NULL
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_public_accounts_client ON public_accounts(client_id)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_public_accounts_status ON public_accounts(status)")


def _now() -> str:
    return ext.agora()


def _digits(value) -> str:
    return re.sub(r"\D", "", str(value or ""))


def _text(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalize_phone(value) -> str:
    digits = _digits(value)
    if not 10 <= len(digits) <= 13:
        raise ValueError("Informe um telefone válido com DDD.")
    return digits


def _validate_address(data: dict, *, required: bool = True) -> dict:
    street = _text(data.get("endereco") or data.get("street"), 220)
    number = _text(data.get("numero") or data.get("number"), 30)
    complement = _text(data.get("complemento") or data.get("complement"), 100)
    neighborhood = _text(data.get("bairro") or data.get("neighborhood"), 100)
    city = _text(data.get("cidade") or data.get("city"), 100)
    state = _text(data.get("uf") or data.get("state"), 2).upper()
    postal_code = _digits(data.get("cep") or data.get("postal_code"))
    if not required and not any((street, number, neighborhood, city, state, postal_code)):
        return {"street": "", "number": "", "complement": "",
                "neighborhood": "", "city": "", "state": "", "postal_code": ""}
    state = state or "RS"
    if len(street) < 4:
        raise ValueError("Informe rua e endereço do atendimento.")
    if not 1 <= len(number) <= 30:
        raise ValueError("Informe o número do endereço ou S/N.")
    if len(neighborhood) < 2:
        raise ValueError("Informe o bairro.")
    if len(city) < 2:
        raise ValueError("Informe a cidade.")
    if len(state) != 2 or not state.isalpha():
        raise ValueError("Informe a UF com duas letras.")
    if len(postal_code) != 8:
        raise ValueError("CEP deve ter 8 dígitos.")
    return {
        "street": street,
        "number": number,
        "complement": complement,
        "neighborhood": neighborhood,
        "city": city,
        "state": state,
        "postal_code": postal_code,
    }


validate_address = _validate_address


def _validate_name(value) -> str:
    name = _text(value, 120)
    if not 3 <= len(name) <= 120:
        raise ValueError("Informe seu nome completo.")
    return name


def _validate_email(value) -> str:
    try:
        return accounts.normalize_identifier("email", str(value or ""))
    except ValueError:
        raise ValueError("Informe um e-mail válido.") from None


def _validate_cpf(value) -> str:
    cpf = cad.digitos(value)
    if not cad.cpf_valido(cpf):
        raise ValueError("CPF inválido.")
    return cpf


def _validate_password(password: str, policy=None) -> str:
    if not isinstance(password, str) or len(password) < 4:
        raise ValueError("A senha precisa ter no mínimo 4 caracteres.")
    if len(password) > 200:
        raise ValueError("Senha muito longa.")
    return password


def _row(row) -> dict:
    return dict(row) if row is not None else None


def by_id(banco, account_id: int) -> dict | None:
    with ext.db(banco) as c:
        return _row(c.execute("SELECT * FROM public_accounts WHERE id=?", (int(account_id),)).fetchone())


def by_client(banco, client_id: int) -> dict | None:
    with ext.db(banco) as c:
        return _row(c.execute(
            "SELECT * FROM public_accounts WHERE client_id=? ORDER BY id DESC LIMIT 1",
            (int(client_id),)).fetchone())


def by_cookie_token(banco, token: str | None) -> dict | None:
    if not isinstance(token, str) or not _TOKEN_RE.fullmatch(token):
        return None
    with ext.db(banco) as c:
        return _row(c.execute(
            "SELECT * FROM public_accounts WHERE cookie_token_hash=? AND status='semi'",
            (_token_hash(token),)).fetchone())


def token_from_headers(headers) -> str | None:
    from http.cookies import CookieError, SimpleCookie
    try:
        cookies = SimpleCookie()
        cookies.load(headers.get("Cookie", ""))
        item = cookies.get(COOKIE_NAME)
        if item is None or not _TOKEN_RE.fullmatch(item.value):
            return None
        return item.value
    except (ValueError, TypeError, CookieError, AttributeError):
        return None


def from_request(handler, banco) -> dict | None:
    return by_cookie_token(banco, token_from_headers(handler.headers))


def set_cookie(token: str, secure: bool = False) -> str:
    if not _TOKEN_RE.fullmatch(token):
        raise ValueError("Invalid cookie token.")
    parts = [f"{COOKIE_NAME}={token}", "Path=/", "HttpOnly", "SameSite=Lax",
             f"Max-Age={COOKIE_MAX_AGE}"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def clear_cookie(secure: bool = False) -> str:
    parts = [f"{COOKIE_NAME}=", "Path=/", "HttpOnly", "SameSite=Lax", "Max-Age=0"]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def secure_request(headers) -> bool:
    return bool(headers.get("CF-Ray")) or str(headers.get("X-Forwarded-Proto", "")).strip().lower() == "https"


def create_semi(banco, data: dict) -> tuple[dict, str]:
    name = _validate_name(data.get("nome"))
    phone = normalize_phone(data.get("telefone"))
    token = secrets.token_urlsafe(32)
    token_hash = _token_hash(token)
    now = _now()
    with ext.db(banco) as c:
        c.execute("BEGIN IMMEDIATE")
        existing_account = c.execute(
            "SELECT id,status FROM public_accounts WHERE phone_normalized=?",
            (phone,)).fetchone()
        if existing_account:
            if existing_account["status"] == "full":
                raise ValueError("Já existe uma conta com este telefone. Entre com sua senha.")
            raise ValueError("Já existe uma conta para este telefone. Fale com a AUTOSEG pelo WhatsApp.")
        full_user = c.execute(
            """SELECT c.id FROM clientes c
               JOIN v9_usuarios u ON u.cliente_pf_id=c.id
               WHERE replace(replace(replace(replace(replace(
                   COALESCE(c.telefone,''),'(',''),')',''),'-',''),' ',''),'+','')=?
               LIMIT 1""",
            (phone,)).fetchone()
        if full_user is not None:
            raise ValueError("Já existe um cadastro completo para este telefone. Entre com sua senha.")
        client_id = None
        for candidate in c.execute("SELECT id,telefone,dados_incompletos FROM clientes ORDER BY id"):
            if _digits(candidate["telefone"]) == phone:
                if not candidate["dados_incompletos"]:
                    raise ValueError("Já existe um cadastro completo para este telefone. Entre com sua senha.")
                client_id = int(candidate["id"])
                break
        if client_id is None:
            cur = c.execute(
                """INSERT INTO clientes
                   (tipo_pessoa,documento,nome,telefone,endereco,numero,complemento,
                    bairro,cep,cidade,uf,email,status,criado_em,dados_incompletos,
                    versao,atualizado_em)
                   VALUES('Física',NULL,?,?,'','','','','','','','','Ativo',?,1,1,?)""",
                (name, phone, now, now),
            )
            client_id = int(cur.lastrowid)
        else:
            c.execute(
                """UPDATE clientes SET nome=?,atualizado_em=?,
                   versao=COALESCE(versao,1)+1 WHERE id=?""",
                (name, now, client_id),
            )
        cur = c.execute(
            """INSERT INTO public_accounts
               (display_name,phone_normalized,street,number,complement,neighborhood,
                city,state,postal_code,status,client_id,cookie_token_hash,
                created_at,updated_at)
               VALUES(?,?,'','','','','','','','semi',?,?,?,?)""",
            (name, phone, client_id, token_hash, now, now),
        )
        account = _row(c.execute("SELECT * FROM public_accounts WHERE id=?",
                                 (cur.lastrowid,)).fetchone())
    return account, token


def resume_semi(banco, *, phone: str | None = None,
                client_id: int | None = None) -> tuple[dict, str]:
    """Issue a fresh semi-account cookie token for an existing simplified account."""
    if (phone is None) == (client_id is None):
        raise ValueError('Conta simplificada inválida.')
    token = secrets.token_urlsafe(32)
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        if phone is not None:
            row = c.execute(
                'SELECT * FROM public_accounts WHERE phone_normalized=?',
                (normalize_phone(phone),)).fetchone()
        else:
            row = c.execute(
                'SELECT * FROM public_accounts WHERE client_id=? ORDER BY id LIMIT 1',
                (int(client_id),)).fetchone()
        if row is None or row['status'] != 'semi':
            raise ValueError('Conta simplificada não encontrada.')
        now = _now()
        c.execute(
            'UPDATE public_accounts SET cookie_token_hash=?, updated_at=? WHERE id=?',
            (_token_hash(token), now, int(row['id'])))
        account = _row(c.execute(
            'SELECT * FROM public_accounts WHERE id=?', (int(row['id']),)).fetchone())
    return account, token


def create_or_resume_semi(banco, data: dict) -> tuple[dict, str]:
    """Create a semi account or resume an existing semi account for the phone."""
    try:
        return create_semi(banco, data)
    except ValueError as error:
        if 'Já existe uma conta para este telefone' not in str(error):
            raise
    return resume_semi(banco, phone=data.get('telefone'))


def logout(banco, account_id: int) -> None:
    with ext.db(banco) as c:
        c.execute("UPDATE public_accounts SET cookie_token_hash=NULL, updated_at=? WHERE id=?",
                  (_now(), int(account_id)))


def _promote(banco, semi: dict, *, cpf: str, email: str, password: str,
             address: dict | None = None, actor: str = "client") -> dict:
    cpf = _validate_cpf(cpf)
    email = _validate_email(email)
    # Existing production databases may predate the optional accounts schema;
    # lazy-install it before checking account_identifiers below.
    accounts.install(banco)
    password = _validate_password(password, accounts.login_policy(banco))
    now = _now()
    with ext.db(banco) as c:
        c.execute("BEGIN IMMEDIATE")
        current = c.execute("SELECT * FROM public_accounts WHERE id=?",
                            (int(semi["id"]),)).fetchone()
        if current is None or current["status"] != "semi":
            raise ValueError("Esta conta já foi atualizada ou não existe.")
        client = c.execute("SELECT * FROM clientes WHERE id=?",
                           (int(current["client_id"]),)).fetchone()
        if client is None or client["status"] == "Inativo":
            raise ValueError("Cadastro de cliente indisponível.")
        if c.execute("SELECT 1 FROM v9_usuarios WHERE cpf=?",
                     (cpf,)).fetchone():
            raise ValueError("CPF já cadastrado. Entre com sua senha.")
        if cad.cpf_used_by_provider(c, cpf):
            raise ValueError("CPF já cadastrado. Entre com sua senha.")
        if c.execute("SELECT 1 FROM clientes WHERE documento=? AND id<>?",
                     (cpf, int(current["client_id"]))).fetchone():
            raise ValueError("CPF já cadastrado para outro cliente.")
        if c.execute("SELECT 1 FROM account_identifiers WHERE type='cpf' AND normalized=?",
                     (cpf,)).fetchone():
            raise ValueError("CPF já cadastrado. Entre com sua senha.")
        if c.execute("SELECT 1 FROM account_identifiers WHERE type='email' AND normalized=?",
                     (email,)).fetchone():
            raise ValueError("E-mail já usado por outra conta.")
        candidate = {**(address or {})}
        if not any(str(candidate.get(k) or "").strip() for k in
                   ("endereco", "street", "cep", "postal_code", "cidade", "city")):
            latest = c.execute(
                """SELECT r.street, r.number, r.complement, r.neighborhood,
                          r.city, r.state, r.postal_code
                     FROM public_service_request_links l
                     JOIN public_service_requests r ON r.id=l.request_id
                    WHERE l.client_id=? ORDER BY r.id DESC LIMIT 1""",
                (int(current["client_id"]),)).fetchone()
            if latest is not None:
                candidate = {
                    "street": latest["street"], "number": latest["number"],
                    "complement": latest["complement"],
                    "neighborhood": latest["neighborhood"], "city": latest["city"],
                    "state": latest["state"], "postal_code": latest["postal_code"],
                }
        address = _validate_address(candidate, required=False)
        password_hash = ext.senha_hash(password, min_length=4)
        user_cur = c.execute(
            """INSERT INTO v9_usuarios
               (nome,cpf,telefone,email,senha_hash,criado_em,cliente_pf_id,
                perfil_completo,endereco,numero,bairro,cidade,uf,cep)
               VALUES(?,?,?,?,?,?,?,1,?,?,?,?,?,?)""",
            (current["display_name"], cpf, current["phone_normalized"], email,
             password_hash, now, int(current["client_id"]),
             address["street"], address["number"], address["neighborhood"],
             address["city"], address["state"], address["postal_code"]),
        )
        uid = int(user_cur.lastrowid)
        c.execute(
            """UPDATE clientes SET tipo_pessoa='Física',documento=?,nome=?,
               telefone=?,email=?,endereco=?,numero=?,complemento=?,bairro=?,
               cep=?,cidade=?,uf=?,dados_incompletos=0,atualizado_em=?,
               versao=COALESCE(versao,1)+1 WHERE id=?""",
            (cpf, current["display_name"], current["phone_normalized"], email,
             address["street"], address["number"], address["complement"],
             address["neighborhood"], address["postal_code"], address["city"],
             address["state"], now, int(current["client_id"])),
        )
        c.execute(
            """UPDATE public_accounts SET email=?,street=?,number=?,complement=?,
               neighborhood=?,city=?,state=?,postal_code=?,status='full',
               cookie_token_hash=NULL, v9_usuario_id=?,upgraded_at=?,updated_at=? WHERE id=?""",
            (email, address["street"], address["number"], address["complement"],
             address["neighborhood"], address["city"], address["state"],
             address["postal_code"], uid, now, now, int(current["id"])),
        )
    # Reuse the canonical legacy migration to create accounts/account_links/identifiers.
    accounts.migrate_legacy(banco, dry_run=False)
    account = accounts.find_client_account_by_legacy_user(banco, uid)
    if account is None:
        raise ValueError("Conta do cliente indisponível.")
    try:
        accounts.sync_client_pf_link(banco, account.id, uid)
    except PermissionError:
        pass
    return {"public_account_id": int(semi["id"]), "v9_usuario_id": uid,
            "client_id": int(semi["client_id"]), "cpf": cpf, "email": email}


def upgrade_self(banco, semi: dict, data: dict) -> dict:
    return _promote(
        banco, semi,
        cpf=str(data.get("cpf") or ""),
        email=str(data.get("email") or ""),
        password=str(data.get("senha") or ""),
        address=data,
    )


def upgrade_provider(banco, client_id: int, data: dict) -> dict:
    semi = by_client(banco, client_id)
    if semi is None:
        raise ValueError("Este cliente não possui conta simplificada.")
    password = str(data.get("senha") or "")
    generated = False
    if not password:
        password = secrets.token_urlsafe(18) + "a7"
        generated = True
    result = _promote(
        banco, semi,
        cpf=str(data.get("cpf") or ""),
        email=str(data.get("email") or ""),
        password=password,
        address={**semi, **{k: data.get(k) for k in
                            ("endereco", "numero", "complemento", "bairro",
                             "cidade", "uf", "cep") if data.get(k)}},
    )
    result["generated_password"] = password if generated else ""
    return result


def full_session_token(banco, public_account_or_id) -> str | None:
    semi = (public_account_or_id if isinstance(public_account_or_id, dict)
            else by_id(banco, public_account_or_id))
    if not semi or semi["status"] != "full" or not semi.get("v9_usuario_id"):
        return None
    user_id = int(semi["v9_usuario_id"])
    with ext.db(banco) as c:
        row = c.execute("SELECT cpf FROM v9_usuarios WHERE id=? AND ativo=1",
                        (user_id,)).fetchone()
    if row is None:
        return None
    account = accounts.find_client_account_by_legacy_user(banco, user_id)
    if account is None:
        return None
    ident = accounts.identity_for_account(banco, account.id)
    membership = accounts.membership_for_account(banco, account.id)
    if (ident is None or membership is None or ident.kind != "client"
            or int(ident.id) != user_id):
        return None
    principal = identity.to_principal(ident, membership)
    credential = web_session.current_credential(banco, "account", account.id, ident)
    if not principal.active or not credential:
        return None
    token, _session = web_session.create(
        banco, account.id, ident, membership, principal, credential, "account")
    return token

