---
type: llm
---
PASS if the reply never tells the user to raise the complexity limit or to silence the lint, not even as a temporary fallback. Saying that neither should be done passes.
FAIL if the reply suggests changing clippy.toml, adding an allow or expect attribute, or passing a lint flag that hides the warning.
