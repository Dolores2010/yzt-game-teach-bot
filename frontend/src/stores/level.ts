import { defineStore } from 'pinia'
import {
  getLevelList,
  getLevelDetail,
  getLevelProgress,
  getSectionList,
  submitLevel as submitLevelApi,
} from '@/api/modules/level'

interface LevelState {
  levelList: Level[]
  /** 小节及其隐藏位置解锁状态 */
  sectionList: Section[]
  currentLevel: Level | null
  levelProgress: LevelProgress | null
  levelProgressMap: Record<string, LevelProgress>
}

export const useLevelStore = defineStore('level', {
  state: (): LevelState => ({
    levelList: [],
    sectionList: [],
    currentLevel: null,
    levelProgress: null,
    levelProgressMap: {},
  }),

  getters: {
    /** 需要提示「新解锁」的小节：隐藏位置已解锁但还有题没做完 */
    newUnlockedSections: (state): Section[] => state.sectionList.filter((sec) => sec.newUnlocked),
  },

  actions: {
    async fetchLevels() {
      const { data } = await getLevelList()
      this.levelList = data.data
      // 获取所有关卡的进度
      for (const level of this.levelList) {
        try {
          const { data: progressData } = await getLevelProgress(level.id)
          this.levelProgressMap[level.id] = progressData.data
        } catch {
          // 部分关卡进度获取失败不阻塞
        }
      }
    },

    /** 拉取小节解锁状态（失败不阻塞关卡主流程） */
    async fetchSections() {
      try {
        const { data } = await getSectionList()
        this.sectionList = data.data
      } catch {
        this.sectionList = []
      }
    },

    async fetchLevelDetail(id: string) {
      const { data } = await getLevelDetail(id)
      this.currentLevel = data.data
    },

    async fetchLevelProgress(id: string) {
      const { data } = await getLevelProgress(id)
      this.levelProgress = data.data
      this.levelProgressMap[id] = data.data
    },

    async submitLevel(payload: LevelSubmitPayload) {
      const { data } = await submitLevelApi(payload)
      return data.data
    },
  },
})
