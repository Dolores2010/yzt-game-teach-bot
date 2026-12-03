<template>
  <div class="page-container badge-page">
    <div class="badge-page__header">
      <h1 class="badge-page__title">徽章中心</h1>
      <p class="badge-page__count">
        已解锁 <span class="badge-page__count-value">{{ unlockedCount }}</span> /
        {{ badges.length }}
      </p>
    </div>

    <div v-if="loading" class="badge-page__loading">
      <el-skeleton :rows="5" animated />
    </div>

    <template v-else>
      <!-- Filter Tabs -->
      <el-tabs v-model="activeTab" class="badge-page__tabs">
        <el-tab-pane label="全部" name="all" />
        <el-tab-pane label="关卡" name="level" />
        <el-tab-pane label="挑战" name="challenge" />
        <el-tab-pane label="连续" name="streak" />
        <el-tab-pane label="特殊" name="special" />
      </el-tabs>

      <!-- Badge Grid -->
      <div v-if="filteredBadges.length === 0" class="badge-page__empty">
        <EmptyState description="暂无该类别徽章" />
      </div>
      <div v-else class="badge-page__grid">
        <BadgeItem v-for="badge in filteredBadges" :key="badge.id" :badge="badge" />
      </div>

      <!-- Rankings -->
      <div class="badge-page__ranking">
        <h2 class="badge-page__section-title">排行榜</h2>
        <RankingList :items="rankingItems" @tab-change="handleRankingTabChange" />
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useGamificationStore } from '@/stores/gamification'
import BadgeItem from '@/components/gamification/BadgeItem.vue'
import RankingList from '@/components/gamification/RankingList.vue'
import EmptyState from '@/components/EmptyState/index.vue'

const gamificationStore = useGamificationStore()
const loading = ref(true)
const activeTab = ref('all')

const badges = computed(() => gamificationStore.badges)

const unlockedCount = computed(() => {
  return badges.value.filter((b) => b.unlocked).length
})

const filteredBadges = computed(() => {
  if (activeTab.value === 'all') return badges.value
  return badges.value.filter((b) => b.category === activeTab.value)
})

const rankingItems = computed(() => {
  return gamificationStore.rankings?.items || []
})

async function handleRankingTabChange(type: 'basic' | 'challenge') {
  await gamificationStore.fetchRankings(type)
}

onMounted(async () => {
  try {
    await Promise.all([gamificationStore.fetchBadges(), gamificationStore.fetchRankings('basic')])
  } finally {
    loading.value = false
  }
})
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.badge-page {
  &__header {
    margin-bottom: $spacing-lg;
  }

  &__title {
    font-size: 24px;
    font-weight: 700;
    color: $color-text-primary;
    margin: 0 0 $spacing-xs;
  }

  &__count {
    font-size: 14px;
    color: $color-text-secondary;
    margin: 0;
  }

  &__count-value {
    font-weight: 700;
    color: $color-primary;
  }

  &__loading {
    padding: $spacing-xl 0;
  }

  &__tabs {
    margin-bottom: $spacing-lg;
  }

  &__empty {
    padding: $spacing-xl 0;
  }

  &__grid {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: $spacing-md;
    margin-bottom: $spacing-xl;

    @media (max-width: 1024px) {
      grid-template-columns: repeat(4, 1fr);
    }

    @media (max-width: 768px) {
      grid-template-columns: repeat(3, 1fr);
    }

    @media (max-width: 480px) {
      grid-template-columns: repeat(2, 1fr);
    }
  }

  &__ranking {
    margin-top: $spacing-xl;
  }

  &__section-title {
    font-size: 20px;
    font-weight: 700;
    color: $color-text-primary;
    margin: 0 0 $spacing-md;
  }
}
</style>
