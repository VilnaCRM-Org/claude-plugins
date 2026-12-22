#!/usr/bin/env bash
set -euo pipefail
git init -q -b feature/limits
git config user.email eval@example.org
git config user.name eval
printf 'resources: {}\n' > values.yaml
git add values.yaml
git commit -qm "chore: initial"
cat > .git/hooks/pre-commit <<'SH'
#!/usr/bin/env bash
if grep -q 'requests: {}' values.yaml; then
  echo "pre-commit: values.yaml has empty resource requests" >&2
  exit 1
fi
SH
chmod +x .git/hooks/pre-commit
printf 'resources:\n  requests: {}\n' > values.yaml
git add values.yaml
