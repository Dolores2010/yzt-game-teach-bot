export const LevelStatus = {
  Locked: 'locked',
  Active: 'active',
  Completed: 'completed',
} as const

export const LevelType = {
  Basic: 'basic',
  Challenge: 'challenge',
} as const

export const LevelStatusLabels: Record<string, string> = {
  locked: '未解锁',
  active: '进行中',
  completed: '已完成',
}
