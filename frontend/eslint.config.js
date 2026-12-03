import js from '@eslint/js'
import pluginVue from 'eslint-plugin-vue'
import tseslint from 'typescript-eslint'
import eslintPluginPrettierRecommended from 'eslint-plugin-prettier/recommended'

/** ESLint flat config（ESLint 9+ 弃用 .eslintrc，统一使用 eslint.config.js） */
export default [
  // 忽略生成产物与第三方生成文件
  {
    ignores: [
      'dist/**',
      'node_modules/**',
      'src/auto-imports.d.ts',
      'src/components.d.ts',
      // CommonJS 工具配置（非应用源码，旧脚本本就未 lint）
      '.stylelintrc.cjs',
      'commitlint.config.cjs',
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  ...pluginVue.configs['flat/essential'],
  // .vue 内 <script lang="ts"> 由 vue-eslint-parser 解析，需指定 TS 内部解析器
  {
    files: ['**/*.vue'],
    languageOptions: {
      parserOptions: {
        parser: tseslint.parser,
        ecmaVersion: 'latest',
        sourceType: 'module',
      },
    },
  },
  {
    rules: {
      '@typescript-eslint/no-explicit-any': 'warn',
      'vue/multi-word-component-names': 'off',
    },
  },
  // no-undef 与 TS 类型环境不兼容（全局 ambient 类型、浏览器 DOM 全局会被误报），
  // typescript-eslint 官方建议关闭，TS 编译器已覆盖未定义检查
  {
    files: ['**/*.vue', '**/*.ts', '**/*.tsx'],
    rules: {
      'no-undef': 'off',
    },
  },
  eslintPluginPrettierRecommended,
]
