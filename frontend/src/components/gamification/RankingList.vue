<template>
  <div class="ranking-list">
    <el-tabs v-model="activeTab" @tab-change="handleTabChange">
      <el-tab-pane label="基础关卡排行" name="basic" />
      <el-tab-pane label="挑战关卡排行" name="challenge" />
    </el-tabs>

    <div class="ranking-list__content">
      <div
        v-for="item in items"
        :key="item.userId"
        class="ranking-list__item"
        :class="{ [`ranking-list__item--top-${item.rank}`]: item.rank <= 3 }"
      >
        <span class="ranking-list__rank" :class="rankClass(item.rank)">
          <span v-if="item.rank <= 3" class="ranking-list__medal">{{ medalEmoji(item.rank) }}</span>
          <span v-else>{{ item.rank }}</span>
        </span>

        <div class="ranking-list__avatar">
          <el-avatar :size="32" :src="item.avatar">
            {{ item.realName.charAt(0) }}
          </el-avatar>
        </div>

        <span class="ranking-list__name">{{ item.realName }}</span>

        <span class="ranking-list__score">{{ item.score }} 分</span>

        <span class="ranking-list__levels">{{ item.levelCompleted }} 关</span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

defineProps<{
  items: RankingItem[]
}>()

const emit = defineEmits<{
  'tab-change': [type: 'basic' | 'challenge']
}>()

const activeTab = ref<'basic' | 'challenge'>('basic')

function handleTabChange(tab: string | number) {
  emit('tab-change', tab as 'basic' | 'challenge')
}

function rankClass(rank: number): string {
  if (rank === 1) return 'ranking-list__rank--gold'
  if (rank === 2) return 'ranking-list__rank--silver'
  if (rank === 3) return 'ranking-list__rank--bronze'
  return ''
}

function medalEmoji(rank: number): string {
  if (rank === 1) return '🥇'
  if (rank === 2) return '🥈'
  if (rank === 3) return '🥉'
  return ''
}
</script>

<style scoped lang="scss">
@use '@/styles/variables' as *;

.ranking-list {
  background: $color-bg-card;
  border: 1px solid $color-border;
  border-radius: $radius-md;
  padding: $spacing-md;
  overflow: hidden;

  &__content {
    max-height: 400px;
    overflow-y: auto;
  }

  &__item {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    padding: $spacing-sm $spacing-xs;
    border-radius: $radius-sm;
    transition: background 0.15s ease;

    &:hover {
      background: $color-bg-page;
    }

    &--top-1,
    &--top-2,
    &--top-3 {
      padding: $spacing-sm;
      margin-bottom: $spacing-xs;
    }

    &--top-1 {
      background: rgba($color-gold, 0.08);
    }

    &--top-2 {
      background: rgba($color-silver, 0.08);
    }

    &--top-3 {
      background: rgba($color-bronze, 0.08);
    }
  }

  &__rank {
    width: 32px;
    text-align: center;
    font-weight: 700;
    font-size: 14px;
    color: $color-text-secondary;
    flex-shrink: 0;

    &--gold {
      color: $color-gold;
    }

    &--silver {
      color: $color-silver;
    }

    &--bronze {
      color: $color-bronze;
    }
  }

  &__medal {
    font-size: 20px;
    line-height: 1;
  }

  &__avatar {
    flex-shrink: 0;
  }

  &__name {
    flex: 1;
    font-size: 14px;
    font-weight: 500;
    color: $color-text-primary;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__score {
    font-size: 13px;
    font-weight: 600;
    color: $color-primary;
    flex-shrink: 0;
  }

  &__levels {
    font-size: 12px;
    color: $color-text-secondary;
    flex-shrink: 0;
    min-width: 36px;
    text-align: right;
  }
}
</style>
