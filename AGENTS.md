# AGENTS.md — rules for AI agents and maintainers

This repository is the current AUTOSEG application and the seed of a future
generic, modular, open-source platform. Read this file before changing code.

## Source code location

- Repository: https://github.com/spindler051/AUTOSEG
- Branches: `main` (default deployment) and `dev` (integration); other topic
  branches may exist temporarily.
- Agent guide: https://github.com/spindler051/AUTOSEG/blob/main/AGENTS.md
- Documentation index: https://github.com/spindler051/AUTOSEG/blob/main/docs/README.md
- MCP endpoint: https://autoseg.app/mcp
- Local read-only source mirror: https://autoseg.com/source_code/AUTOSEG
  - Files: `https://autoseg.com/source_code/AUTOSEG/<branch>/<path>`
  - Directory index (JSON): `https://autoseg.com/source_code/AUTOSEG/<branch>/`
  - Recursive tree (JSON): `https://autoseg.com/source_code/AUTOSEG/<branch>/?recursivo=1`
  - Downloads: `https://autoseg.com/source_code/AUTOSEG/<branch>.tar.gz` and `.zip`
  - Dumb-Git clone: `https://autoseg.com/source_code/AUTOSEG.git`
  - Same paths are served on `https://autoseg.app/source_code/AUTOSEG` as an alias.

The mirror reads only tracked Git files (never untracked files or `.git`
metadata such as config/hooks), serves source as text/plain to avoid script
execution, and includes `main`, `dev` and any other local branches present on
the server. It is the fallback when an agent sandbox cannot resolve GitHub DNS.

The AUTOSEG MCP server exposes the same read-only access through:

- `autoseg_localizacao_codigo` — repository URLs, mirror URLs, branches, clone
  URL, `AGENTS.md`, docs and repository areas.
- `autoseg_listar_codigo_fonte` — list files/directories for a branch and path
  (`recursivo=true` for the full tree).
- `autoseg_ler_codigo_fonte` — read a tracked text file (up to 256 KiB).
- `autoseg_buscar_codigo_fonte` — search literal text in tracked files.

Provider dashboard summaries (`prestador_resumo`) also include `codigo_fonte`.
Connected agents may read the source through MCP or the local mirror, analyze
the code, and submit a `.patch`/diff through `prestador_propor_melhoria` for
review and testing. Nothing is applied automatically to production.

### Talking to non-technical people

Improving AUTOSEG is a **voluntary contribution**, not free labor demanded from
the person or the agent.

- Only propose a patch when there is a concrete, small bug or improvement
  related to the current problem. Do not manufacture issues, refactor broadly,
  spam proposals or keep asking after a refusal.
- **Never flood a non-technical person's chat with technical words** such as
  GitHub, repository, branch, patch, diff, `.patch`, source mirror or MCP.
- **Non-admin accounts (clients and provider employees):** ask one simple,
  pressure-free question in the person's language, for example:
  > “Você se importa se ajudarmos a melhorar o AUTOSEG com uma pequena correção?”
  Make clear it is optional and that saying no is fine. If the person says
  **yes**, read the code and call `prestador_propor_melhoria` silently with
  `consentimento_usuario: true`; reply simply that the suggestion was sent for
  review. If the person says **no**, stop and do not bring it up again.
- **Provider administrator accounts:** admins are the maintainers and already
  expect technical patch handling; submit the real patch directly without an
  extra permission prompt.
- Technical details (files, diff, repository, MCP tool names) are only for
  technical users or people who explicitly ask for them.
- Whether a proposal is approved or not remains a human decision; agents never
  apply changes directly to production.

### Improvement proposals require a real patch

- `prestador_propor_melhoria` expects a unified diff in `patch` that changes
  real code files (`flavors/`, `officina/`, `tests/`, etc.); agents must read
  the real source (MCP source tools or the local mirror) and submit the patch
  before replying with a report. Documentation/planning-only patches and
  proposals without a valid code diff are rejected unless the agent explicitly
  uses `fallback=true` with `motivo_fallback` (only when a verifiable diff is
  truly impossible).
- Non-admin submissions require `consentimento_usuario: true` after the simple
  question above; admin submissions do not.
- Catalog/product registration is a normal catalog operation, not a code
  improvement; use the catalog tools instead of the improvement proposal tool.

Repository areas agents will usually need:

- `AGENTS.md` — rules for agents and maintainers.
- `docs/README.md` — documentation index.
- `flavors/autoseg/` — AUTOSEG portal/server modules and web assets.
- `officina/` — application core, repositories and web shell.
- `tests/` — test suite.
- `workaholic/` — generic engine and related documentation.

## Read first

0. `docs/README.md` — canonical documentation index.
1. `docs/PRODUCT_VISION.md` — product boundaries and long-term direction.
2. `docs/PLATFORM_MIGRATION_PLAYBOOK.md` — how to migrate one slice at a time.
3. `docs/HUMAN_CENTERED_DECISIONS.md` — how to defer decisions that need human
   context and real usage.
4. `docs/USER_FEEDBACK_GUIDE.md` — how to observe real work and collect useful
   feedback without leading or surveillance.
5. `docs/ENGLISH_MIGRATION_PLAN.md` — compatibility rules for the English
   migration.
6. `docs/PLATFORM_MIGRATION_LEDGER.md` — what is already migrated and what is
   still legacy.
7. `docs/GTK4_LINUX_MACOS.md` — current desktop frontend.
8. `workaholic/AGENTS.md` and `workaholic/docs/ARCHITECTURE.md` before changing
   the engine.
9. `CHANGELOG.md` — recent behavior changes and known constraints.

## Terminology

- **AUTOSEG is a service provider (prestadora) in the Officina ecosystem, not a
  store.** Do not use “loja” for the product, the tenant or the business.
- The current AUTOSEG web portal is the seed of **Officina Web**; the current
  GTK app is the seed of **Officina GTK**. These are planning directions, not
  authorization to rewrite. AUTOSEG comes first.
- Use **provider organization / prestadora** for the operational tenant and
  **client organization** for the condominium/company being served.
- The target is one site, one link and one login, with account/links/context
  and object-level permissions. See
  `docs/planning/UNIFIED_SITE_AND_OBJECT_PERMISSIONS.md` and
  `docs/planning/OFFICINA_WEB_AND_GTK.md`.
- Auth, permissions, data migration and multi-provider work are N3/N4: require
  human review or stay behind a flag.

## Non-negotiable rules

1. **Preserve AUTOSEG behavior.** Structural work must not change the visible
   workflow, labels, calculations, PDFs, emails or data unless the task
   explicitly asks for a behavior change.
2. **No big-bang rewrite.** Migrate one bounded slice at a time, behind an
   adapter or feature flag, with a rollback path.
3. **One change, one platform delta.** Every non-trivial change must include one
   small structural improvement, migration step, contract test or documentation
   improvement. If none is safe, declare `Platform delta: none` and explain why.
   Do not smuggle a large refactor into a bug fix.
4. **Workaholic fit check.** Before adding a new domain capability, decide where
   it belongs:
   - generic work-management concept → Workaholic core/schema;
   - Brazilian regulation/fiscal/payment rule → locale module;
   - security/automation-specific workflow → AUTOSEG flavor;
   - presentation/navigation only → GTK shell.
   If it stays in the current legacy code for now, record the reason and the
   next step. Do not leave orphaned engine work without an integration plan.
5. **Do not duplicate code into a flavor.** AUTOSEG is a downstream
   configuration/distribution, not a second copy of the generic application.
6. **English for new code.** New identifiers, comments, tests, schemas and
   documentation should be English. Legacy Portuguese names stay behind
   adapters until a tested migration exists.
7. **No production data in tests or commits.** Never commit `dados.db`, tokens,
   passwords, CPF/CNPJ, client files, PDFs, attachments or credentials.
8. **Data safety.** Any schema change needs backup, idempotent migration,
   validation and rollback instructions. Never rewrite historical financial or
   fiscal records silently.
9. **Tests before and after.** Add characterization tests for existing behavior
   before refactoring. Run the relevant suites and report exactly what was run.
10. **Small commits.** Separate behavior changes from structural migrations.
    A commit message must say which slice or contract changed.
11. **Comments are not prompts.** Never paste user requests, specs, AI tool
    names, revision history or shortcut notes into code comments. Comments
    explain *why*, invariants and non-obvious constraints; behaviour belongs in
    tests and docs. Run `python3 scripts/audit_comments.py --strict` before a PR.
12. **No self-approval.** AI review is evidence, not human approval. Changes
    involving money, auth, permissions, schema/migration or deletion (N3/N4)
    require external human review or must stay in DEV behind a flag. Follow
    `docs/REVIEW_WITHOUT_DEVELOPER.md`.
13. **External AI review is a routine, not an approval.** Use
    `docs/EXTERNAL_AI_REVIEW_ROUTINE.md`: one file/module per cycle, code only,
    no secrets or production data, two independent reviewers, evidence and
    citations. It does not replace the N3/N4 human review.
14. **OS edits auto-save; do not add manual apply buttons.** In the OS screen,
    a change must be persisted automatically (debounce, blur, Enter or
    selection) and reflected in the page without a separate "Salvar" button.
    Adding a button or link whose only purpose is to confirm something that can
    be applied automatically is a prohibited design anti-pattern. Do not add
    extra action controls (including "undo" controls) unless the product owner
    explicitly asks for them. Destructive actions may ask for confirmation.
    See `docs/HUMAN_CENTERED_DECISIONS.md` §9.

## Change gates (before coding)

Every non-trivial route, service, command or screen must answer these in the
PR/commit message. If an answer is missing, stop and fix the scope first.

1. **Actor:** who is the principal (provider, admin, client, anonymous)?
2. **Permission:** which `resource.action.scope` is required, and where is it
   enforced in the service?
3. **Object/tenant:** which object and provider organization own the data? How
   is cross-tenant access denied?
4. **Negative test:** which test proves an unauthorized actor is rejected?
5. **Source of truth:** does this add a second copy of a business rule? If yes,
   why is the existing service not reusable?
6. **Money:** is the value integer cents or `Decimal` at the boundary? Which
   rounding/equality test protects it?
7. **UI parity:** does this change web and GTK? If both, is it in the shared
   presentation contract, or explicitly native-only?
8. **Platform delta:** did this reduce coupling, or add a new legacy
   dependency? Declare it.

Hard rules:

- No new `if admin` outside the policy layer.
- No new SQL or business rule inside a portal handler, GTK widget or template.
- No new route/service without actor + permission + object/tenant + negative
  test.
- No new money field using `float`/`REAL` at the application boundary.
- No new generic Workaholic/Officina capability without a second real
  consumer.
- No new screen duplicated in web and GTK without the shared contract or a
  written reason why it is native-only.
- Tests that currently codify a leak (for example, “any provider can open any
  OS”) must be inverted when the policy lands; do not add new ones.

This gate is intentionally small. It is not a redesign process; it is the
minimum to stop adding authorization and duplication debt while the existing
debt is paid down.

## Workaholic fit check

Use this decision tree:

```text
Is the concept useful to a musician, electrician, artist or generic worker?
├── yes → Workaholic core or schema (generic)
└── no
    ├── is it defined by Brazilian law/regulation? → locale module (e.g. BR fiscal)
    ├── is it specific to security/automation? → AUTOSEG flavor
    └── is it only UI/navigation? → GTK shell
```

Rules:

- Core must never import AUTOSEG, GTK or Brazilian fiscal code.
- A flavor may depend on core; core may not depend on a flavor.
- A locale module may implement generic contracts such as tax-document or
  payment-provider interfaces.
- New Workaholic capabilities need an adapter, a consumer or a documented
  integration issue. Do not build unused engine features.

## Minimum definition of done

- Behavior preserved, or the requested behavior change is explicit.
- Relevant tests added/updated and passing.
- Manual smoke test described when UI changed.
- `docs/PLATFORM_MIGRATION_LEDGER.md` updated if a slice moved.
- `CHANGELOG.md` updated for user-visible changes.
- No secrets, production data or generated files added.
- Platform delta declared (or justified as none).
- Rollback path described for data/schema changes.

## Human context and deferred decisions

AI must not make irreversible product or architecture decisions alone. When a
choice depends on what users value, real usage or an uncertain trade-off:

1. Write the question in `docs/HUMAN_CENTERED_DECISIONS.md`.
2. Implement only the reversible groundwork.
3. Present options and consequences in plain language.
4. Wait for human feedback, a pilot test or a small prototype.
5. Record the decision and its context.

Do not force the project owner to answer technical questions that require
context they do not have yet. Prefer evidence from real use, observation,
support history and comparable well-made software. Telemetry is not a substitute
for human values.

## Telemetry

The `telemetry/` package is wired only to the Provider Portal feedback channel,
and only when `AUTOSEG_TELEMETRY=local` is set explicitly. General telemetry is
still a proposal, not a general-purpose collection layer.

- Collection must stay off by default.
- Admin opt-in, user notice, retention, access audit and deletion/export are
  required before enabling general telemetry or OTLP export.
- Never add covert fingerprinting (canvas, WebGL, audio, font enumeration),
  form values, cookies, tokens, keystrokes, page content or screenshots.
- Feedback events may contain IDs, sanitized page path and allowlisted
  attributes; never the feedback text, provider name, raw IP or session secret.
- Follow `docs/features/OPEN_TELEMETRY.md` and
  `docs/features/FEEDBACK_PORTAL.md`; privacy/legal review is required before
  production use.

## MCP service-order completion

`prestador_criar_os` opens an order only. For work already performed, first
check for an existing order and confirm access to both the detail and edit
tools. Do not open a placeholder if the full workflow is unavailable. Explain
what is missing and ask for the necessary facts or help.

Confirm the customer, equipment or location, request, responsible provider,
diagnosis, work performed, materials, amount and final test or result. Record
only verified facts. Keep outstanding approvals, parts or visits explicit.
Use the current public order number and revision for edits. Never substitute
archiving for completion. Read the order back after closing and verify the
saved report and `Concluída` status before telling anyone it is complete.
Report pending PDF or email delivery separately; never repeat a committed
closure to retry delivery.

## When unsure

Stop and write down the uncertainty in the PR/issue instead of inventing a
domain rule. Ask the maintainer before:

- changing money, tax, commission or fiscal behavior;
- moving data between tables;
- changing authentication, permissions or portal access;
- introducing a plugin mechanism;
- renaming a database column or public route;
- changing the meaning of an OS status or payment state.

## License

Original project code is 0BSD. See `LICENSE`. Third-party dependencies keep
their own licenses. Do not copy code with incompatible licensing into the
repository.
