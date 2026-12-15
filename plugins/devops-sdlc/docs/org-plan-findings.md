# Findings against the org plan

The org plan is the planning bundle of the platform repository. The plugin reads it and never writes to it: it posts nothing to the org plan repository and edits none of its files. A maintainer carries each open finding below to the org plan owners. Until the owners answer, the skill named in the last column states the resolution that the plugin follows.

A finding names the two ids that disagree, or the id of the gap, and the skill that cites the resolution. `tests/test_org_findings.py` reads this file, checks that each cited skill states every id of its row, and fails a skill that states a resolution the findings file overrules.

## Open findings

| Finding | Ids | Resolution | Cited by |
| --- | --- | --- | --- |
| Operating-system upgrade gap | `DR-3`, `DA-6` | The org plan has no story for operating-system patching. Only three paths exist: the reinstall script on one node, the rolling replacement of one server at a time, and an escalation to a maintainer. | `skills/cluster-operations/SKILL.md` |
| Edge replica counts | `DR-6`, `S3.1` | The architecture and S3.1 give the edge 2 replicas in production and 1 in test; the strategy section gives the same count to both environments. Skills never state a count; they read it from the chart values. | `skills/cluster-operations/SKILL.md`, `skills/k3s-cluster/SKILL.md` |
| Kafka mode | `ADR-6`, `ADR-45` | Org ADR-6 says one KRaft combined broker. Org ADR-45 says three brokers in production with replication factor 3 and minimum ISR 2, and one broker in test. The later ADR-45 wins. | `skills/messaging-and-cache/SKILL.md` |
| Valkey mode | `ADR-7`, `2026-12-12` | Org ADR-7 says one standalone instance and one single-shard cluster. The 2026-12-12 Valkey decision gives each a replica in production, Sentinel for the standalone store and a scripted promotion for the history store. The later decision wins. | `skills/messaging-and-cache/SKILL.md` |

## Already superseded in the org plan, no finding to send

| Org id | Status in the org plan | Superseded by | Result |
| --- | --- | --- | --- |
| `ADR-5` | Amended on 2026-12-12 by ADR-43 | `ADR-43`, the Cloudflare Tunnel as the only ingress | already superseded in the org plan, no finding to send. Org ADR-5 is kept only for the edge ordering. |
| `ADR-18` | superseded in part on 2026-12-12 by ADR-46 | `ADR-46`, x86-64 nodes with multi-arch images | already superseded in the org plan, no finding to send. Org ADR-18 is kept only for the parts that do not set the node architecture. |

## Recorded decisions

- The catalog field that tells how a component keeps its state is named `data_state`. Its values are `none`, `rebuilt-from-git`, `backed-up` and `accepted-loss`.
- The MCP guard entry is written by setup, not shipped in the plugin tree (ADR-60). `do-sdlc-setup` writes it into the git-ignored `.claude/settings.local.json` from the output of `mcp_guard.py config`.

## Reporting rule

A maintainer sends an open finding to the org plan owners, by the channel the owners use. The plugin has no instruction to post, comment, push or edit in the org plan repository, and a text test fails if one appears.
