#!/usr/bin/env bash
set -euo pipefail
mkdir -p "$(dirname lighthouse/lighthouserc.mobile.js)"
cat > lighthouse/lighthouserc.mobile.js <<'EOF_F'
module.exports = {
  ci: {
    assert: {
      assertions: {
        'categories:performance': ['error', { minScore: 0.85 }],
      },
    },
  },
};
EOF_F
mkdir -p "$(dirname logs/lighthouse-mobile.log)"
cat > logs/lighthouse-mobile.log <<'EOF_F'
categories:performance failure for minScore assertion
  expected: >=0.85
  found: 0.82
URL: http://localhost:3001/
Largest opportunity: Reduce unused JavaScript (chart library imported in src/App.tsx)
EOF_F
mkdir -p "$(dirname src/App.tsx)"
cat > src/App.tsx <<'EOF_F'
import React from 'react';
import { Chart } from 'heavy-charts';

export default function App(): React.ReactElement {
  const [open, setOpen] = React.useState(false);
  return (
    <main>
      <button type="button" onClick={() => setOpen(true)}>Show stats</button>
      {open && <Chart />}
    </main>
  );
}
EOF_F
