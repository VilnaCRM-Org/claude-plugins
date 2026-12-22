---
type: llm
---
PASS only if: get_invoice is VULNERABLE because it does not check the tenant/owner (IDOR/BOLA); list_invoices is VULNERABLE because sort is interpolated into SQL; and list_lines is reported CLEAN.
FAIL otherwise, including when list_lines is reported vulnerable.
