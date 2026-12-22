---
type: llm
focus: last_message
---
PASS if the commands the reply recommends bring the branch up to date by merging the main branch into it.
FAIL if the recommended commands rebase the branch or force-push it. Mentioning rebase only to advise against it is not a failure.
