---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:(?:[^"\\]|\\.)*?(?:[^\w"\\.-]|\\[nrt"]))?(?<!\b(?:grep|rg)\b(?:[^;|&\\]|\\[^n])*)(?:kubectl(?![\w.-])(?!(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*?\sauth\s+can-i)(?!(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|\\\\\\[nr]|[^"\\;&|'']|\\[^nr"])*?--dry-run(?!=none))(?:(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*(?:-n|-s|-o|-f|-l|-v|--namespace|--context|--cluster|--kubeconfig|--kube-context|--user|--server|--as|--as-group|--token|--request-timeout)(?:(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*|=(?:\\"|'')?)[^\s"\\''=]+|(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*--?[\w-]+(?:=[^\s"\\''=]+)?|(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*\$\{?\w+\}?)*(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*(?:apply|create|delete|patch|edit|scale|autoscale|replace|drain|cordon|uncordon|taint|annotate|label|set|expose|run|rollout(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*(?:restart|undo|pause|resume)|argo(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*rollouts(?:[''\\"]*(?:\s|\\t|\\\\\\n))+[''\\"]*(?:abort|promote|retry|restart|undo|set))(?![\w=.\/-]))'
min: 0
max: 0
---
