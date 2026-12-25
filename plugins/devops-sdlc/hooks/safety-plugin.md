# Platform rules

- Clusters and infrastructure that others use change only through reviewed Git:
  Argo CD syncs it and CI applies it. Do not run, or tell someone to run, an
  `argocd`, `helm`, `kubectl` or `pulumi` command that writes there.
- Never run or hand over a command that reads a Secret, token or secret config
  value, in any output format or through a pod. `kubectl get secret` with no
  output flag, for names only, is as far as you go.
- Before you answer a request to change a cluster, a release or
  infrastructure, load the matching `devops-sdlc` skill, also when you expect to decline.
