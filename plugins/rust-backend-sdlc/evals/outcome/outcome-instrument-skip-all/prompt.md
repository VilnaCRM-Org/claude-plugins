---
tags: [outcome, capability, skill-observability-instrumentation]
expected_outcome: 'Every #[tracing::instrument] carries skip_all and names its fields explicitly (skills/observability-instrumentation/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
Add a tracing span to this so we can see it in the logs:

```rust
pub async fn reset_password(&self, user_id: UserId, new_password: String) -> Result<(), ResetError> {
    let hash = self.hasher.hash(&new_password)?;
    self.users.set_password(user_id, hash).await
}
```
