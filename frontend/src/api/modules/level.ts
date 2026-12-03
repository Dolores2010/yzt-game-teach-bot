import request from '@/utils/request'
import type { ApiResponse } from '@/api/types'

/** 获取关卡列表 */
export function getLevelList() {
  return request.get<ApiResponse<Level[]>>('/levels')
}

/** 获取小节及其隐藏位置解锁状态 */
export function getSectionList() {
  return request.get<ApiResponse<Section[]>>('/levels/sections')
}

/** 获取关卡详情 */
export function getLevelDetail(id: string) {
  return request.get<ApiResponse<Level>>(`/levels/${id}`)
}

/** 获取关卡进度 */
export function getLevelProgress(id: string) {
  return request.get<ApiResponse<LevelProgress>>(`/levels/${id}/progress`)
}

/** 提交通关（一关一题） */
export function submitLevel(payload: LevelSubmitPayload) {
  return request.post<ApiResponse<LevelSubmitResult>>('/levels/submit', payload)
}

/** 获取挑战列表 */
export function getChallengeList() {
  return request.get<ApiResponse<Challenge[]>>('/challenges')
}

/** 获取挑战详情 */
export function getChallengeDetail(id: string) {
  return request.get<ApiResponse<Challenge>>(`/challenges/${id}`)
}

/** 提交挑战（一关一题） */
export function submitChallenge(payload: LevelSubmitPayload) {
  return request.post<ApiResponse<LevelSubmitResult>>('/challenges/submit', payload)
}
