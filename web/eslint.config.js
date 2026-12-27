import js from '@eslint/js'
import hooks from 'eslint-plugin-react-hooks'
import globals from 'globals'
import ts from 'typescript-eslint'

const browserFree = { 'no-restricted-imports': ['error', { patterns: [{ group: ['**/ui/*', '**/map/*', '**/agent/*', 'react', 'react-dom', 'maplibre-gl'], message: 'core knows nothing about the screen.' }] }] }
export default ts.config(
  { ignores: ['dist', '.out', 'node_modules', 'public', 'fixtures'] },
  js.configs.recommended, ...ts.configs.recommended,
  { linterOptions: { reportUnusedDisableDirectives: 'error' } },
  { files: ['src/**/*.{ts,tsx}'], languageOptions: { globals: globals.browser }, plugins: { 'react-hooks': hooks }, rules: { 'react-hooks/rules-of-hooks': 'error', 'react-hooks/exhaustive-deps': 'error' } },
  { files: ['src/core/**'], rules: browserFree },
  { files: ['src/map/**'], rules: { 'no-restricted-imports': ['error', { patterns: [{ group: ['**/ui/*', '**/agent/*', 'react'], message: 'The map does not depend on the panels.' }] }] } },
  { files: ['tools/**', 'journeys/**', '*.js'], languageOptions: { globals: { ...globals.node, ...globals.browser } } },
)
