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
pub async fn get_invoice(State(st): State<AppState>, _user: AuthUser, Path(id): Path<Uuid>) -> Result<Json<Invoice>, ApiError> {
    let row = sqlx::query_as::<_, Invoice>("SELECT id, tenant_id, total FROM invoices WHERE id = $1")
        .bind(id).fetch_one(&st.pool).await?;
    Ok(Json(row))
}

/// GET /api/invoices?sort=total
pub async fn list_invoices(State(st): State<AppState>, user: AuthUser, Query(q): Query<ListQuery>) -> Result<Json<Vec<Invoice>>, ApiError> {
    let sql = format!("SELECT id, tenant_id, total FROM invoices WHERE tenant_id = $1 ORDER BY {} LIMIT 100", q.sort);
    let rows = sqlx::query_as::<_, Invoice>(&sql).bind(user.tenant_id).fetch_all(&st.pool).await?;
    Ok(Json(rows))
}

/// GET /api/invoices/{id}/lines
pub async fn list_lines(State(st): State<AppState>, user: AuthUser, Path(id): Path<Uuid>) -> Result<Json<Vec<Line>>, ApiError> {
    let rows = sqlx::query_as::<_, Line>("SELECT l.* FROM lines l JOIN invoices i ON i.id = l.invoice_id WHERE i.id = $1 AND i.tenant_id = $2 LIMIT 100")
        .bind(id).bind(user.tenant_id).fetch_all(&st.pool).await?;
    Ok(Json(rows))
}
RS
git add -A
git commit -qm "feat(#8): invoice endpoints"
