<script setup lang="ts">
/**
 * 站内通知铃（三端通用）。
 *
 * 展示巡检智能体产生的通知：教师收到学情预警、学生收到学习资料推荐。
 * 打开时拉取列表，平时每 60 秒拉一次未读数；点击通知标记已读并跳转
 * （教师 → 巡检详情，学生 → 对应关卡）。学期切换由父布局给组件换 key 重置。
 */
import { onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Bell } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { getPatrolNotices, markPatrolNoticeRead } from '@/api/modules/patrol'
import { formatDate } from '@/utils/format'

const router = useRouter()

const notices = ref<PatrolNotice[]>([])
const unreadCount = ref(0)
const fetching = ref(false)
const loaded = ref(false)

async function fetchNotices(unreadOnly = false, quiet = false) {
  if (fetching.value) return
  fetching.value = true
  try {
    const { data } = await getPatrolNotices({ unread: unreadOnly, page: 1, pageSize: 20 })
    notices.value = data.data.list
    unreadCount.value = data.data.unreadCount
    loaded.value = true
  } catch {
    if (!quiet) ElMessage.error('加载通知失败')
  } finally {
    fetching.value = false
  }
}

async function handleClick(notice: PatrolNotice) {
  if (!notice.read) {
    try {
      await markPatrolNoticeRead(notice.id)
      notice.read = true
      unreadCount.value = Math.max(0, unreadCount.value - 1)
    } catch {
      // 标记失败不影响跳转
    }
  }
  if (notice.category === 'alert') {
    router.push(`/teacher/patrol/${notice.runId}`)
    return
  }
  const levelId = notice.payload?.levelId
  if (typeof levelId === 'string' && levelId) {
    // 后端在 payload 里标明关卡类型：隐藏题走挑战路由，其余走基础关卡路由。
    // 老通知可能没有 levelType，按基础关卡处理（保持原行为）。
    if (notice.payload?.levelType === 'challenge') {
      router.push({ name: 'StudentChallengeDetail', params: { id: levelId } })
    } else {
      router.push({ name: 'StudentLevelDetail', params: { id: levelId } })
    }
    return
  } // 没有可跳转的关卡时回到关卡列表，避免点击后不跳转
  if (notice.category === 'material') {
    router.push({ name: 'StudentLevels' })
  }
}

// 每 60 秒刷新未读数；首次挂载立即拉一次
fetchNotices(false, true)
const timer = window.setInterval(() => fetchNotices(true, true), 60_000)
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <el-popover
    placement="bottom-end"
    :width="360"
    trigger="click"
    popper-class="notice-bell__popper"
    @show="fetchNotices()"
  >
    <template #reference>
      <span class="notice-bell" title="通知">
        <el-badge :value="unreadCount" :hidden="unreadCount === 0" :max="99">
          <el-icon :size="18"><Bell /></el-icon>
        </el-badge>
      </span>
    </template>

    <div v-loading="fetching && !loaded" class="notice-bell__panel">
      <div class="notice-bell__head">
        <span class="notice-bell__title">通知</span>
        <span class="notice-bell__count">{{ unreadCount }} 条未读</span>
      </div>

      <el-empty v-if="loaded && !notices.length" description="暂无通知" :image-size="56" />

      <el-scrollbar v-else max-height="360px">
        <ul class="notice-bell__list">
          <li
            v-for="notice in notices"
            :key="notice.id"
            class="notice-bell__item"
            :class="{ 'notice-bell__item--unread': !notice.read }"
            @click="handleClick(notice)"
          >
            <div class="notice-bell__item-head">
              <el-tag
                size="small"
                effect="plain"
                :type="notice.category === 'alert' ? 'warning' : 'primary'"
              >
                {{ notice.category === 'alert' ? '学情预警' : '资料推荐' }}
              </el-tag>
              <span class="notice-bell__time">
                {{ formatDate(notice.createdAt, 'MM-DD HH:mm') }}
              </span>
            </div>
            <p class="notice-bell__item-title">{{ notice.title }}</p>
            <p class="notice-bell__item-content">{{ notice.content }}</p>
          </li>
        </ul>
      </el-scrollbar>
    </div>
  </el-popover>
</template>

<style lang="scss" scoped>
.notice-bell {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  cursor: pointer;
  color: $color-text-secondary;
  border-radius: $radius-sm;
  transition: all 0.2s;

  &:hover {
    color: $color-primary;
    background: $color-bg-page;
  }

  &__panel {
    min-height: 80px;
  }

  &__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: $spacing-sm;
    border-bottom: 1px solid $color-divider;
  }

  &__title {
    font-size: 14px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__count {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__list {
    margin: 0;
    padding: 0;
    list-style: none;
  }

  &__item {
    padding: $spacing-sm $spacing-xs;
    border-bottom: 1px solid $color-divider;
    cursor: pointer;
    transition: background 0.2s;

    &:last-child {
      border-bottom: none;
    }

    &:hover {
      background: $color-bg-page;
    }

    &--unread {
      border-left: 2px solid $color-primary;
    }
  }

  &__item-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $spacing-sm;
  }

  &__time {
    font-size: 11px;
    color: $color-text-placeholder;
  }

  &__item-title {
    margin: $spacing-xs 0 0;
    font-size: 13px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__item-content {
    margin: $spacing-xs 0 0;
    font-size: 12px;
    line-height: 1.6;
    color: $color-text-secondary;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }
}
</style>
