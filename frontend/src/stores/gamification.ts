import { defineStore } from 'pinia'
import request from '@/utils/request'

interface GamificationState {
  badges: Badge[]
  rankings: Ranking | null
}

export const useGamificationStore = defineStore('gamification', {
  state: (): GamificationState => ({
    badges: [],
    rankings: null,
  }),

  actions: {
    async fetchBadges() {
      const { data } = await request.get<ApiResponse<Badge[]>>('/gamification/badges')
      this.badges = data.data
    },

    async fetchRankings(type: 'basic' | 'challenge') {
      const { data } = await request.get<ApiResponse<Ranking>>('/gamification/rankings', {
        params: { type },
      })
      this.rankings = data.data
    },
  },
})
