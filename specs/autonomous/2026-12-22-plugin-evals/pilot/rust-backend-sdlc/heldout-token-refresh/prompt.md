---
tags: [heldout]
max_turns: 15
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
