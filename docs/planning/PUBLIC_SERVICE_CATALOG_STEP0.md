# AUTOSEG Public Service Catalog — Step 0 Inspection and Migration Proposal

**Scope:** read-only repository inspection and design proposal only.  
**Repository:** `spindler051/AUTOSEG`  
**Branch / inspected revision:** `dev` at `2aa3780f45228b89d52d06a646bbf4356a94a6ad`  
**Production web domain (product requirement):** `https://autoseg.app`  
**Separate finance product:** `https://maf.autoseg.app`  
**Status:** proposal only — not approved for implementation.

> This document distinguishes repository facts observed at the inspected commit from recommendations and unresolved product/security decisions. Line references point to that exact commit, not to a potentially newer branch tip.

---

## 1. Inspection scope and evidence standard

The GitHub branch metadata was read and `dev` resolved to the exact SHA stated in the task. The repository tree at that SHA was also read to confirm the named paths and relevant test files. All findings below are source inspection only.

No local checkout was opened. No tests, migrations, database operations, servers, or tunnels were run. No repository file was written or modified.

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
| HTTP tests | `tests/test_officina_web.py:72-110`, `tests/test_rev04_http.py:24-86`, and `tests/test_security_public_limits.py:1-85` provide existing real-HTTP test patterns and limiter coverage. |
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

**Missing:** anonymous homepage/catalogue/detail/cart/request routes, a request receipt verified against stored state, a provider request inbox, route-precedence tests for these new paths, and a public lead-notification pipeline.

### 2.3 Current bootstrap is split — a blocking integration fact

**Verified facts**

- `officina/application/bootstrap.py:13-30` defines `preparar_banco_local()` with the sequence `criar_banco`, `ext.instalar`, `fluxo.instalar`, `aten.instalar`, `cad9.instalar`, `estoque.instalar`, `empresa.instalar`, `catalogo.instalar`, then composition setup and report recovery.
- The current portal does **not** call `preparar_banco_local()`; it has its own installer sequence inside `PortalPrestador.iniciar()` (`portal_prestador.py:1071-1082`).
- The API headless entrypoint also has its own setup sequence in `flavors/autoseg/modules/api_server.py:121-145`; `api_server.start()` calls its own API installers before creating the server (`api_server.py:88-105`).
- Repository code search for `preparar_banco_local` found the definition and GTK callers (`flavors/autoseg/modules/gtk_login.py:237-247`, `flavors/autoseg/modules/gtk_app.py:110-118`), not portal/API use.

**Consequence:** adding the new migration only to the current `preparar_banco_local()` would not guarantee that an existing production portal database is migrated before the portal serves requests. Conversely, placing DDL directly in `PortalPrestador.iniciar()`, `api_server.start()`, a request handler, or a domain service would create multiple schema owners. The canonical bootstrap boundary must be consolidated before this feature is wired into public routes.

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
- The current `work_item_access.require_admin_locked()` explicitly requires an active writer transaction and a live DB-backed admin check (`officina/application/work_item_access.py:65-86`). Use it only inside an existing writer transaction for mutations. Do not call it merely to list the inbox. A lock-free read path needs a corresponding live DB-backed admin read check under an ordinary SELECT transaction.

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

This policy remains unchanged. Public pages must use same-origin forms and external same-origin JavaScript only. No inline script, no external script, no external CAPTCHA origin, and no CSP weakening. The shared `pagina()`/`ShellPage` path should be used so the current shell, manifest, and PWA behavior are preserved. Keep `Cache-Control: no-store` on request form, submission response, receipt, and admin PII pages.

### 3.5 PII and privacy

- Do not collect name, phone, address, CPF, CNPJ, or other personal data until purpose, consent text, retention, access, export, and deletion are approved.
- Keep PII out of URLs, logs, analytics, audit event text, idempotency keys, browser cart storage, and exception messages.
- Restrict PII reads to currently active AUTOSEG administrators. Record admin PII access/export/deletion in an audit trail without duplicating the PII in that trail.
- The request data must not silently become a customer profile. Any conversion must occur later through the existing verified customer workflow.

### 3.6 Pricing

- The browser never determines or submits prices. The server resolves the active published service and selected active options, then recalculates all amounts in integer cents.
- Quote-only is an explicit state and is never represented or displayed as `R$ 0,00`.
- A mixed cart may show the sum of known fixed-price items as a **known subtotal**, but must state that quote-only items still require a quote and must not show a misleading final total.

---

## 4. Schema proposal

This is a proposal, not approved DDL. Names below are proposed English identifiers to align with current new-module conventions; the existing catalogue table remains `catalogo_servicos`.

### 4.1 Additive columns on `catalogo_servicos`

| Column | Proposed type / default | Purpose |
|---|---|---|
| `publicado` | `INTEGER NOT NULL DEFAULT 0 CHECK (publicado IN (0,1))` | Fail-closed public visibility. Existing rows remain private until explicitly published. |
| `categoria_publica` | `TEXT NOT NULL DEFAULT ''` | Public category label/group. |
| `modo_preco_publico` | `TEXT NOT NULL DEFAULT 'orcamento' CHECK (modo_preco_publico IN ('fixo','orcamento'))` | Explicit price semantics; no inference from a zero price. Existing services default to quote-only until reviewed. |
| `unidade_quantidade` | `TEXT NOT NULL DEFAULT 'un'` | Human-readable unit (`un`, `ponto`, `metro`, etc.). |
| `quantidade_minima` | `INTEGER NOT NULL DEFAULT 1 CHECK (quantidade_minima >= 1)` | Per-service lower bound. |
| `quantidade_maxima` | `INTEGER NOT NULL DEFAULT 1 CHECK (quantidade_maxima >= quantidade_minima)` | Per-service upper bound. Existing services default to one unit until configured. |
| `ordem_publica` | `INTEGER NOT NULL DEFAULT 100` | Stable public ordering without relying on name or insertion order. |

**Indexes:** `idx_catalogo_publico_lista` on `(publicado, ativo, categoria_publica, ordem_publica, nome)`; inspect actual query plans before adding further indexes.

The current `valores_orcamento()` accepts integer quantities 1–20 (`catalogo_servicos.py:165-182`). The proposed per-service min/max replaces a global assumption for the public contract. Fractional quantities such as 2.5 meters are **not** silently supported by this design; see Open Decisions.

### 4.2 `catalogo_servico_opcao_grupos`

One row defines a question or selection group attached to one service.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Group identifier. |
| `servico_id` | `INTEGER NOT NULL REFERENCES catalogo_servicos(id) ON DELETE CASCADE` | Owning service. |
| `chave` | `TEXT NOT NULL` | Stable machine key within the service. |
| `rotulo` | `TEXT NOT NULL` | Public question/label. |
| `tipo` | `TEXT NOT NULL CHECK (tipo IN ('single','multiple','text','integer'))` | Input semantics. |
| `obrigatorio` | `INTEGER NOT NULL DEFAULT 0 CHECK (obrigatorio IN (0,1))` | Required value/selection. |
| `min_escolhas` | `INTEGER NOT NULL DEFAULT 0 CHECK (min_escolhas >= 0)` | Minimum choices for `multiple`. |
| `max_escolhas` | `INTEGER NOT NULL DEFAULT 1 CHECK (max_escolhas >= 1)` | Maximum choices for `single`/`multiple`. |
| `max_caracteres` | `INTEGER NOT NULL DEFAULT 300 CHECK (max_caracteres BETWEEN 1 AND 1000)` | Bound for `text`. |
| `min_numero` / `max_numero` | `INTEGER` nullable | Bounds for `integer`; no arbitrary numeric range. |
| `forca_orcamento` | `INTEGER NOT NULL DEFAULT 0 CHECK (forca_orcamento IN (0,1))` | Free text/number answer means a quote is required. |
| `ativo` | `INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0,1))` | Retire a group without deleting historical snapshots. |
| `ordem` | `INTEGER NOT NULL DEFAULT 100` | Display order. |
| `criado_em`, `atualizado_em` | `TEXT NOT NULL` | Audit timestamps. |

Unique constraint: `UNIQUE(servico_id, chave)`. Index: `(servico_id, ativo, ordem, id)`.

### 4.3 `catalogo_servico_opcao_escolhas`

One row defines a selectable choice for a `single` or `multiple` group.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Choice identifier. |
| `grupo_id` | `INTEGER NOT NULL REFERENCES catalogo_servico_opcao_grupos(id) ON DELETE CASCADE` | Owning group. |
| `chave` | `TEXT NOT NULL` | Stable choice key within the group. |
| `rotulo` | `TEXT NOT NULL` | Display label. |
| `adicional_centavos` | `INTEGER NOT NULL DEFAULT 0 CHECK (adicional_centavos >= 0)` | Server-applied fixed price modifier in cents. |
| `exige_orcamento` | `INTEGER NOT NULL DEFAULT 0 CHECK (exige_orcamento IN (0,1))` | Selecting this choice makes the item quote-only. |
| `ativo` | `INTEGER NOT NULL DEFAULT 1 CHECK (ativo IN (0,1))` | Disable without erasing snapshots. |
| `ordem` | `INTEGER NOT NULL DEFAULT 100` | Display order. |

Unique constraint: `UNIQUE(grupo_id, chave)`. Index: `(grupo_id, ativo, ordem, id)`.

A choice cannot carry an arbitrary browser-supplied price. Negative modifiers/discounts are excluded from this initial proposal pending a specific accounting/pricing decision.

### 4.4 `public_service_requests`

One row represents a public intake lead, not a customer, account, OS, or financial event.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Internal identity. |
| `protocolo` | `TEXT NOT NULL UNIQUE` | Random human reference; not a credential. |
| `idempotency_sha256` | `TEXT NOT NULL UNIQUE` | SHA-256 of a 256-bit client-generated idempotency key; raw key is not stored. |
| `payload_sha256` | `TEXT NOT NULL` | Digest of the normalized, server-validated request payload; permits detecting reuse of one idempotency key with different content without retaining another raw payload copy. |
| `status` | `TEXT NOT NULL DEFAULT 'Pendente' CHECK (status IN ('Pendente','Em análise','Atendida','Recusada','Expirada'))` | Explicit state machine. |
| `contato_nome` | `TEXT NOT NULL` | Minimum contact name after privacy approval. |
| `contato_telefone` | `TEXT NOT NULL` | Minimum response channel after privacy approval. |
| `endereco`, `numero`, `complemento`, `bairro`, `cidade`, `uf`, `cep` | `TEXT` with only approved requiredness | Location needed to assess/organize the work. Collect only fields justified by the chosen workflow. |
| `observacoes` | `TEXT NOT NULL DEFAULT ''` | Bounded general request note; must not prompt CPF or sensitive data. |
| `subtotal_conhecido_centavos` | `INTEGER NOT NULL DEFAULT 0 CHECK (subtotal_conhecido_centavos >= 0)` | Server-calculated fixed-price subtotal only. |
| `tem_item_orcamento` | `INTEGER NOT NULL DEFAULT 0 CHECK (tem_item_orcamento IN (0,1))` | Whether any item/options require a quote. |
| `consentimento_em` | `TEXT NOT NULL` | Timestamp of the explicit, unchecked consent action. |
| `aviso_privacidade_versao` | `TEXT NOT NULL` | Version of the privacy notice presented. |
| `prazo_exclusao_pii` | `TEXT NOT NULL` | Server-calculated PII deletion deadline. |
| `pii_excluida_em` | `TEXT` nullable | Records completion of PII erasure/anonymization. |
| `motivo_decisao` | `TEXT NOT NULL DEFAULT ''` | Bounded reason for refusal/decision; must not contain PII. |
| `criado_em`, `atualizado_em`, `encerrado_em` | `TEXT NOT NULL` / nullable as appropriate | Lifecycle timestamps. |

**Indexes:** `(status, criado_em, id)` for inbox ordering; `(status, prazo_exclusao_pii, id)` for retention sweeps; unique index on `idempotency_sha256` is enforced by its unique constraint.

Do not store the source IP, raw idempotency key, CAPTCHA answer, session token, or PII in an event. If abuse telemetry needs an IP, keep it in the in-memory limiter or a separately approved, time-limited security log with a documented purpose.

### 4.5 `public_service_request_items`

A request can contain multiple services; items preserve what the applicant selected even if the catalogue changes later.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Item identity. |
| `request_id` | `INTEGER NOT NULL REFERENCES public_service_requests(id) ON DELETE CASCADE` | Parent request. |
| `servico_id` | `INTEGER` nullable `REFERENCES catalogo_servicos(id) ON DELETE SET NULL` | Optional live link; not the source of historical display. |
| `nome_snapshot`, `descricao_snapshot`, `unidade_snapshot` | `TEXT NOT NULL` | Exact display details at submission. |
| `quantidade` | `INTEGER NOT NULL CHECK (quantidade >= 1)` | Validated service-specific quantity. |
| `modo_preco_snapshot` | `TEXT NOT NULL CHECK (modo_preco_snapshot IN ('fixo','orcamento'))` | Price mode at submission. |
| `preco_unitario_centavos` | `INTEGER` nullable | Fixed unit price; NULL for quote-only. |
| `total_centavos` | `INTEGER` nullable | Fixed line total; NULL for quote-only. |
| `opcoes_snapshot_json` | `TEXT NOT NULL DEFAULT '[]'` | Validated option labels/answers and server-calculated modifiers at submission. |
| `detalhes` | `TEXT NOT NULL DEFAULT ''` | Per-item bounded free-text detail. |

Constraint: a `fixo` item requires positive non-NULL unit and line prices; an `orcamento` item stores NULL prices, never zero as a quote marker. Index: `(request_id, id)`.

### 4.6 `public_service_request_events`

Append-only audit history for state transitions and administrative access events.

| Column | Proposed type / default | Purpose |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY AUTOINCREMENT` | Event identity. |
| `request_id` | `INTEGER NOT NULL REFERENCES public_service_requests(id) ON DELETE CASCADE` | Parent request. |
| `actor_kind` | `TEXT NOT NULL CHECK (actor_kind IN ('public','provider','system'))` | Actor category. |
| `actor_provider_id` | `INTEGER` nullable `REFERENCES prestadores(id) ON DELETE SET NULL` | Provider actor if applicable. |
| `acao` | `TEXT NOT NULL` | Event code. |
| `status_anterior`, `status_novo` | `TEXT` nullable | State transition. |
| `motivo` | `TEXT NOT NULL DEFAULT ''` | Bounded non-PII explanation. |
| `criado_em` | `TEXT NOT NULL` | Event timestamp. |

Index: `(request_id, criado_em, id)`. Do not store contact details, full form payloads, raw tokens, or email bodies in events.

### 4.7 Reversibility and FK notes

- All new request tables and catalogue columns are additive. New columns default to private/quote-only and therefore do not expose old catalogue rows.
- New option rows can be deactivated; do not hard-delete choices used by historical requests unless their item snapshots are already sufficient and deletion policy explicitly permits it.
- `catalogo_servicos` may be deleted by the existing catalogue workflow (`catalogo_servicos.py:155-164`); `servico_id ON DELETE SET NULL` preserves request item snapshots.
- Option groups/choices cascade with their owning catalogue parent; item snapshots remain independent of those rows.
- Requests should normally be anonymized, not hard-deleted, so a non-PII audit trail can remain. Whether hard deletion is legally or operationally required is an Open Decision.
- Rollback of the feature should first disable public routing and stop writes, export any requests subject to retention, then remove new tables/columns only after an approved backup and compatibility check. SQLite column removal is not assumed. A forward-only rollback (retain unused additive columns/tables, remove code/routes) is the safer default.

---

## 5. Options model and validation contract

### 5.1 Supported types

- `single`: exactly one choice when required; at most one choice.
- `multiple`: a bounded set of distinct choices; `min_escolhas` and `max_escolhas` control cardinality.
- `text`: bounded plain-text answer; no client-side price field. If the group is configured `forca_orcamento=1`, any submitted answer makes the line quote-only.
- `integer`: bounded whole-number answer; no client-side price field. If the group is configured `forca_orcamento=1`, the item becomes quote-only.

For `single` and `multiple`, each active choice may add a non-negative fixed price in cents or force a quote. A choice that forces a quote overrides fixed-price display for the entire service line. If several fixed modifiers are selected, the server applies the approved rule exactly once per line or once per quantity; see Open Decisions.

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

- `request_key`: cryptographically random 256-bit idempotency key.
- `catalogue_revision`: server-issued revision/fingerprint for the service/option configuration rendered to the visitor.
- `items[]`: each contains only `service_id`, `quantity`, selected option IDs/answers, and bounded `details`.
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

1. Browser creates a fresh random request key for a new checkout attempt and retains it only until a receipt is confirmed. The database stores SHA-256 of that key, never the raw key.
2. On duplicate key with the same stored `payload_sha256`, return the same generic receipt/result; do not create another request.
3. On duplicate key with a different `payload_sha256`, return `409 Conflict` and require a fresh checkout key. Do not overwrite the original request.
4. The unique constraint is the concurrency arbiter. A simultaneous retry must resolve by re-reading the row after the unique-conflict path.
5. Generate the human protocol server-side with sufficient random entropy. On a rare unique collision, retry generation inside a bounded loop; do not let a uniqueness collision become an unexplained HTTP 500.
6. The catalogue revision is compared under the writer transaction. If price, publication, options, or active state changed since the visitor loaded the cart, return `409 Conflict` with a safe “refresh your cart” message. Do not silently accept an unexpected current price.

### 6.4 What is snapshotted vs referenced

**Snapshot at submission:** service name/description/unit; quantity; price mode; fixed price/line total if applicable; selected option labels and answer values; option modifiers; per-item details; request subtotal/quote indicator; privacy notice version; consent timestamp.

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
- `Atendida`: provider has completed the request intake/hand-off. This state alone does not assert that an OS or payment exists.
- `Recusada`: refusal reason required; no customer/OS/finance record is created.
- `Expirada`: automatic closure after the approved retention rule; event records the system action.

Any subsequent conversion to a verified customer and OS uses the existing workflows and is a distinct, explicit action. Whether conversion should link `cliente_id`/`os_id` back to the request is an Open Decision; do not add those columns until approved.

Every transition is an event appended in the same writer transaction. Invalid transitions return a conflict and produce no partial write.

---

## 7. Route contract and precedence

### 7.1 Proposed paths

| Method / path | Anonymous | Authenticated client | Authenticated provider | Purpose |
|---|---|---|---|---|
| `GET /` | Public landing page | Preserve existing client dashboard | Preserve existing provider dashboard | Public home without replacing either authenticated home. |
| `GET /servicos` | Public published catalogue | Public published catalogue | **Preserve existing provider catalogue-management page.** | Intent-aware dispatch for the current path collision. |
| `GET /servicos/<id>` | Public published detail | Public published detail | Public detail only if explicitly linked; existing provider subroutes remain management routes | Public item detail. |
| `GET /carrinho` | Public cart shell | Public cart shell | Not a replacement for provider pages | Cart state is browser-only and non-PII. |
| `GET /pedido/novo` | Public request form | Public request form | Not a provider action | Review/submit contact and cart. |
| `POST /pedido/novo` | Allowed with abuse, challenge, size, and idempotency controls | Same public-intake contract | Same public-intake contract only if active provider context is intentionally allowed; default recommendation is to reject provider-context submission | Create pending intake only. |
| `GET /pedido/recebido` | Verify stored reference; generic acknowledgement only | Same | Same | Show receipt only when the request exists; never display PII. |
| `GET /solicitacoes-site` | Deny | Deny | Active provider administrator only | Admin inbox and PII view. |
| `POST /solicitacoes-site/<id>/...` | Deny | Deny | Active provider administrator only, CSRF + writer transaction | Review/decision/export/delete actions. |
| Existing `/solicitar` | Do not alias to the new public form | Preserve current authenticated client workflow | Preserve existing behavior/authorization | Existing client request path remains unchanged. |
| Existing `/servicos/novo`, `/servicos/<id>/editar`, `/servicos/salvar`, archive/delete/reactivate | Deny | Deny | Preserve existing provider admin routes | Do not break provider catalogue management. |

### 7.2 Dispatch precedence

The current router resolves the client branch before provider routing (`portal_prestador.py:3834-3840`) and routes anonymous requests to login after that (`portal_prestador.py:3910-3915`). New public route dispatch must be inserted deliberately, not as a broad prefix catch.

Recommended order:

1. Normalize the path and handle existing explicit retired/alias routes as today.
2. Resolve the session and active identity/context using the existing auth/session layer. If one account has multiple memberships, use the selected active context; do not infer provider authority from an account having any provider link.
3. Preserve current authenticated client `GET /` and current `/solicitar` dispatch. Allow the explicitly public catalogue/cart/request routes to be reached by a client context without replacing its dashboard.
4. If the active context is provider, preserve current `/` and `/servicos` management ownership and all existing provider `/servicos/...` routes. The new public details path must not shadow `/servicos/<id>/editar` or other exact management subroutes.
5. If there is no authenticated provider context, dispatch the explicit public route allowlist (`/`, `/servicos`, `/servicos/<numeric-id>`, `/carrinho`, `/pedido/novo`, `/pedido/recebido`) before the legacy anonymous-login fallback.
6. All unlisted paths continue to existing auth/404 behavior. Do not add an open-ended `/servicos/*` public handler.

This ordering is a proposal; route tests must prove provider, client, anonymous, and multi-membership behavior before merge.

### 7.3 Shared shell and static assets

Use `Handler.pagina()` so the shared `ShellPage`/`officina_web.render_page()` path applies (`portal_prestador.py:1146-1157`). Serve cart JavaScript through a new exact same-origin static asset mapping, following the existing explicit `/static/cliente_whatsapp.js` handling (`portal_prestador.py:3799-3804`) or existing `/static/portal.js` mapping. Do not create a generic arbitrary filesystem static route. The page must include an external `<script src="/static/...">`, not inline script.

The public homepage link/canonical origin must be `https://autoseg.app`. `maf.autoseg.app` is a separate finance product and is not an AUTOSEG catalogue route. No `autoseg.com` reference is permitted.

---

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

### 9.1 Rate limiting

**Existing reference:** `PublicBudget` is monotonic, per peer-IP/category, with concurrency slots, and runs before the handler (`officina/application/public_limits.py:16-48,78-96`). The current public categories and defaults do not include `/pedido/novo` (`public_limits.py:50-60`).

**Proposal:**

- Add an explicit `request` category for `POST /pedido/novo`; do not let it fall through to the generic `public` bucket.
- Initial policy proposal: at most **3 accepted submission attempts per peer IP per 10 minutes**, plus a concurrency cap and a daily abuse review. The count should include invalid/rejected attempts that reached the handler, while the idempotent retry of an already accepted key should not create a new request. Human approval is required for exact numbers.
- Extend the limiter to support a category-specific period, or add a separately configured request-submission budget; current `PublicBudget` uses one global `period`, so merely adding a limit value does not create a 10-minute window.
- Keep the existing generic public/read limits and login throttle. A successful login should not reset the public-intake budget.
- The limiter currently uses the socket peer address and deliberately does not trust arbitrary forwarding headers (`public_limits.py:1-7,26-41`). If production is behind Cloudflare or a reverse proxy, only honor a client-IP header when the origin is locked to that proxy and the header is authenticated by that trust boundary. Otherwise use the socket peer and understand that many visitors may share a proxy address.

### 9.2 Bot control under the current CSP

Third-party Turnstile/reCAPTCHA cannot be assumed compatible with the present policy: `script-src`, `connect-src`, `form-action`, and `default-src` are same-origin/deny-by-default (`portal_prestador.py:1131`). Do not weaken CSP or add external origins for this feature.

**Proposal for review:** use a first-party, short-lived, single-use challenge issued by the server and verified before accepting a request, plus a honeypot and minimum form-completion time. A same-origin external script may perform an adaptive proof-of-work challenge using browser APIs; the server must bind the challenge to a nonce, expire it quickly, and reject replay. Provide a no-JavaScript or accessible alternative only after abuse testing. Proof-of-work is a friction mechanism, not proof of a human; it must supplement, not replace, server rate limits and operational monitoring.

The challenge token must not be stored in the request row, cart storage, logs, or URLs. Do not rely on a hidden honeypot alone.

### 9.3 Consent copy and purpose

Proposed visible, unchecked consent line (final wording and privacy policy must be approved before collection):

> “Autorizo a AUTOSEG a usar meu nome, telefone e endereço exclusivamente para responder, avaliar e organizar este pedido de serviço. Li o Aviso de Privacidade.”

Purpose: respond to the specific service request, clarify scope/location, and arrange the next step. No marketing, unrelated outreach, account creation, or automatic OS/customer creation. Link the notice from the same origin; record its immutable version and consent timestamp.

Do not deploy the form until the privacy notice names a real, monitored privacy contact. The contact channel is a human decision and must not be invented in code or in this proposal.

### 9.4 Proposed retention rule (requires human/legal approval)

This is a proposed operational rule, not a statement of legal compliance:

1. `Pendente` and `Em análise`: retain request PII for at most **90 days after creation**. If not resolved by then, mark `Expirada`, append a system event, and erase/anonymize PII.
2. `Atendida`, `Recusada`, or `Expirada`: erase/anonymize PII **30 days after closure**.
3. If a request is manually converted through the existing verified customer workflow, copy only the necessary data into the proper customer/OS records under that workflow; erase the public-intake copy within **30 days of conversion**. The conversion and erasure must be audited.
4. Retention runs through an explicit maintenance job/command with a dry-run mode, bounded batch size, audit output, and a documented schedule (daily is proposed). It must not run on a page render or in a public request.
5. After erasure, preserve only non-PII request/item snapshot data and non-PII event metadata needed for operational audit, subject to a separately approved retention schedule. If snapshots themselves can contain personal data in free text, redact those fields too.

### 9.5 Access, export, deletion

- Only active AUTOSEG provider administrators may read full request PII. Employees/non-admin providers receive no access by default.
- Inbox list can show a minimal summary. Opening a request or exporting its PII is an auditable read event; ordinary SELECTs only, no writer lock.
- Provide a verified, admin-mediated data-export path for the person who submitted the request and a deletion/anonymization path. A request from a caller is not enough to disclose data; verify contact ownership through a separate approved process.
- Admin exports must be `no-store`, short-lived, and not saved to repository/runtime logs. Do not put PII into the URL or export filename.
- Erasure must clear all PII-bearing columns and text fields, not merely hide the inbox row. Preserve only the minimum non-PII audit record.

---

## 10. Migration plan — exact ownership and order

### 10.1 Approved location proposal

**Canonical schema owner:** `officina/application/bootstrap.py`.  
**Proposed new migration module:** `officina/core/public_service_catalog.py`, function `instalar(banco)` (or an equivalent migration function named by the maintainer after reviewing repository conventions).  
**Canonical bootstrap function to establish:** `officina/application/bootstrap.py::preparar_esquema_compartilhado(banco)`.

This new schema-only helper is a proposal because the repository currently has multiple setup paths; it does not exist today. It should own the common SQLite schema sequence, and be called by the local bootstrap and by every supported server entrypoint **before** opening/listening for HTTP traffic.

### 10.2 Proposed order

Inside the canonical schema bootstrap, after the existing base schema and catalogue dependencies are present:

1. `criar_banco(caminho)` — base tables and base additive columns (`officina/core/banco.py:34-159`).
2. Shared dependency installers in the currently established order: `ext.instalar`, `fluxo.instalar`, `aten.instalar`, `cad9.instalar`, `estoque.instalar`, `empresa.instalar`, `catalogo.instalar` (`officina/application/bootstrap.py:16-23`).
3. `composicao.instalar_banco(caminho)` so current catalogue composition columns exist (`bootstrap.py:24-25`; `composicao.py:938-952`).
4. `public_service_catalog.instalar(caminho)` — the new public catalogue/request migration. It may assume `catalogo_servicos` and `prestadores` exist; it must not assume any request rows exist.
5. Only after schema setup completes may the portal/API bind and accept traffic.

`composicao.instalar()` concerns its configuration file and should remain in its appropriate setup stage; it is not a substitute for the SQLite migration. Report recovery and other non-schema startup work should remain outside the schema-only helper.

### 10.3 Reconcile all current startup paths first

Before adding public routes, refactor the existing setup so there is one schema owner and all supported entrypoints invoke it:

- `preparar_banco_local()` currently owns the local setup sequence (`bootstrap.py:13-30`). It should delegate to the common schema helper and then run its local non-schema recovery step.
- `PortalPrestador.iniciar()` currently has its own installer list (`portal_prestador.py:1071-1082`). It must call the common schema bootstrap before accepting requests; it may retain only portal-specific non-schema initialization after that.
- `api_server.main()` currently has a separate setup sequence (`api_server.py:121-145`), while `api_server.start()` installs API modules before constructing the server (`api_server.py:88-105`). The API entrypoint must be reconciled with the same schema owner before listening.
- Do not call the entire existing `preparar_banco_local()` indiscriminately from server startup until its report-recovery side effects and the server-only installers have been separated and reviewed.
- Remove or relocate schema calls embedded in operational/service paths as part of the broader schema-ownership review. In particular, `catalogo.salvar()` currently calls `composicao.instalar_banco()` (`catalogo_servicos.py:103-109`); new code must not add more such request/service-path migration calls.

**Blocking point:** until all production-capable entrypoints invoke the approved canonical schema bootstrap before traffic, there is no safe guarantee that a production DB is migrated. Do not ship public routes before this is resolved.

### 10.4 Idempotency, backfill, and existing databases

- Use one transaction for the migration where SQLite supports it. Acquire the writer lock before inspecting/updating the schema. The code must use fixed table/column identifiers, not caller-provided names.
- Use `PRAGMA table_info(catalogo_servicos)` and the repository's established `adicionar_coluna_se_nao_existir()` convention where appropriate (`officina/core/banco.py:170-178`). Create new tables/indexes with `IF NOT EXISTS`; add columns only if missing.
- Existing catalogue rows receive `publicado=0`, `modo_preco_publico='orcamento'`, quantity min/max 1, and safe empty/default ordering/category fields. Do not infer publication or quote status from existing price values.
- No public requests or PII are backfilled. The new request tables start empty.
- If a table/column exists with an incompatible shape, fail startup with a clear migration error; do not silently overwrite or guess.
- Run the migration twice in an isolated test database and assert the schema and contents are unchanged on the second pass. This test is planned, not run.

### 10.5 Rollback and production handling

- Before applying to any existing production DB: take and verify a consistent SQLite backup using the repository's approved operational process; record the database version and migration outcome.
- Deploy schema before code/routes that query it, and keep all services unpublished by default. A failed migration must abort startup before serving requests.
- If new code must be rolled back, disable public route exposure first. Preserve additive schema by default; do not try to drop columns/tables automatically while any code version may still reference them.
- A destructive rollback requires the app stopped, verified backup, export/retention review for all public requests, and explicit human approval.
- Existing production records remain private; no old catalogue item becomes public because of deployment.

---

## 11. Test plan — real repository fixtures and HTTP behavior

No tests were run for this inspection. The following is a plan for the implementation PR.

### 11.1 Existing fixture patterns to build on

- `tests/test_officina_web.py:72-110` creates a temporary SQLite DB, seeds test-only provider/client accounts, starts the real `PortalPrestador`, and tests through HTTP. Its fixture currently calls a subset of installers, not `preparar_banco_local()`.
- `tests/test_rev04_http.py:24-86` is an actual HTTP integration test for provider `/servicos` catalogue administration and admin-vs-employee access; preserve and extend this route contract.
- `tests/test_security_public_limits.py:1-85` covers fake-clock limiter behavior and a real HTTP 429 response. `tests/test_login_web.py:442-457` covers the login failure throttle.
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
- Non-admin provider cannot read `/solicitacoes-site`, cannot open individual requests, and cannot perform any inbox action. Active admin can read and act. Revoked/inactive admin is denied immediately even if the browser session remains.
- Test an account with more than one membership and selected active context; provider management routes must not be exposed merely because the account has a provider membership.
- Receipt with a valid stored protocol/key shows a generic acknowledgement only; fabricated/nonexistent `?ref=` returns a generic not-found/invalid state and never echoes arbitrary unverified references as a successful receipt.
- Assert exact CSP value remains unchanged; assert no inline `<script>` and no third-party origin in rendered pages; assert scripts are served by explicit same-origin static routes.
- Assert `Cache-Control: no-store` on form, POST response, receipt, inbox, item detail containing private data, and exports.
- Assert every public POST path is classified and rate-limited before body parsing; verify 429 and `Retry-After` using fake clock; verify oversized body rejected before parsing.

### 11.4 Required domain/security tests

- Fixed price, quote-only, mixed cart, option price modifiers, option-forces-quote, and service-specific quantity min/max.
- Browser-submitted `price`, `price_cents`, `unit_price`, `subtotal`, `total`, and other unknown fields are rejected; server recomputes all amounts.
- Stale catalogue revision, unpublished service, inactive choice, cross-service option, duplicate choice, missing required option, invalid cardinality, excessive text, and malformed values are rejected.
- Same idempotency key/same normalized payload returns the same request; same key/different payload returns conflict; concurrent duplicate sends create exactly one request; protocol collision path retries safely.
- Request transaction appends initial event atomically; failed insert does not leave partial item/event rows.
- Assert no row is created in `clientes`, `v9_usuarios`, `v9_organizacoes`, `ordens_servico`, `financeiro`, or account/link tables by public intake.
- Read queries use ordinary read transactions and do not acquire `BEGIN IMMEDIATE`; mutation actions use one writer transaction and `require_admin_locked()` on that same connection.
- Admin PII access/export/deletion is audited without copying PII into the event. Non-admin responses disclose no PII.
- Consent missing/false, wrong notice version, expired/replayed challenge, honeypot filled, rate exceeded, and retention due are all negative tests.
- Retention dry-run identifies due records without mutation; real cleanup erases PII fields and relevant text snapshots, preserves permitted non-PII events, and is idempotent.
- DEV seed is deterministic/idempotent, visibly fictitious, and refuses production DB paths. It is invoked only by an explicit DEV seed command; never by a public page render or every server start.

### 11.5 Commands and evidence

The eventual implementation PR should name exact commands and provide their actual outputs. This Step 0 document has not run any command or test and makes no passing-test claim.

---

## 12. Open decisions for the human

1. **Canonical bootstrap consolidation:** approve `preparar_esquema_compartilhado()` in `officina/application/bootstrap.py` as the single schema owner and require GTK-local, provider portal, and API startup to call it before serving? This is the primary implementation blocker.
2. **Quantity units:** are all first-release quantities whole units, or must linear measures (meters) accept fractional values? Confirm default max quantity and whether option modifiers apply per item or per unit.
3. **Address collection:** must a full address be mandatory for every request, or only for service categories where location is needed? Confirm whether contact name and phone alone are sufficient for an initial callback.
4. **Privacy approval:** approve or replace the proposed retention periods (90 days while pending/in review; 30 days after closure/conversion), the consent sentence, the exact privacy notice versioning approach, the monitored privacy contact, and who may authorize deletion/export.
5. **Completion and conversion:** should `Atendida` mean intake completed, or should there be an explicit verified conversion action to existing customer/OS? Should request rows keep nullable `cliente_id`/`os_id` references after conversion, or remain independent?
6. **Notification:** is an admin inbox sufficient for the first production release, or must a request trigger email/another alert? If email is required, who receives it and should a dedicated request outbox be designed rather than repurposing `os_effect_outbox`?
7. **Bot control and limits:** approve first-party proof-of-work plus honeypot, or require a different same-origin accessible challenge? Confirm the proposed 3 attempts/10 minutes and proxy/IP trust configuration.
8. **Option pricing:** confirm that modifiers are non-negative and whether each modifier is per unit or per job. Confirm how free-text/number questions force a quote.
9. **Route/context precedence:** confirm public `/` for anonymous visitors, client `/` remains the client dashboard, provider `/` remains provider dashboard, and provider session keeps `/servicos` management. Define active-context selection for accounts with multiple memberships.
10. **Public catalogue content:** confirm category taxonomy, service descriptions, imagery/source policy, labels for fixed/quote-only, and which provider administrators can publish/update services.
11. **Protocol and applicant follow-up:** should the public receipt show only a generic acknowledgement, or is a non-PII protocol intended for telephone follow-up? Confirm whether applicants need a cancellation or status-check path; neither is included by default.
12. **DEV examples:** approve the specific fake service catalogue and values. Seed only through an explicit `AUTOSEG_DEV=1`-guarded command against the repository's DEV database path; no new public-catalogue environment flag is proposed.

---

## 13. Approval checklist — no code before sign-off

- [ ] Exact `dev` base SHA and source paths confirmed by the maintainer.
- [ ] Canonical schema-bootstrap owner and all startup entrypoints approved.
- [ ] Migration module/function name, DDL order, defaults, indexes, FKs, idempotency, and rollback policy approved.
- [ ] Existing production DB migration/backup and startup-failure behavior approved.
- [ ] Catalogue publication defaults and fixed-vs-quote-only semantics approved.
- [ ] Service option types, limits, modifier semantics, and per-service quantity contract approved.
- [ ] Pending-request fields, item snapshots, idempotency behavior, and status transitions approved.
- [ ] Route dispatch matrix and provider/client/anonymous precedence approved.
- [ ] Abuse controls, request rate window, bot challenge, proxy trust, and body-size cap approved.
- [ ] Consent copy, purpose, privacy notice, retention, deletion/export, and responsible contact approved.
- [ ] PII access policy, admin audit requirements, and retention maintenance schedule approved.
- [ ] Notification scope and delivery ownership approved.
- [ ] Exact public domain `autoseg.app` confirmed for production content; finance remains separate at `maf.autoseg.app`.
- [ ] CSP remains unchanged; same-origin external scripts and `no-store` behavior accepted.
- [ ] HTTP/domain/migration/security test plan and evidence requirements accepted.
- [ ] GTK remains out of scope until the existing 6.5 remote-auth milestone; any future GTK work uses AppService/LocalService/HttpService and no SQL in widgets.
- [ ] Only after all applicable approvals: implementation may begin on `dev`, with small reviewable changes and no unapproved branch/production operation.

---

## 14. Source index

All references below are pinned to `2aa3780f45228b89d52d06a646bbf4356a94a6ad`.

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
- `tests/test_security_public_limits.py:1-85`
- `tests/test_login_web.py:442-457`

---

No files, schema, branches or tunnels were changed.
