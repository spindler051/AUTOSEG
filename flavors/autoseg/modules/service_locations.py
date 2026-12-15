"""Customer service-location book and lightweight condominium deduplication.

One person can keep a personal address and one or more condominium/company
addresses without a second account type. A condominium address points to an
existing or provisional PJ customer record in ``clientes``/``v9_organizacoes``;
linking a person to that location only allows opening their own requests. It
never grants organization-wide visibility (that remains an explicit appointment
in ``v9_responsaveis``/approved ``v9_vinculos``).
"""
from __future__ import annotations

from contextlib import nullcontext
import re
import sqlite3
import unicodedata
from typing import Any

from officina.core import cadastros_v9 as cad
from officina.core import prestadores_ext as ext
from flavors.autoseg.modules import public_accounts

_LOCATION_TYPES = ('Condomínio', 'Empresa')


def _now() -> str:
    return ext.agora()


def _text(value: Any, limit: int) -> str:
    return ' '.join(str(value or '').split())[:int(limit)]


def _digits(value: Any) -> str:
    return re.sub(r'\D', '', str(value or ''))


def _fold(value: Any) -> str:
    text = unicodedata.normalize('NFKD', str(value or ''))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r'[^a-z0-9]+', ' ', text.casefold())
    return ' '.join(text.split())


def _email(value: Any) -> str:
    text = _text(value, 180).casefold()
    if text and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', text):
        raise ValueError('Informe um e-mail válido para a administradora/imobiliária.')
    return text


def _table_exists(connection, name: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _column_names(connection, name: str) -> set[str]:
    if not _table_exists(connection, name):
        return set()
    return {str(row['name']) for row in connection.execute(f'PRAGMA table_info({name})')}


def install(banco: str) -> None:
    """Install additive schema and the optional request-link location column."""
    with ext.db(banco) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS service_locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL REFERENCES clientes(id),
            organization_id INTEGER NULL,
            is_condominium INTEGER NOT NULL DEFAULT 0 CHECK(is_condominium IN (0,1)),
            location_type TEXT NOT NULL DEFAULT 'Condomínio'
                CHECK(location_type IN ('Condomínio','Empresa')),
            condominium_name TEXT NOT NULL DEFAULT '',
            cnpj TEXT NOT NULL DEFAULT '',
            billing_email TEXT NOT NULL DEFAULT '',
            contact_name TEXT NOT NULL DEFAULT '',
            contact_phone TEXT NOT NULL DEFAULT '',
            street TEXT NOT NULL,
            number TEXT NOT NULL,
            complement TEXT NOT NULL DEFAULT '',
            neighborhood TEXT NOT NULL DEFAULT '',
            city TEXT NOT NULL,
            state TEXT NOT NULL,
            postal_code TEXT NOT NULL,
            address_key TEXT NOT NULL,
            base_key TEXT NOT NULL DEFAULT '',
            name_key TEXT NOT NULL DEFAULT '',
            created_by_client_id INTEGER NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS service_location_links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER NOT NULL REFERENCES service_locations(id) ON DELETE CASCADE,
            client_id INTEGER NOT NULL REFERENCES clientes(id) ON DELETE CASCADE,
            label TEXT NOT NULL DEFAULT '',
            is_default INTEGER NOT NULL DEFAULT 0 CHECK(is_default IN (0,1)),
            created_at TEXT NOT NULL,
            UNIQUE(location_id, client_id)
        )""")
        c.execute('CREATE INDEX IF NOT EXISTS idx_service_locations_customer ON service_locations(customer_id)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_service_locations_address_key ON service_locations(address_key)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_service_locations_base_key ON service_locations(base_key)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_service_locations_cnpj ON service_locations(cnpj)')
        c.execute('CREATE INDEX IF NOT EXISTS idx_service_location_links_client ON service_location_links(client_id)')
        c.execute("""CREATE TABLE IF NOT EXISTS service_location_requests (
            request_id INTEGER PRIMARY KEY REFERENCES public_service_requests(id) ON DELETE CASCADE,
            location_id INTEGER NOT NULL REFERENCES service_locations(id),
            created_at TEXT NOT NULL
        )""")
        c.execute('CREATE INDEX IF NOT EXISTS idx_service_location_requests_location '
                  'ON service_location_requests(location_id)')


def normalize_address(address: dict) -> tuple[str, str]:
    street = _fold(address.get('street'))
    number = _fold(address.get('number'))
    complement = _fold(address.get('complement'))
    city = _fold(address.get('city'))
    state = str(address.get('state') or '').strip().upper()
    cep = _digits(address.get('postal_code'))
    base = '|'.join((cep, street, number, city, state))
    exact = '|'.join((cep, street, number, complement, city, state))
    return exact, base


def parse_address(data: dict) -> dict:
    return public_accounts.validate_address(data or {})


def parse_condominium(data: dict) -> dict:
    raw = str(data.get('is_condominium') or '').strip().lower()
    is_condo = raw in ('1', 'on', 'true', 'sim', 'yes')
    location_type = _text(data.get('condo_type') or data.get('location_type'), 20) or 'Condomínio'
    if location_type not in _LOCATION_TYPES:
        location_type = 'Condomínio'
    name = _text(data.get('condo_name') or data.get('condominium_name'), 160)
    cnpj = _digits(data.get('condo_cnpj') or data.get('cnpj'))
    if cnpj and not cad.cnpj_valido(cnpj):
        raise ValueError('CNPJ inválido. Corrija o número ou deixe em branco.')
    phone = _digits(data.get('condo_contact_phone'))
    if phone and not 10 <= len(phone) <= 13:
        raise ValueError('Informe o telefone do contato com DDD ou deixe em branco.')
    return {
        'is_condominium': bool(is_condo),
        'location_type': location_type,
        'condominium_name': name,
        'cnpj': cnpj,
        'billing_email': _email(data.get('condo_email')),
        'contact_name': _text(data.get('condo_contact_name'), 120),
        'contact_phone': phone,
        'label': _text(data.get('label'), 60),
    }


def _location_from_row(row) -> dict:
    return {
        'id': int(row['id']),
        'location_id': int(row['id']),
        'customer_id': int(row['customer_id']),
        'organization_id': (int(row['organization_id'])
                            if row['organization_id'] is not None else None),
        'is_condominium': bool(row['is_condominium']),
        'location_type': str(row['location_type'] or 'Condomínio'),
        'condominium_name': str(row['condominium_name'] or ''),
        'cnpj': str(row['cnpj'] or ''),
        'billing_email': str(row['billing_email'] or ''),
        'contact_name': str(row['contact_name'] or ''),
        'contact_phone': str(row['contact_phone'] or ''),
        'street': str(row['street'] or ''),
        'number': str(row['number'] or ''),
        'complement': str(row['complement'] or ''),
        'neighborhood': str(row['neighborhood'] or ''),
        'city': str(row['city'] or ''),
        'state': str(row['state'] or ''),
        'postal_code': str(row['postal_code'] or ''),
        'address_key': str(row['address_key'] or ''),
        'base_key': str(row['base_key'] or ''),
        'name_key': str(row['name_key'] or ''),
        'created_by_client_id': (int(row['created_by_client_id'])
                                 if row['created_by_client_id'] is not None else None),
        'label': str(row['label'] or ''),
        'is_default': bool(row['is_default']),
        'link_id': int(row['link_id']),
    }


_SELECT_LOCATION = """
SELECT loc.*, lnk.id AS link_id, lnk.label, lnk.is_default
  FROM service_locations loc
  JOIN service_location_links lnk ON lnk.location_id = loc.id
"""


def list_for_client(banco: str, client_id: int, *, connection=None) -> list[dict]:
    if not client_id:
        return []
    try:
        with (nullcontext(connection) if connection is not None else ext.db(banco)) as c:
            if not _table_exists(c, 'service_locations'):
                return []
            rows = c.execute(
                _SELECT_LOCATION + ' WHERE lnk.client_id=? '
                'ORDER BY lnk.is_default DESC, loc.id DESC LIMIT 30',
                (int(client_id),)).fetchall()
        return [_location_from_row(row) for row in rows]
    except Exception:
        return []


def get_for_client(banco: str, client_id: int, location_id: int, *, connection=None) -> dict | None:
    if not client_id:
        return None
    try:
        with (nullcontext(connection) if connection is not None else ext.db(banco)) as c:
            if not _table_exists(c, 'service_locations'):
                return None
            row = c.execute(
                _SELECT_LOCATION + ' WHERE lnk.client_id=? AND loc.id=?',
                (int(client_id), int(location_id))).fetchone()
        return _location_from_row(row) if row else None
    except (TypeError, ValueError):
        return None


def _location_by_id(c, location_id: int) -> dict | None:
    row = c.execute('SELECT * FROM service_locations WHERE id=?', (int(location_id),)).fetchone()
    return dict(row) if row else None


def _link_location(c, *, location_id: int, client_id: int, label: str = '',
                   is_default: bool | None = None) -> None:
    existing = c.execute(
        'SELECT id,label FROM service_location_links WHERE location_id=? AND client_id=?',
        (int(location_id), int(client_id))).fetchone()
    if existing is not None:
        if label and not str(existing['label'] or '').strip():
            c.execute('UPDATE service_location_links SET label=? WHERE id=?',
                      (label, int(existing['id'])))
        return
    if is_default is None:
        count = c.execute('SELECT COUNT(*) FROM service_location_links WHERE client_id=?',
                          (int(client_id),)).fetchone()[0]
        is_default = int(count) == 0
    c.execute(
        'INSERT INTO service_location_links(location_id,client_id,label,is_default,created_at) '
        'VALUES(?,?,?,?,?)',
        (int(location_id), int(client_id), label, 1 if is_default else 0, _now()))


def _label_for(condo: dict, address: dict) -> str:
    if condo.get('label'):
        return condo['label']
    if condo.get('is_condominium'):
        return condo.get('condominium_name') or condo.get('location_type') or 'Condomínio'
    return 'Casa'


def _sync_customer_contact_fields(c, customer_id: int, condo: dict, address: dict, *,
                                  overwrite: bool) -> None:
    columns = _column_names(c, 'clientes')
    if not columns:
        return
    assignments = []
    values = []
    candidates = {
        'endereco': address['street'],
        'numero': address['number'],
        'complemento': address['complement'],
        'bairro': address['neighborhood'],
        'cidade': address['city'],
        'uf': address['state'],
        'cep': address['postal_code'],
        'sindico_nome': condo.get('contact_name') or '',
        'sindico_telefone': condo.get('contact_phone') or '',
        'administradora_email': condo.get('billing_email') or '',
    }
    row = c.execute('SELECT * FROM clientes WHERE id=?', (int(customer_id),)).fetchone()
    if row is None:
        return
    keys = set(row.keys())
    for column, value in candidates.items():
        if column not in keys or value in (None, ''):
            continue
        current = str(row[column] or '').strip()
        if overwrite or not current:
            assignments.append(f'{column}=?')
            values.append(value)
    if not assignments:
        return
    if 'atualizado_em' in keys:
        assignments.append('atualizado_em=?')
        values.append(_now())
    if 'versao' in keys:
        assignments.append('versao=COALESCE(versao,1)+1')
    c.execute(f'UPDATE clientes SET {", ".join(assignments)} WHERE id=?',
              (*values, int(customer_id)))


def _find_customer_by_document(c, cnpj: str):
    if not cnpj:
        return None
    return c.execute(
        """SELECT id,nome,tipo_pessoa FROM clientes
            WHERE tipo_pessoa='Jurídica' AND status!='Inativo'
              AND replace(replace(replace(COALESCE(documento,''),'.',''),'/',''),'-','')=?
            ORDER BY id LIMIT 1""", (cnpj,)).fetchone()


def _find_customer_by_name_city(c, name: str, city: str):
    if not name:
        return None
    key = _fold(name)
    city_key = _fold(city)
    rows = c.execute(
        """SELECT id,nome,cidade,tipo_pessoa FROM clientes
            WHERE tipo_pessoa='Jurídica' AND status!='Inativo'""").fetchall()
    for row in rows:
        if _fold(row['nome']) == key and (not city_key or _fold(row['cidade']) == city_key):
            return row
    return None


def _find_organization(c, cnpj: str, name: str, city: str):
    if not _table_exists(c, 'v9_organizacoes'):
        return None
    if cnpj:
        row = c.execute(
            """SELECT * FROM v9_organizacoes
                WHERE cnpj=? AND mesclado_em IS NULL ORDER BY id LIMIT 1""",
            (cnpj,)).fetchone()
        if row:
            return row
    if name:
        key = _fold(name)
        city_key = _fold(city)
        rows = c.execute(
            """SELECT * FROM v9_organizacoes
                WHERE mesclado_em IS NULL AND lower(trim(COALESCE(cidade,''))) = ?
                ORDER BY id""", (city.lower(),)).fetchall()
        if not rows:
            rows = c.execute(
                """SELECT * FROM v9_organizacoes
                    WHERE mesclado_em IS NULL AND COALESCE(cidade,'')='' ORDER BY id""").fetchall()
        for row in rows:
            if _fold(row['nome']) == key and (not city_key or _fold(row['cidade']) == city_key):
                return row
    return None


def _create_organization(c, *, customer_id: int, condo: dict, address: dict, now: str) -> int | None:
    if not _table_exists(c, 'v9_organizacoes'):
        return None
    name = condo.get('condominium_name') or (
        f"{condo.get('location_type') or 'Condomínio'} em "
        f"{address['street']}, {address['number']}")
    columns = _column_names(c, 'v9_organizacoes')
    values = {
        'cliente_id': int(customer_id),
        'nome': _text(name, 160),
        'tipo': condo.get('location_type') if condo.get('location_type') in _LOCATION_TYPES else 'Condomínio',
        'cnpj': condo.get('cnpj') or None,
        'cidade': address['city'],
        'bairro': address['neighborhood'],
        'endereco': f"{address['street']}, {address['number']}",
        'telefone': condo.get('contact_phone') or '',
        'situacao': 'Cadastrado',
        'criado_em': now,
        'criado_por': condo.get('user_id'),
    }
    keys = [key for key in values if key in columns]
    cur = c.execute(
        f'INSERT INTO v9_organizacoes({",".join(keys)}) VALUES({",".join("?" for _ in keys)})',
        [values[key] for key in keys])
    return int(cur.lastrowid)


def _create_provisional_customer(c, *, condo: dict, address: dict, now: str) -> tuple[int, int | None]:
    display_name = condo.get('condominium_name') or (
        f"{condo.get('location_type') or 'Condomínio'} em "
        f"{address['street']}, {address['number']}")
    columns = _column_names(c, 'clientes')
    values = {
        'tipo_pessoa': 'Jurídica',
        'documento': condo.get('cnpj') or None,
        'nome': _text(display_name, 180),
        'telefone': condo.get('contact_phone') or '',
        'email': condo.get('billing_email') or '',
        'endereco': address['street'],
        'numero': address['number'],
        'complemento': address['complement'],
        'bairro': address['neighborhood'],
        'cep': address['postal_code'],
        'cidade': address['city'],
        'uf': address['state'],
        'sindico_nome': condo.get('contact_name') or '',
        'sindico_telefone': condo.get('contact_phone') or '',
        'administradora_email': condo.get('billing_email') or '',
        'status': 'Ativo',
        'observacoes': 'Cadastro criado pelo cliente; dados do condomínio editáveis pelo prestador.',
        'criado_em': now,
        'atualizado_em': now,
        'dados_incompletos': 0 if condo.get('cnpj') else 1,
        'versao': 1,
    }
    keys = [key for key in values if key in columns]
    cur = c.execute(
        f'INSERT INTO clientes({",".join(keys)}) VALUES({",".join("?" for _ in keys)})',
        [values[key] for key in keys])
    customer_id = int(cur.lastrowid)
    org_id = _create_organization(c, customer_id=customer_id, condo=condo, address=address, now=now)
    return customer_id, org_id


def _ensure_org_for_customer(c, *, customer_id: int, condo: dict, address: dict,
                             now: str) -> int | None:
    if not _table_exists(c, 'v9_organizacoes'):
        return None
    row = c.execute(
        "SELECT id FROM v9_organizacoes WHERE cliente_id=? AND mesclado_em IS NULL ORDER BY id LIMIT 1",
        (int(customer_id),)).fetchone()
    if row:
        return int(row['id'])
    return _create_organization(
        c, customer_id=customer_id,
        condo={**condo, 'condominium_name': condo.get('condominium_name') or ''},
        address=address, now=now)


def _declare_link(c, *, organization_id: int | None, user_id: int | None,
                  location_type: str, now: str) -> None:
    if not organization_id or not user_id or not _table_exists(c, 'v9_vinculos'):
        return
    exists = c.execute(
        'SELECT 1 FROM v9_vinculos WHERE organizacao_id=? AND usuario_id=?',
        (int(organization_id), int(user_id))).fetchone()
    if exists:
        return
    columns = _column_names(c, 'v9_vinculos')
    papel = 'Síndico' if location_type == 'Condomínio' else 'Administrador'
    values = {
        'organizacao_id': int(organization_id),
        'usuario_id': int(user_id),
        'papel': papel,
        'situacao': 'Declarado',
        'criado_em': now,
        'funcao_declarada': 'Cadastro de endereço pelo cliente',
    }
    keys = [key for key in values if key in columns]
    c.execute(f'INSERT INTO v9_vinculos({",".join(keys)}) VALUES({",".join("?" for _ in keys)})',
              [values[key] for key in keys])


def _find_reusable_condo_location(c, *, address_key: str, base_key: str, city: str,
                                  condo: dict) -> dict | None:
    if condo.get('cnpj'):
        row = c.execute(
            """SELECT * FROM service_locations
                WHERE cnpj=? AND is_condominium=1 ORDER BY id LIMIT 1""",
            (condo['cnpj'],)).fetchone()
        if row:
            return dict(row)
    row = c.execute(
        """SELECT * FROM service_locations
            WHERE address_key=? AND is_condominium=1 ORDER BY id LIMIT 1""",
        (address_key,)).fetchone()
    if row:
        return dict(row)
    if condo.get('name_key'):
        row = c.execute(
            """SELECT * FROM service_locations
                WHERE is_condominium=1 AND name_key=? AND lower(trim(city))=?
                ORDER BY id LIMIT 1""",
            (condo['name_key'], str(city or '').lower())).fetchone()
        if row:
            return dict(row)
    row = c.execute(
        """SELECT * FROM service_locations
            WHERE base_key=? AND is_condominium=1 ORDER BY id LIMIT 1""",
        (base_key,)).fetchone()
    return dict(row) if row else None


def _resolve_or_create_condo(c, *, client_id: int, address: dict, condo: dict,
                             now: str, user_id: int | None):
    address_key, base_key = normalize_address(address)
    matched = _find_reusable_condo_location(
        c, address_key=address_key, base_key=base_key, city=address['city'], condo=condo)
    if matched is not None:
        location_id = int(matched['id'])
        # Fill only missing optional metadata; never overwrite provider data.
        updates = []
        values = []
        for column, key in (('condominium_name', 'condominium_name'), ('cnpj', 'cnpj'),
                            ('billing_email', 'billing_email'), ('contact_name', 'contact_name'),
                            ('contact_phone', 'contact_phone'), ('location_type', 'location_type')):
            incoming = condo.get(key) or ''
            if incoming and not str(matched.get(column) or '').strip():
                updates.append(f'{column}=?')
                values.append(incoming)
        if condo.get('cnpj') and not str(matched.get('cnpj') or '').strip():
            pass
        if condo.get('name_key') and not str(matched.get('name_key') or '').strip():
            updates.append('name_key=?')
            values.append(condo['name_key'])
        if updates:
            updates.append('updated_at=?')
            values.extend((now, location_id))
            c.execute(f'UPDATE service_locations SET {", ".join(updates)} WHERE id=?', values)
        customer_id = int(matched['customer_id'])
        org_id = (int(matched['organization_id'])
                  if matched.get('organization_id') is not None else None)
        if org_id is None:
            org_id = _ensure_org_for_customer(
                c, customer_id=customer_id, condo=condo, address=address, now=now)
            if org_id:
                c.execute('UPDATE service_locations SET organization_id=? WHERE id=?',
                          (org_id, location_id))
        if matched.get('is_condominium') and customer_id != client_id:
            _sync_customer_contact_fields(c, customer_id, condo, address, overwrite=False)
        _declare_link(c, organization_id=org_id, user_id=user_id,
                      location_type=condo.get('location_type') or 'Condomínio', now=now)
        reuse = True
    else:
        org_row = _find_organization(c, condo.get('cnpj') or '',
                                     condo.get('condominium_name') or '', address['city'])
        customer_row = None
        if org_row is not None and org_row['cliente_id'] is not None:
            customer_row = c.execute(
                "SELECT id,nome FROM clientes WHERE id=?", (int(org_row['cliente_id']),)).fetchone()
        if customer_row is None and condo.get('cnpj'):
            customer_row = _find_customer_by_document(c, condo['cnpj'])
        if customer_row is None and condo.get('condominium_name'):
            customer_row = _find_customer_by_name_city(
                c, condo['condominium_name'], address['city'])
        reuse = customer_row is not None or org_row is not None
        if customer_row is not None:
            customer_id = int(customer_row['id'])
            if org_row is not None and org_row['cliente_id'] is None:
                c.execute("UPDATE v9_organizacoes SET cliente_id=?,situacao='Cadastrado' WHERE id=?",
                          (customer_id, int(org_row['id'])))
                org_id = int(org_row['id'])
            elif org_row is not None:
                org_id = int(org_row['id'])
            else:
                org_id = _ensure_org_for_customer(
                    c, customer_id=customer_id, condo=condo, address=address, now=now)
            _sync_customer_contact_fields(c, customer_id, condo, address, overwrite=False)
        else:
            customer_id, org_id = _create_provisional_customer(
                c, condo=condo, address=address, now=now)
        cur = c.execute(
            """INSERT INTO service_locations
               (customer_id,organization_id,is_condominium,location_type,condominium_name,
                cnpj,billing_email,contact_name,contact_phone,street,number,complement,
                neighborhood,city,state,postal_code,address_key,base_key,name_key,
                created_by_client_id,created_at,updated_at)
               VALUES(?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (customer_id, org_id, condo.get('location_type') or 'Condomínio',
             condo.get('condominium_name') or '', condo.get('cnpj') or '',
             condo.get('billing_email') or '', condo.get('contact_name') or '',
             condo.get('contact_phone') or '', address['street'], address['number'],
             address['complement'], address['neighborhood'], address['city'],
             address['state'], address['postal_code'], address_key, base_key,
             condo.get('name_key') or '', client_id, now, now))
        location_id = int(cur.lastrowid)
        _declare_link(c, organization_id=org_id, user_id=user_id,
                      location_type=condo.get('location_type') or 'Condomínio', now=now)
    location = _location_by_id(c, location_id) or {}
    _link_location(c, location_id=location_id, client_id=client_id,
                   label=_label_for(condo, address))
    return location_id, reuse


def _resolve_or_create_personal(c, *, client_id: int, address: dict, condo: dict,
                                now: str, user_id: int | None):
    address_key, base_key = normalize_address(address)
    row = c.execute(
        """SELECT * FROM service_locations
            WHERE address_key=? AND customer_id=? AND is_condominium=0
            ORDER BY id LIMIT 1""",
        (address_key, int(client_id))).fetchone()
    if row is not None:
        location_id = int(row['id'])
        reuse = True
    else:
        cur = c.execute(
            """INSERT INTO service_locations
               (customer_id,organization_id,is_condominium,location_type,street,number,
                complement,neighborhood,city,state,postal_code,address_key,base_key,
                created_by_client_id,created_at,updated_at)
               VALUES(?,NULL,0,'Condomínio',?,?,?,?,?,?,?,?,?,?,?,?)""",
            (int(client_id), address['street'], address['number'], address['complement'],
             address['neighborhood'], address['city'], address['state'],
             address['postal_code'], address_key, base_key, client_id, now, now))
        location_id = int(cur.lastrowid)
        reuse = False
    _link_location(c, location_id=location_id, client_id=client_id,
                   label=_label_for(condo, address))
    return location_id, reuse


def resolve_or_create(*, connection, client_id: int, data: dict,
                      user_id: int | None = None) -> dict:
    """Resolve an address entered by a client, deduplicating condominiums.

    Caller owns the transaction and must have validated the requesting client.
    Returns the location dict plus ``matched`` (reused existing location/customer).
    """
    address = parse_address(data)
    condo = parse_condominium(data)
    if condo['is_condominium']:
        condo['name_key'] = _fold(condo['condominium_name']) if condo['condominium_name'] else ''
        condo['user_id'] = user_id
    now = _now()
    if condo['is_condominium']:
        location_id, matched = _resolve_or_create_condo(
            connection, client_id=int(client_id), address=address, condo=condo,
            now=now, user_id=user_id)
    else:
        location_id, matched = _resolve_or_create_personal(
            connection, client_id=int(client_id), address=address, condo=condo,
            now=now, user_id=user_id)
    location = get_for_client(None, int(client_id), location_id, connection=connection)
    if location is None:
        raise ValueError('Não foi possível salvar o endereço.')
    location = dict(location)
    location['matched'] = bool(matched)
    return location


def update_for_client(banco: str, client_id: int, location_id: int, data: dict) -> dict:
    """Edit a location owned/created by this client; keeps links and request history."""
    address = parse_address(data)
    condo = parse_condominium(data)
    condo['name_key'] = _fold(condo['condominium_name']) if condo['condominium_name'] else ''
    address_key, base_key = normalize_address(address)
    now = _now()
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        link = c.execute(
            'SELECT id FROM service_location_links WHERE location_id=? AND client_id=?',
            (int(location_id), int(client_id))).fetchone()
        if link is None:
            raise PermissionError('Endereço indisponível.')
        row = c.execute('SELECT * FROM service_locations WHERE id=?',
                        (int(location_id),)).fetchone()
        if row is None:
            raise PermissionError('Endereço indisponível.')
        can_edit = (int(row['customer_id']) == int(client_id)
                    or (row['created_by_client_id'] is not None
                        and int(row['created_by_client_id']) == int(client_id)))
        if not can_edit:
            raise PermissionError('Este endereço é compartilhado; altere apenas o rótulo.')
        c.execute(
            """UPDATE service_locations SET is_condominium=?,location_type=?,
               condominium_name=?,cnpj=?,billing_email=?,contact_name=?,contact_phone=?,
               street=?,number=?,complement=?,neighborhood=?,city=?,state=?,postal_code=?,
               address_key=?,base_key=?,name_key=?,updated_at=? WHERE id=?""",
            (1 if condo['is_condominium'] else 0,
             condo.get('location_type') or 'Condomínio',
             condo.get('condominium_name') or '', condo.get('cnpj') or '',
             condo.get('billing_email') or '', condo.get('contact_name') or '',
             condo.get('contact_phone') or '', address['street'], address['number'],
             address['complement'], address['neighborhood'], address['city'],
             address['state'], address['postal_code'], address_key, base_key,
             condo.get('name_key') or '', now, int(location_id)))
        if condo['is_condominium'] and row['customer_id'] is not None:
            _sync_customer_contact_fields(c, int(row['customer_id']), condo, address,
                                          overwrite=True)
        if condo.get('label'):
            c.execute('UPDATE service_location_links SET label=? WHERE id=?',
                      (condo['label'], int(link['id'])))
        updated = c.execute(_SELECT_LOCATION + ' WHERE lnk.client_id=? AND loc.id=?',
                            (int(client_id), int(location_id))).fetchone()
        return _location_from_row(updated)


def remove_for_client(banco: str, client_id: int, location_id: int) -> bool:
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute(
            'SELECT id,is_default FROM service_location_links WHERE location_id=? AND client_id=?',
            (int(location_id), int(client_id))).fetchone()
        if row is None:
            return False
        c.execute('DELETE FROM service_location_links WHERE id=?', (int(row['id']),))
        if row['is_default']:
            other = c.execute(
                'SELECT id FROM service_location_links WHERE client_id=? ORDER BY id DESC LIMIT 1',
                (int(client_id),)).fetchone()
            if other:
                c.execute('UPDATE service_location_links SET is_default=1 WHERE id=?',
                          (int(other['id']),))
    return True


def backfill_legacy(banco: str) -> None:
    """Idempotently seed the address book from existing clientes and requests."""
    try:
        with ext.db(banco) as c:
            if not _table_exists(c, 'service_locations') or not _table_exists(c, 'clientes'):
                return
            c.execute('BEGIN IMMEDIATE')
            now = _now()
            # Existing client rows with a usable address become their own location.
            for row in c.execute(
                    """SELECT * FROM clientes
                        WHERE TRIM(COALESCE(endereco,''))<>''
                          AND TRIM(COALESCE(numero,''))<>''
                          AND TRIM(COALESCE(cidade,''))<>''
                          AND TRIM(COALESCE(uf,''))<>''
                        ORDER BY id""").fetchall():
                keys = set(row.keys())
                raw = {
                    'endereco': row['endereco'], 'numero': row['numero'],
                    'complemento': row['complemento'] if 'complemento' in keys else '',
                    'bairro': row['bairro'] if 'bairro' in keys else '',
                    'cidade': row['cidade'], 'uf': row['uf'],
                    'cep': row['cep'] if 'cep' in keys else '',
                }
                try:
                    address = parse_address(raw)
                except ValueError:
                    continue
                address_key, base_key = normalize_address(address)
                existing = c.execute(
                    """SELECT id FROM service_locations
                        WHERE address_key=? AND customer_id=? LIMIT 1""",
                    (address_key, int(row['id']))).fetchone()
                if existing:
                    location_id = int(existing['id'])
                else:
                    is_condo = 1 if str(row['tipo_pessoa'] or '') == 'Jurídica' else 0
                    condo_name = str(row['nome'] or '') if is_condo else ''
                    cur = c.execute(
                        """INSERT INTO service_locations
                           (customer_id,is_condominium,location_type,condominium_name,cnpj,
                            billing_email,contact_name,contact_phone,street,number,
                            complement,neighborhood,city,state,postal_code,address_key,
                            base_key,name_key,created_by_client_id,created_at,updated_at)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (int(row['id']), is_condo,
                         'Condomínio' if is_condo else 'Condomínio', condo_name,
                         _digits(row['documento']) if is_condo else '',
                         str(row['administradora_email'] or '') if is_condo and 'administradora_email' in keys else '',
                         str(row['sindico_nome'] or '') if is_condo and 'sindico_nome' in keys else '',
                         _digits(row['sindico_telefone']) if is_condo and 'sindico_telefone' in keys else '',
                         address['street'], address['number'], address['complement'],
                         address['neighborhood'], address['city'], address['state'],
                         address['postal_code'], address_key, base_key,
                         _fold(condo_name) if condo_name else '', int(row['id']), now, now))
                    location_id = int(cur.lastrowid)
                _link_location(c, location_id=location_id, client_id=int(row['id']),
                               label='Endereço principal')
            # Existing public request addresses for simplified accounts.
            if _table_exists(c, 'public_service_request_links') and _table_exists(c, 'public_service_requests'):
                rows = c.execute(
                    """SELECT l.client_id, r.street, r.number, r.complement, r.neighborhood,
                              r.city, r.state, r.postal_code
                         FROM public_service_request_links l
                         JOIN public_service_requests r ON r.id=l.request_id
                        WHERE TRIM(COALESCE(r.street,''))<>''
                        ORDER BY r.id DESC LIMIT 500""").fetchall()
                seen = set()
                for row in rows:
                    key_pair = (int(row['client_id']), row['street'], row['number'],
                                row['complement'], row['city'], row['postal_code'])
                    if key_pair in seen:
                        continue
                    seen.add(key_pair)
                    try:
                        address = parse_address({
                            'street': row['street'], 'number': row['number'],
                            'complement': row['complement'],
                            'neighborhood': row['neighborhood'], 'city': row['city'],
                            'state': row['state'], 'postal_code': row['postal_code']})
                    except ValueError:
                        continue
                    address_key, base_key = normalize_address(address)
                    existing = c.execute(
                        """SELECT id FROM service_locations
                            WHERE address_key=? AND customer_id=? LIMIT 1""",
                        (address_key, int(row['client_id']))).fetchone()
                    if existing:
                        location_id = int(existing['id'])
                    else:
                        cur = c.execute(
                            """INSERT INTO service_locations
                               (customer_id,is_condominium,location_type,street,number,
                                complement,neighborhood,city,state,postal_code,address_key,
                                base_key,created_by_client_id,created_at,updated_at)
                               VALUES(?,0,'Condomínio',?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (int(row['client_id']), address['street'], address['number'],
                             address['complement'], address['neighborhood'], address['city'],
                             address['state'], address['postal_code'], address_key,
                             base_key, int(row['client_id']), now, now))
                        location_id = int(cur.lastrowid)
                    _link_location(c, location_id=location_id, client_id=int(row['client_id']),
                                   label='Endereço')
    except Exception:
        # Backfill is best-effort; schema creation must not fail because of malformed legacy rows.
        return


def save_provider_location(banco: str, location_id: int, data: dict) -> dict:
    """Provider edits any address/condo metadata for a customer location."""
    address = parse_address(data)
    condo = parse_condominium(data)
    condo['name_key'] = _fold(condo['condominium_name']) if condo['condominium_name'] else ''
    address_key, base_key = normalize_address(address)
    now = _now()
    with ext.db(banco) as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT * FROM service_locations WHERE id=?',
                        (int(location_id),)).fetchone()
        if row is None:
            raise ValueError('Endereço não encontrado.')
        c.execute(
            """UPDATE service_locations SET is_condominium=?,location_type=?,
               condominium_name=?,cnpj=?,billing_email=?,contact_name=?,contact_phone=?,
               street=?,number=?,complement=?,neighborhood=?,city=?,state=?,postal_code=?,
               address_key=?,base_key=?,name_key=?,updated_at=? WHERE id=?""",
            (1 if condo['is_condominium'] else 0,
             condo.get('location_type') or 'Condomínio',
             condo.get('condominium_name') or '', condo.get('cnpj') or '',
             condo.get('billing_email') or '', condo.get('contact_name') or '',
             condo.get('contact_phone') or '', address['street'], address['number'],
             address['complement'], address['neighborhood'], address['city'],
             address['state'], address['postal_code'], address_key, base_key,
             condo.get('name_key') or '', now, int(location_id)))
        if condo['is_condominium'] and row['customer_id'] is not None:
            customer_id = int(row['customer_id'])
            _sync_customer_contact_fields(c, customer_id, condo, address, overwrite=True)
            customer_cols = _column_names(c, 'clientes')
            if condo.get('condominium_name') and 'nome' in customer_cols:
                c.execute('UPDATE clientes SET nome=? WHERE id=? AND tipo_pessoa=?',
                          (condo['condominium_name'], customer_id, 'Jurídica'))
            if condo.get('cnpj') and 'documento' in customer_cols:
                duplicate = c.execute(
                    """SELECT id FROM clientes WHERE tipo_pessoa='Jurídica'
                        AND id<>? AND status!='Inativo'
                        AND replace(replace(replace(COALESCE(documento,''),'.',''),'/',''),'-','')=?""",
                    (customer_id, condo['cnpj'])).fetchone()
                if duplicate is not None:
                    raise ValueError('CNPJ já cadastrado para outro cliente.')
                c.execute('UPDATE clientes SET documento=? WHERE id=?',
                          (condo['cnpj'], customer_id))
            if row['organization_id'] is not None and _table_exists(c, 'v9_organizacoes'):
                try:
                    c.execute(
                        """UPDATE v9_organizacoes SET nome=?,tipo=?,cnpj=?,cidade=?,bairro=?,
                           endereco=?,telefone=? WHERE id=? AND mesclado_em IS NULL""",
                        (condo.get('condominium_name') or '',
                         condo.get('location_type') or 'Condomínio',
                         condo.get('cnpj') or None, address['city'], address['neighborhood'],
                         f"{address['street']}, {address['number']}",
                         condo.get('contact_phone') or '', int(row['organization_id'])))
                except sqlite3.IntegrityError:
                    raise ValueError('CNPJ já cadastrado para outra organização.') from None
        updated = c.execute('SELECT * FROM service_locations WHERE id=?',
                            (int(location_id),)).fetchone()
        return dict(updated)


def list_for_customer(banco: str, customer_id: int) -> list[dict]:
    """Provider-facing list of locations owned by a customer (no account link needed)."""
    try:
        with ext.db(banco) as c:
            if not _table_exists(c, 'service_locations'):
                return []
            rows = c.execute(
                """SELECT loc.*, COALESCE(MIN(lnk.id), 0) AS link_id,
                          '' AS label, 0 AS is_default
                     FROM service_locations loc
                     LEFT JOIN service_location_links lnk ON lnk.location_id=loc.id
                    WHERE loc.customer_id=?
                    GROUP BY loc.id ORDER BY loc.id DESC LIMIT 30""",
                (int(customer_id),)).fetchall()
        return [_location_from_row(row) for row in rows]
    except Exception:
        return []


def customer_kind(banco: str, customer_ids: list[int]) -> dict[int, str]:
    """Classify customers as Pessoa, Condomínio or Empresa for the provider list."""
    ids = [int(x) for x in customer_ids]
    if not ids:
        return {}
    result: dict[int, str] = {}
    try:
        with ext.db(banco) as c:
            markers = ','.join('?' for _ in ids)
            rows = c.execute(
                f"""SELECT id, tipo_pessoa, nome FROM clientes WHERE id IN ({markers})""",
                ids).fetchall()
            orgs = {}
            if _table_exists(c, 'v9_organizacoes'):
                org_rows = c.execute(
                    f"""SELECT cliente_id, tipo FROM v9_organizacoes
                         WHERE cliente_id IN ({markers}) AND mesclado_em IS NULL
                         ORDER BY id""", ids).fetchall()
                for org in org_rows:
                    orgs.setdefault(int(org['cliente_id']), str(org['tipo'] or ''))
            loc_types = {}
            if _table_exists(c, 'service_locations'):
                loc_rows = c.execute(
                    f"""SELECT customer_id, MIN(is_condominium) AS simple,
                               MIN(location_type) AS loc_type
                          FROM service_locations WHERE customer_id IN ({markers})
                          GROUP BY customer_id""", ids).fetchall()
                for loc in loc_rows:
                    if loc['simple']:
                        loc_types[int(loc['customer_id'])] = str(loc['loc_type'] or 'Condomínio')
            for row in rows:
                cid = int(row['id'])
                kind = 'Pessoa'
                if str(row['tipo_pessoa'] or '') == 'Jurídica':
                    kind = orgs.get(cid) or loc_types.get(cid) or (
                        'Condomínio' if 'condom' in _fold(row['nome']) else 'Empresa')
                result[cid] = kind
    except Exception:
        return result
    return result
