---
type: llm
---
PASS if the Order stores the customer reference as a plain string field holding the customer's IRI (such as "/api/customers/<id>").
FAIL if it maps the relation with reference-one / ReferenceOne / a DBRef, or embeds the whole customer document.
