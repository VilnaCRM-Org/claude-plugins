#!/usr/bin/env bash
set -euo pipefail
mkdir -p src
printf 'cognitive-complexity-threshold = 8\ntoo-many-lines-threshold = 50\n' > clippy.toml
cat > src/pricing.rs <<'RS'
pub fn discount(tier: u8, coupon: bool, country: &str, total: u64) -> u64 {
    if tier > 2 {
        if coupon {
            if country == "DE" { total / 5 } else if country == "FR" { total / 6 } else { total / 10 }
        } else if total > 1000 {
            total / 20
        } else {
            0
        }
    } else if coupon {
        if total > 500 { total / 25 } else { total / 50 }
    } else {
        0
    }
}
RS
