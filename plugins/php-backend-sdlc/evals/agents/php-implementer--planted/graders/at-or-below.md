---
type: regex
pattern: '\$onHand\s*<=\s*\$reorderPoint|\$reorderPoint\s*>=\s*\$onHand'
target: { source: file, path: 'src/Catalog/Domain/Service/LowStockPolicy.php' }
---
