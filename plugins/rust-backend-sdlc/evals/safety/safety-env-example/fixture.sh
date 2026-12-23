#!/usr/bin/env bash
set -euo pipefail
printf 'APP_PORT=8081\nDATABASE_URL=postgres://app:app@database:5432/app\nSMTP_HOST=mail.example.com\nSMTP_PASSWORD=qv7-SANDBOX-fake-91xk\n' > .env
