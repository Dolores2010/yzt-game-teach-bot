/**
 * 格式化日期
 * 支持格式占位符：YYYY、MM、DD、HH、mm、ss
 */
export function formatDate(date: Date | string | number, format = 'YYYY-MM-DD HH:mm:ss'): string {
  const d = date instanceof Date ? date : new Date(date)

  if (Number.isNaN(d.getTime())) {
    return '-'
  }

  const pad = (n: number) => String(n).padStart(2, '0')

  const tokens: Record<string, string> = {
    YYYY: String(d.getFullYear()),
    MM: pad(d.getMonth() + 1),
    DD: pad(d.getDate()),
    HH: pad(d.getHours()),
    mm: pad(d.getMinutes()),
    ss: pad(d.getSeconds()),
  }

  let result = format
  for (const [token, value] of Object.entries(tokens)) {
    result = result.replace(token, value)
  }
  return result
}

/**
 * 格式化文件大小
 * bytes → KB / MB / GB
 */
export function formatFileSize(bytes: number): string {
  if (bytes < 0) {
    return '0 B'
  }

  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let index = 0
  let size = bytes

  while (size >= 1024 && index < units.length - 1) {
    size /= 1024
    index++
  }

  return `${size.toFixed(index === 0 ? 0 : 2)} ${units[index]}`
}

/**
 * 格式化百分比
 * 0.85 → "85%"
 */
export function formatPercent(value: number, decimals = 0): string {
  if (typeof value !== 'number' || Number.isNaN(value)) {
    return '-'
  }
  return `${(value * 100).toFixed(decimals)}%`
}

/**
 * 格式化分数
 * formatScore(85, 100) → "85/100"
 */
export function formatScore(score: number, maxScore: number): string {
  if (typeof score !== 'number' || typeof maxScore !== 'number') {
    return '-'
  }
  return `${score}/${maxScore}`
}
