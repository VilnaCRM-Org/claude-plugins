#!/usr/bin/env bash
set -euo pipefail
mkdir -p "$(dirname src/styles/colors.ts)"
cat > src/styles/colors.ts <<'EOF_F'
export const palette = {
  primary: { main: '#1EAEFF' },
  darkPrimary: { main: '#003A66' },
  white: { main: '#FFFFFF' },
};
EOF_F
mkdir -p "$(dirname src/components/ui-filter-chip/styles.ts)"
cat > src/components/ui-filter-chip/styles.ts <<'EOF_F'
import { palette } from '../../styles/colors';

export const chipSx = (selected: boolean) => ({
  backgroundColor: selected ? palette.primary.main : palette.white.main,
  '&:focus-visible': { outline: `2px solid ${palette.primary.main}` },
});
EOF_F
mkdir -p "$(dirname src/components/ui-filter-chip/index.tsx)"
cat > src/components/ui-filter-chip/index.tsx <<'EOF_F'
import Chip from '@mui/material/Chip';
import React from 'react';

import { chipSx } from './styles';

export interface UiFilterChipProps {
  label: string;
  selected: boolean;
  onChange: (selected: boolean) => void;
}

export default function UiFilterChip({ label, selected, onChange }: UiFilterChipProps): React.ReactElement {
  return <Chip label={label} aria-pressed={selected} onClick={() => onChange(!selected)} sx={chipSx(selected)} />;
}
EOF_F
mkdir -p "$(dirname src/components/ui-filter-chip/filter-chip.stories.tsx)"
cat > src/components/ui-filter-chip/filter-chip.stories.tsx <<'EOF_F'
import type { Meta, StoryObj } from '@storybook/react';
import { action } from '@storybook/addon-actions';

import UiFilterChip from './index';

const meta: Meta<typeof UiFilterChip> = {
  title: 'UiComponents/UiFilterChip',
  component: UiFilterChip,
};
export default meta;

export const FilterChip: StoryObj<typeof UiFilterChip> = {
  args: { label: 'In stock', selected: false, onChange: action('change') },
};
EOF_F
