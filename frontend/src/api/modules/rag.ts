import request from '@/utils/request'
import type { ApiResponse, PageParams, PageResult } from '@/api/types'
import { getToken, getTermId } from '@/utils/storage'
import { LLM_REQUEST_TIMEOUT } from '@/constants/common'

/** RAG 参考资料来源（后端返回） */
export interface RagSource {
  doc: string
  page: number | null
}

/** 非流式问答响应（后端 /api/qa/ask） */
export interface QaAnswer {
  answer: string
  sources: RagSource[]
}

/** 流式问答事件回调 */
export interface QaStreamHandlers {
  /** 检索阶段进度提示（如「正在理解问题…」），首个 token 到达后即可清除 */
  onStatus?: (content: string) => void
  onSources?: (sources: RagSource[]) => void
  onToken?: (content: string) => void
  /** 后端忠实度校验提示（如回答与课程资料吻合度过低），流末尾下发 */
  onNotice?: (content: string) => void
  onError?: (msg: string) => void
  onDone?: () => void
}

/** 提问（非流式，真实后端 RAG）。POST /api/qa/ask */
export function askQa(question: string, userId: string) {
  return request.post<ApiResponse<QaAnswer>>(
    '/qa/ask',
    { question, user_id: userId },
    { timeout: LLM_REQUEST_TIMEOUT },
  )
}

/**
 * 提问（流式 SSE，真实后端 RAG）。POST /api/qa/ask/stream
 *
 * 后端为 POST + JSON body 的 SSE，浏览器原生 EventSource 仅支持 GET 且不能带 body，
 * 因此必须用 fetch + ReadableStream 手动解析 `data: {json}\n\n` 事件流。
 * 事件 type：status(content) / sources / token(content) / notice(content) / done / error(msg)。
 */
export async function askQaStream(
  question: string,
  userId: string,
  handlers: QaStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const token = getToken()
  const resp = await fetch(`${import.meta.env.VITE_API_BASE_URL}/qa/ask/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(getTermId() ? { 'X-Term-Id': getTermId()! } : {}),
    },
    body: JSON.stringify({ question, user_id: userId }),
    signal,
  })

  if (!resp.ok || !resp.body) {
    throw new Error(`流式请求失败：HTTP ${resp.status}`)
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    // 按 SSE 事件分隔符切分，保留最后一段不完整数据
    const chunks = buffer.split('\n\n')
    buffer = chunks.pop() ?? ''

    for (const chunk of chunks) {
      const dataLine = chunk.split('\n').find((line) => line.startsWith('data:'))
      if (!dataLine) continue

      let evt: {
        type: string
        content?: string
        sources?: RagSource[]
        msg?: string
        level?: string
      }
      try {
        evt = JSON.parse(dataLine.slice(5).trim())
      } catch {
        continue
      }

      if (evt.type === 'status') handlers.onStatus?.(evt.content ?? '')
      else if (evt.type === 'sources') handlers.onSources?.(evt.sources ?? [])
      else if (evt.type === 'token') handlers.onToken?.(evt.content ?? '')
      else if (evt.type === 'notice') handlers.onNotice?.(evt.content ?? '')
      else if (evt.type === 'error') handlers.onError?.(evt.msg ?? '流式问答失败')
      // 'done' 事件无需单独处理，流结束后统一回调 onDone
    }
  }
  handlers.onDone?.()
}

/** 问答请求参数 */
interface AskPayload {
  question: string
  levelId?: string
}

/** 问答记录 */
interface QuestionRecord {
  id: string
  question: string
  answer: string
  status: string
  createdAt: string
  levelId?: string
}

/** 问答响应 */
interface AskResult {
  id: string
  question: string
  answer: string
  status: string
  forwarded: boolean
}

/** 提问（契约兼容入口，真实后端走 /api/qa/ask） */
export function askQuestion(payload: AskPayload) {
  return request.post<ApiResponse<AskResult>>('/qa/ask', payload, {
    timeout: LLM_REQUEST_TIMEOUT,
  })
}

/** 获取问答历史 */
export function getQuestionHistory(params?: PageParams) {
  return request.get<ApiResponse<PageResult<QuestionRecord>>>('/qa/history', { params })
}

/** 获取转交问题列表（教师视图） */
export function getForwardedQuestions(params?: PageParams) {
  return request.get<ApiResponse<PageResult<QuestionRecord>>>('/qa/forwarded', { params })
}

/** 解答问题 */
export function resolveQuestion(questionId: string, answer: string) {
  return request.put<ApiResponse<null>>(`/qa/questions/${questionId}/resolve`, { answer })
}
