<template>
  <div class="page-container challenge-list-page">
    <div class="challenge-list-page__header">
      <h1 class="challenge-list-page__title">隐藏挑战</h1>
      <p class="challenge-list-page__subtitle">完成某一小节的全部题目，即可解锁该小节的隐藏挑战</p>
    </div>

    <!-- 新解锁提示：可关闭的顶部条，不打断操作。
         必须独立于下方 loading → isLocked → EmptyState → 列表 的条件链，
         一旦插入链中间，后面的 v-else 就永远不会渲染 -->
    <el-alert
      v-if="!loading && newUnlockedCount > 0 && !alertDismissed"
      class="challenge-list-page__notice"
      type="success"
      :closable="true"
      show-icon
      @close="alertDismissed = true"
    >
      <template #title>
        恭喜！你已解锁 {{ newUnlockedCount }} 个小节的隐藏挑战（共 {{ newUnlockedTotal }} 题）
      </template>
    </el-alert>

    <div v-if="loading" class="challenge-list-page__loading">
      <el-skeleton :rows="5" animated />
    </div>

    <div v-else-if="isLocked" class="challenge-list-page__locked">
      <div class="challenge-list-page__locked-content">
        <el-icon :size="64" class="challenge-list-page__locked-icon">
          <Lock />
        </el-icon>
        <h2 class="challenge-list-page__locked-title">挑战尚未解锁</h2>
        <p class="challenge-list-page__locked-desc">
          完成任一小节的全部题目即可解锁该小节的隐藏挑战
        </p>
        <el-button type="primary" @click="goToLevels"> 前往基础关卡 </el-button>
      </div>
    </div>

    <EmptyState v-else-if="challengeList.length === 0" description="暂无挑战数据" />

    <!-- 按隐藏位置分组，同一位置可有多道题 -->
    <div v-else class="challenge-list-page__positions">
      <div
        v-for="group in positionGroups"
        :key="group.key || 'ungrouped'"
        class="position-group"
        :class="{ 'position-group--target': group.key === targetSectionKey }"
        :data-group-key="group.key"
      >
        <div class="position-group__head">
          <h3 class="position-group__title">
            {{ group.title || '隐藏挑战' }}
            <el-tag
              v-if="group.unlocked && !group.finished"
              type="danger"
              size="small"
              effect="dark"
              round
            >
              新解锁
            </el-tag>
            <el-tag v-else-if="group.finished" type="success" size="small" effect="plain">
              已完成
            </el-tag>
            <el-tag v-else type="info" size="small" effect="plain">未解锁</el-tag>
          </h3>
          <span class="position-group__count">
            已完成 {{ group.doneCount }} / {{ group.items.length }} 题
          </span>
        </div>
        <div class="challenge-list-page__grid">
          <ChallengeCard
            v-for="challenge in group.items"
            :key="challenge.id"
            :challenge="challenge"
            @click="handleChallengeClick"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Lock } from '@element-plus/icons-vue'
import { getChallengeList } from '@/api/modules/level'
import ChallengeCard from '@/components/level/ChallengeCard.vue'
import EmptyState from '@/components/EmptyState/index.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const challengeList = ref<Challenge[]>([])
/** 顶部新解锁提示是否已被用户关闭（可关闭，不阻塞操作） */
const alertDismissed = ref(false)
/** 从基础关卡小节跳进来时，需要定位并高亮的隐藏位置 key */
const targetSectionKey = ref('')

const isLocked = computed(() => {
  return challengeList.value.length > 0 && challengeList.value.every((c) => !c.unlocked)
})

/** 已解锁但尚未全完成的位置数量 */
const newUnlockedCount = computed(
  () => positionGroups.value.filter((g) => g.unlocked && !g.finished).length,
)

/** 这些位置里还没做完的题数总和 */
const newUnlockedTotal = computed(() =>
  positionGroups.value
    .filter((g) => g.unlocked && !g.finished)
    .reduce((sum, g) => sum + (g.items.length - g.doneCount), 0),
)

interface PositionGroup {
  key: string
  title: string
  unlocked: boolean
  finished: boolean
  doneCount: number
  items: Challenge[]
}

/** 按隐藏位置（sectionKey）分组：同一位置可有多道题，共用解锁条件 */
const positionGroups = computed<PositionGroup[]>(() => {
  const map = new Map<string, PositionGroup>()
  for (const item of challengeList.value) {
    const key = item.sectionKey ?? ''
    let group = map.get(key)
    if (!group) {
      group = {
        key,
        title: item.sectionTitle ?? '',
        unlocked: false,
        finished: false,
        doneCount: 0,
        items: [],
      }
      map.set(key, group)
    }
    group.items.push(item)
    if (item.unlocked) group.unlocked = true
    if (item.status === 'completed') group.doneCount += 1
  }
  for (const group of map.values()) {
    group.finished = group.items.length > 0 && group.doneCount === group.items.length
  }
  return Array.from(map.values())
})

function goToLevels() {
  router.push({ name: 'StudentLevels' })
}

function handleChallengeClick(challenge: Challenge) {
  // 未解锁的位置不跳转，避免落到报错页
  if (!challenge.unlocked) return
  router.push({ name: 'StudentChallengeDetail', params: { id: challenge.id } })
}

/**
 * 从「基础关卡 → 小节」跳进来时，滚动到对应隐藏位置。
 *
 * 直接跳页会让用户停在顶部、还要自己往下找，故按 ?section=<challengeKey> 定位。
 * 找不到对应分组（key 失效 / 该位置本轮无题）时保持顶部，不做任何滚动。
 */
async function scrollToTargetSection() {
  const key = typeof route.query.section === 'string' ? route.query.section : ''
  if (!key) return
  // 数据与 v-else 列表渲染完成后再找 DOM，否则节点还不存在
  await nextTick()
  const el = document.querySelector<HTMLElement>(
    `.position-group[data-group-key="${CSS.escape(key)}"]`,
  )
  if (!el) return
  targetSectionKey.value = key
  el.scrollIntoView({ behavior: 'smooth', block: 'start' })
  // 高亮一小段时间后淡出，避免长期干扰阅读
  window.setTimeout(() => {
    targetSectionKey.value = ''
  }, 2400)
}

onMounted(async () => {
  try {
    const { data } = await getChallengeList()
    challengeList.value = data.data
  } finally {
    loading.value = false
  }
  await scrollToTargetSection()
})
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.challenge-list-page {
  &__header {
    margin-bottom: $spacing-xl;
  }

  &__title {
    font-size: 24px;
    font-weight: 700;
    color: $color-challenge;
    margin: 0 0 $spacing-xs;
  }

  &__subtitle {
    font-size: 14px;
    color: $color-text-secondary;
    margin: 0;
  }

  &__loading {
    padding: $spacing-xl 0;
  }

  &__locked {
    position: relative;
    min-height: 400px;
    border-radius: $radius-md;
    overflow: hidden;
    background: $color-bg-card;
    border: 1px solid $color-border;
  }

  &__locked-content {
    position: relative;
    z-index: 11;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    height: 100%;
    min-height: 400px;
    gap: $spacing-md;
    padding: $spacing-xl;
  }

  &__locked-icon {
    color: $color-text-placeholder;
  }

  &__locked-title {
    font-size: 20px;
    font-weight: 600;
    color: $color-text-primary;
    margin: 0;
  }

  &__locked-desc {
    font-size: 14px;
    color: $color-text-secondary;
    margin: 0;
  }

  &__grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
    gap: $spacing-md;
  }

  &__notice {
    margin-bottom: $spacing-md;
  }

  &__positions {
    display: flex;
    flex-direction: column;
    gap: $spacing-lg;
  }
}

// 隐藏位置分组
.position-group {
  // 定位到该分组时留出顶部空间，避免被页面头部/提示条遮挡
  scroll-margin-top: $spacing-lg;
  transition: background-color 0.4s ease;

  // 从小节跳进来时短暂高亮，帮助用户确认「就是这一组」
  &--target {
    background: rgba($color-challenge, 0.06);
    border-radius: $radius-md;
  }

  &__head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $spacing-sm;
    margin-bottom: $spacing-sm;
    padding-bottom: $spacing-xs;
    border-bottom: 1px solid $color-divider;
  }

  &__title {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    margin: 0;
    font-size: 16px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__count {
    font-size: 12px;
    color: $color-text-secondary;
  }
}
</style>
