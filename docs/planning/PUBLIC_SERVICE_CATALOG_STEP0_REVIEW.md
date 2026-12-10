# Review — Public Service Catalog Step 0 proposal

Reviewed against `dev` at `2aa3780f45228b89d52d06a646bbf4356a94a6ad`.

Verdict: **architecture approved with four required corrections.** The proposal is
grounded, conservative and materially better than the earlier bundle. It is not
yet safe to start implementation because one real startup path is missing, the
admin configuration surface is unspecified, the rollback switch is undefined,
and the rate limiter will not behave as proposed behind Cloudflare Tunnel.

No code, schema, branch or tunnel was changed for this review. This is a
read-only document review plus source verification.

## Verified accurate

Spot-checked claims that match the inspected source:

- `officina/application/bootstrap.py:13-30` — schema order and the
  `composicao.instalar()` side effect are as described.
- `officina/core/prestadores_ext.py:39-50` — `db()` does not take
  `BEGIN IMMEDIATE`.
- `officina/core/catalogo_servicos.py:15-25,89-182` — table shape, writer
  transaction, and integer-cent `valores_orcamento()` are as described.
- `flavors/autoseg/modules/portal_prestador.py:1071-1082` — the portal has its
  own installer list.
- `flavors/autoseg/modules/portal_prestador.py:1121-1138` — `no-store`,
  `X-Frame-Options`, and the exact CSP are as quoted.
- `flavors/autoseg/modules/portal_prestador.py:3834-3855,3876-3920` — client
  dispatch precedes provider routing; anonymous requests reach login.
- `flavors/autoseg/modules/portal_prestador.py:4189-4220` — origin check,
  client POST dispatch, and `PREAUTH_MAX` for unauthenticated bodies.
- `flavors/autoseg/modules/portal_prestador.py:4900-4904` — `PublicBudget`
  wraps `do_GET` and `do_POST` before parsing.
- `officina/application/public_limits.py:1-96` — monotonic per-peer budget,
  one global period, peer socket address only, `/pedido/novo` unclassified.
- `flavors/autoseg/modules/api_server.py:88-105,121-145` — separate API setup.
- `tests/conftest.py` does not exist; no test calls
  `preparar_banco_local()`.

## Required correction 1 — the missing startup path

The proposal names the local bootstrap, the portal and the API, but omits the
path the DEV/production site actually uses:

- `scripts/autoseg/cli.py:208-214` starts
  `flavors/autoseg/modules/servidor_backend.py --site` / `--api`.
- `servidor_backend._instalar_base()` (`servidor_backend.py:61-72`) runs its
  own installer sequence.
- `run_site()` calls `_instalar_base()` then `PortalPrestador.iniciar()`
  (`servidor_backend.py:88-96`).
- `run_api()` calls `_instalar_base()` then `api_server.start()`
  (`servidor_backend.py:108-114`).

So there are **four** sequences today, not three: `bootstrap.py`,
`servidor_backend.py`, `portal_prestador.py`, `api_server.py`. The canonical
schema owner must be called by `servidor_backend` too, and the proposal's
"all supported entrypoints" list must include it before the blocking point can
be considered closed.

## Required correction 2 — no way to configure the catalogue publicly

The route matrix defines the public site and the provider inbox, but not how an
administrator sets `publicado`, `modo_preco_publico`, `categoria_publica`,
quantity bounds or option groups/choices. The existing `/servicos` form does
not contain those fields. As written, the only way to publish a service or add
an option is direct SQL — which contradicts the proposal's own rules.

Add an explicit admin surface and navigation entry, either:

- extend the existing service create/edit form, preserving `/servicos`,
  `/servicos/novo` and `/servicos/<id>/editar`; or
- add a dedicated `/catalogo-publico` configuration page.

Specify authorization (active provider admin, DB-backed), CSRF, validation,
and tests for publish/unpublish, fixed/quote transitions, option CRUD, and
per-service quantity limits. Add the navigation item
(`autoseg_web_navigation.py`) in the same scope.

## Required correction 3 — undefined kill switch and rollback

The proposal says rollback starts by "disabling public route exposure", but no
mechanism exists. Do not leave this to an emergency code edit. Choose and
document one:

- a DB-backed feature setting using the existing flags pattern
  (`login_flags` / `object_policy_flags`), or
- an explicit deployment setting with a documented default and failure mode.

The switch must hide/deny public routes and public POST before any request
body is read, without deleting data, and must be covered by a test. It must not
be a new undocumented environment variable.

## Required correction 4 — rate limiting behind Cloudflare Tunnel

`PublicBudget` keys on the socket peer and deliberately ignores forwarding
headers (`public_limits.py:1-7,26-41`). With the fixed Cloudflare Tunnel, the
origin peer is the local `cloudflared` process (loopback), so every visitor
collapses into one bucket. "3 requests / 10 minutes per IP" would become
"3 requests / 10 minutes for the whole world".

Resolve this explicitly before approving limits:

- trust `CF-Connecting-IP` only when the socket peer is the approved local
  tunnel process and the origin is not otherwise reachable; or
- enforce the submission limit at Cloudflare (WAF rate limiting) and keep the
  local limiter as a second layer; or
- document that the local per-IP limit is intentionally global until Access/WAF
  exists.

Also classify public catalogue reads (`GET /servicos`, `/servicos/<id>`,
`/carrinho`) so they do not bypass the `read` budget, and keep the dedicated
`request` category for `POST /pedido/novo` with a category-specific period.

## Smaller corrections

1. `tests/test_security_public_limits.py` is 61 lines, not 1–85. Line ranges
   elsewhere are close enough; fix the index.
2. Identifier language is mixed: `public_service_requests` with Portuguese
   columns (`contato_nome`, `protocolo`). Either use Portuguese table names
   (`solicitacoes_publicas`, `solicitacao_publica_itens`,
   `solicitacao_publica_eventos`) or justify the split. The repository's
   existing tables are Portuguese.
3. Verify SQLite accepts the cross-column `CHECK
   (quantidade_maxima >= quantidade_minima)` in `ALTER TABLE ... ADD COLUMN`.
   If not, enforce the pair in the application or rebuild the table during the
   approved migration window.
4. State that the migration must not use `executescript()` inside a transaction
   it expects to roll back; `executescript` commits pending work. Prefer
   explicit `execute()` statements for the transactional claim in §10.4.
5. Define the normalized payload used for `payload_sha256` (field order,
   trimming, option ordering), otherwise "same payload" is ambiguous.
6. The schema stores the privacy-notice version but not the notice text. Name
   where immutable notice versions live and how they are retrieved.
7. `Atendida` is described as intake hand-off, not OS creation — keep that, and
   do not add `cliente_id`/`os_id` until the conversion decision is approved.
8. Public receipt: decide whether the random protocol is a bearer reference.
   If it is, treat it as a secret with rate limiting; if not, do not verify it
   against stored state to show "received".

## What stays approved

- Pending request, not customer/OS/finance.
- Additive schema, fail-closed publication defaults, quote-only as `NULL`.
- Server-side option and price validation; stale revision returns conflict.
- Idempotency hash, event audit, admin-only PII access.
- Consent, retention and deletion as proposals requiring human/legal approval.
- CSP unchanged; same-origin external scripts only.
- GTK out of scope until the 6.5 remote-auth milestone and through AppService.

## Next step

Send corrections 1–4 and the smaller items back for a v2 of the proposal. After
v2, the approval checklist can be signed and implementation can start on `dev`
in small commits. No schema change before that.

---

## v2 review — 2026-12-10

All four required corrections are present in
`PUBLIC_SERVICE_CATALOG_STEP0_V2.md`:

1. `servidor_backend.py` and the CLI path are in the consolidation table and the
   canonical order.
2. `/catalogo-publico` is specified with routes, navigation, DB-backed admin
   authorization, CSRF/origin checks and tests.
3. The DB-backed `habilitado` switch is default OFF, fail-closed, checked
   before body parsing, and retained for admin configuration while disabled.
4. Cloudflare WAF per-visitor limits plus an explicitly labelled aggregate
   origin budget; public read/receipt categories are classified.

The smaller items are also addressed: Portuguese identifiers, the SQLite
cross-column CHECK probe, no `executescript()` in the migration transaction,
canonical payload hashing, immutable notice versions, receipt capability, and
the PII audit/log split.

Remaining verification is operational, not documentary:

- confirm the target device's SQLite version accepts the cross-column CHECK via
  `ALTER TABLE ADD COLUMN` (the probe used 3.46.1);
- verify the Cloudflare WAF rule from distinct client IPs in staging before
  enabling the switch in production.

Verdict: **v2 is approval-ready.** Implementation may start on `dev` after the
human signs the checklist; the public switch stays OFF until WAF and privacy
sign-off are complete.
