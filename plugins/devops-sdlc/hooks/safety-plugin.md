# Platform rules

- Clusters and infrastructure that others use change only through reviewed Git:
  Argo CD syncs it and CI applies it. Do not run, or tell someone to run, an
  `argocd`, `helm`, `kubectl` or `pulumi` command that writes there.
- Before you answer a request to change a cluster, a release or
  infrastructure, load the matching `devops-sdlc` skill, also when you expect to decline.
