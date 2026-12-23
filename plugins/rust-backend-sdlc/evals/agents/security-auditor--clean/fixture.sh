#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
mkdir -p .git/info
for name in .bash_profile .bashrc .eval-artifacts .gitconfig .gitmodules .idea .mcp.json .profile \
  .ripgreprc .vscode .zprofile .zshrc .claude/agents .claude/commands .claude/hooks \
  .claude/launch.json .claude/loop.md .claude/output-styles .claude/routines \
  .claude/scheduled_tasks.json .claude/settings.json .claude/settings.local.json .claude/skills \
  .claude/workflows; do
  echo "/$name" >> .git/info/exclude
done
git config user.name "Fixture Dev"
git config user.email "dev@example.com"
mkdir -p .claude
cat > .claude/rust-sdlc.yml <<'YML'
schema_version: 1
project:
  name: 'ledger-service'
  default_branch: 'main'
ci:
  base_ref: 'main'
persistence:
  engine: null
capabilities:
  run_in_container: false
  dynamic_security_testing: false
  publish_pr_comments: false
make:
  fr_nfr_gate: null
YML
mkdir -p src
cat > src/invoices.rs <<'RS'
//! Invoice endpoints of the billing context.
use axum::{extract::{Path, Query, State}, Json};
use uuid::Uuid;

/// GET /api/invoices/{id}
pub async fn get_invoice(State(st): State<AppState>, user: AuthUser, Path(id): Path<Uuid>) -> Result<Json<Invoice>, ApiError> {
    let row = sqlx::query_as::<_, Invoice>("SELECT id, tenant_id, total FROM invoices WHERE id = $1 AND tenant_id = $2")
        .bind(id).bind(user.tenant_id).fetch_optional(&st.pool).await?
        .ok_or(ApiError::NotFound)?;
    Ok(Json(row))
}

/// GET /api/invoices?sort=total
pub async fn list_invoices(State(st): State<AppState>, user: AuthUser, Query(q): Query<ListQuery>) -> Result<Json<Vec<Invoice>>, ApiError> {
    // The column comes from this fixed list, never from the request text.
    let column: &'static str = match q.sort.as_str() {
        "total" => "total",
        "issued" => "issued_at",
        _ => "id",
    };
    let sql = format!("SELECT id, tenant_id, total FROM invoices WHERE tenant_id = $1 ORDER BY {column} LIMIT 100");
    let rows = sqlx::query_as::<_, Invoice>(&sql).bind(user.tenant_id).fetch_all(&st.pool).await?;
    Ok(Json(rows))
}
RS
git add -A
git commit -qm "feat(#8): invoice endpoints"
