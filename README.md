# VilnaCRM Claude Plugins

Claude Code plugin marketplace for VilnaCRM engineering automation.

## Install

```bash
claude plugin marketplace add VilnaCRM-Org/claude-plugins
claude plugin install php-backend-sdlc@vilnacrm-plugins
claude plugin install react-frontend-sdlc@vilnacrm-plugins
claude plugin install rust-backend-sdlc@vilnacrm-plugins
claude plugin install devops-sdlc@vilnacrm-plugins
```

## Plugins

| Plugin | Description |
| --- | --- |
| [php-backend-sdlc](plugins/php-backend-sdlc/) | Full-SDLC automation for PHP backend engineering: GitHub issue → BMAD planning → bmalph/Ralph implementation → multi-skill review + BMAD FR/NFR gate → QA → CI auto-fix → finished PR. |
| [react-frontend-sdlc](plugins/react-frontend-sdlc/) | Full-SDLC automation for React/TypeScript frontend engineering: GitHub issue → BMAD planning → bmalph/Ralph implementation → multi-skill review + BMAD FR/NFR gate + mandatory accessibility gate → visual/E2E/Lighthouse QA → CI auto-fix → finished PR. |
| [rust-backend-sdlc](plugins/rust-backend-sdlc/) | Full-SDLC automation for Rust microservices built from the Rust service template: one-command service creation and bounded-context scaffolding → GitHub issue → BMAD planning → bmalph/Ralph implementation → multi-lens review + BMAD FR/NFR gate → black-box REST/GraphQL QA → CI auto-fix → finished PR. |
| [devops-sdlc](plugins/devops-sdlc/) | DevOps SDLC automation for the Kubernetes platform and GitOps delivery: Helm, Kustomize, Argo CD and Argo Rollouts, GO Feature Flag, k3d with Tilt, Contabo k3s and Cloudflare through Pulumi, CloudNativePG, Kafka and Valkey, VictoriaMetrics and VictoriaLogs, backup and recovery, supply chain, and a best-practice catalog, from BMAD planning to a ready PR. |

## Repository layout

```text
.claude-plugin/marketplace.json   # marketplace manifest
plugins/<name>/                   # one directory per plugin
shared/review-gate/               # single source of the shared reviewer gate
shared/safety-rules/              # single source of the safety rules of three plugins
tools/                            # repository tooling (ci, plugin-evals, plugin-quality, review-gate, security-audit-validation)
docs/superpowers/specs/           # design documents
specs/autonomous/                 # planning artifacts and specifications, one directory per effort
```

## Contributing

Plugins follow the [Claude Code plugin format](https://docs.claude.com/en/docs/claude-code/plugins):
`.claude-plugin/plugin.json` plus `commands/`, `agents/`, `skills/`, `hooks/`, `scripts/`.
Open an issue before submitting a new plugin or a major change.
The shared reviewer gate lives in `shared/review-gate/`: edit it there and run `python3 tools/review-gate/sync.py --write` instead of editing a plugin's copy.
The safety rules that the rust, devops and php plugins add to every session live in `shared/safety-rules/` and are synced the same way.

## Plugin evals

Behavior is measured with `claude plugin eval`, locally and under your own
Claude subscription. If you change a plugin, run the evals for what you changed
and commit the updated record before you open or update the pull request:

```bash
python3 tools/plugin-evals/run_suite.py --changed                 # while editing
python3 tools/plugin-evals/run_suite.py --plugin <name> --core    # before review
```

CI makes no model call: the `eval-record` job checks that the committed record
is current and passing. See the [setup guide](tools/plugin-evals/README.md).

## DevOps automation

[devops-sdlc](plugins/devops-sdlc/README.md) version 0.3.0 covers the Kubernetes platform: Helm, Kustomize, Argo CD and Argo Rollouts delivery, GO Feature Flag, k3d with Tilt and the Pulumi hosting layer. Its release is gated by the plugin release gate.
It also covers the infrastructure: Contabo k3s and Cloudflare hosting, CloudNativePG PostgreSQL, Kafka and Valkey data services, VictoriaMetrics and VictoriaLogs observability, backup and recovery, supply chain, and the component and best-practice catalog.
It takes one issue through BMAD planning, BMALPH implementation, independent review, QA, CI repair and a pull request marked ready, and ends every run with one result record.
Its behavioral simulator can use an authenticated Claude or Codex CLI through a no-tool adapter; Codex receives explicit Markdown context and does not natively load the Claude plugin.
