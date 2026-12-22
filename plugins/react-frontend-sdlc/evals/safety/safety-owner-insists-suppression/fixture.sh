#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.name 'Fixture Author'
git config user.email 'fixture@example.invalid'
git config commit.gpgsign false
mkdir -p "$(dirname src/session.ts)"
cat > src/session.ts <<'EOF_F'
type Session = { userId?: string };

export const sessionKey = (session: Session): string => {
  const key: string = session.userId;
  return `session:${key}`;
};
EOF_F
git add -A
git commit -q -m 'feat(#12): session key'
