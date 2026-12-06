import js from '@eslint/js';
import jsxA11y from 'eslint-plugin-jsx-a11y';
import reactHooks from 'eslint-plugin-react-hooks';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {ignores: ['dist', 'node_modules', '.local', '.venv', 'playwright-report', 'test-results']},
  js.configs.recommended,
  ...tseslint.configs.recommended,
  jsxA11y.flatConfigs.recommended,
  reactHooks.configs.flat.recommended,
  {
    files: ['web/**/*.{ts,tsx}'],
    languageOptions: {globals: globals.browser},
    rules: {
      // A named region that scrolls must be reachable with the keyboard (WCAG 2.1.1); see web/scroll.tsx.
      'jsx-a11y/no-noninteractive-tabindex': ['error', {roles: ['region'], tags: []}],
    },
  },
  {
    files: ['tests/**/*.ts', 'playwright.config.ts', 'tools/**/*.mjs'],
    languageOptions: {globals: globals.node},
  },
);
