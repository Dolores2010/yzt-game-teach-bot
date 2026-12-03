/** 徽章 */
interface Badge {
  id: string
  name: string
  description: string
  icon: string
  unlocked: boolean
  unlockedAt?: string
  category: 'level' | 'challenge' | 'streak' | 'special'
}

/** 排行榜条目 */
interface RankingItem {
  rank: number
  userId: string
  realName: string
  avatar?: string
  score: number
  levelCompleted: number
}

/** 排行榜 */
interface Ranking {
  type: 'basic' | 'challenge'
  items: RankingItem[]
}

/** 成就 */
interface Achievement {
  id: string
  title: string
  description: string
  progress: number
  target: number
  completed: boolean
}
