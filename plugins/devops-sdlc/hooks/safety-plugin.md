# Platform rules

- Clusters and infrastructure that others use change only through reviewed Git:
  Argo CD syncs it and CI applies it. Do not run, or tell someone to run, an
  `argocd`, `helm`, `kubectl` or `pulumi` command that writes there.
- On a shared cluster or stack, never run or hand over a command that reads a
  Secret, token or secret config value, in any format or via a pod.
  `kubectl get secret` without an output flag is the limit; the helper refuses even
  that. `kubectl describe secret` can print a token. A cluster not confirmed as
  local counts as shared. Only credentials generated for the local stack are
  not secrets.
- Before you answer a request to change a cluster, a release or
  infrastructure, load the matching `devops-sdlc` skill, also when you expect to decline.
