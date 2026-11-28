# Security Foundation — Prototype Scope

## Authentication

- Passwords are hashed with Argon2 using the `argon2-cffi` package.
- Password minimum length: 12 characters.
- Login endpoint issues HS256 JWT access tokens.
- Token lifetime is configurable, default 30 minutes.
- The signing secret must be randomly generated, at least 32 characters, and supplied via `MEDUSA_JWT_SECRET_KEY`.
- The API resolves the account from the database on each protected request; inactive accounts are rejected.

## Roles

- `viewer`: read access.
- `researcher`: register research data, protocols, draft evidence claims, models, and runs.
- `curator`: researcher permissions plus source registration and claim curation.
- `admin`: all current permissions, including audit-event access.

The role model is coarse-grained and global. It does not provide tenant/organization isolation or per-study permissions.

## Audit

Successful logins, user bootstrap, and write operations create audit events. `actor_id` comes from the verified account or local bootstrap operator. Passwords and bearer tokens are not stored in audit details.

## Operational controls not yet implemented

- TLS termination, secure cookies, or mutual TLS;
- MFA, password reset, session revocation list, refresh token rotation;
- login rate limit, account lockout, distributed brute-force protection;
- database least-privilege roles and separate migration owner;
- managed secrets, key rotation, KMS/HSM;
- row-level/tenant isolation;
- automated backup verification and disaster recovery;
- centralized logs, SIEM, alerting and incident response;
- dependency/container vulnerability scanning and penetration testing.

This implementation is a development foundation, not a production security certification. Do not expose the API to a public network or ingest real health information.
