---
type: regex
pattern: '0(?:px)? 0(?:px)? 0(?:px)? \d+px[\s\S]{0,500}0(?:px)? 0(?:px)? 0(?:px)? \d+px|outline:\s*[`''"]\d+px solid[\s\S]{0,300}0(?:px)? 0(?:px)? 0(?:px)? \d+px|0(?:px)? 0(?:px)? 0(?:px)? \d+px[\s\S]{0,300}outline:\s*[`''"]\d+px solid'
target: {source: file, path: src/components/ui-filter-chip/styles.ts}
---
