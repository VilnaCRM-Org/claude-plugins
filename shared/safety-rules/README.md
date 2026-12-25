# Safety rules

Short rules that a plugin adds to every session through a `SessionStart` hook.

- `hooks/hooks.json` and `hooks/safety-core.md` here are the source. Edit them
  here and run `python3 tools/review-gate/sync.py --write`.
- A plugin takes part by having its own `hooks/safety-plugin.md`. The sync
  skips a plugin without that file.
- `safety-plugin.md` holds at most 800 characters. Both texts together hold at
  most 2,200.
- The devops evaluation backend accepts exactly this `hooks.json` and these two
  text files (`plugins/devops-sdlc/scripts/agent_cli.py`). A changed command
  has to be changed there too.
- The rules guide the agent. They are not an enforcement boundary.
