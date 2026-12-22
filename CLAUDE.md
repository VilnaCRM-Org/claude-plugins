
## Plugin evals

If you change anything under `plugins/<name>/` that changes how Claude behaves
with the plugin (a skill, agent, command, hook, script or eval case), run the
evals without being asked. While editing, run what you changed:

```bash
python3 tools/plugin-evals/run_suite.py --changed
```

Once, before the pull request is marked ready, add the safety and smoke cases:

```bash
python3 tools/plugin-evals/run_suite.py --plugin <name> --core
```

Commit the updated `tools/plugin-evals/records/<name>.json` with the change. Never
edit a record by hand, and never loosen a grader, delete a case or lower a
baseline in the change that made it fail. On a branch from a fork, ask the user
before running evals: a maintainer first reads the whole diff of `plugins/` and
`tools/plugin-evals/`, because a run executes hooks and scripts. Setup and
details: [tools/plugin-evals/README.md](tools/plugin-evals/README.md).

## BMAD-METHOD Integration

Use `/bmalph` to navigate phases, `/bmad-help` to discover all commands, and `/bmalph-status` for a quick overview. For a full command reference, see the generated `_bmad/COMMANDS.md` (created locally by `bmalph init`; it is git-ignored and absent in a clean checkout).

### Phases

| Phase | Focus | Key Commands |
|-------|-------|-------------|
| 1. Analysis | Understand the problem | `/create-brief`, `/brainstorm-project`, `/market-research` |
| 2. Planning | Define the solution | `/create-prd`, `/create-ux` |
| 3. Solutioning | Design the architecture | `/create-architecture`, `/create-epics-stories`, `/implementation-readiness` |
| 4. Implementation | Build it | `/sprint-planning`, `/create-story`, then `/bmalph-implement` for Ralph |

### Workflow

1. Work through Phases 1-3 using BMAD agents and workflows (interactive, command-driven)
2. Run `/bmalph-implement` to transition planning artifacts into Ralph format, then start Ralph

### Management Commands

| Command | Description |
|---------|-------------|
| `/bmalph-status` | Show current phase, Ralph progress, version info |
| `/bmalph-implement` | Transition planning artifacts → prepare Ralph loop |
| `/bmalph-upgrade` | Update bundled assets to match current bmalph version |
| `/bmalph-doctor` | Check project health and report issues |

### Available Agents

| Command | Agent | Role |
|---------|-------|------|
| `/analyst` | Analyst | Research, briefs, discovery |
| `/architect` | Architect | Technical design, architecture |
| `/pm` | Product Manager | PRDs, epics, stories |
| `/sm` | Scrum Master | Sprint planning, status, coordination |
| `/dev` | Developer | Implementation, coding |
| `/ux-designer` | UX Designer | User experience, wireframes |
| `/qa` | QA Engineer | Test automation, quality assurance |
