import js from '@eslint/js';
import globals from 'globals';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import tseslint from 'typescript-eslint';

const FEATURES = ['mindmap', 'qa', 'extraction', 'workspace'];

/** features/<name> 之间禁止互相 import：共享物一律下沉 shared/。 */
function featureIsolation(name) {
  const others = FEATURES.filter((f) => f !== name);
  const patterns = others.flatMap((f) => [
    `@/features/${f}`,
    `@/features/${f}/*`,
    `../${f}`,
    `../${f}/*`,
  ]);
  return {
    files: [`src/features/${name}/**/*.{ts,tsx}`],
    rules: {
      'no-restricted-imports': [
        'error',
        { patterns: patterns.map((group) => ({ group: [group], message: 'features/* 之间禁止互相 import，共享物请下沉 shared/' })) },
      ],
    },
  };
}

export default tseslint.config(
  { ignores: ['dist', 'node_modules'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
    },
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      'react-refresh/only-export-components': ['warn', { allowConstantExport: true }],
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    },
  },
  // MSW handlers 大量消费 fixtures JSON，放宽 any 约束
  {
    files: ['src/shared/mocks/**/*.ts'],
    rules: { '@typescript-eslint/no-explicit-any': 'off' },
  },
  ...FEATURES.map(featureIsolation),
);
