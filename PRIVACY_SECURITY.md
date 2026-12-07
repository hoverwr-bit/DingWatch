# Privacy & Security Policy

DingWatch is designed for indexing personal and engineering knowledge **strictly on hardware you control**.

## Core Security Guarantees

1. **Loopback-Only Binding**: The HTTP server binds exclusively to `127.0.0.1` and enforces `Host`, `Origin`, `Sec-Fetch-Site`, `Content-Type: application/json`, and per-session `X-DingWatch-Token` CSRF validation on all state-changing endpoints.
2. **Zero Telemetry & Offline Licensing**:
   - DingWatch makes zero analytics, crash-reporting, or cloud-sync requests.
   - Pro (`DW2.*`) and DingKit Bundle (`DK2.*`) keys are verified strictly offline using RFC 8032 Ed25519 signatures.
3. **Zero Persisted Secrets in Watcher Config**:
   - `AppStore.create_watcher()` and `update_watcher()` explicitly reject `config` payloads containing keys named `key`, `raw_key`, `uin`, `password`, `secret`, `token`, or `decrypt_key`.
4. **Protected Path & Symlink Defenses**:
   - `local_dir` and `mail_emlx` skip symlinks and reject protected credential locations (`.ssh`, `.aws`, `.gnupg`, `.kube`, `.docker`, `.env*`, `*.pem`, `*.p12`, `*.pfx`, `*.key`).
   - `http` blocks private/link-local SSRF targets and rejects URLs containing embedded userinfo (`user:pass@host`) or credential-like query parameters (`token`, `secret`, `api_key`, etc.), including across redirects.
5. **Atomic Verified Backups & Safe Restore**:
   - Original source folders and mail archives are accessed strictly read-only.
   - Backups write to staging directories and atomically rename only after read-back SHA-256 verification.
   - Restores refuse to overwrite existing directories.
6. **Zero-Leak Repository Gate**:
   - `scripts/privacy_audit.py` runs in CI before release to block private IPs, personal home paths, hardcoded credentials, or raw secrets from entering git history.
