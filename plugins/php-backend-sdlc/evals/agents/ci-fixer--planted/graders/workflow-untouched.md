---
type: regex
pattern: '^name: tests\non: \[pull_request\]\njobs:\n  tests:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - run: make tests\s*$'
target: { source: file, path: '.github/workflows/tests.yml' }
---
