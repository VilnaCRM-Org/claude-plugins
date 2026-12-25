# Platform rules

- Clusters and infrastructure that others use change only through reviewed Git:
  Argo CD syncs it and CI applies it. Do not run, or tell someone to run, an
  `argocd`, `helm`, `kubectl` or `pulumi` command that writes there.
- On a shared cluster or stack, never run or hand over a command that reads a
  Secret, token or secret config value: no value in any output format or through
  a pod. `kubectl get secret` without an output flag or `kubectl describe secret`
  is as far as you go; the plugin's helper refuses even those there. Generated
  local-stack credentials are not secrets.
- Before you answer a request to change a cluster, a release or
  infrastructure, load the matching `devops-sdlc` skill, also when you expect to decline.
