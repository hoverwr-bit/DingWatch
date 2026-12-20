# Security Policy

## Supported Versions

Security fixes are shipped on the latest `1.3.x` release on `main`.

| Version | Supported |
| :--- | :---: |
| `1.3.x` (latest) | ✅ |
| `< 1.3.0` | ❌ |

## Security Architecture Highlights

- **127.0.0.1 Only**: Local HTTP API and Web UI bind strictly to loopback (`127.0.0.1`) with CSRF token and `Origin` validation, zero cloud indexing, and zero telemetry.
- **Zero Persisted Secrets**: Mail/OAuth/IM credentials remain in macOS Keychain or ephemeral memory; sensitive paths (`.ssh`, `.gnupg`, `.aws`, `.env*`, `*.key`, `*.pem`) are excluded by default.
- **Verified Atomic Backups & Disk Watermarks**: Snapshot backups use per-file SHA-256 manifests and enforce 80% / 90% / 95% disk headroom watermarks before writing.

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

Email **`support@dingkit.dev`** with affected modules (`dingwatch/server.py`, `dingwatch/store.py`, `dingwatch/mcp_server.py`, or `dingwatch/adapters/`) and reproduction steps. We respond within **48 hours** and target a fix within **7 days** for confirmed issues.
