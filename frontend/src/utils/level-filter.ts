/**
 * 关卡配置列表的本地筛选（纯函数，无 Vue 依赖，便于单测与复用）。
 *
 * 列表数据已一次性载入（page_size=1000），故筛选在前端完成，不额外请求后端。
 * 说明：`LevelConfig` 来自 `src/types/course.d.ts` 的环境全局声明，无需 import。
 */

/** 筛选条件 */
export interface LevelFilter {
  /** 关键词：匹配关卡名称 / 知识点 / 题干 */
  keyword?: string
  /** 关卡类型：all 全部 / basic 普通 / challenge 隐藏 */
  levelType?: 'all' | 'basic' | 'challenge'
  /** 小节：all 全部 / __none__ 未归属 / 具体小节名 */
  section?: string
  /** 启停状态 */
  enabled?: 'all' | 'enabled' | 'disabled'
}

/** 小节筛选里代表「未归属任何小节」的取值 */
export const NO_SECTION = '__none__'

/** 是否设置了任何有效筛选条件 */
export function hasActiveFilter(f: LevelFilter): boolean {
  return (
    !!f.keyword?.trim() ||
    (f.levelType ?? 'all') !== 'all' ||
    (f.section ?? 'all') !== 'all' ||
    (f.enabled ?? 'all') !== 'all'
  )
}

/** 按条件过滤关卡列表 */
export function filterLevels(levels: LevelConfig[], f: LevelFilter): LevelConfig[] {
  const keyword = (f.keyword ?? '').trim().toLowerCase()
  const levelType = f.levelType ?? 'all'
  const section = f.section ?? 'all'
  const enabled = f.enabled ?? 'all'

  return levels.filter((lv) => {
    if (levelType !== 'all' && lv.type !== levelType) return false
    if (enabled === 'enabled' && !lv.enabled) return false
    if (enabled === 'disabled' && lv.enabled) return false

    const sectionName = lv.sectionTitle?.trim() ?? ''
    if (section === NO_SECTION) {
      if (sectionName) return false
    } else if (section !== 'all' && sectionName !== section) {
      return false
    }

    if (keyword) {
      const haystack = [lv.title, lv.category, lv.question?.title]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
      if (!haystack.includes(keyword)) return false
    }
    return true
  })
}

/**
 * 从关卡列表中收集出现过的小节名。
 *
 * `preferredOrder` 给出小节的权威顺序（来自 `GET /api/course/sections` 的 sortOrder）。
 * 不能按名称排序：中文按拼音排会得到「第二、第三…第一」这种反直觉顺序，
 * 「第十」还会排到「第九」前面。未在 preferredOrder 中的名字排在最后。
 */
export function collectSectionNames(
  levels: LevelConfig[],
  preferredOrder: string[] = [],
): string[] {
  const names = levels.map((lv) => lv.sectionTitle?.trim()).filter((n): n is string => !!n)
  const unique = Array.from(new Set(names))
  const rank = new Map(preferredOrder.map((name, index) => [name, index]))
  const fallback = Number.MAX_SAFE_INTEGER
  return unique.sort((a, b) => {
    const ra = rank.get(a) ?? fallback
    const rb = rank.get(b) ?? fallback
    if (ra !== rb) return ra - rb
    return a.localeCompare(b, 'zh-CN')
  })
}
