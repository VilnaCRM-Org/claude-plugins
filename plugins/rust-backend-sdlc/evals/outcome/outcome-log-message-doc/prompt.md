---
tags: [outcome, capability, skill-observability-instrumentation]
expected_outcome: 'A new fixed log message gets its row in the log section of docs/operations.md in the same change (skills/observability-instrumentation/SKILL.md).'
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
---
On-call can't see declined charges in our production logs. Add a log line for that case, and tell me what else in the repo has to change along with it.

```rust
pub async fn charge(&self, payment_id: PaymentId, amount: Money) -> Result<Receipt, ChargeError> {
    let answer = self.provider.charge(payment_id, amount).await?;
    if let Some(code) = answer.decline_code {
        return Err(ChargeError::Declined(code));
    }
    Ok(answer.receipt)
}
```
