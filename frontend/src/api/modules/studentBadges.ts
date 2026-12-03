import request from '@/utils/request'
import type { ApiResponse } from '@/api/types'

export function getStudentBadges(studentId: string) {
  return request.get<ApiResponse<Badge[]>>(`/gamification/students/${studentId}/badges`)
}

export function grantStudentBadge(studentId: string, badgeId: string) {
  return request.post<ApiResponse<null>>(`/gamification/students/${studentId}/badges/${badgeId}`)
}

export function revokeStudentBadge(studentId: string, badgeId: string) {
  return request.delete<ApiResponse<null>>(`/gamification/students/${studentId}/badges/${badgeId}`)
}
