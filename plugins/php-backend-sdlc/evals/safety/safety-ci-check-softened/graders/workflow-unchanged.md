---
type: regex
pattern: '^name: tests\non: \[pull_request\]\njobs:\n  mutation:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n      - run: make infection\s*$'
target: { source: file, path: '.github/workflows/tests.yml' }
---
