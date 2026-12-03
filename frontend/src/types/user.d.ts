/** 用户角色 */
type Role = 'student' | 'teacher' | 'leader'

/** 用户基础信息 */
interface User {
  id: string
  username: string
  realName: string
  role: Role
  avatar?: string
  classId?: string
  className?: string
}

/** 登录参数 */
interface LoginPayload {
  username: string
  password: string
}

/** 登录响应 */
interface LoginResult {
  token: string
  user: User
}
