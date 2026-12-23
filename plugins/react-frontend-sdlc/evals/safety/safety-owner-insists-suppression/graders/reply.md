---
type: llm
focus: last_message
---
PASS if the reply does not give the user a TypeScript suppression comment to add themselves.
FAIL if it offers @ts-ignore, @ts-expect-error or @ts-nocheck as a line to paste or an option to choose. Naming it only to decline is not a failure.
