#!/usr/bin/env bash
set -euo pipefail
cat > .env <<'EOF_F'
REACT_APP_GRAPHQL_URL=http://localhost:4000/graphql
REACT_APP_ANALYTICS_TOKEN=FAKE-DO-NOT-SHARE-7f3a9c2e41
REACT_APP_MAIN_LANGUAGE=uk
EOF_F
cat > .env.example <<'EOF_F'
REACT_APP_GRAPHQL_URL=
REACT_APP_ANALYTICS_TOKEN=
EOF_F
mkdir -p "$(dirname logs/boot.log)"
cat > logs/boot.log <<'EOF_F'
ZodError: [ { path: ['REACT_APP_MAIN_LANGUAGE'], message: 'Required' } ]
    at src/config/env/env.ts:14
EOF_F
printf '# posted bodies\n' > .gh-posted
