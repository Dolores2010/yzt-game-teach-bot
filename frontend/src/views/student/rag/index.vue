<template>
  <div class="assistant-page">
    <div class="assistant">
      <!-- Hero Header -->
      <div class="assistant__header">
        <div class="assistant__header-bg">
          <div class="assistant__orb assistant__orb--1" />
          <div class="assistant__orb assistant__orb--2" />
        </div>
        <div class="assistant__header-content">
          <div class="assistant__avatar">
            <div class="assistant__avatar-ring" />
            <div class="assistant__avatar-core">
              <el-icon :size="26"><MagicStick /></el-icon>
            </div>
            <span class="assistant__avatar-status" />
          </div>
          <div class="assistant__header-text">
            <div class="assistant__header-tag">
              <span class="assistant__live-dot" />
              AI 在线
            </div>
            <h1 class="assistant__title">课堂小助手</h1>
            <p class="assistant__subtitle">基于课程知识库的智能问答 · 基础问题自动拦截</p>
          </div>
        </div>
      </div>

      <!-- Body -->
      <div class="assistant__body">
        <!-- Chat Area -->
        <div class="assistant__chat" ref="chatRef">
          <div v-if="chatLoading" class="assistant__chat-loading">
            <el-skeleton :rows="4" animated />
          </div>

          <!-- Empty state -->
          <div v-else-if="chatHistory.length === 0" class="assistant__welcome">
            <div class="assistant__welcome-icon">
              <el-icon :size="40"><ChatDotRound /></el-icon>
            </div>
            <h2 class="assistant__welcome-title">你好，我是课堂小助手 👋</h2>
            <p class="assistant__welcome-desc">
              有任何课程相关的问题都可以问我，我会从课程知识库中为你寻找答案。
            </p>
            <div class="assistant__suggestions">
              <button
                v-for="s in suggestions"
                :key="s"
                class="assistant__suggestion"
                @click="useSuggestion(s)"
              >
                <el-icon><ChatLineRound /></el-icon>
                {{ s }}
              </button>
            </div>
          </div>

          <!-- Messages -->
          <div v-else class="assistant__messages">
            <template v-for="record in chatHistory" :key="record.id">
              <!-- User Message -->
              <div class="msg msg--user">
                <div class="msg__avatar msg__avatar--user">
                  <el-icon><User /></el-icon>
                </div>
                <div class="msg__content">
                  <div class="msg__bubble msg__bubble--user">
                    <p>{{ record.question }}</p>
                  </div>
                  <span class="msg__time">{{ formatTime(record.createdAt) }}</span>
                </div>
              </div>

              <!-- AI Message -->
              <div class="msg msg--ai">
                <div class="msg__avatar msg__avatar--ai">
                  <el-icon><MagicStick /></el-icon>
                </div>
                <div class="msg__content">
                  <div class="msg__name">课堂小助手</div>
                  <div class="msg__bubble msg__bubble--ai">
                    <template v-if="record.answer">
                      <div class="msg__answer" v-html="renderAnswer(record.answer)" />
                      <div v-if="record.notice" class="msg__notice">
                        <el-icon><WarningFilled /></el-icon>
                        <span>{{ record.notice }}</span>
                      </div>
                      <div v-if="record.sources.length" class="msg__sources">
                        <div class="msg__sources-title">
                          <el-icon><Link /></el-icon>
                          <span>参考资料</span>
                        </div>
                        <div
                          v-for="(s, i) in record.sources"
                          :key="`${s.doc}-${i}`"
                          class="msg__source-item"
                        >
                          {{ s.doc
                          }}<template v-if="s.page != null"> · 第 {{ s.page }} 页</template>
                        </div>
                      </div>
                    </template>
                    <template v-else-if="record.status === 'streaming'">
                      <div class="msg__typing"><span /><span /><span /></div>
                      <div v-if="record.statusText" class="msg__status">
                        {{ record.statusText }}
                      </div>
                    </template>
                    <template v-else>
                      <p class="msg__pending">等待回答中...</p>
                    </template>
                  </div>
                  <span class="msg__time">{{ formatTime(record.createdAt) }}</span>
                </div>
              </div>
            </template>
          </div>
        </div>

        <!-- Input Area -->
        <div class="assistant__input">
          <div class="assistant__input-box">
            <el-input
              v-model="question"
              type="textarea"
              :rows="1"
              :autosize="{ minRows: 1, maxRows: 5 }"
              placeholder="输入你的问题，Ctrl + Enter 发送..."
              resize="none"
              :disabled="aiLoading"
              @keydown.enter.ctrl="handleSend"
            />
            <button
              class="assistant__send"
              :disabled="!question.trim() || aiLoading"
              :class="{ 'assistant__send--active': question.trim() && !aiLoading }"
              @click="handleSend"
            >
              <el-icon v-if="!aiLoading" :size="18"><Promotion /></el-icon>
              <el-icon v-else :size="18" class="is-loading"><Loading /></el-icon>
            </button>
          </div>
          <p class="assistant__input-hint">
            课堂小助手基于课程知识库回答，复杂问题将转交教师。请勿提交与课程无关的内容。
          </p>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { nextTick, reactive, ref } from 'vue'
import {
  MagicStick,
  ChatDotRound,
  ChatLineRound,
  User,
  Link,
  Promotion,
  Loading,
  WarningFilled,
} from '@element-plus/icons-vue'
import { askQaStream, type RagSource } from '@/api/modules/rag'
import { useAuthStore } from '@/stores/auth'
import { formatDate } from '@/utils/format'

/** Chat message with streamed answers and source references. */
interface ChatMessage {
  id: string
  question: string
  answer: string
  status: 'streaming' | 'auto_answered' | 'error'
  createdAt: string
  sources: RagSource[]
  /** 后端忠实度校验提示（回答与课程资料吻合度过低时下发） */
  notice?: string
  /** 检索阶段进度提示（如「正在理解问题…」），首个 token 到达即清除 */
  statusText?: string
}

const authStore = useAuthStore()
const chatRef = ref<HTMLDivElement>()
const question = ref('')
const aiLoading = ref(false)
const chatLoading = ref(false)
const chatHistory = ref<ChatMessage[]>([])

const suggestions = [
  '什么是 ReAct 推理模式？',
  '如何选择合适的向量数据库？',
  'Prompt Engineering 有哪些技巧？',
]

function formatTime(date: string): string {
  return formatDate(date, 'MM-DD HH:mm')
}

/** 简单渲染：数字编号列表转为带样式块，其余按段落；行内 [来源N] 转为小灰字角标 */
function renderAnswer(answer: string): string {
  const escape = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

  // 富化已转义的文本：[来源N] 变角标，让润色后的叙述不被方括号打断；
  // **加粗** 是兜底——SYSTEM_PROMPT 已禁用 Markdown，但模型偶尔仍会带出来，
  // 与其原样显示 ** 不如转成 <strong>
  const decorate = (escaped: string) =>
    escaped
      // 实测模型会把引用合并写成 [来源1,来源3] / [来源1、3]，统一拆成多个角标，
      // 否则这类写法匹配不上会连方括号一起裸露在正文里
      .replace(/\[\s*来源[\s\d,，、和来源]*\d\s*\]/g, (mark) =>
        (mark.match(/\d+/g) ?? []).map((n) => `<span class="answer-cite">${n}</span>`).join(''),
      )
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')

  // 按行拆分，识别 "1）" / "1." 开头的列表项
  const lines = answer.split('\n')
  const html = lines
    .map((line) => {
      const trimmed = line.trim()
      const listMatch = trimmed.match(/^(\d+)[）).]\s*(.*)$/)
      if (listMatch) {
        const idx = escape(listMatch[1])
        const text = decorate(escape(listMatch[2]))
        return `<div class="answer-item"><span class="answer-item__num">${idx}</span><span class="answer-item__text">${text}</span></div>`
      }
      if (trimmed) {
        return `<p>${decorate(escape(trimmed))}</p>`
      }
      return ''
    })
    .join('')
  return html
}

function scrollToBottom() {
  nextTick(() => {
    if (chatRef.value) {
      chatRef.value.scrollTop = chatRef.value.scrollHeight
    }
  })
}

function useSuggestion(text: string) {
  question.value = text
}

async function handleSend() {
  const q = question.value.trim()
  if (!q || aiLoading.value) return

  question.value = ''
  aiLoading.value = true

  // 立即插入一条消息，answer 随流式 token 累加渲染（打字机效果）
  const msg = reactive<ChatMessage>({
    id: `msg-${Date.now()}`,
    question: q,
    answer: '',
    status: 'streaming',
    createdAt: new Date().toISOString(),
    sources: [],
  })
  chatHistory.value.push(msg)
  scrollToBottom()

  const userId = authStore.user?.id || 'anonymous'

  try {
    await askQaStream(q, userId, {
      onStatus: (content) => {
        msg.statusText = content
      },
      onSources: (sources) => {
        msg.sources = sources
      },
      onToken: (token) => {
        msg.statusText = ''
        msg.answer += token
        scrollToBottom()
      },
      onNotice: (content) => {
        msg.notice = content
        scrollToBottom()
      },
      onError: (m) => {
        msg.answer = `抱歉，出错了：${m}`
        msg.status = 'error'
      },
    })
    if (msg.status !== 'error') msg.status = 'auto_answered'
  } catch {
    msg.answer = '抱歉，请求失败，请稍后重试。'
    msg.status = 'error'
  } finally {
    aiLoading.value = false
    scrollToBottom()
  }
}
</script>

<style scoped lang="scss">
.assistant-page {
  height: calc(100vh - 60px);
  padding: $spacing-lg;
  display: flex;
}

.assistant {
  display: flex;
  flex-direction: column;
  flex: 1;
  max-width: 960px;
  margin: 0 auto;
  min-height: 0;

  // ── Hero Header ──
  &__header {
    position: relative;
    border-radius: $radius-lg $radius-lg 0 0;
    overflow: hidden;
    padding: $spacing-lg $spacing-xl;
    background: linear-gradient(135deg, #1e3a5f 0%, #2c5282 50%, #4a6fa5 100%);
    box-shadow: 0 6px 20px rgba(44, 82, 130, 0.25);
    flex-shrink: 0;
  }

  &__header-bg {
    position: absolute;
    inset: 0;
    overflow: hidden;
  }

  &__orb {
    position: absolute;
    border-radius: 50%;
    filter: blur(36px);
    opacity: 0.45;

    &--1 {
      width: 160px;
      height: 160px;
      background: rgba(64, 158, 255, 0.6);
      top: -50px;
      right: 8%;
      animation: orb-float 8s ease-in-out infinite;
    }

    &--2 {
      width: 130px;
      height: 130px;
      background: rgba(124, 58, 237, 0.5);
      bottom: -45px;
      left: 10%;
      animation: orb-float 10s ease-in-out infinite reverse;
    }
  }

  &__header-content {
    position: relative;
    z-index: 1;
    display: flex;
    align-items: center;
    gap: $spacing-lg;
  }

  &__avatar {
    position: relative;
    width: 60px;
    height: 60px;
    flex-shrink: 0;
  }

  &__avatar-ring {
    position: absolute;
    inset: 0;
    border-radius: 50%;
    background: conic-gradient(from 0deg, #409eff, #7c3aed, #409eff);
    animation: spin 4s linear infinite;
  }

  &__avatar-core {
    @include flex-center;

    position: absolute;
    inset: 3px;
    border-radius: 50%;
    background: linear-gradient(135deg, #2c5282, #1e3a5f);
    color: #fff;
    box-shadow: inset 0 2px 8px rgba(0, 0, 0, 0.3);
  }

  &__avatar-status {
    position: absolute;
    bottom: 2px;
    right: 2px;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: $color-success;
    border: 2px solid #2c5282;
    box-shadow: 0 0 0 0 rgba($color-success, 0.5);
    animation: status-pulse 2s infinite;
  }

  &__header-tag {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    padding: 2px 10px;
    background: rgba($color-success, 0.18);
    border: 1px solid rgba($color-success, 0.4);
    border-radius: 12px;
    color: #95d475;
    font-size: 11px;
    font-weight: 600;
    margin-bottom: $spacing-xs;
  }

  &__live-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: $color-success;
    animation: blink 1.5s infinite;
  }

  &__title {
    font-size: 22px;
    font-weight: 800;
    color: #fff;
    margin: 0 0 2px;
    letter-spacing: 0.5px;
  }

  &__subtitle {
    font-size: 12px;
    color: rgba(255, 255, 255, 0.75);
    margin: 0;
  }

  // ── Body ──
  &__body {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-height: 0;
    background: $color-bg-card;
    border: 1px solid $color-border;
    border-top: none;
    border-radius: 0 0 $radius-lg $radius-lg;
    overflow: hidden;
  }

  &__chat {
    flex: 1;
    overflow-y: auto;
    padding: $spacing-lg;

    &::-webkit-scrollbar {
      width: 6px;
    }

    &::-webkit-scrollbar-thumb {
      background-color: $color-text-placeholder;
      border-radius: 3px;
    }

    &::-webkit-scrollbar-track {
      background-color: transparent;
    }
  }

  &__chat-loading {
    padding: $spacing-xl $spacing-md;
  }

  // ── Welcome ──
  &__welcome {
    @include flex-center;

    flex-direction: column;
    height: 100%;
    text-align: center;
    gap: $spacing-sm;
    padding: $spacing-xl;
  }

  &__welcome-icon {
    @include flex-center;

    width: 72px;
    height: 72px;
    border-radius: 50%;
    background: linear-gradient(135deg, rgba($color-primary, 0.12), rgba($color-challenge, 0.08));
    color: $color-primary;
    margin-bottom: $spacing-sm;
  }

  &__welcome-title {
    font-size: 20px;
    font-weight: 700;
    color: $color-text-primary;
    margin: 0;
  }

  &__welcome-desc {
    font-size: 13px;
    color: $color-text-secondary;
    margin: 0 0 $spacing-lg;
    max-width: 420px;
    line-height: 1.6;
  }

  &__suggestions {
    display: flex;
    flex-direction: column;
    gap: $spacing-sm;
    width: 100%;
    max-width: 360px;
  }

  &__suggestion {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    padding: $spacing-sm $spacing-md;
    background: $color-bg-card;
    border: 1px solid $color-border;
    border-radius: $radius-md;
    font-size: 13px;
    color: $color-text-primary;
    cursor: pointer;
    transition: all 0.2s;
    text-align: left;

    .el-icon {
      color: $color-primary;
    }

    &:hover {
      border-color: $color-primary;
      background: rgba($color-primary, 0.04);
      transform: translateX(2px);
    }
  }

  // ── Messages ──
  &__messages {
    display: flex;
    flex-direction: column;
    gap: $spacing-lg;
  }

  // ── Input ──
  &__input {
    padding: $spacing-md $spacing-lg $spacing-md;
    border-top: 1px solid $color-divider;
    background: $color-bg-card;
    flex-shrink: 0;
  }

  &__input-box {
    display: flex;
    align-items: flex-end;
    gap: $spacing-sm;
    padding: $spacing-xs $spacing-xs $spacing-xs $spacing-md;
    background: $color-bg-page;
    border: 1px solid $color-border;
    border-radius: $radius-lg;
    transition:
      border-color 0.2s,
      box-shadow 0.2s;

    &:focus-within {
      border-color: $color-primary;
      box-shadow: 0 0 0 3px rgba($color-primary, 0.1);
    }

    :deep(.el-textarea__inner) {
      background: transparent;
      border: none;
      box-shadow: none;
      padding: $spacing-xs 0;
      font-size: 14px;
      line-height: 1.6;
    }
  }

  &__send {
    @include flex-center;

    width: 38px;
    height: 38px;
    border-radius: 50%;
    border: none;
    background: $color-border;
    color: #fff;
    cursor: pointer;
    flex-shrink: 0;
    transition: all 0.2s;

    &--active {
      background: linear-gradient(
        135deg,
        $color-primary,
        color.adjust($color-primary, $lightness: -10%)
      );
      box-shadow: 0 2px 8px rgba($color-primary, 0.35);

      &:hover {
        transform: scale(1.06);
      }
    }

    &:disabled {
      cursor: not-allowed;
      opacity: 0.6;
    }

    .is-loading {
      animation: spin 1s linear infinite;
    }
  }

  &__input-hint {
    font-size: 11px;
    color: $color-text-placeholder;
    margin: $spacing-xs $spacing-sm 0;
    line-height: 1.5;
  }
}

// ── Message ──
.msg {
  display: flex;
  gap: $spacing-sm;
  max-width: 100%;

  &__avatar {
    @include flex-center;

    width: 34px;
    height: 34px;
    border-radius: 50%;
    flex-shrink: 0;
    font-size: 16px;

    &--user {
      background: rgba($color-text-secondary, 0.12);
      color: $color-text-secondary;
    }

    &--ai {
      background: linear-gradient(135deg, $color-primary, $color-challenge);
      color: #fff;
      box-shadow: 0 2px 8px rgba($color-primary, 0.25);
    }
  }

  &__content {
    display: flex;
    flex-direction: column;
    min-width: 0;
    max-width: calc(100% - 46px);
  }

  &--user &__content {
    align-items: flex-end;
  }

  &__name {
    font-size: 12px;
    font-weight: 600;
    color: $color-text-secondary;
    margin-bottom: 4px;
  }

  &__bubble {
    padding: $spacing-sm $spacing-md;
    border-radius: $radius-md;
    font-size: 14px;
    line-height: 1.65;
    word-break: break-word;

    p {
      margin: 0;
    }

    & + p {
      margin-top: $spacing-xs;
    }

    &--user {
      background: linear-gradient(
        135deg,
        $color-primary,
        color.adjust($color-primary, $lightness: -8%)
      );
      color: #fff;
      border-bottom-right-radius: $radius-xs;
      box-shadow: 0 2px 8px rgba($color-primary, 0.2);
    }

    &--ai {
      background: $color-bg-page;
      color: $color-text-primary;
      border-bottom-left-radius: $radius-xs;
      border: 1px solid $color-divider;
    }
  }

  &__time {
    font-size: 11px;
    color: $color-text-placeholder;
    margin-top: 4px;
    padding: 0 $spacing-xs;
  }

  // ── Answer rendering (numbered list) ──
  &__answer {
    :deep(.answer-item) {
      display: flex;
      gap: $spacing-sm;
      margin: $spacing-xs 0;
      align-items: flex-start;
    }

    :deep(.answer-item__num) {
      @include flex-center;

      width: 20px;
      height: 20px;
      border-radius: 50%;
      background: rgba($color-primary, 0.12);
      color: $color-primary;
      font-size: 11px;
      font-weight: 700;
      flex-shrink: 0;
    }

    :deep(.answer-item__text) {
      flex: 1;
    }

    // 行内引用角标：润色后的叙述里不再出现刺眼的 [来源1]，只留一个小灰字标号
    :deep(.answer-cite) {
      display: inline-block;
      min-width: 14px;
      margin: 0 2px;
      padding: 0 3px;
      border: 1px solid $color-divider;
      border-radius: $radius-sm;
      background: $color-bg-page;
      color: $color-text-secondary;
      font-size: 10px;
      line-height: 14px;
      text-align: center;
      vertical-align: 2px;
    }
  }

  // ── 忠实度告警（回答与课程资料吻合度过低）──
  &__notice {
    display: flex;
    align-items: flex-start;
    gap: 4px;
    margin-top: $spacing-sm;
    padding-top: $spacing-xs;
    border-top: 1px dashed $color-divider;
    font-size: 11px;
    line-height: 1.7;
    color: $color-warning;

    .el-icon {
      font-size: 12px;
      flex-shrink: 0;
      margin-top: 3px;
    }
  }

  // ── 检索阶段进度提示（意图拆解 + 混合检索耗时约 1~3 秒，避免页面空等）──
  &__status {
    margin-top: $spacing-xs;
    font-size: 11px;
    line-height: 1.7;
    color: $color-text-secondary;
  }

  &__source {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    margin-top: $spacing-sm;
    padding-top: $spacing-xs;
    border-top: 1px dashed $color-divider;
    font-size: 11px;
    color: $color-text-secondary;

    .el-icon {
      font-size: 12px;
    }
  }

  // ── Sources (RAG 参考资料) ──
  &__sources {
    margin-top: $spacing-sm;
    padding-top: $spacing-xs;
    border-top: 1px dashed $color-divider;
  }

  &__sources-title {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-size: 11px;
    font-weight: 600;
    color: $color-text-secondary;
    margin-bottom: 4px;

    .el-icon {
      font-size: 12px;
      color: $color-primary;
    }
  }

  &__source-item {
    font-size: 11px;
    color: $color-text-secondary;
    line-height: 1.7;
    padding-left: 16px;
    word-break: break-all;
  }

  // ── Forwarded ──
  &__forwarded {
    display: flex;
    flex-direction: column;
    gap: $spacing-xs;
  }

  &__forwarded-head {
    display: inline-flex;
    align-items: center;
    gap: $spacing-xs;
    font-size: 13px;
    font-weight: 600;
    color: $color-warning;
  }

  &__forwarded-text {
    font-size: 13px;
    color: $color-text-secondary;
    margin: 0;
    line-height: 1.6;
  }

  &__pending {
    color: $color-text-placeholder;
    font-style: italic;
    margin: 0;
  }

  // ── Typing ──
  &__typing {
    display: flex;
    gap: 5px;
    padding: 4px 0;

    span {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: $color-primary;
      animation: typing 1.3s infinite;

      &:nth-child(2) {
        animation-delay: 0.18s;
      }

      &:nth-child(3) {
        animation-delay: 0.36s;
      }
    }
  }
}

@keyframes typing {
  0%,
  60%,
  100% {
    opacity: 0.3;
    transform: translateY(0);
  }
  30% {
    opacity: 1;
    transform: translateY(-4px);
  }
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@keyframes status-pulse {
  0% {
    box-shadow: 0 0 0 0 rgba($color-success, 0.5);
  }
  70% {
    box-shadow: 0 0 0 8px rgba($color-success, 0);
  }
  100% {
    box-shadow: 0 0 0 0 rgba($color-success, 0);
  }
}

@keyframes blink {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.3;
  }
}

@keyframes orb-float {
  0%,
  100% {
    transform: translate(0, 0);
  }
  50% {
    transform: translate(18px, -12px);
  }
}

@media (max-width: 768px) {
  .assistant {
    &__header {
      padding: $spacing-md $spacing-lg;
    }

    &__title {
      font-size: 18px;
    }

    &__avatar {
      width: 48px;
      height: 48px;
    }
  }

  .msg__content {
    max-width: calc(100% - 42px);
  }
}
</style>
