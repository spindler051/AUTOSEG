# AUTOSEG Public Service Catalog — Step 0 Proposal (v2)

**Scope:** read-only inspection and corrected migration/design proposal.  
**Repository:** `spindler051/AUTOSEG`  
**Current `dev` tip checked:** `12e88ff7da5e1722ee3b2194214fdd977c09ab60`  
**Application-code baseline:** `2aa3780f45228b89d52d06a646bbf4356a94a6ad`  
**Production web domain:** `https://autoseg.app`  
**Separate finance product:** `https://maf.autoseg.app`  
**Status:** v2 proposal; review corrections incorporated; implementation remains blocked on human sign-off.

> The comparison from `2aa3780` to `12e88ff` contains documentation-only changes (`docs/README.md`, this proposal, and its review). Application-code references therefore remain pinned to `2aa3780`; additional startup paths were independently checked at the `12e88ff` tip. This document separates verified repository facts, design proposals, and unresolved approvals.

### Review response — v2 coverage

| Review item | v2 resolution |
|---|---|
| 1. Missing `servidor_backend` startup path | Added to inventory and canonical bootstrap plan, including the CLI path that launches it. |
| 2. No admin catalogue configuration surface | Chosen: dedicated `/catalogo-publico` admin screen, route set, navigation item, DB-backed authorization, CSRF, and tests. |
| 3. No rollback switch | Chosen: singleton DB setting, default `habilitado=0`, fail-closed reads, and public POST denial before body parsing. |
| 4. Cloudflare Tunnel peer-IP collapse | Chosen: per-visitor limit at Cloudflare WAF plus a separate aggregate local budget; application code will not trust `CF-Connecting-IP`. Public read paths are now classified. |
| Smaller items | Portuguese table names; SQLite CHECK probe recorded; no `executescript()` in the transaction; canonical payload hash defined; immutable notice path named; receipt token explicitly treated as a short-lived bearer capability and rate-limited. |

---

## 1. Inspection scope and evidence standard

The GitHub branch metadata was read and `dev` resolved to the exact SHA stated in the task. The repository tree at that SHA was also read to confirm the named paths and relevant test files. All findings below are source inspection only.

No local repository checkout was opened and no repository tests, migrations, database operations, servers, or tunnels were run. A separate in-memory SQLite syntax/constraint probe was run only to answer the cross-column `CHECK` question; it did not open or modify an AUTOSEG database. No repository file was written or modified.

### 1.1 Verified repository facts

| Area | Verified facts at the inspected revision |
|---|---|
| Bootstrap | `officina/application/bootstrap.py:13-30` defines `preparar_banco_local()` and its ordered setup calls. |
| SQLite | `officina/core/banco.py:22-27,34-43,134-178` defines connections, base-table setup, additive column helper, and indexes. |
| Service catalogue | `officina/core/catalogo_servicos.py:15-25,89-148,165-182` defines the current table, create/update/list/get operations, and integer-cent estimate calculation. |
| Database context | `officina/core/prestadores_ext.py:39-50` defines `db()` transaction/connection handling. |
| Existing migration style | `officina/core/empresa_financeiro.py:26-64` and `officina/core/cadastros_v9.py:84-185` show repeatable table creation, schema introspection, additive `ALTER TABLE`, indexes, and backfill. |
| Portal | `flavors/autoseg/modules/portal_prestador.py:1044-1094,1121-1157,1176-1251,3792-3915,4175-4220,4031-4104,4623-4650,4900-4904` contains startup setup, HTTP dispatch, CSP, sessions, CSRF, parsing, current catalogue routes, and public rate-budget wrapping. |
| Public limits | `officina/application/public_limits.py:1-96` defines per-peer budgets, active slots, route classification, and pre-handler guarding. |
| Navigation | `flavors/autoseg/modules/autoseg_web_navigation.py:1-52,120-145` and `officina/web/navigation.py:1-15` define context/permission-filtered navigation. |
| HTTP tests | `tests/test_officina_web.py:72-110`, `tests/test_rev04_http.py:24-86`, and `tests/test_security_public_limits.py:1-61` (61 numbered lines; trailing newline excluded) provide existing real-HTTP test patterns and limiter coverage. |
| Single writer / data location | `docs/operations/BANCO_TESTE_PRODUCAO.md:43-48` and `docs/operations/DATA_STORAGE.md:1-26,53-67` define one writer per SQLite database and external runtime-data locations. |
| Web/GTK boundary | `docs/planning/OFFICINA_WEB_AND_GTK.md:143-160,212-221` and `docs/planning/WEB_GTK_SHARED_CONTRACT.md:29-65` define the GTK milestone and AppService boundary. |

### 1.2 What does not exist today

The inspected code does **not** currently provide a public service catalogue or public service-request intake with the proposed behavior. In particular, the inspected source does not define public visibility or public price-mode fields on `catalogo_servicos`, service option groups/choices, a public request/item/event model, request idempotency storage, public-request consent/retention fields, a public-request inbox, or request-specific notification delivery.

The existing `/servicos` page is the authenticated provider's catalogue-management page, not a public storefront. The existing client `/solicitar` route is a separate authenticated client workflow and must remain separate.

---

## 2. Inventory — current behavior and missing pieces

### 2.1 Current service catalogue

**Verified facts**

- `catalogo_servicos` is currently created by `catalogo.instalar()` with `id`, `nome`, `descricao`, `preco_servico_centavos`, `materiais_json`, `relatorio_padrao`, `ativo`, `criado_em`, and `atualizado_em` (`officina/core/catalogo_servicos.py:15-25`).
- `tempo_horas` and `composicao_json` are added separately by `composicao.instalar_banco()` (`officina/core/composicao.py:938-952`). The central local bootstrap calls the catalogue installer before the composition-column installer (`officina/application/bootstrap.py:21-25`).
- `catalogo.salvar()` validates the current service form and writes in an explicit `BEGIN IMMEDIATE` transaction (`officina/core/catalogo_servicos.py:89-137`). It also calls `composicao.instalar_banco()` from that save path (`catalogo_servicos.py:103-109`); this is existing legacy behavior and must not become a pattern for the new feature.
- `listar()` and `obter()` use ordinary database contexts and SELECTs (`officina/core/catalogo_servicos.py:140-148`).
- `valores_orcamento()` accepts an integer quantity from 1 through 20 and calculates subtotals and totals in integer cents (`officina/core/catalogo_servicos.py:165-182`). It includes service labor and materials. There is no public quote-only state: a stored zero is simply a zero-valued catalogue price, not a defined request-for-quote mode.

**Missing:** public listing state, public category/order, explicit fixed-vs-quote mode, per-service quantity rules, option configuration, public detail rendering, and a public request contract.

### 2.2 Current portal and route ownership

**Verified facts**

- `PortalPrestador.iniciar()` installs several modules before binding/serving the portal, including `ext`, `prod`, `pj_publico`, `fluxo`, `aten`, `cad9`, `catalogo`, `estoque`, `feedback`, and `api_fin` (`flavors/autoseg/modules/portal_prestador.py:1053-1082`).
- The HTTP response helper adds `Cache-Control: no-store, max-age=0` by default and the current CSP (`portal_prestador.py:1121-1138`).
- `pagina()` renders through `ShellPage` and `officina_web.render_page()` (`portal_prestador.py:1146-1157`). `officina_web.context_for(None)` produces the anonymous context (`flavors/autoseg/modules/officina_web.py:10-15`); the portal shell is the existing renderer.
- `do_GET` resolves a client session and dispatches current client paths before it reaches provider routing (`portal_prestador.py:3834-3840`). The client path allowlist includes `/`, `/os`, `/documentos`, `/solicitar`, and `/em-rota` (`flavors/autoseg/modules/autoseg_web_navigation.py:125-145`).
- After client dispatch, an unauthenticated request reaches the login path; provider `/servicos` currently calls `servicos_lista()` (`portal_prestador.py:3910-3915,4031-4035`). The existing provider list includes catalogue-management actions and uses `catalogo.listar()`/`valores_orcamento()` (`portal_prestador.py:1606-1626`).
- Provider catalogue edit routes include `/servicos/novo`, `/servicos/<id>/editar`, and POST endpoints for save/archive/delete/reactivate (`portal_prestador.py:4034-4035,4103-4104,4633-4650`). The POST actions check the admin flag (`portal_prestador.py:4633-4650`).
- `do_POST` checks the request origin before body parsing, dispatches authenticated client `/solicitar` through `client_web`, then parses the body and handles provider/login routes (`portal_prestador.py:4189-4220`).
- The handler is wrapped by `PublicBudget` for GET and POST before requests enter `do_GET`/`do_POST` (`portal_prestador.py:4900-4904`).

**Missing:** anonymous homepage/catalogue/detail/cart/request routes; publication/category/price-mode/quantity configuration; option-group and choice management; a public request and receipt contract; a provider request inbox; a public-catalogue kill switch; route-precedence tests; and a request-specific notification pipeline.

### 2.3 Current schema setup has four code paths plus the CLI orchestrator — blocking integration fact

**Verified facts**

- `officina/application/bootstrap.py:13-30` defines `preparar_banco_local()` and its GTK/local order: `criar_banco`, `ext.instalar`, `fluxo.instalar`, `aten.instalar`, `cad9.instalar`, `estoque.instalar`, `empresa.instalar`, `catalogo.instalar`, composition setup, then legacy report recovery.
- `scripts/autoseg/cli.py:208-214` launches `flavors/autoseg/modules/servidor_backend.py --site` or `--api`. The CLI is the process orchestrator; it delegates schema setup to the backend rather than owning DDL itself.
- `flavors/autoseg/modules/servidor_backend.py:61-72` defines `_instalar_base()` with its own installer sequence. `run_site()` calls `_instalar_base()` before `PortalPrestador.iniciar()` (`servidor_backend.py:88-105`); `run_api()` calls it before `api_server.start()` (`servidor_backend.py:108-114`).
- `PortalPrestador.iniciar()` contains another installer list (`portal_prestador.py:1071-1082`).
- `api_server.main()` has a separate installer sequence (`api_server.py:113-145`), and `api_server.start()` installs API-specific modules before serving (`api_server.py:88-105`).
- GTK callers use `preparar_banco_local()` (`flavors/autoseg/modules/gtk_login.py:237-247`; `flavors/autoseg/modules/gtk_app.py:110-118`).

**Consequence:** there are four schema-setup code paths to consolidate — `bootstrap.py`, `servidor_backend.py`, `portal_prestador.py`, and `api_server.py` — while `scripts/autoseg/cli.py` is the production/DEV launcher that reaches the backend path. The earlier proposal omitted `servidor_backend`; that omission is corrected here. The canonical schema owner must be used by the CLI backend, GTK/local bootstrap, and the direct API entrypoint, while the portal and API server classes themselves must stop acting as independent schema installers.

The exact proposed consolidation is in §10. No public route may be exposed until all supported paths reach that same schema owner before listening. `composicao.instalar()` is a configuration-file operation rather than SQLite DDL and must remain outside the schema-only helper. Existing DDL calls inside service operations, including `catalogo.salvar()` calling `composicao.instalar_banco()` (`catalogo_servicos.py:103-109`), must be removed from operational paths as part of the ownership cleanup.

### 2.4 Existing abuse-control primitives

**Verified facts**

- `PublicBudget` uses a monotonic clock, keys its budget by peer socket IP and category, and uses a bounded semaphore (`officina/application/public_limits.py:1-48`). Default categories are `login: 40`, `public: 180`, and `read: 480` per default 60-second period (`public_limits.py:16-24`).
- `category()` currently recognizes `/login`, `/entrar`, `/solicitar`, selected API paths, `/pj-publicas`, and `/` (`public_limits.py:50-60`). It does **not** classify `/pedido/novo` or `/servicos` today.
- `guarded()` reserves the budget before calling the handler, so rejection can occur before body parsing (`public_limits.py:78-96`).
- The provider login throttle retains attempts in memory for 600 seconds and blocks after 10 failures (`portal_prestador.py:1216-1229`).

**Missing:** a dedicated submission budget and bot challenge for public intake. The present default public budget is not a sufficient lead-submission limit by itself.

### 2.5 Existing notifications

**Verified facts**

- The Gmail adapter is documented for sending OS report emails; actual sending is optional (`docs/operations/GMAIL_API.md:1-5,17-24`).
- `os_effect_outbox` is explicitly tied to OS effects and its enqueue functions require an active OS transaction and an `os_id` (`officina/core/os_effect_outbox.py:1-6,55-80,102-152`). The dispatcher supports email delivery for those OS operations (`scripts/autoseg/dispatch_os_effect_outbox.py:29-67`).

**Missing:** a request-specific notification/outbox contract. The existing OS outbox must not be reused by inventing an OS just to send a notification.

### 2.6 Current GTK boundary

**Verified facts**

- GTK already has `AppService`/`LocalService`/`HttpService` and the existing customer GTK flow is planned for milestone 6.5, remote-only (`docs/planning/OFFICINA_WEB_AND_GTK.md:143-160,212-221`).
- The shared contract states that AppService is the business and permission boundary; the presentation contract contains no SQL or domain rules (`docs/planning/WEB_GTK_SHARED_CONTRACT.md:29-65`).

**Missing:** a public service-request application service contract and any GTK feature support. GTK is not part of this first public-web milestone.

---

## 3. Invariants — conditions implementation must preserve

### 3.1 Database and writer ownership

1. One process writes each SQLite database. Do not use concurrent independent writer processes against the same file; do not place the SQLite DB on SSHFS, SMB, or NFS (`docs/operations/BANCO_TESTE_PRODUCAO.md:43-48`).
2. Runtime data stays outside Git. Production, DEV, and GTK-local databases have separate configured storage locations (`docs/operations/DATA_STORAGE.md:1-26`).
3. **No runtime DDL:** no `CREATE`, `ALTER`, schema introspection that mutates schema, or migration calls from a GET, POST, page renderer, service request, or ordinary service startup outside the approved bootstrap function.
4. The new migration must be applied before the web listener accepts traffic and before any public route can query the new schema.
5. All schema changes are additive, idempotent, transactionally applied where SQLite permits, reviewed, backed up, and explicitly reversible or documented as forward-only.

### 3.2 Transactions and lock discipline

- `ext.db()` owns connection closure and commits/rolls back the context; it does not automatically take `BEGIN IMMEDIATE` (`officina/core/prestadores_ext.py:39-50`).
- Catalogue writes use `BEGIN IMMEDIATE` (`officina/core/catalogo_servicos.py:108-110`). Use the same writer-lock discipline for request creation and status changes.
- Public catalogue reads, request-inbox reads, receipt existence checks, and option rendering must use ordinary read connections/transactions. **They must not use `BEGIN IMMEDIATE`.**
- A writer transaction must reload all services/options, recompute prices, validate current publication/active state, authorize the actor where applicable, then insert/update and append the event atomically.
- The current `work_item_access.require_admin_locked()` explicitly requires an active writer transaction and a live DB-backed admin check (`officina/application/work_item_access.py:65-86`). Use it only inside an existing writer transaction for mutations. Do not call it merely to list the inbox. A read path needs a corresponding live DB-backed admin read check under an ordinary SELECT transaction; page access auditing must use the separate privacy-safe log channel, not a SQLite write on the read path.

### 3.3 Authentication and authorization

- Anonymous users may read only records explicitly marked public and may submit only the approved intake request.
- Public submission does not create a user, customer, organization link, OS, or financial record.
- The provider inbox and all PII access are admin-only. Navigation visibility is not authorization. Enforce it in the application service and in the HTTP handler.
- Admin status must be checked against current database state, not a submitted field, stale role label, or browser-side value.
- The existing authenticated client `/solicitar` workflow remains unchanged and separate from public `/pedido/novo`.

### 3.4 Content Security Policy and cache

**Verified current CSP** (`portal_prestador.py:1126-1132`):

```text
default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; img-src 'self'
```

This policy remains unchanged. Public pages must use same-origin forms and external same-origin JavaScript only. No inline script, no external-origin script, no external CAPTCHA origin, and no CSP weakening. The shared `pagina()`/`ShellPage` path should be used so the current shell, manifest, and PWA behavior are preserved. Keep `Cache-Control: no-store` on request form, submission response, receipt, and admin PII pages.

### 3.5 PII and privacy

- Do not collect name, phone, address, CPF, CNPJ, or other personal data until purpose, consent text, retention, access, export, and deletion are approved.
- Keep PII out of URLs, logs, analytics, audit event text, idempotency keys, browser cart storage, and exception messages.
- Restrict PII reads to currently active AUTOSEG administrators. Do not force ordinary detail/list reads through `BEGIN IMMEDIATE` just to log them. Record page-level PII reads in a privacy-safe, access-controlled security log outside SQLite (actor provider ID, request ID, action, timestamp only); record exports, decisions, setting changes, and deletion in the database audit transaction. Never duplicate PII in any audit record.
- The request data must not silently become a customer profile. Any conversion must occur later through the existing verified customer workflow.

### 3.6 Pricing

- The browser never determines or submits prices. The server resolves the active published service and selected active options, then recalculates all amounts in integer cents.
- Quote-only is an explicit state and is never represented or displayed as `R$ 0,00`.
- A mixed cart may show the sum of known fixed-price items as a **known subtotal**, but must state that quote-only items still require a quote and must not show a misleading final total.

---

## 4. Schema proposal

This is proposed DDL shape, not approved SQL. New table identifiers are consistently Portuguese to match the existing schema vocabulary. New columns are also Portuguese apart from standard cryptographic suffixes such as `_sha256`.

### 4.1 Additive columns on `catalogo_servicos`

| Column | Proposed type / default | Purpose |
|---|---|---|
| `publicado` | `INTEGER NOT NULL DEFAULT 0 CHECK (publicado IN (0,1))` | Fail-closed public visibility; every existing service remains hidden. |
| `categoria_publica` | `TEXT NOT NULL DEFAULT ''` | Public category and filter grouping. |
| `modo_preco_publico` | `TEXT NOT NULL DEFAULT 'orcamento' CHECK (modo_preco_publico IN ('fixo','orcamento'))` | Explicit fixed-price vs quote-only behavior; never infer it from a zero price. |
| `unidade_quantidade` | `TEXT NOT NULL DEFAULT 'un'` | Human-readable unit (`un`, `ponto`, `metro`, etc.). |
| `quantidade_minima` | `INTEGER NOT NULL DEFAULT 1 CHECK (quantidade_minima >= 1)` | Per-service lower bound. |
| `quantidade_maxima` | `INTEGER NOT NULL DEFAULT 1 CHECK (quantidade_maxima >= quantidade_minima)` | Per-service upper bound; pair is constrained in SQLite. |
| `ordem_publica` | `INTEGER NOT NULL DEFAULT 100` | Explicit public ordering. |

Index proposal: `idx_catalogo_publico_lista` on `(publicado, ativo, categoria_publica, ordem_publica, nome)`. Verify with `EXPLAIN QUERY PLAN` against realistic catalogue sizes before retaining it.

**SQLite cross-column CHECK verification:** a disposable in-memory SQL probe (not an AUTOSEG migration or repository test) was run with Python `sqlite3` linked to SQLite **3.46.1**. Exact command and output:

```text
$ python - <<PY
import sqlite3
print(f"sqlite_version={sqlite3.sqlite_version}")
con = sqlite3.connect(":memory:")
con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, quantidade_minima INTEGER NOT NULL DEFAULT 1)")
con.execute("ALTER TABLE t ADD COLUMN quantidade_maxima INTEGER NOT NULL DEFAULT 1 CHECK (quantidade_maxima >= quantidade_minima)")
print("alter_table_add_cross_column_check=accepted")
try:
    con.execute("INSERT INTO t (quantidade_minima, quantidade_maxima) VALUES (3, 2)")
except sqlite3.IntegrityError as exc:
    print(f"invalid_pair_insert=rejected ({type(exc).__name__}: {exc})")
PY
sqlite_version=3.46.1
alter_table_add_cross_column_check=accepted
invalid_pair_insert=rejected (IntegrityError: CHECK constraint failed: quantidade_maxima >= quantidade_minima)
```

This confirms the `ALTER TABLE` syntax accepts the cross-column CHECK in SQLite 3.46.1 and rejects an invalid pair on insert. SQLite documents the `ADD COLUMN` constraints and validation of added CHECK constraints against existing rows in versions supporting the 3.37.0 enhancement: [SQLite ALTER TABLE](https://www.sqlite.org/lang_altertable.html). The migration test must repeat this against the minimum SQLite version supported by deployed AUTOSEG runtimes; do not infer that every older runtime was tested here.

### 4.2 `catalogo_servico_grupos_opcoes`

One row defines a question/selection group on a service.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Group identity. |
| `servico_id` | `INTEGER NOT NULL REFERENCES catalogo_servicos(id) ON DELETE CASCADE` | Owning service. |
| `chave` | `TEXT NOT NULL` | Stable key inside the service. |
| `rotulo` | `TEXT NOT NULL` | Public question/label. |
| `tipo` | `TEXT NOT NULL CHECK (tipo IN ('unica','multipla','texto','inteiro'))` | Answer type. |
| `obrigatorio` | `INTEGER NOT NULL DEFAULT 0 CHECK (obrigatorio IN (0,1))` | Whether an answer is required. |
| `min_escolhas` | `INTEGER NOT NULL DEFAULT 0 CHECK (min_escolhas >= 0)` | Minimum choice count for `multipla`. |
| `max_escolhas` | `INTEGER NOT NULL DEFAULT 1 CHECK (max_escolhas >= 1)` | Maximum choices for `unica`/`multipla`. |
| `max_caracteres` | `INTEGER NOT NULL DEFAULT 300 CHECK (max_caracteres BETWEEN 1 AND 1000)` | Text answer bound. |
| `min_inteiro`, `max_inteiro` | `INTEGER` nullable | Bounds for integer answers. |
| `forca_orcamento` | `INTEGER NOT NULL DEFAULT 0 CHECK (forca_orcamento IN (0,1))` | Makes an answered text/integer group quote-only. |
| `ativo` | `INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0,1))` | Deactivate without destroying request snapshots. |
| `ordem` | `INTEGER NOT NULL DEFAULT 100` | Display order. |
| `criado_em`, `atualizado_em` | `TEXT NOT NULL` | Timestamps. |

Unique constraint: `UNIQUE(servico_id, chave)`. Index: `(servico_id, ativo, ordem, id)`.

### 4.3 `catalogo_servico_opcoes`

One row is a selectable choice for a `unica` or `multipla` group.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Choice identity. |
| `grupo_id` | `INTEGER NOT NULL REFERENCES catalogo_servico_grupos_opcoes(id) ON DELETE CASCADE` | Owning group. |
| `chave` | `TEXT NOT NULL` | Stable key inside the group. |
| `rotulo` | `TEXT NOT NULL` | Public display label. |
| `adicional_centavos` | `INTEGER NOT NULL DEFAULT 0 CHECK (adicional_centavos >= 0)` | Server-applied non-negative price modifier. |
| `exige_orcamento` | `INTEGER NOT NULL DEFAULT 0 CHECK (exige_orcamento IN (0,1))` | Selecting the choice forces quote-only for the line. |
| `ativo` | `INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0,1))` | Deactivate without invalidating old snapshots. |
| `ordem` | `INTEGER NOT NULL DEFAULT 100` | Display order. |

Unique constraint: `UNIQUE(grupo_id, chave)`. Index: `(grupo_id, ativo, ordem, id)`.

### 4.4 `configuracoes_catalogo_publico` and `configuracoes_catalogo_publico_eventos`

A singleton row provides the production kill switch. It is part of the migration, not an environment variable.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY CHECK (id=1)` | Enforces one settings row. |
| `habilitado` | `INTEGER NOT NULL DEFAULT 0 CHECK (habilitado IN (0,1))` | Global public-route gate; default OFF. |
| `atualizado_em` | `TEXT NOT NULL` | Last change timestamp. |
| `atualizado_por` | `INTEGER` nullable `REFERENCES prestadores(id) ON DELETE SET NULL` | Admin who changed the setting. |

Migration inserts row `id=1, habilitado=0` idempotently. Missing row, invalid value, unavailable database, or schema mismatch is interpreted as **disabled**. Only an active DB-backed provider administrator can change the setting through `/catalogo-publico`; the setting change is appended to `configuracoes_catalogo_publico_eventos` with actor, previous/new values, reason, and timestamp. Event rows are append-only.

`configuracoes_catalogo_publico_eventos` columns: `id INTEGER PRIMARY KEY AUTOINCREMENT`; `prestador_id INTEGER` nullable without an FK (immutable historical actor ID);  `habilitado_anterior INTEGER NOT NULL CHECK (habilitado_anterior IN (0,1))`; `habilitado_novo INTEGER NOT NULL CHECK (habilitado_novo IN (0,1))`; `motivo TEXT NOT NULL DEFAULT ''`; `criado_em TEXT NOT NULL`. Index `(criado_em, id)`. No PII is stored in this table.

### 4.5 `solicitacoes_publicas`

One row represents a public intake request only — never a customer, login, organization link, OS, or financial transaction.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Internal identity. |
| `protocolo` | `TEXT NOT NULL UNIQUE` | Human-readable reference; not an authentication credential. |
| `chave_idempotencia_sha256` | `TEXT NOT NULL UNIQUE` | SHA-256 of the raw 256-bit idempotency key. |
| `payload_normalizado_sha256` | `TEXT` nullable | Digest of the precisely normalized request payload (§6.3); set to NULL during PII erasure because the canonical payload includes contact/address data and a digest can remain guessable for low-entropy fields. |
| `token_recibo_sha256` | `TEXT` nullable `UNIQUE` | SHA-256 of a separate short-lived receipt bearer token; raw token is never stored; clear the hash when the token expires. |
| `token_recibo_expira_em` | `TEXT NOT NULL` | Receipt capability expiry, proposed 15 minutes after successful submission. |
| `status` | `TEXT NOT NULL DEFAULT 'Pendente' CHECK (status IN ('Pendente','Em análise','Atendida','Recusada','Expirada'))` | Intake lifecycle. |
| `contato_nome`, `contato_telefone` | `TEXT NOT NULL` | Minimum contact fields, only after privacy approval. |
| `endereco`, `numero`, `complemento`, `bairro`, `cidade`, `uf`, `cep` | `TEXT` | Collect only what the approved service flow needs; exact requiredness is a human decision. |
| `observacoes` | `TEXT NOT NULL DEFAULT ''` | Bounded general note; do not solicit CPF/CNPJ or sensitive data. |
| `subtotal_conhecido_centavos` | `INTEGER NOT NULL DEFAULT 0 CHECK (subtotal_conhecido_centavos >= 0)` | Sum of fixed-price lines only. |
| `tem_item_orcamento` | `INTEGER NOT NULL DEFAULT 0 CHECK (tem_item_orcamento IN (0,1))` | Whether any line needs a quote. |
| `consentimento_em` | `TEXT NOT NULL` | Server timestamp for accepted consent. |
| `aviso_privacidade_versao` | `TEXT NOT NULL` | Exact immutable notice version presented. |
| `aviso_privacidade_sha256` | `TEXT NOT NULL` | Digest of the notice bytes served to the visitor. |
| `prazo_exclusao_pii` | `TEXT NOT NULL` | Server-calculated erasure deadline. |
| `pii_excluida_em` | `TEXT` nullable | Erasure/anonymization completion timestamp. |
| `motivo_decisao` | `TEXT NOT NULL DEFAULT ''` | Bounded non-PII decision reason. |
| `criado_em`, `atualizado_em`, `encerrado_em` | `TEXT NOT NULL` / nullable | Lifecycle timestamps. |

Indexes: `(status, criado_em, id)` for inbox; `(status, prazo_exclusao_pii, id)` for retention. The raw idempotency key and raw receipt token are never persisted. No source IP, CAPTCHA answer, browser/session token, or personal data is placed in event text.

### 4.6 `solicitacao_publica_itens`

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Item identity. |
| `solicitacao_id` | `INTEGER NOT NULL REFERENCES solicitacoes_publicas(id) ON DELETE CASCADE` | Parent request; items are removed only if a parent is physically purged under an approved destructive-retention procedure. Normal retention anonymizes instead. |
| `servico_id` | `INTEGER` nullable `REFERENCES catalogo_servicos(id) ON DELETE SET NULL` | Optional live link; never used to rebuild the snapshot. |
| `nome_snapshot`, `descricao_snapshot`, `unidade_snapshot` | `TEXT NOT NULL` | Service labels as submitted. |
| `quantidade` | `INTEGER NOT NULL CHECK (quantidade >= 1)` | Server-validated service-specific quantity. |
| `modo_preco_snapshot` | `TEXT NOT NULL CHECK (modo_preco_snapshot IN ('fixo','orcamento'))` | Price mode at submission. |
| `preco_unitario_centavos`, `total_centavos` | `INTEGER` nullable | Fixed values; both NULL for quote-only. |
| `opcoes_snapshot_json` | `TEXT NOT NULL DEFAULT '[]'` | Validated option labels/answers and server-computed modifiers. |
| `detalhes` | `TEXT NOT NULL DEFAULT ''` | Bounded item-specific details. |

A fixed-price line requires a positive non-NULL unit price and line total. A quote-only line stores NULL amounts, never zero as a quote marker. Index: `(solicitacao_id, id)`.

### 4.7 `solicitacao_publica_eventos`

Append-only request history; do not store PII in event descriptions.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Event identity. |
| `solicitacao_id` | `INTEGER NOT NULL REFERENCES solicitacoes_publicas(id) ON DELETE RESTRICT` | Parent request; physical deletion is blocked while append-only audit events exist. Retention anonymizes the parent instead. |
| `tipo_ator` | `TEXT NOT NULL CHECK (tipo_ator IN ('publico','prestador','sistema'))` | Actor category. |
| `prestador_id` | `INTEGER` nullable, no FK | Immutable historical provider ID; retain the identifier even if the provider is later deactivated or removed. The actor is verified against current DB state when the event is written. |
| `acao` | `TEXT NOT NULL` | Event code. |
| `status_anterior`, `status_novo` | `TEXT` nullable | Transition record. |
| `motivo` | `TEXT NOT NULL DEFAULT ''` | Bounded non-PII explanation. |
| `criado_em` | `TEXT NOT NULL` | Event timestamp. |

Index: `(solicitacao_id, criado_em, id)`. Implement append-only behavior in the application service and protect event rows against update/delete (e.g. reviewed SQLite triggers); retention erases PII-bearing parent/item fields but preserves permitted non-PII event metadata.

### 4.8 Reversibility and FK notes

- New catalogue columns and new tables are additive. Existing services are unpublished, quote-only, quantity 1, and are not made public by deployment.
- Option groups/choices can be deactivated. Historical request items keep their own option snapshots.
- `servico_id ON DELETE SET NULL` keeps the request item snapshot if the catalogue service is deleted; option groups/choices cascade from the catalogue service/group.
- `protocolo` is not a bearer credential. The separate receipt token is a short-lived bearer capability and is stored only as a hash. No request status lookup or PII access is exposed by that token; the receipt response returns a generic acknowledgement plus the human protocol only.
- Requests are anonymized according to the approved retention rule. Hard deletion is not automatic. A destructive migration rollback is not the normal rollback path: disable the public setting, stop writes, preserve/export records under policy, and retain unused additive schema until an explicitly approved backup/compatibility review.

## 5. Options model and validation contract

### 5.1 Supported types

- `unica`: exactly one choice when required; at most one choice.
- `multipla`: a bounded set of distinct choices; `min_escolhas` and `max_escolhas` control cardinality.
- `texto`: bounded plain-text answer; no client-side price field. If the group is configured `forca_orcamento=1`, any submitted answer makes the line quote-only.
- `inteiro`: bounded whole-number answer; no client-side price field. If the group is configured `forca_orcamento=1`, the item becomes quote-only.

For `unica` and `multipla`, each active choice may add a non-negative fixed price in cents or force a quote. A choice that forces a quote overrides fixed-price display for the entire service line. If several fixed modifiers are selected, the server applies the approved rule exactly once per line or once per quantity; see Open Decisions.

### 5.2 Server-side validation

On every submission, the service must reload the published, active service and all active option groups/choices from the database. It must reject:

1. option group IDs that do not belong to the submitted service;
2. inactive, unknown, duplicated, or cross-service choice IDs;
3. missing required answers or cardinalities outside the configured min/max;
4. text exceeding `max_caracteres`, malformed UTF-8, unexpected control characters, or values outside approved numeric bounds;
5. option answers for groups that are not configured on that service;
6. unexpected request properties, including `price`, `price_cents`, `unit_price`, `subtotal`, `total`, `discount`, or similar client-calculated fields.

The server stores the resolved choice labels, answer values, modifier amounts, and quote-only effect in the item snapshot. A stale or unpublished service/option must invalidate the submission instead of silently accepting a changed configuration.

---

## 6. Public request contract

### 6.1 Request fields

Proposed public input:

- `chave_idempotencia`: cryptographically random 256-bit idempotency key.
- `revisao_catalogo`: server-issued revision/fingerprint for the service/option configuration rendered to the visitor.
- `itens[]`: each contains only `servico_id`, `quantidade`, selected option IDs/answers, and bounded `detalhes`.
- contact name and phone;
- address fields only to the extent approved as necessary;
- bounded general note;
- required privacy-consent checkbox plus the server-known privacy notice version.
- bot challenge token and honeypot field.

Do not ask for CPF/CNPJ or create an account in this public form. If identity/document verification is needed before creating an OS, the provider performs it later through the existing customer workflow.

### 6.2 Validation limits

Proposed initial limits (subject to human confirmation): no more than 10 cart lines, each line quantity constrained by the service's own min/max, no more than 20 total units unless a service-specific rule says otherwise, 1,000 characters per item detail, 2,000 characters for the general note, 100 characters for a name, 30 characters for a phone input before normalization, and explicit maximum lengths for every address field. Reject invalid UF/CEP formats, malformed input, unexpected keys, and empty carts. Use the existing body-size parser limit (`PREAUTH_MAX` is selected for unauthenticated posts at `portal_prestador.py:4219-4220`); confirm its numeric value and choose a tighter request-specific cap before implementation.

These are proposed application limits, not claims about current behavior.

### 6.3 Idempotency and duplicate handling

1. The browser creates a fresh random 256-bit idempotency key for a new checkout attempt and retains it only until the receipt is confirmed. The database stores `SHA-256(raw_key)` in `chave_idempotencia_sha256`, never the raw key.
2. On duplicate key with the same non-NULL `payload_normalizado_sha256` within 24 hours of original creation, return the same request/protocol without creating another request, but mint a fresh 256-bit receipt token, replace the stored token hash/expiry, and set a new receipt cookie. This invalidates any earlier receipt cookie for that request; no raw token is stored or recovered. The 24-hour replay window is a proposal that requires approval.
3. On duplicate key with a different `payload_normalizado_sha256`, or after the 24-hour replay window, return `409 Conflict` and require a fresh checkout key. If the stored payload digest is NULL after PII erasure, always return an expired/conflict result; do not compare or reconstruct erased data.
4. The unique constraint is the concurrency arbiter. A simultaneous retry must resolve by re-reading the row after the unique-conflict path.
5. Generate the human protocol server-side with sufficient randomness; on a rare unique collision, retry in a bounded loop. Separately generate a 256-bit receipt token, store only its SHA-256, and deliver it in a short-lived HttpOnly cookie scoped to `/pedido/recebido`. The token expires after 15 minutes and is a bearer capability for the generic receipt only.
6. The catalogue revision is compared under the writer transaction. If price, publication, options, quantity rules, or active state changed since the visitor loaded the cart, return `409 Conflict` with a safe “refresh your cart” message. Do not silently accept an unexpected current price.


**Canonical bytes for `payload_normalizado_sha256`:** reject unknown fields first, then construct a new server-side object containing only the validated business inputs. Normalize all text to Unicode NFC, convert CRLF/CR to LF, trim leading/trailing whitespace, and use empty strings for absent optional text. Normalize phone to the validated Brazilian digit form used by the contact validator. Use integers for service IDs, quantity, option IDs, and bounds; never floats or client prices. Reject repeated service lines for the same service rather than trying to merge them. Sort items by `servico_id`; sort option groups by `grupo_id`; sort choice IDs numerically for `multipla`; preserve text-answer case after normalization. Include normalized contact, address, notes, item details, selected options, quantity, and privacy-notice version. Exclude the idempotency key, catalogue revision, CSRF, honeypot, bot-challenge token, IP, cookies, request timestamps, and all price/total fields. Serialize using UTF-8 JSON with sorted object keys, compact separators, and no ASCII escaping (`sort_keys=True`, `separators=(',', ':')`, `ensure_ascii=False`), then calculate SHA-256 over those bytes. The same semantic input therefore yields the same digest independent of JSON key order or choice ordering.

### 6.4 What is snapshotted vs referenced

**Snapshot at submission:** service name/description/unit; quantity; price mode; fixed price/line total if applicable; selected option labels and answer values; option modifiers; per-item details; request subtotal/quote indicator; privacy notice version and notice digest; consent timestamp.

**Reference only:** nullable `servico_id` for navigation back to the current catalogue; provider actor ID in events. The live catalogue is never used to reconstruct the original request display.

**Never create automatically:** `clientes`, `v9_usuarios`, `v9_organizacoes`, account links, `ordens_servico`, finance records, or OS attachments.

### 6.5 State machine

Proposed states:

```text
Pendente ──► Em análise ──► Atendida
    │              │
    ├──────────────┴──────► Recusada
    │
    └── retention job ───► Expirada
```

- `Pendente`: received; not yet reviewed.
- `Em análise`: an authorized provider administrator has started review.
- `Atendida`: provider has completed the intake/hand-off. This state does not mean an OS was created, work was performed, or payment exists. Keep it as an intake state only.
- `Recusada`: refusal reason required; no customer/OS/finance record is created.
- `Expirada`: automatic closure after the approved retention rule; event records the system action.

Any subsequent conversion to a verified customer and OS uses the existing workflows and is a distinct, explicit action. Whether conversion should link `cliente_id`/`os_id` back to the request is an Open Decision; do not add those columns until approved.

Every transition is an event appended in the same writer transaction. Invalid transitions return a conflict and produce no partial write.

---

## 7. Route contract and precedence

### 7.1 Public and authenticated paths

| Method / path | Anonymous | Authenticated client | Authenticated provider | Purpose |
|---|---|---|---|---|
| `GET /` | Public landing only when global setting is ON; otherwise existing login fallback | Preserve client dashboard | Preserve provider dashboard | No authenticated home is replaced. |
| `GET /servicos` | Published catalogue when setting is ON | Published catalogue when setting is ON | **Preserve existing provider catalogue-management page.** | Explicit dispatch for the path collision. |
| `GET /servicos/<numeric-id>` | Published detail when setting is ON | Published detail when setting is ON | Do not shadow existing provider `/servicos/<id>/editar` or other management subroutes. | Public service detail. |
| `GET /carrinho` | Cart shell when setting is ON | Cart shell when setting is ON | Deny unless explicitly justified later. | Browser-only non-PII cart. |
| `GET /pedido/novo` | Form when setting is ON | Form when setting is ON | Deny. | Public intake form. |
| `POST /pedido/novo` | Public intake only when setting is ON and all controls pass | Same public-intake contract when setting is ON; no client linkage or OS creation | Deny in provider context | Create a pending intake request only. Check kill switch before parsing body. |
| `GET /pedido/recebido` | Generic acknowledgement only with valid short-lived receipt cookie | Same | Deny | Receipt token is a bearer capability; rate-limited separately. No PII/status details. |
| `GET /catalogo-publico` | Deny | Deny | Active provider administrator only | Global setting, publication overview, and service configuration. |
| `GET /catalogo-publico/<service-id>` | Deny | Deny | Active provider administrator only | Configure price mode, category, quantity rules, option groups and choices. |
| `POST /catalogo-publico/ativacao` | Deny | Deny | Active provider administrator, CSRF, origin check, writer transaction | Enable/disable public routes. |
| `POST /catalogo-publico/<service-id>/salvar` | Deny | Deny | Active provider administrator, CSRF, origin check, writer transaction | Save publication/category/price/quantity/order metadata. |
| `POST /catalogo-publico/<service-id>/grupos/criar` and `/grupos/<group-id>/salvar` | Deny | Deny | Active provider administrator, CSRF, origin check, writer transaction | Create/update a typed option group. |
| `POST /catalogo-publico/<service-id>/grupos/<group-id>/desativar` | Deny | Deny | Active provider administrator, CSRF, origin check, writer transaction | Deactivate a group without deleting historical snapshots. |
| `POST /catalogo-publico/<service-id>/grupos/<group-id>/opcoes/criar` and `/opcoes/<choice-id>/salvar` | Deny | Deny | Active provider administrator, CSRF, origin check, writer transaction | Create/update a selectable option. |
| `POST /catalogo-publico/<service-id>/grupos/<group-id>/opcoes/<choice-id>/desativar` | Deny | Deny | Active provider administrator, CSRF, origin check, writer transaction | Deactivate a choice without deleting historical snapshots. |
| `GET /solicitacoes-site` | Deny | Deny | Active provider administrator only | Admin request inbox; list view should expose only a minimal summary. |
| `GET /solicitacoes-site/<id>` | Deny | Deny | Active provider administrator only | Request detail and PII view; current DB-backed read authorization and no-store. |
| `POST /solicitacoes-site/<id>/analisar`, `/atendida`, `/recusar` | Deny | Deny | Active provider administrator, CSRF, writer transaction | Apply allowed state transitions; refusal requires a reason. |
| `POST /solicitacoes-site/<id>/exportar`, `/anonimizar` | Deny | Deny | Active provider administrator, CSRF, writer transaction | Controlled export or erasure under the approved privacy policy. |
| Existing `/solicitar` | Do not alias | Preserve existing authenticated client flow | Preserve existing behavior/authorization | Separate legacy/client workflow. |
| Existing `/servicos`, `/servicos/novo`, `/servicos/<id>/editar`, `/servicos/salvar`, archive/delete/reactivate | Deny | Deny | Preserve existing provider management behavior | Existing `/servicos` management precedence remains intact for provider context. |

### 7.2 Admin configuration surface — required, not optional

Choose a dedicated **`/catalogo-publico`** surface rather than relying on direct SQL or hiding publication controls in an otherwise unrelated form. It has:

- an overview showing each existing catalogue service's publication state, category, public price mode, and configured quantity unit/min/max;
- a per-service editor for publish/unpublish, category, fixed/quote mode, quantity bounds, ordering, and option groups/choices;
- a global enable/disable control for `configuracoes_catalogo_publico.habilitado`;
- visible validation errors and an explicit confirmation for publishing or disabling the whole catalogue.

Add one web-only navigation item in `flavors/autoseg/modules/autoseg_web_navigation.py`, e.g. `NavItem("public-catalog", "Catálogo público", "/catalogo-publico", permission="provider.manage.all", contexts=("provider",), surfaces=("web",), ...)`. The navigation entry is presentation only; every GET/POST must independently perform current DB-backed admin authorization.

**Authorization contract:** reads use a normal read-only/deferred SELECT path that verifies an active provider row and current admin membership; do not use `BEGIN IMMEDIATE` just to display a page. Writes acquire one `BEGIN IMMEDIATE`, call `work_item_access.require_admin_locked(connection, principal)` on that same connection, validate CSRF and same-origin request policy, then write the service/config change and its audit event atomically. Do not rely on a session dictionary's cached `admin` boolean as the final authority.

### 7.3 Dispatch precedence

1. Preserve explicit retired-route and alias handling.
2. Resolve active session and selected identity context. An account with a provider membership is not automatically in provider context.
3. If active context is client, preserve its existing `/` dashboard and `/solicitar` behavior. Permit the public catalogue/cart/intake allowlist only while the global setting is ON. Do not silently route `/solicitar` to `/pedido/novo`.
4. If active context is provider, preserve provider `/` and existing `/servicos` management routes. Expose `/catalogo-publico` and `/solicitacoes-site` only after current DB-backed admin authorization. Do not apply the public kill switch to provider management pages.
5. If anonymous, check the singleton setting before dispatching the explicit public allowlist (`/`, `/servicos`, `/servicos/<numeric-id>`, `/carrinho`, `/pedido/novo`, `/pedido/recebido`). If disabled or the setting cannot be read, deny public catalogue routes before body parsing; `/` falls back to the current login behavior.
6. Every other path retains existing auth/404 behavior. No broad `/servicos/*` prefix catch.

### 7.4 Kill-switch behavior at the HTTP boundary

- `GET` public paths are hidden/denied when `habilitado != 1`.
- Anonymous/client `POST /pedido/novo` checks the setting immediately after path/context classification and before `self.form(...)`, multipart parsing, bot-token parsing, or PII validation.
- Missing setting row, invalid value, SQLite error, or incomplete migration fails closed. Public request data is not accepted.
- `/catalogo-publico` remains available to active administrators while disabled so they can configure the catalogue or re-enable it.
- This is a DB-backed switch, not a new environment variable. Migration seeds it OFF. Only an authenticated admin action can turn it ON.

### 7.5 Shared shell and static assets

Use `Handler.pagina()` and the shared `ShellPage`/`officina_web.render_page()` path (`portal_prestador.py:1146-1157`). Serve all client-side behavior from an exact, same-origin static asset mapping, following the existing explicit `/static/cliente_whatsapp.js` route (`portal_prestador.py:3799-3809`). No generic filesystem path, inline script, third-party origin, or CSP weakening. Keep `Cache-Control: no-store` for forms, receipts and admin PII pages.

The canonical public URL is `https://autoseg.app`. `maf.autoseg.app` remains the separate finance product. `autoseg.com` must not appear in content or configuration.

## 8. Pricing contract

### 8.1 Fixed-price service

- The provider explicitly selects `modo_preco_publico='fixo'` and publishes the service.
- The server calls the existing catalogue calculation as a starting point, using the current service record and server-owned material/composition data (`catalogo_servicos.py:165-182`).
- The server adds validated option modifiers in integer cents under the approved per-line/per-unit rule.
- A fixed public service must have a strictly positive server-calculated amount. If it calculates to zero or cannot be calculated, publication/submission fails closed; it must be changed to quote-only or corrected by an administrator.

### 8.2 Quote-only service

- `modo_preco_publico='orcamento'` or a selected option's `exige_orcamento=1` means quote-only.
- Do not send a numeric `0` as the public price. Do not persist zero as a representation of “quote required”. Store `NULL` for the item unit/line amount and display “Sob orçamento”.
- A quote-only item remains in the cart and request snapshot; it is not discarded.

### 8.3 Mixed cart

- `subtotal_conhecido_centavos` is the sum of fixed lines only.
- `tem_item_orcamento=1` means one or more lines need manual pricing.
- Show a known subtotal only when there is at least one fixed item. State visibly that quote-only items are not included and that the final amount depends on a later quote.
- Do not call the known subtotal a final total or allow payment/finance creation from public intake.

### 8.4 Browser tampering and stale data

The browser submits only IDs, quantities, option IDs/answers, descriptions, and the catalogue revision. It cannot submit an amount. Reject unexpected amount fields rather than ignoring them. Re-read current price, materials, options, active state, visibility, quantity limits, and revision on the server. A stale revision returns `409`; client-side display values are never trusted.

### 8.5 Quantity semantics

Quantity is defined per service, not globally. The proposed first implementation stores integer min/max and a unit label per service. For a “troca de interfone” style one-off job, the safe default is quantity 1; repeatable units can be explicitly configured up to the approved maximum. Fractional linear-meter quantities require a separate decision and likely a Decimal/scaled-integer pricing contract; do not approximate with floats.

---

## 9. Abuse controls and privacy proposal

### 9.1 Rate limiting — Cloudflare edge + application aggregate guard

**Verified limitation:** `PublicBudget` uses the socket peer address only and intentionally ignores forwarding headers (`officina/application/public_limits.py:1-7,26-41`). Behind the fixed Cloudflare Tunnel, the origin peer is the local `cloudflared` process. Therefore an application-level per-IP claim would collapse visitors into one loopback bucket. The app must not trust a client-supplied `CF-Connecting-IP` header merely because it is present.

**Chosen proposal:** enforce the per-visitor submission rule at Cloudflare's edge, and retain an independent aggregate origin budget in AUTOSEG.

- Required Cloudflare WAF/rate-limiting rule: match `POST /pedido/novo`; limit **3 requests per Cloudflare-observed client IP per 10 minutes**. Count rejected attempts as well as accepted attempts. This is a deployment prerequisite, not something the local `PublicBudget` can emulate behind the tunnel.
- Keep the site origin bound to loopback for the tunnel path (`runtime_config.provider_server()` defaults to `127.0.0.1`; `runtime_config.py:148-164`). Do not expose the origin port directly to the Internet. The WAF rule must be enabled and verified in staging before the DB kill switch can be enabled in production.
- Application fallback: add a dedicated `request` category with its own **600-second** period and a deliberately aggregate ceiling (proposal: 120 attempts/10 minutes per origin peer) to protect the single origin if the edge rule is misconfigured or unavailable. This aggregate ceiling is not described as a per-person limit.
- Add a dedicated `receipt` read category with its own period (proposal: 60 requests/10 minutes per origin peer), because the receipt cookie is a bearer capability.
- Extend `PublicBudget` to accept category-specific periods; its current single `period` cannot express a 10-minute request window (`public_limits.py:16-24`). Do not trust `CF-Connecting-IP` in application code in this design.
- Classify public `GET /`, `/servicos`, `/servicos/<numeric-id>`, `/carrinho`, and `/pedido/novo` under the `read` budget. Classify `GET /pedido/recebido` under `receipt` and `POST /pedido/novo` under `request`. The limiter wrapper must continue running before `do_GET`/`do_POST` body parsing (`portal_prestador.py:4900-4904`).
- If Cloudflare WAF per-IP rate limiting is unavailable in the active account or cannot be verified, keep the DB switch OFF; do not silently fall back to pretending the origin aggregate is per-user.

These counts are initial policy proposals and require human approval plus staging verification.

### 9.2 Bot control under the current CSP

Third-party Turnstile/reCAPTCHA cannot be assumed compatible with the present policy: `script-src`, `connect-src`, `form-action`, and `default-src` are same-origin/deny-by-default (`portal_prestador.py:1131`). Do not weaken CSP or add external origins for this feature.

**Proposal for review:** use a first-party, short-lived, single-use challenge issued by the server and verified before accepting a request, plus a honeypot and minimum form-completion time. A same-origin external script may perform an adaptive proof-of-work challenge using browser APIs; the server must bind the challenge to a nonce, expire it quickly, and reject replay. Provide a no-JavaScript or accessible alternative only after abuse testing. Proof-of-work is a friction mechanism, not proof of a human; it must supplement, not replace, server rate limits and operational monitoring.

The challenge token must not be stored in the request row, cart storage, logs, or URLs. Do not rely on a hidden honeypot alone.

### 9.3 Consent copy and purpose

Proposed visible, unchecked consent line (final wording and privacy policy must be approved before collection):

> “Autorizo a AUTOSEG a usar meu nome, telefone e endereço exclusivamente para responder, avaliar e organizar este pedido de serviço. Li o Aviso de Privacidade.”

Purpose: respond to the specific service request, clarify scope/location, and arrange the next step. No marketing, unrelated outreach, account creation, or automatic OS/customer creation. The immutable notice source is proposed at `flavors/autoseg/config/privacidade/solicitacao_publica/<versao>.md`. A published version is append-only: never edit or replace an existing version file; create a new version for wording changes. Load the file by an allowlisted version identifier from the application-owned config directory, compute SHA-256 over the exact UTF-8 bytes served, and store both `aviso_privacidade_versao` and `aviso_privacidade_sha256` with the request. Keep old versions in Git for the full retention/audit period. Link the notice from the same origin; record its version and consent timestamp.

Do not deploy the form until the privacy notice names a real, monitored privacy contact. The contact channel is a human decision and must not be invented in code or in this proposal.

### 9.4 Proposed retention rule (requires human/legal approval)

This is a proposed operational rule, not a statement of legal compliance:

1. `Pendente` and `Em análise`: retain request PII for at most **90 days after creation**. If not resolved by then, mark `Expirada`, append a system event, and erase/anonymize PII in that same maintenance run.
2. `Atendida` or `Recusada`: erase/anonymize PII **30 days after closure**. `Expirada` rows follow the immediate erasure rule in item 1; they do not receive an additional 30-day period.
3. If a request is manually converted through the existing verified customer workflow, copy only the necessary data into the proper customer/OS records under that workflow; erase the public-intake copy within **30 days of conversion**. The conversion and erasure must be audited.
4. Retention runs through an explicit maintenance job/command with a dry-run mode, bounded batch size, audit output, and a documented schedule (daily is proposed). It must not run on a page render or in a public request.
5. During PII erasure, blank `contato_nome` and `contato_telefone`, set optional contact/address fields and PII-bearing free-text snapshots to NULL or empty values according to their constraints, set `payload_normalizado_sha256` to NULL, and clear any expired `token_recibo_sha256`. Keep the non-PII `chave_idempotencia_sha256` so a previously used idempotency key cannot silently create a second request; if that key is replayed after the payload digest has been erased, return an expired/conflict result without revealing whether personal data remains.
6. After erasure, preserve only non-PII request/item snapshot data and non-PII event metadata needed for operational audit, subject to a separately approved retention schedule. If snapshots themselves can contain personal data in free text, redact those fields too.

### 9.5 Access, export, deletion

- Only active AUTOSEG provider administrators may read full request PII. Employees/non-admin providers receive no access by default.
- Inbox list can show a minimal summary. Opening a request uses ordinary SELECTs and a current DB-backed admin check, without `BEGIN IMMEDIATE`; record the access in a privacy-safe, access-controlled security log outside SQLite (actor provider ID, request ID, action, timestamp only). Its concrete path, rotation, permissions, and retention must be approved with the deployment logging policy; do not invent a log destination during implementation. Export is a controlled action and is recorded in the same writer transaction as its audit event.
- Provide a verified, admin-mediated data-export path for the person who submitted the request and a deletion/anonymization path. A request from a caller is not enough to disclose data; verify contact ownership through a separate approved process.
- Admin exports must be `no-store`, short-lived, and not saved to repository/runtime logs. Do not put PII into the URL or export filename. Neither the file audit log nor the database audit events store form fields, address, name, phone, receipt cookie, or token.
- Erasure must clear all PII-bearing columns and text fields, not merely hide the inbox row. Preserve only the minimum non-PII audit record.

### 9.6 Receipt capability and protocol

The human `protocolo` is a reference code, not an authenticator. The actual public receipt is protected by a separate random **256-bit bearer token**. A same-payload idempotent retry rotates this token and replaces the stored hash/expiry, invalidating any earlier receipt cookie; this permits the server to reissue receipt access without ever storing the raw token. On successful POST, store only `SHA-256(token)` in `token_recibo_sha256`, set an HttpOnly, SameSite=Strict cookie scoped to `/pedido/recebido`, and expire it after 15 minutes. The receipt route performs a read-only lookup by token hash and returns only a generic acknowledgement plus the non-secret protocol; it does not expose contact data, status history, or an edit/cancel capability. No token appears in the URL. Clear the cookie on invalid/expired receipt. Rate-limit the receipt route under its own `receipt` category and return `Cache-Control: no-store`; do not log cookie values. If later product requirements need status checking, cancellation, or document access, that is a separate capability design and must not be added to this token by implication.

---

## 10. Migration plan — canonical owner and all startup paths

### 10.1 Exact file and function

- **Canonical schema owner:** `officina/application/bootstrap.py::preparar_esquema_compartilhado(banco=None)` — new schema-only function.
- **Feature migration module:** `officina/core/solicitacoes_publicas.py::instalar(banco)` — new additive migration, called only from the canonical schema owner.
- **Existing local wrapper:** `officina/application/bootstrap.py::preparar_banco_local(banco=None)` delegates schema work to `preparar_esquema_compartilhado()` and then performs its existing non-schema configuration/recovery work.

This exact location is chosen so schema ownership stays in the application bootstrap layer and the feature-specific DDL remains in a core migration module. The new migration function is not called by a route, page renderer, business query, save operation, `PortalPrestador.iniciar()`, or `api_server.start()`.

### 10.2 Canonical schema order

The common schema function is the only place that orders SQLite schema installers. Proposed dependency order, reconciled from the currently separate setup sequences:

1. `criar_banco(caminho)` — base tables/columns (`officina/core/banco.py:34-178`).
2. `ext.instalar(caminho)` — provider table and provider-owned tables.
3. `fluxo.instalar(caminho)`, `aten.instalar(caminho)`, `cad9.instalar(caminho)` — operational/customer schema currently installed after provider/base tables.
4. `estoque.instalar(caminho)`, `empresa.instalar(caminho)`, `catalogo.instalar(caminho)` — catalogue dependencies and existing service catalogue.
5. `composicao.instalar_banco(caminho)` — current composition columns, after `catalogo_servicos` exists (`bootstrap.py:21-25`; `composicao.py:938-952`).
6. `prod.instalar(caminho)`.
7. `pj_publico.instalar(caminho)`.
8. `feedback.instalar(caminho)`.
9. `api_financeiro.instalar(caminho)`.
10. `api_desktop.instalar(caminho)`.
11. `web_session.install(caminho)` only when the repository's existing durable-session mechanism is enabled.
12. `solicitacoes_publicas.instalar(caminho)` — feature migration, after `catalogo_servicos`, `prestadores`, and the admin table exist.
13. Return from schema function. Only after success may the server bind/listen.

This is the proposed single call order assembled from the four existing setup paths. Before implementation, inspect each of the six server/API-specific installers for FK dependencies and adjust only with a documented dependency reason; do not leave any installer in the portal or API server itself.

`composicao.instalar()` creates/ensures a configuration file and is not SQLite DDL; keep it in a separate configuration/setup stage. Report recovery, legacy OS reconciliation, filesystem work and background dispatch are also not schema migrations and remain outside the schema-only helper.

### 10.3 Required reconciliation of every current path

| Current path | Verified current behavior | Required v2 target |
|---|---|---|
| GTK/local | `preparar_banco_local()` in `officina/application/bootstrap.py:13-30`; called from GTK (`gtk_login.py:237-247`, `gtk_app.py:110-118`). | It delegates to `preparar_esquema_compartilhado()` once, then performs non-schema local work. |
| CLI site/API | `scripts/autoseg/cli.py:208-214` launches `servidor_backend.py --site` or `--api`; `_instalar_base()` at `servidor_backend.py:61-72` currently runs its own installers. | `_instalar_base()` becomes a thin call to `preparar_esquema_compartilhado()`. `run_site()`/`run_api()` must call it before starting either server (`servidor_backend.py:88-114`). The CLI itself remains orchestration only. |
| Provider portal | `PortalPrestador.iniciar()` currently installs modules (`portal_prestador.py:1071-1082`). | Remove schema installers from portal startup. Treat schema readiness as a precondition; tests/direct callers must run the canonical bootstrap before `iniciar()`. No DDL from the request server class. |
| Headless API | `api_server.main()` installs base modules (`api_server.py:121-145`); `api_server.start()` installs API modules (`api_server.py:88-105`). | Direct `api_server.main()` delegates to the canonical bootstrap before `start()`. `api_server.start()` does not install schema; callers must provide an already bootstrapped database. |

This corrects the earlier omission: `servidor_backend` is the actual CLI site/API path and is part of the blocking ownership consolidation. The canonical helper must include the union of schema installers required by GTK, the site, and the headless API. Do not simply call all of `preparar_banco_local()` from server startup: its non-schema work must remain separate.

Also remove DDL from operational/service paths. In particular, `catalogo.salvar()` currently calls `composicao.instalar_banco()` (`catalogo_servicos.py:103-109`); after the approved refactor, that schema work belongs only to the canonical bootstrap. Search for any other nested `instalar()`/`instalar_banco()` calls in services and route handlers during implementation Step 0.5.

### 10.4 Migration transaction and idempotency

- Open the DB via the established connection helper, enable foreign keys, explicitly acquire `BEGIN IMMEDIATE`, inspect schema, and apply DDL/backfill in one transaction. Keep the migration bounded and deterministic.
- Use individual `connection.execute()` statements for each `CREATE TABLE`, `CREATE INDEX`, `ALTER TABLE`, `INSERT`, and backfill. **Do not use `executescript()` inside a transaction expected to roll back.** Python's `sqlite3` documentation states that `executescript()` implicitly commits a pending transaction before executing the script under legacy transaction control: [Python sqlite3 transaction control](https://docs.python.org/3/library/sqlite3.html#transaction-control). The migration must be able to roll back the full unit on failure.
- Use `PRAGMA table_info(catalogo_servicos)` plus fixed identifiers and the existing `adicionar_coluna_se_nao_existir()` convention (`officina/core/banco.py:170-178`). Never interpolate a caller-supplied table or column name.
- Add `quantidade_minima` before `quantidade_maxima`; defaults for existing rows are both 1, so the cross-column CHECK remains true for the backfill. Test this with the exact minimum SQLite version supported in production; the disposable 3.46.1 probe is not a substitute for the deployment matrix.
- Create new tables/indexes idempotently. Insert singleton settings row `id=1, habilitado=0` with conflict-safe semantics. If an existing object has an incompatible shape, abort startup with a clear migration error; do not try to repair by guessing.
- Existing catalogue rows remain unpublished and quote-only, category empty, quantity 1, and safe display order. Do not infer publication/price mode from old prices. No request/PII rows are backfilled.
- The migration is safe to run again: a second call must make no schema/data change. A failure must roll back all feature DDL and seed data before any server listens.

### 10.5 Existing production DB and rollback

- Apply schema only in a controlled maintenance/deploy step against a verified backup; keep public setting OFF. The application must abort startup if migration fails or the feature schema is incomplete.
- Rollback switch is now concrete: set `configuracoes_catalogo_publico.habilitado=0` through the authenticated `/catalogo-publico` admin action. This immediately denies/hides public routes and rejects public POST before reading its body. It does not delete catalogue data or pending requests.
- If code is rolled back, retain additive columns/tables by default. Do not attempt automatic DROP COLUMN/DROP TABLE. Stop writers and use an explicitly approved destructive rollback only after backup, retention/export review, and compatibility analysis.
- Existing production services remain private until an admin deliberately publishes them and enables the global setting. The initial migrated setting stays OFF even if service rows are configured.

## 11. Test plan — real repository fixtures and HTTP behavior

No tests were run for this inspection. The following is a plan for the implementation PR.

### 11.1 Existing fixture patterns to build on

- `tests/test_officina_web.py:72-110` creates a temporary SQLite DB, seeds test-only provider/client accounts, starts the real `PortalPrestador`, and tests through HTTP. Its fixture currently calls a subset of installers, not `preparar_banco_local()`.
- `tests/test_rev04_http.py:24-86` is an actual HTTP integration test for provider `/servicos` catalogue administration and admin-vs-employee access; preserve and extend this route contract.
- `tests/test_security_public_limits.py:1-61` covers fake-clock limiter behavior and a real HTTP 429 response; the file has 61 numbered lines (the API's decoded content includes a trailing newline). `tests/test_login_web.py:442-457` covers the login failure throttle.
- The inspected tree contains no `tests/conftest.py`; code search did not find tests calling `preparar_banco_local()`. Existing HTTP tests often create the DB with `criar_banco()` plus a hand-selected set of module installers.

**Required fixture adjustment:** add a fixture that exercises the real canonical schema bootstrap against a temporary DB whose runtime/config/data paths are isolated. The test must not run `composicao.instalar()` against a real user configuration directory. Keep a separate real-HTTP fixture that starts `PortalPrestador` against the same temporary, migrated DB.

### 11.2 Required migration tests

1. Fresh empty temporary DB: canonical bootstrap creates the expected catalogue, options, request, item, and event structures.
2. Existing DB containing the current catalogue: migration adds columns with safe defaults and leaves all old rows unpublished.
3. Repeat migration: second run causes no schema/data change.
4. Incompatible pre-existing schema: bootstrap fails closed before the server accepts requests.
5. Migration rollback test: forced failure leaves no half-installed feature tables/columns where SQLite transactional DDL permits.
6. Startup-path test: local, provider portal, and API entrypoints all use the same schema owner; no duplicate feature migration code remains.
7. Static source/security assertion: no request/page/service handler imports or invokes the migration installer.

### 11.3 Required HTTP tests

Use the actual `PortalPrestador` and real temporary SQLite DB, not mocked handler methods:

- Anonymous `GET /` returns the public landing page; anonymous `GET /servicos` returns published services; unpublished/inactive services are absent; direct detail access to an unpublished/nonexistent service does not leak it.
- Anonymous `GET /carrinho`, `/pedido/novo`, and `/pedido/recebido` render safely and do not cache PII.
- Anonymous `POST /pedido/novo` requires valid consent, bot challenge, honeypot policy, request size, idempotency key, valid catalogue revision, and server-side option validation.
- Authenticated client keeps its current `/` dashboard and existing `/solicitar` behavior; public catalogue routes do not replace those routes or disclose another client’s data.
- Provider keeps the existing management page at `/servicos`, existing `/servicos/novo`, `/servicos/<id>/editar`, save/archive/delete/reactivate behavior, and provider dashboard at `/`.
- Active admin can open `/catalogo-publico`, publish/unpublish, change fixed/quote mode, change category and quantity bounds, create/update/deactivate option groups/choices, and toggle the global setting. Every write requires CSRF, same-origin validation, and current DB-backed admin authority. A non-admin receives 403/404 and no write occurs.
- Non-admin provider cannot read `/solicitacoes-site`, cannot open individual requests, and cannot perform any inbox action. Active admin can read and act. Revoked/inactive admin is denied immediately even if the browser session remains.
- Test an account with more than one membership and selected active context; provider management routes must not be exposed merely because the account has a provider membership.
- Receipt cookie is set only after a successful insert, is HttpOnly/SameSite/short-lived, and is scoped to `/pedido/recebido`; the receipt route validates its hash, returns only a generic acknowledgement and human protocol, rejects expired/invalid tokens without PII, and is rate-limited under `receipt`. No protocol or token appears in the URL or logs.
- Assert exact CSP value remains unchanged; assert no inline `<script>` and no third-party origin in rendered pages; assert scripts are served by explicit same-origin static routes.
- Assert `Cache-Control: no-store` on form, POST response, receipt, inbox, item detail containing private data, and exports.
- Assert every public GET path is classified under `read`, `GET /pedido/recebido` under `receipt`, and `POST /pedido/novo` under `request`; verify the category-specific periods and 429/`Retry-After` before body parsing. For the kill switch, send a real HTTP POST with `Content-Length` but no body and prove the disabled route returns before waiting for/parsing the body. Verify oversized enabled requests are rejected before parsing.
- Verify the Cloudflare WAF rule in a staging deployment from distinct client IPs; unit tests cannot prove Cloudflare edge behavior. If WAF is not enabled/verified, production public setting must remain OFF.

### 11.4 Required domain/security tests

- Fixed price, quote-only, mixed cart, option price modifiers, option-forces-quote, and service-specific quantity min/max.
- Browser-submitted `price`, `price_cents`, `unit_price`, `subtotal`, `total`, and other unknown fields are rejected; server recomputes all amounts.
- Stale catalogue revision, unpublished service, inactive choice, cross-service option, duplicate choice, missing required option, invalid cardinality, excessive text, and malformed values are rejected.
- Same idempotency key/same canonical normalized payload inside the approved replay window returns the same request and rotates the short-lived receipt token; same key/different payload or an expired replay returns conflict; post-erasure replay never discloses PII; semantically identical field/JSON/choice ordering produces the same digest; concurrent duplicate sends create exactly one request; protocol collision path retries safely.
- Request transaction appends initial event atomically; failed insert does not leave partial item/event rows.
- Assert no row is created in `clientes`, `v9_usuarios`, `v9_organizacoes`, `ordens_servico`, `financeiro`, or account/link tables by public intake.
- Read queries use ordinary read transactions and do not acquire `BEGIN IMMEDIATE`; mutation actions use one writer transaction and `require_admin_locked()` on that same connection. Page-level admin PII reads go to the privacy-safe file audit channel described in §9.5, not a SQLite write on the read path. Exports/deletions and state changes are audited in the corresponding writer transaction. Non-admin responses disclose no PII.
- Consent missing/false, wrong notice version, expired/replayed challenge, honeypot filled, rate exceeded, and retention due are all negative tests. After PII erasure, assert `payload_normalizado_sha256` and expired receipt hashes are NULL, while a replayed old idempotency-key hash returns conflict/expired without PII disclosure.
- Retention dry-run identifies due records without mutation; real cleanup erases PII fields and relevant text snapshots, preserves permitted non-PII events, and is idempotent.
- DEV seed is deterministic/idempotent, visibly fictitious, and refuses production DB paths. It is invoked only by an explicit DEV seed command; never by a public page render or every server start.

### 11.5 Commands and evidence

The eventual implementation PR should name exact commands and provide their actual outputs. This Step 0 document has not run any command or test and makes no passing-test claim.

---

## 12. Open decisions for the human

1. **Canonical startup/bootstrap consolidation:** approve `preparar_esquema_compartilhado()` in `officina/application/bootstrap.py` as the only schema owner, including the complete installer union required by GTK, `servidor_backend`, `PortalPrestador`, and `api_server`? Confirm the dependency order after reviewing each installer's FK/table needs.
2. **Cloudflare WAF prerequisite:** confirm the active Cloudflare account can enforce and log the per-client-IP rule for `POST /pedido/novo` (3/10 minutes), and approve keeping the public DB switch OFF until a staging test proves it. The app-level 120/10-minute request budget is aggregate per origin peer, not per visitor.
3. **Public admin surface:** approve `/catalogo-publico` as the dedicated web-only admin screen and its `provider.manage.all` navigation/permission contract; confirm which active administrators may publish and toggle the whole public site.
4. **Quantity units:** confirm integer-only quantities for the first release, quantity ceilings, and whether any first-release service requires fractional meters/length units. Confirm whether option modifiers apply per unit or per line.
5. **Contact/address fields:** confirm whether full address is required for every service or only service categories needing location; approve minimum contact fields and exact input lengths.
6. **Privacy approval:** approve the consent copy, purpose, immutable notice path/version policy, monitored privacy contact, retention periods (90 days pending/in review; 30 days after closure/conversion), deletion/export procedure, and the roles authorized to perform them. Obtain legal/privacy review before enabling PII collection.
7. **Receipt capability:** approve the proposed short-lived HttpOnly receipt cookie (256-bit bearer token, 15-minute expiry, generic receipt only), token rotation on duplicate, 24-hour idempotency replay window, and receipt rate category. Public protocol itself is not an authenticator.
8. **Completion/conversion:** keep `Atendida` as completed intake hand-off, not OS completion. Decide separately whether a verified later conversion should link `cliente_id`/`os_id`; no such columns are proposed now.
9. **Notifications:** is the provider inbox enough for first release, or must a new request-specific email/outbox be implemented? Do not reuse `os_effect_outbox` by creating a fake OS.
10. **Bot control and WAF:** approve same-origin proof-of-work plus honeypot and accessibility fallback, or specify an alternative that works under the exact CSP without third-party origins.
11. **Option pricing:** confirm modifiers are non-negative and whether each is per line or per unit; confirm which text/integer answers force quote-only.
12. **Public catalogue content:** approve service categories, descriptions, image/source policy, price labels, and which service records may be published.
13. **DEV examples:** approve the exact fictitious services/values. Seed only through an explicit `AUTOSEG_DEV=1`-guarded command against the repository's DEV database path; never on page render or every startup. No new public-catalogue environment flag is proposed.

## 13. Approval checklist — no code before sign-off

- [ ] `dev` base SHA, current tip, source paths, and all four schema-setup code paths confirmed.
- [ ] `preparar_esquema_compartilhado()` location/function and installer dependency order approved.
- [ ] `servidor_backend._instalar_base()` delegates to the canonical owner; `PortalPrestador` and `api_server.start()` no longer own schema DDL; direct API main path calls the canonical owner.
- [ ] New migration file/function (`officina/core/solicitacoes_publicas.py::instalar`) approved.
- [ ] Portuguese table names and exact columns/types/defaults/indexes/FKs/constraints approved.
- [ ] SQLite minimum version supported by all target runtimes is confirmed; cross-column quantity CHECK migration test passes in that version.
- [ ] Migration is transactional, uses `execute()` statements (not `executescript()`), idempotent, and fails startup on incompatible schema.
- [ ] Global DB setting defaults OFF, missing/invalid setting fails closed, admin can change it only through `/catalogo-publico`, and disabled public POST is denied before body parsing.
- [ ] Dedicated `/catalogo-publico` configuration page, navigation entry, current DB-backed admin authorization, CSRF, and negative tests approved.
- [ ] Fixed-vs-quote pricing, option model, per-service quantity semantics, snapshots, normalized payload hashing, and duplicate behavior approved.
- [ ] Pending request states approved; `Atendida` remains intake hand-off and does not imply customer/OS/finance creation.
- [ ] Receipt bearer-token semantics, cookie scope/expiry, duplicate-token rotation, idempotency replay window, generic response, and `receipt` rate budget approved.
- [ ] Cloudflare WAF per-client-IP rule is available, configured, and verified in staging; app-level aggregate guard does not get mislabeled per user.
- [ ] Public read paths and `request`/`receipt` POST/GET categories are rate-limited before body parsing.
- [ ] Bot control works under the exact CSP and adds no external origin.
- [ ] Consent, purpose, immutable notice path/hash, retention, deletion/export, access control, and privacy contact approved before collection.
- [ ] Notification scope and delivery owner approved.
- [ ] Domain `autoseg.app` confirmed; MAF stays separate at `maf.autoseg.app`; no `autoseg.com`.
- [ ] Existing HTTP fixtures are migrated to the canonical bootstrap and all public route precedence, real HTTP, CSP, auth, idempotency, tampering, and no-customer/no-OS tests are specified.
- [ ] GTK remains outside this milestone until 6.5 remote auth and later consumes only AppService/LocalService/HttpService; no SQL in widgets.
- [ ] Only after all applicable approvals: implementation may begin on `dev` in small reviewable commits. No schema change or implementation before sign-off.

## 14. Source index

Application-code references below are pinned to `2aa3780f45228b89d52d06a646bbf4356a94a6ad`. The current `dev` tip `12e88ff7da5e1722ee3b2194214fdd977c09ab60` was compared; its intervening commit changes only documentation. New startup-path references were checked at that current tip and are listed separately.

- `officina/application/bootstrap.py:1-30`
- `officina/core/banco.py:22-27,34-43,46-159,170-178`
- `officina/core/catalogo_servicos.py:1-25,89-148,155-182`
- `officina/core/composicao.py:938-952`
- `officina/core/prestadores_ext.py:39-50,52-80`
- `officina/core/empresa_financeiro.py:26-64`
- `officina/core/cadastros_v9.py:84-185`
- `officina/application/public_limits.py:1-96`
- `officina/application/work_item_access.py:65-86`
- `flavors/autoseg/modules/portal_prestador.py:1044-1094,1121-1157,1176-1251,3792-3915,4031-4104,4175-4220,4623-4650,4900-4904`
- `flavors/autoseg/modules/officina_web.py:10-15,44-60`
- `flavors/autoseg/modules/autoseg_web_navigation.py:1-52,120-145`
- `officina/web/navigation.py:1-15`
- `flavors/autoseg/modules/api_server.py:88-105,113-145`
- `flavors/autoseg/modules/servidor_backend.py:61-114` (checked at `12e88ff`)
- `scripts/autoseg/cli.py:208-214` (checked at `12e88ff`)
- `officina/core/os_effect_outbox.py:1-6,55-80,102-152`
- `scripts/autoseg/dispatch_os_effect_outbox.py:29-67,89-96`
- `docs/operations/GMAIL_API.md:1-32`
- `docs/operations/BANCO_TESTE_PRODUCAO.md:43-48`
- `docs/operations/DATA_STORAGE.md:1-26,53-67`
- `docs/operations/BRANCH_MODEL.md:17-25`
- `docs/planning/OFFICINA_WEB_AND_GTK.md:143-160,212-221`
- `docs/planning/WEB_GTK_SHARED_CONTRACT.md:29-65`
- `tests/test_officina_web.py:72-110`
- `tests/test_rev04_http.py:24-86`
- `tests/test_security_public_limits.py:1-61` (61 numbered lines; trailing newline excluded)
- `tests/test_login_web.py:442-457`

---

No files, schema, branches or tunnels were changed.
