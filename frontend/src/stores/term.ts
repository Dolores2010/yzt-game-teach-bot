import { defineStore } from 'pinia'
import {
  getTermList as getTermListApi,
  getCurrentTerm as getCurrentTermApi,
  switchCurrentTerm as switchCurrentTermApi,
} from '@/api/modules/term'
import { getTermId, setTermId, removeTermId } from '@/utils/storage'

interface TermState {
  /** 可见学期列表（学生仅含自己有选课记录的学期） */
  terms: Term[]
  /** 当前选中学期 ID（请求头 X-Term-Id 的值） */
  selectedTermId: string
  /** 系统当前学期 ID（唯一可写学期） */
  currentTermId: string
  loading: boolean
}

export const useTermStore = defineStore('term', {
  state: (): TermState => ({
    terms: [],
    selectedTermId: getTermId() ?? '',
    currentTermId: '',
    loading: false,
  }),

  getters: {
    /** 当前选中的学期实体 */
    selectedTerm: (state): Term | null =>
      state.terms.find((t) => t.termId === state.selectedTermId) ?? null,

    /** 选中学期是否可写：仅系统当前学期允许写操作，历史学期只读 */
    writable: (state): boolean =>
      !!state.selectedTermId && state.selectedTermId === state.currentTermId,

    /** 选中学期的展示名，用于页面标题与只读提示 */
    selectedTermName(state): string {
      return state.terms.find((t) => t.termId === state.selectedTermId)?.name ?? ''
    },
  },

  actions: {
    /**
     * 拉取学期列表与系统当前学期。
     * 选中学期无效（未选 / 已被删除 / 学生无权访问）时回落到当前学期。
     */
    async loadTerms() {
      this.loading = true
      try {
        const [listRes, currentRes] = await Promise.all([getTermListApi(), getCurrentTermApi()])
        this.terms = listRes.data.data ?? []
        this.currentTermId = currentRes.data.data?.termId ?? ''

        const valid = this.terms.some((t) => t.termId === this.selectedTermId)
        if (!valid) {
          const currentVisible = this.terms.some((t) => t.termId === this.currentTermId)
          this.selectTerm((currentVisible ? this.currentTermId : this.terms[0]?.termId) || '')
        }
      } finally {
        this.loading = false
      }
    },

    /** 切换本地查看的学期（不改变系统当前学期，仅影响本端数据视角） */
    selectTerm(termId: string) {
      this.selectedTermId = termId
      if (termId) {
        setTermId(termId)
      } else {
        removeTermId()
      }
    },

    /**
     * 切换系统全局当前学期（教师 / 组长）。
     * 原学期自动归档为只读，切换后本端视角同步到新学期。
     */
    async switchCurrent(termId: string) {
      const { data } = await switchCurrentTermApi(termId)
      this.currentTermId = data.data.termId
      this.selectTerm(data.data.termId)
      await this.loadTerms()
    },

    /** 退出登录时清理，下次登录回落到后端当前学期 */
    reset() {
      this.terms = []
      this.selectedTermId = ''
      this.currentTermId = ''
      removeTermId()
    },
  },
})
