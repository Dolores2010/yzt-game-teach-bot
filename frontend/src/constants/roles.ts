export const Role = {
  Student: 'student',
  Teacher: 'teacher',
  Leader: 'leader',
} as const

export const RoleLabels: Record<string, string> = {
  student: '学生',
  teacher: '教师',
  leader: '课程组长',
}
