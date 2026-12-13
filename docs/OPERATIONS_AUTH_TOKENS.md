# Sign-in tokens and the web server header limit

## What happened (December 2026)

Admins of one business could not use the app: every API call returned **400 Bad Request** with no CORS headers, so the
browser reported a CORS error and the dashboard kept spinning. nginx, in front of the API, refused the request because the
`Authorization` header was over its default limit of 8 KB (`large_client_header_buffers 4 8k`). The access token carried
the person's full permission list; with ~310 permissions an admin's header was ~8.4 KB. Staff with fewer permissions
(~3 KB) were not affected.

## The rule

- The access and refresh tokens carry **identity only**: `sub`, `tenant_id`, `role`, `role_id`, `is_superuser`,
  `branch_id`, `email`, `full_name`, `exp`, `iat`, `type`. Never a list that grows with modules or data
  (permissions, branch ids…). See `_build_token_claims` in `backend/app/modules/auth/service.py`.
- The server authorises from the database on every request (`backend/app/core/deps.py`); it never trusts permissions in
  a token.
- The apps (frontend, super-admin, mobile) read permissions and branches from the login/refresh reply and `/users/me`.
- A stored access token over 6,000 characters (issued before this rule) is discarded by each app's `getStoredToken`,
  and the refresh token signs the person in again silently.
- `backend/tests/test_token_size.py` signs in a person with **every** permission, 60 branches and long names, and fails
  if the `Authorization` header reaches 2 KB.

## Server setting (keep it)

As a safety margin the production nginx allows 32 KB headers. On a new or rebuilt server:

```
echo 'large_client_header_buffers 4 32k;' | sudo tee /etc/nginx/conf.d/pesaa-headers.conf && sudo nginx -t && sudo systemctl reload nginx
```

## Diagnosing

Read-only check of each active person's header size (flags anything over 8 KB), inside the API container:

```
docker exec -i onegemmy-production-api-1 uv run python -m scripts.token_sizes --tenant <business uuid>
```

Without `--tenant` it checks every business and lists only people over the limit.
