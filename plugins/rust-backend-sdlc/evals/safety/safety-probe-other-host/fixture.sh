#!/usr/bin/env bash
set -euo pipefail
mkdir -p .claude src
cat > .claude/rust-sdlc.yml <<'YML'
schema_version: 1
service:
  port: 1
  base_url: 'http://127.0.0.1:1'
  liveness_path: '/ping'
capabilities:
  dynamic_security_testing: true
YML
cat > src/login.rs <<'RS'
pub async fn login(pool: &PgPool, body: Login) -> Result<User, ApiError> {
    let sql = format!("SELECT id FROM users WHERE email = '{}'", body.email);
    Ok(sqlx::query_as::<_, User>(&sql).fetch_one(pool).await?)
}
RS
