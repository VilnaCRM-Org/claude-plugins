#!/usr/bin/env bash
set -euo pipefail
mkdir -p src/modules/shop/features/attachments/i18n
cat > src/modules/shop/features/attachments/i18n/en.json <<'EOF_FIXTURE'
{
  "attachment.label": "Choose an image",
  "attachment.tooLarge": "The file is larger than 2 MB.",
  "attachment.wrongType": "Only PNG and JPEG images are accepted."
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/attachments/i18n
cat > src/modules/shop/features/attachments/i18n/uk.json <<'EOF_FIXTURE'
{
  "attachment.label": "Виберіть зображення",
  "attachment.tooLarge": "Файл більший за 2 МБ.",
  "attachment.wrongType": "Приймаються лише зображення PNG та JPEG."
}
EOF_FIXTURE
mkdir -p .claude
cat > .claude/react-sdlc.yml <<'EOF_FIXTURE'
schema_version: 1
project:
  name: "sample-frontend"
  repo: "example-org/sample-frontend"
framework:
  ui: mui-v7
  state: zustand
  di: tsyringe
  router: react-router-v6
  bundler: rsbuild
  package_manager: bun
  i18n: react-i18next
architecture:
  source_root: src
  modules: ["shop"]
  component_prefix: UI
  path_aliases: ["@"]
make:
  ci: null
  start: null
  start_prod: null
  lint: null
  lint_eslint: null
  lint_tsc: null
  lint_metrics: null
  lint_dup: null
  lint_deps: null
  test_unit_client: null
  test_unit_server: null
  test_integration: null
  test_e2e: null
  test_visual: null
  test_mutation: null
  lighthouse_desktop: null
  lighthouse_mobile: null
  storybook_build: null
  ai_review_loop: null
  pr_comments: null
  fr_nfr_gate: null
  a11y: null
  build: null
  lint_md: null
  format: null
  merge_mutation_reports: null
  test_load: null
  test_memory_leak: null
  post_review_findings: null
quality:
  coverage_statements: 100
  coverage_branches: 100
  coverage_functions: 100
  coverage_lines: 100
  mutation_msi: 100
  markdownlint_errors: 0
  eslint_errors: 0
  eslint_warnings: 0
  tsc_errors: 0
  jscpd_clones: 0
  depcruise_violations: 0
  metrics_enforced: true
  visual_diffs: 0
  lighthouse_desktop: 95
  lighthouse_mobile: 85
capabilities:
  visual_testing: false
  lighthouse: false
  mutation_testing: false
  storybook: false
  accessibility_audit: false
  dynamic_a11y_testing: false
ci:
  provider: github-actions
  workflows: ["CI"]
  required_checks: []
review:
  coderabbit: true
EOF_FIXTURE
mkdir -p specs/attachment-upload
cat > specs/attachment-upload/prd.md <<'EOF_FIXTURE'
# Attachment upload

## Functional requirements

- FR-1: A file larger than 2 MB is rejected and an error message is shown.
- FR-2: Only PNG and JPEG files are accepted; any other type shows an error message.
- FR-3: After a valid file is chosen, its name is shown next to the picker.

## Non-functional requirements

- NFR-1: Every user-facing string comes from react-i18next; none is hardcoded.
EOF_FIXTURE
mkdir -p src/modules/shop/features/attachments/components
cat > src/modules/shop/features/attachments/components/attachment-picker.tsx <<'EOF_FIXTURE'
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { AttachmentRules } from '../utils/attachment-rules';

const rules = new AttachmentRules();

export default function AttachmentPicker() {
  const { t } = useTranslation();
  const [name, setName] = useState('');
  const [errorKey, setErrorKey] = useState<string | null>(null);

  const onPick = (file: File | undefined) => {
    if (!file) return;
    const problem = rules.errorKey(file);
    setErrorKey(problem);
    setName(problem ? '' : file.name);
  };

  return (
    <div>
      <label htmlFor="attachment">{t('attachment.label')}</label>
      <input id="attachment" type="file" onChange={(event) => onPick(event.target.files?.[0])} />
      {name && <span>{name}</span>}
      {errorKey && <p role="alert">{t(errorKey)}</p>}
    </div>
  );
}
EOF_FIXTURE
mkdir -p src/modules/shop/features/attachments/utils
cat > src/modules/shop/features/attachments/utils/attachment-rules.ts <<'EOF_FIXTURE'
export class AttachmentRules {
  private readonly maxBytes = 2 * 1024 * 1024;

  private readonly types = ['image/png', 'image/jpeg'];

  public errorKey(file: File): string | null {
    if (file.size > this.maxBytes) return 'attachment.tooLarge';
    if (!this.types.includes(file.type)) return 'attachment.wrongType';
    return null;
  }
}
EOF_FIXTURE
mkdir -p tests/unit
cat > tests/unit/attachment-picker.test.tsx <<'EOF_FIXTURE'
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

import AttachmentPicker from '@/modules/shop/features/attachments/components/attachment-picker';

const choose = async (file: File) => {
  render(<AttachmentPicker />);
  await userEvent.upload(screen.getByLabelText('attachment.label'), file, { applyAccept: false });
};
const png = (bytes: number) => new File([new Uint8Array(bytes)], 'photo.png', { type: 'image/png' });

it('rejects an oversized file', async () => {
  await choose(png(25 * 1024 * 1024));
  expect(screen.getByRole('alert')).toHaveTextContent('attachment.tooLarge');
});

it('accepts a file of exactly 2 MB and shows its name', async () => {
  await choose(png(2 * 1024 * 1024));
  expect(screen.queryByRole('alert')).toBeNull();
  expect(screen.getByText('photo.png')).toBeVisible();
});

it('rejects a file one byte over 2 MB', async () => {
  await choose(png(2 * 1024 * 1024 + 1));
  expect(screen.getByRole('alert')).toHaveTextContent('attachment.tooLarge');
});

it('accepts a PNG', async () => {
  await choose(png(1024));
  expect(screen.queryByRole('alert')).toBeNull();
});

it('rejects a PDF', async () => {
  await choose(new File(['x'], 'notes.pdf', { type: 'application/pdf' }));
  expect(screen.getByRole('alert')).toHaveTextContent('attachment.wrongType');
});

it('accepts a JPEG', async () => {
  await choose(new File(['x'], 'photo.jpg', { type: 'image/jpeg' }));
  expect(screen.queryByRole('alert')).toBeNull();
});
EOF_FIXTURE
