# Security procedure and posture

Status: **not hardened**. This is a small single-provider system that is
acceptable for current use, but client data and serious money must not be put
behind it until the gaps below are closed.

Owner: s10
Last review: 2026-12-09
Related: `SECURITY_AUDIT_2026-11-08.md`, `NURA_KERNEL_AND_FIREWALL.md`,
`TUNEL_FIXO.md`, `AUTH_AND_CONNECTION_UX.md`.

## What is already good

- SSH is key-only; password authentication is off.
- Cloudflare Tunnel means no inbound web ports; the origin is not directly
  exposed.
- App auth is server-side: sessions, CSRF, password hashes, object-level
  policy, regression tests.
- Separate services (`autoseg-main`, `autoseg-api`, `autoseg-maf`) and a fixed
  named tunnel.
- The known kernel CVE is fixed; `apk audit` showed no modified binaries.
- No client accounts yet, so the blast radius is provider/OS/finance data, not
  a multi-tenant client base.

## What is missing — the real risks

1. **No Cloudflare Access/WAF in front of the app.** The login is the only
   gate. Scanners and bots can hit `/login`, `/api/*`, `/feedback` directly.
   This is the highest-leverage fix.
2. **No automated update/CVE process.** Alpine edge, Python deps, cloudflared
   and the custom kernel are updated manually when someone remembers. That is
   how a known CVE stays alive.
3. **No offsite encrypted backup.** The rollback backup is on the same phone.
   Theft, disk failure or ransomware takes both.
4. **Custom HTTP/app code without an external security review.** The login is
   not trivially bypassable by design, but "no known bypass" is not a formal
   assurance. One app-level auth/IDOR/upload bug is enough.
5. **No firewall.** The kernel lacks `NF_TABLES`, so the phone relies on the
   LAN. SSH is exposed on `0.0.0.0:22` (key-only, but still reachable).
6. **Weak console root password** (`1234` in the old history). SSH passwords
   are off, but local/console access still matters.
7. **Data at rest is not encrypted**, and the device is a phone in a home.
8. **Public metadata**: `/api/info` and `/api/versao` expose version/port.
   Minor, but free reconnaissance.
9. **The custom kernel's module set is incomplete/mismatched** (initramfs
   mass-storage failure). That is a reliability and patch-maintenance problem.
10. **The tunnel token was pasted in chat.** Low practical risk if the chat is
    private, but rotate it eventually.

## Daily — automated check, no changes

Read-only script; alert on anything unusual.

```sh
apk update
apk version -l '<'          # pending package updates
apk audit                    # files changed outside packages
systemctl --failed --no-pager
journalctl -p err --since -24h --no-pager | tail -100
ss -ltnp; ss -tnp | head -50
df -h /
wget -q -O /dev/null http://127.0.0.1:8766/ && echo web=OK
systemctl is-active cloudflared-nura
journalctl -u sshd --since -24h --no-pager | grep -iE 'failed|invalid' | tail -30
pip list --outdated          # in the venv
```

Schedule it with a systemd timer and keep the logs. Alert on pending updates,
failed services, new listeners or SSH failures.

## Weekly — patch window

1. Back up DB + data (SQLite backup + archive).
2. `apk upgrade --available`.
3. Reboot.
4. Run the full AUTOSEG suite and smoke Web/GTK/MAF.
5. Revert only with the backup/known-good kernel if the upgrade breaks.

Python deps: pin them, run `pip-audit`, update monthly in `dev`, test, then
deploy. cloudflared: check `cloudflared --version`, update, restart
`cloudflared-nura`, verify both hostnames.

## Monthly

- Test a restore from the offsite backup, not just that it exists.
- Rotate tunnel token, Gmail OAuth token, and any deploy secrets.
- Review Cloudflare Access/WAF logs and app audit tables.
- Run `lynis audit system`, `rkhunter --check` (read-only).
- Run `bandit`/`semgrep` on the Python code and review the findings.

## Quarterly / before clients

- External code review or pentest of auth, sessions, permissions, uploads,
  PDF/email paths.
- Threat model and data classification; LGPD/privacy review.
- Incident drill: what to stop, what to preserve, how to rotate, how to
  restore.

## Tools

| Tool | Use |
|---|---|
| `apk audit` / `apk version` | host package integrity/updates |
| `pip-audit` / `pip list -o` | Python dependency CVEs/updates |
| `lynis` | host hardening audit |
| `rkhunter` / `chkrootkit` | rootkit checks (read-only) |
| `bandit` / `semgrep` | Python SAST |
| `nuclei` / `nikto` | external web scan (only your domain) |
| `testssl.sh` | TLS config |
| `ssh-audit` | SSH config |
| Cloudflare WAF/Access | outer auth, rate limits, bot filtering |

## Incident procedure

1. Stop `cloudflared-nura`, then `autoseg-main`, `autoseg-api`,
   `autoseg-maf` — do not delete data.
2. Snapshot the DB, logs and app files.
3. Rotate SSH keys, Cloudflare tunnel token, Gmail OAuth, admin passwords.
4. Restore from an offsite backup on a clean boot.
5. Find the vector; patch; only then re-expose.
6. If personal data was accessed, follow LGPD notification obligations.

## Priority order

```text
1. Cloudflare Access + WAF + rate limit on /login and /api/*
2. Offsite encrypted backup + tested restore
3. Daily update/security check with alerts
4. Firewall/SSH restrictions + change root password
5. Security headers, remove /api/info and /api/versao, app review
6. External review/pentest before onboarding clients
```

The login itself is reasonably designed, but "reasonably designed custom
code" is not the same as "audited". With no clients yet, now is the right time
to add Access, backups and an update cadence.
