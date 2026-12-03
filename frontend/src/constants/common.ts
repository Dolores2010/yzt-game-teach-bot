export const DEFAULT_PAGE_SIZE = 20
export const MAX_UPLOAD_SIZE = 50 * 1024 * 1024 // 50MB
/**
 * 大文件上传与长耗时任务的超时（30 分钟）。
 *
 * request.ts 的全局超时是 15 秒，够用于普通 CRUD，但上传和查重会直接超。
 * 学生作业压缩包实测单个最大 313MB，查重的 Dolos 比对上限是后端的
 * DOLOS_TIMEOUT（默认 300 秒），两者都远超 15 秒。
 */
export const LONG_REQUEST_TIMEOUT = 30 * 60 * 1000
/**
 * 大模型问答的超时（120 秒）。
 *
 * 后端 LLM_TIMEOUT 默认 120 秒，而全局 15 秒会在检索 + 生成完成前就中断，
 * 学生端看到的是「网络错误」。这里与后端保持同一量级。
 */
export const LLM_REQUEST_TIMEOUT = 120 * 1000
export const TOKEN_KEY = 'yzt_token'
export const USER_KEY = 'yzt_user'
/** 当前选中学期，请求头 X-Term-Id 的来源 */
export const TERM_KEY = 'yzt_term'
