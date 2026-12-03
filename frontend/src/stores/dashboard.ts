import { defineStore } from 'pinia'
import { getDashboardOverview, getRiskStudents, getSubmitStats } from '@/api/modules/dashboard'

interface DashboardState {
  overview: DashboardOverview | null
  classProgress: ClassProgress[]
  riskStudents: StudentRisk[]
  submitStats: SubmitStat[]
}

export const useDashboardStore = defineStore('dashboard', {
  state: (): DashboardState => ({
    overview: null,
    classProgress: [],
    riskStudents: [],
    submitStats: [],
  }),

  actions: {
    async fetchOverview(classId?: string) {
      const { data } = await getDashboardOverview(classId)
      this.overview = data.data
      this.classProgress = data.data.classProgress
      this.riskStudents = data.data.riskStudents
      this.submitStats = data.data.submitStats
    },

    async fetchRiskStudents(classId?: string) {
      const { data } = await getRiskStudents(classId)
      this.riskStudents = data.data
    },

    async fetchSubmitStats(classId?: string) {
      const { data } = await getSubmitStats(classId)
      this.submitStats = data.data
    },
  },
})
