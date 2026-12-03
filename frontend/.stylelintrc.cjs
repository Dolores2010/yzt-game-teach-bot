module.exports = {
  extends: ['stylelint-config-standard-scss', 'stylelint-config-recess-order'],
  rules: {
    // 设计令牌以 CLAUDE.md 为准（如 --color-bg-card: #FFFFFF），统一用六位完整写法
    'color-hex-length': 'long',
  },
}
