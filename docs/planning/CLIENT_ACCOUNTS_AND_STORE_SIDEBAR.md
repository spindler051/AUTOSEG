# Client accounts and store sidebar — planning

**Status:** planning. Details may change. No schema change is approved by this
document.

## 1. Goal

A person can open a service request, create a client account with only name,
phone and password (optional email), contact AUTOSEG on WhatsApp, and later be
verified in person. Verification unlocks the full client sidebar; unverified
accounts see only their current request/OS and the store.

No OTP, no magic link, no fingerprint authentication.

## 2. Account states

```text
provisional client (from public request)
  └── unverified account (name, phone, password, optional email)
        └── verified client account (CPF, email, address, in-person verification)
```

- **Unverified account**: can log in, see the store, and see only its own
  request/OS created by that account. No history, finance, documents, other OS.
- **Verified account**: normal client login and sidebar with customer
  permissions.
- **Provider**: can verify, complete CPF/email/address, cancel an OS, and merge
  duplicate clients.

## 3. Creation flow

```text
/pedido/novo
  → request + provisional client + open OS
  → /acompanhar (current request only)
  → "Criar conta"
      nome
      telefone (normalized)
      senha
      email (optional)
  → account created unverified
  → WhatsApp link with protocol/service summary
  → provider talks to the person, verifies identity in person
  → provider adds CPF/email/address
  → account becomes verified
  → full client sidebar
```

The WhatsApp link is a contact channel, not verification. Reuse the existing
`wa.me` helper pattern from `solicitacoes_pj`.

## 4. OS and request rules

- Public request creates a provisional client if the phone is new;
- same phone reuses the provisional client, even if the name varies;
- an existing verified client with that phone is not auto-linked to a new
  unverified account;
- OS starts `Aberta`, `origem='Site'`, `urgencia` from the request;
- provider can cancel a mistaken OS/request with a reason;
- an OS cannot be finalized (`Concluída`) until the client has:
  - valid CPF/CNPJ in `clientes.documento`;
  - email;
  - complete address;
  - `dados_incompletos=0`;
  - verified account.
- enforcement belongs in the OS writer/application service, not only the UI.

## 5. Sidebar

After login, the store is a sidebar item for clients and providers:

```text
clients:
  Início
  Meus chamados / OS
  Histórico
  Documentos
  Loja / Serviços
  Conta

providers:
  existing provider menu
  Loja / Serviços (public storefront + management)
```

Anonymous visitors keep the public storefront. Unverified clients see the store
and their current request only.

## 6. The schema conflict

`account_links` currently requires `client_user_id` for `link_type='client'`,
and `v9_usuarios.cpf` is `NOT NULL UNIQUE`. A client account cannot exist
without a CPF today.

That means an unverified client account is impossible under the current
account tables without one of:

### Option A — staging identity (recommended)

New `public_accounts` table:

```text
id, display_name, phone_normalized UNIQUE, email, password_hash,
verified, created_at, verified_at, verified_by, client_id, v9_usuario_id
```

- unverified login is a separate, limited session authority;
- it can see only requests/OS linked to that account;
- provider verification creates/links the real `v9_usuarios` + `clientes`;
- then the person logs in through the normal client path.

Advantages: does not weaken the existing auth model; easy to expire/delete
unverified accounts; no fake CPF.

Cost: a second credential store and a promotion step.

### Option B — relax the client link

Allow `account_links.client_user_id` to be NULL and add an `verified` state to
the link. This leaks the unverified state into the main auth/identity code and
requires changes to `identity_for_account`, `membership_for_account`, client
paths and every authorization test.

Not recommended for the first implementation.

## 7. No-OTP consequences

- No self-service password reset. The provider resets the password after
  in-person verification.
- A person can create an unverified account for someone else's phone; it gives
  no history. The provider rejects/removes it during verification.
- Rate-limit account creation and WhatsApp link generation.
- Never show another client’s data based on a phone match.

## 8. Open decisions

1. Approve Option A (`public_accounts`) or B (relax `account_links`).
2. Is email required at verification, or only at account creation?
3. Is address required for every service category at finalization?
4. Who can verify clients: admin only, or any provider employee?
5. Expiry for unverified accounts (e.g. 90 days).
6. Store sidebar ordering and whether it replaces “Serviços” or sits beside it.

## 9. Implementation order after approval

1. Migration for `public_accounts` + request/OS account link.
2. Account creation + login + limited session scope.
3. WhatsApp link and provider verification screen.
4. Server-side finalization gate (CPF/email/address).
5. Client sidebar + store item.
6. Remove the old “pending only” assumptions from the public request docs.
