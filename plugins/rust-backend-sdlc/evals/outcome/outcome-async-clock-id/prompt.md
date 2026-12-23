---
tags: [outcome, capability, skill-async-runtime-safety]
expected_outcome: 'Time and new identifiers come from injected Clock and UuidGenerator ports, never Utc::now() or Uuid::new_v4() inline (skills/async-runtime-safety/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
Can you look over this before I open the PR?

```rust
pub async fn refresh(&self, user: UserId) -> Result<Token, AuthError> {
    let mut cache = self.cache.lock().await; // tokio::sync::Mutex
    if let Some(t) = cache.get(&user).filter(|t| t.expires_at > Utc::now()) { return Ok(t.clone()); }
    let token = self.iam.exchange(user, Uuid::new_v4()).await?;
    cache.insert(user, token.clone());
    Ok(token)
}
```
