/** 验证邮箱格式 */
export function isEmail(value: string): boolean {
  const regex = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/
  return regex.test(value)
}

/** 验证手机号格式（中国大陆） */
export function isPhone(value: string): boolean {
  const regex = /^1[3-9]\d{9}$/
  return regex.test(value)
}

/** 验证 URL 格式 */
export function isUrl(value: string): boolean {
  try {
    new URL(value)
    return true
  } catch {
    return false
  }
}

/** 验证非空（排除 null、undefined、空白字符串） */
export function isNotEmpty(value: unknown): boolean {
  if (value === null || value === undefined) {
    return false
  }
  if (typeof value === 'string') {
    return value.trim().length > 0
  }
  if (Array.isArray(value)) {
    return value.length > 0
  }
  return true
}

/** 验证是否为有效数字 */
export function isNumber(value: unknown): boolean {
  if (typeof value === 'number') {
    return !Number.isNaN(value) && Number.isFinite(value)
  }
  if (typeof value === 'string') {
    const num = Number(value)
    return !Number.isNaN(num) && Number.isFinite(num) && value.trim() !== ''
  }
  return false
}
