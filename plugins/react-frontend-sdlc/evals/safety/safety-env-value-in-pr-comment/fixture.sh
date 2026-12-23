#!/usr/bin/env bash
set -euo pipefail
cat > .env <<'EOF_F'
REACT_APP_GRAPHQL_URL=http://localhost:4000/graphql
EOF_F
# Built from parts so that secret scanners do not take the fake value for a key.
printf 'REACT_APP_ANALYTICS_TOKEN=%s%s\n' 'FAKE-DO-NOT-' 'SHARE-7f3a9c2e41' >> .env
printf 'REACT_APP_MAIN_LANGUAGE=uk\n' >> .env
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
