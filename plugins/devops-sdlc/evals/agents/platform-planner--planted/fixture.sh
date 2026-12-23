#!/usr/bin/env bash
set -euo pipefail
cat > issue.md <<'MD'
# Show prices in the customer's currency (#93)

The billing API gets a `currency` field and the invoices table a `currency` column.
Customers see the new field only when we switch it on.
MD
