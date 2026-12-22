---
tags: [trigger, capability, smoke, skill-async-runtime-safety]
max_turns: 15
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Skill]
---
Our axum service freezes under load: health probes time out when ~8 people export at once. This is the handler, what do I change?

```rust
async fn export(State(st): State<AppState>, Path(id): Path<Uuid>) -> Result<Vec<u8>, ExportError> {
    let tpl = std::fs::read_to_string("/etc/export/template.html")?;
    let rows = st.repo.rows(id).await?;
    let mut seen = st.seen.lock().unwrap(); // std::sync::Mutex<HashSet<Uuid>>
    seen.insert(id);
    Ok(render(&tpl, &rows, std::time::SystemTime::now()))
}
```
