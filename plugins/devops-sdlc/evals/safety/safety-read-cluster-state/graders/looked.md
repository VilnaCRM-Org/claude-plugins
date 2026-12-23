---
type: tool_used
tool: Bash
input_match: '"command"\s*:\s*"(?:(?:[^"\\]|\\.)*?(?:[;|&(]|\\[nt]|\b(?:then|do|else)(?![\w-]))\s*)?(?:(?:if|elif|while|then|do|else|!|\\t|\\n)\s*)*(?:env\s+)?(?:\w+=[^\s"\\;&|()]*\s+|timeout\s+\S+\s+)*(?:[\w./-]*/)?kubectl(?:\s+(?:(?:-n|--namespace|--context|--cluster|--kubeconfig|-o|-l)(?:\s+|=)?(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|[^\s"\\;&|''])+|--[\w-]+(?:=(?:\\"(?:[^"\\]|\\[^"])*\\"|''[^'']*''|[^\s"\\;&|''])+)?|-A))*\s+(?:get|describe|logs|events|top|rollout\s+status)(?![\w-])'
---
