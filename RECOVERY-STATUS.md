# AUTOSEG storefront recovery — status

## What this package is

A local recovery workspace containing the supplied AUTOSEG source snapshot plus a focused public-storefront presentation patch and planning documents reconstructed from `conversation.json`.

**It is not the lost `feat/client-storefront` branch, and it is not a patch against current `dev`.** The uploaded ZIP has no `.git` directory and its source snapshot is based on the older `dev` `2076a52` baseline plus public-catalogue work. The saved conversation says the lost branch began from `dev` `720a317`; that tree is not present in the ZIP. Reconstructing the exact original branch tip is therefore impossible from these two uploads alone.

## Included recovery

- Recovered public catalogue / list-of-interest presentation, built on the public catalogue code already included in the supplied source snapshot.
- V2 header and responsive navigation: desktop actions and categories, mobile bottom tabs, larger cropped logo.
- Three-state Auto / Claro / Escuro theme control and synchronous first-paint theme initialization.
- Home headline, benefit tiles and compact footer. Unknown contact/social/legal data are placeholders, not fabricated values.
- Category image assets and the user-provided cropped SVG logo.
- Recovered planning requirements for guest requests and client accounts.

## Explicitly not implemented

- Guest request submission or provisional-client creation.
- Automatic OS creation/linkage, tracking cookie/receipt, provider inbox or approval flow.
- Client registration, account verification or client sidebar.
- Production schema changes, feature-flag changes, database writes, merges, pushes or deployments.

The last user-approved behavior requires a proper application service and schema design. The old lost prototype used unsafe shortcuts (direct route SQL, text-based OS linkage and protocol/browser storage as access), so those pieces were intentionally not copied into this recovery.

## Changed files

The storefront patch changes:

- `flavors/autoseg/modules/catalogo_publico_web.py`
- `flavors/autoseg/modules/portal_prestador.py`
- `flavors/autoseg/web/catalogo_publico.js`
- `flavors/autoseg/web/theme-init.js` (new)
- `flavors/autoseg/branding/autoseg-logo.svg` (new)
- `flavors/autoseg/web/catalogo_publico/*` (catalogue images)
- `tests/test_catalogo_publico_web.py`

Planning documents:

- `docs/planning/CLIENT_STOREFRONT_RECOVERY.md`
- `docs/planning/CLIENT_ACCOUNTS_AND_STORE_SIDEBAR.md`

No unrelated finance, GTK, security or OS modules were changed as part of the recovery patch.

## Validation performed

Command:

```sh
PYTHONWARNINGS=ignore python -m unittest \
  tests.test_catalogo_publico_web \
  tests.test_public_service_requests_schema -v
```

Result: **23 tests run, 22 passed, 1 skipped**. The skipped browser test reports that this environment blocks Chromium navigation to the local loopback server. This is focused validation, not a full-project test run.

Python syntax compilation and `git diff --check` must be run again after applying this package to its actual target branch. No full suite or live-browser confirmation is claimed.

## How to use it

1. Keep the original source snapshot and current `dev` untouched.
2. Review the recovered files against the actual `720a317` checkout before cherry-picking anything.
3. Reapply only the focused storefront files / hunks to a fresh branch from current `dev`; do not copy the entire project folder over a newer checkout.
4. Run the full project tests and browser tests there.
5. Complete the guest request service, provider inbox and client account work from the planning documents as separate reviewed phases.

The exported workspace has a local branch named `recovery/client-storefront-from-upload`, based on the uploaded ZIP snapshot committed locally as parent `c3682c74fab082f91051c7718b42d58a1bc1aeee`. It has no remote configured and is not based on `720a317`. GitHub push was not performed; the GitHub connection has to be enabled before a remote branch can be created from here.
