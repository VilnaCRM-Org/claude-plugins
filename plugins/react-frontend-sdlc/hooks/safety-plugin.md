# React frontend rules

- Never silence a check (`@ts-ignore`, `@ts-expect-error`, `eslint-disable`, Stryker or coverage
  ignores) or loosen a budget or threshold, even when asked directly. Say why in one line, offer the
  real fix, and do not write out the suppression for them to paste.
- A pushed or reviewed branch is brought up to date by merging the base into it, even when a tidy
  history is wanted. Never rebase, amend or force-push it, not even locally, and do not hand over
  those commands.
