<template>
  <div class="level-map">
    <!-- Hero Header with gradient -->
    <div class="level-map__hero">
      <div class="level-map__hero-bg">
        <div class="level-map__hero-orb level-map__hero-orb--1" />
        <div class="level-map__hero-orb level-map__hero-orb--2" />
        <div class="level-map__hero-grid" />
      </div>
      <div class="level-map__hero-content">
        <div class="level-map__hero-text">
          <div class="level-map__hero-badge">
            <el-icon><TrophyBase /></el-icon>
            <span>闯关模式</span>
          </div>
          <h1 class="level-map__title">基础关卡</h1>
          <p class="level-map__subtitle">
            逐关突破数据结构迷宫，已通关
            <span class="level-map__count">{{ completedCount }}</span>
            / {{ levelList.length }} 关
          </p>
        </div>
        <div class="level-map__hero-stats">
          <div class="level-map__stat">
            <ProgressRing :progress="overallProgress" :size="68" :color="'#FFD700'" />
            <span class="level-map__stat-label">通关率</span>
          </div>
          <div class="level-map__stat level-map__stat--score">
            <span class="level-map__stat-value">{{ totalScore }}</span>
            <span class="level-map__stat-label">累计积分</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Legend bar -->
    <div class="level-map__legend">
      <div class="level-map__legend-group">
        <span class="level-map__legend-title">难度</span>
        <span class="level-map__legend-item">
          <span class="level-map__legend-dot level-map__legend-dot--easy" />简单
        </span>
        <span class="level-map__legend-item">
          <span class="level-map__legend-dot level-map__legend-dot--medium" />中等
        </span>
        <span class="level-map__legend-item">
          <span class="level-map__legend-dot level-map__legend-dot--hard" />困难
        </span>
      </div>
      <div class="level-map__legend-group">
        <span class="level-map__legend-title">题型</span>
        <span class="level-map__legend-item">
          <span class="level-map__legend-mark">Aa</span>选择题
        </span>
        <span class="level-map__legend-item">
          <span class="level-map__legend-mark level-map__legend-mark--tf">✓✗</span>判断题
        </span>
        <span class="level-map__legend-item">
          <span class="level-map__legend-mark level-map__legend-mark--code">&lt;/&gt;</span>代码题
        </span>
      </div>
    </div>

    <!-- 小节进度：完成整节即解锁对应隐藏挑战；仅提示，不阻塞操作 -->
    <div v-if="!loading && sectionList.length > 0" class="section-bar">
      <div class="section-bar__head">
        <span class="section-bar__title">小节进度</span>
        <span class="section-bar__hint">完成整节即可解锁对应的隐藏挑战</span>
      </div>
      <div class="section-bar__list">
        <div
          v-for="sec in sectionList"
          :key="sec.id"
          class="section-bar__item"
          :class="{
            'section-bar__item--done': sec.completed,
            'section-bar__item--new': sec.newUnlocked,
            'section-bar__item--clickable': sec.completed || !!sectionEntryLevel(sec),
          }"
          @click="enterSection(sec)"
        >
          <div class="section-bar__item-title">
            <span class="section-bar__item-name">{{ sec.title }}</span>
            <el-tag v-if="sec.newUnlocked" type="danger" size="small" effect="dark" round>
              新解锁
            </el-tag>
            <el-tag v-else-if="sec.completed" type="success" size="small" effect="plain">
              已完成
            </el-tag>
          </div>
          <div class="section-bar__item-sub">
            已完成 {{ sectionDoneCount(sec) }} / {{ sec.levelIds.length }} 题
          </div>
          <div class="section-bar__progress">
            <span
              class="section-bar__progress-fill"
              :style="{ width: `${sectionPercent(sec)}%` }"
            />
          </div>
        </div>
      </div>
      <el-button
        v-if="newUnlockedCount > 0"
        class="section-bar__action"
        type="primary"
        plain
        @click="goChallenges"
      >
        查看新解锁的隐藏挑战（{{ newUnlockedCount }}）
      </el-button>
    </div>

    <!-- Path（注意：必须紧跟 loading / EmptyState 的 v-else 链，不要插在两者之间） -->
    <div v-if="loading" class="level-map__loading">
      <el-skeleton :rows="8" animated />
    </div>

    <EmptyState v-else-if="levelList.length === 0" description="暂无关卡数据" />

    <div v-else class="level-map__board">
      <div class="level-map__path">
        <div v-for="(level, index) in levelList" :key="level.id" class="level-unit">
          <!-- Node -->
          <div
            class="level-node"
            :class="[
              `level-node--${level.status}`,
              `level-node--${level.question.type}`,
              { 'level-node--clickable': level.status !== 'locked' },
            ]"
            @click="handleLevelClick(level)"
          >
            <!-- Active: orbiting particles -->
            <div v-if="level.status === 'active'" class="level-node__orbit">
              <span class="level-node__particle" />
              <span class="level-node__particle level-node__particle--2" />
            </div>

            <!-- Active: glow -->
            <div v-if="level.status === 'active'" class="level-node__glow" />
            <div
              v-if="level.status === 'active'"
              class="level-node__glow level-node__glow--delay"
            />

            <!-- Completed: ring sparkle -->
            <div v-if="level.status === 'completed'" class="level-node__ring" />

            <!-- Node circle -->
            <div class="level-node__circle">
              <div class="level-node__circle-inner">
                <el-icon v-if="level.status === 'completed'" :size="24"><Check /></el-icon>
                <span v-else-if="level.status === 'active'" class="level-node__type-icon">{{
                  typeIcon(level.question.type)
                }}</span>
                <el-icon v-else :size="18"><Lock /></el-icon>
              </div>
              <!-- Order number -->
              <span v-if="level.status !== 'locked'" class="level-node__order">
                {{ index + 1 }}
              </span>
            </div>

            <!-- Label -->
            <span class="level-node__label">{{ level.label }}</span>

            <!-- Difficulty dots -->
            <div v-if="level.status !== 'locked'" class="level-node__difficulty">
              <span
                v-for="n in difficultyCount(level.difficulty)"
                :key="n"
                class="level-node__dot"
                :class="`level-node__dot--${level.difficulty}`"
              />
            </div>

            <!-- Score badge -->
            <div
              v-if="level.status === 'completed' && getProgress(level.id)"
              class="level-node__score"
            >
              +{{ getProgress(level.id)!.score }}
            </div>
          </div>

          <!-- Arrow connector -->
          <div
            v-if="index < levelList.length - 1"
            class="level-unit__arrow"
            :class="{ 'level-unit__arrow--passed': level.status === 'completed' }"
          >
            <svg class="level-unit__svg" viewBox="0 0 36 12" preserveAspectRatio="none">
              <path
                d="M 2 6 L 30 6"
                class="level-unit__path"
                :class="{ 'level-unit__path--passed': level.status === 'completed' }"
              />
            </svg>
            <div
              class="level-unit__tip"
              :class="{ 'level-unit__tip--passed': level.status === 'completed' }"
            />
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, Check, TrophyBase } from '@element-plus/icons-vue'
import { useLevelStore } from '@/stores/level'
import ProgressRing from '@/components/gamification/ProgressRing.vue'
import EmptyState from '@/components/EmptyState/index.vue'

const router = useRouter()
const levelStore = useLevelStore()
const loading = ref(true)

const levelList = computed(() => levelStore.levelList)

/** 小节列表（含隐藏位置解锁状态） */
const sectionList = computed(() => levelStore.sectionList)

/** 已解锁但还有题没做完的小节数 */
const newUnlockedCount = computed(() => levelStore.newUnlockedSections.length)

/** 某小节内已完成的普通题数 */
function sectionDoneCount(sec: Section): number {
  return sec.levelIds.filter((id) => {
    const lv = levelList.value.find((item) => item.id === id)
    return lv?.status === 'completed'
  }).length
}

/** 某小节完成百分比 */
function sectionPercent(sec: Section): number {
  if (sec.levelIds.length === 0) return 0
  return Math.round((sectionDoneCount(sec) / sec.levelIds.length) * 100)
}

function goChallenges() {
  router.push({ name: 'StudentChallenges' })
}

const completedCount = computed(() => {
  return levelList.value.filter((l) => l.status === 'completed').length
})

const overallProgress = computed(() => {
  if (levelList.value.length === 0) return 0
  return Math.round((completedCount.value / levelList.value.length) * 100)
})

const totalScore = computed(() => {
  return levelList.value.reduce((sum, l) => {
    const p = levelStore.levelProgressMap[l.id]
    return sum + (p?.score ?? 0)
  }, 0)
})

function typeIcon(type: QuestionType): string {
  switch (type) {
    case 'choice':
      return 'Aa'
    case 'true-false':
      return '✓✗'
    case 'code':
      return '</>'
    default:
      return '?'
  }
}

function difficultyCount(difficulty: string): number {
  switch (difficulty) {
    case 'easy':
      return 1
    case 'medium':
      return 2
    case 'hard':
      return 3
    default:
      return 1
  }
}

function getProgress(levelId: string): LevelProgress | undefined {
  return levelStore.levelProgressMap[levelId]
}

/** 某小节待做的普通题：本节的 active 关卡（没有则 undefined）。 */
function sectionEntryLevel(sec: Section): Level | undefined {
  const inSection = sec.levelIds
    .map((id) => levelList.value.find((item) => item.id === id))
    .filter((item): item is Level => !!item)
  return inSection.find((lv) => lv.status === 'active')
}

/**
 * 点击小节卡片的分流：
 * - 本节普通题已完成（隐藏位置已解锁）→ 跳「隐藏挑战」页，并带上本节的隐藏位置标识，
 *   由该页滚动定位到对应分组，避免每次都从页面顶部手动往下找；
 * - 本节还有待做题 → 跳该题继续闯关；
 * - 本节未解锁 → 提示先完成前面的关卡。
 */
function enterSection(sec: Section) {
  if (sec.completed) {
    router.push({
      name: 'StudentChallenges',
      // 用 challengeKey 而非小节 id：挑战页按隐藏位置分组，key 才是那边的定位依据
      query: sec.challengeKey ? { section: sec.challengeKey } : undefined,
    })
    return
  }
  const target = sectionEntryLevel(sec)
  if (target) {
    router.push({ name: 'StudentLevelDetail', params: { id: target.id } })
    return
  }
  ElMessage.info('该小节尚未解锁，请先完成前面的关卡')
}

function handleLevelClick(level: Level) {
  if (level.status !== 'locked') {
    router.push({ name: 'StudentLevelDetail', params: { id: level.id } })
  }
}

onMounted(async () => {
  try {
    await Promise.all([levelStore.fetchLevels(), levelStore.fetchSections()])
  } finally {
    loading.value = false
  }
})
</script>

<style scoped lang="scss">
// ── 小节进度条 ──
.section-bar {
  margin-bottom: $spacing-lg;
  padding: $spacing-md;
  background: $color-bg-card;
  border: 1px solid $color-border;
  border-radius: $radius-md;

  &__head {
    display: flex;
    align-items: baseline;
    gap: $spacing-sm;
    margin-bottom: $spacing-md;
  }

  &__title {
    font-size: 16px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__hint {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__list {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: $spacing-md;
  }

  &__item {
    padding: $spacing-sm $spacing-md;
    border: 1px solid $color-divider;
    border-radius: $radius-sm;
    background: $color-bg-page;

    &--done {
      border-color: $color-success;
    }

    &--new {
      border-color: $color-danger;
      box-shadow: 0 0 0 2px rgba(245, 108, 108, 0.15);
    }

    &--clickable {
      cursor: pointer;
      transition: border-color 0.2s ease;

      &:hover {
        border-color: $color-primary;
      }
    }
  }

  &__item-title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $spacing-sm;
    margin-bottom: $spacing-xs;
  }

  &__item-name {
    font-size: 14px;
    font-weight: 600;
    color: $color-text-primary;
  }

  &__item-sub {
    font-size: 12px;
    color: $color-text-secondary;
    margin-bottom: $spacing-xs;
  }

  &__progress {
    height: 4px;
    border-radius: $radius-sm;
    background: $color-divider;
    overflow: hidden;
  }

  &__progress-fill {
    display: block;
    height: 100%;
    background: $color-primary;
    transition: width 0.3s ease;
  }

  &__action {
    margin-top: $spacing-md;
  }
}

.level-map {
  padding: $spacing-lg;

  // ── Hero Header ──
  &__hero {
    position: relative;
    border-radius: $radius-lg;
    overflow: hidden;
    padding: $spacing-xl $spacing-xl;
    margin-bottom: $spacing-md;
    background: linear-gradient(135deg, #1e3a5f 0%, #2c5282 45%, #4a6fa5 100%);
    box-shadow: 0 8px 28px rgba(44, 82, 130, 0.28);
  }

  &__hero-bg {
    position: absolute;
    inset: 0;
    overflow: hidden;
  }

  &__hero-orb {
    position: absolute;
    border-radius: 50%;
    filter: blur(40px);
    opacity: 0.5;

    &--1 {
      width: 200px;
      height: 200px;
      background: rgba(64, 158, 255, 0.5);
      top: -60px;
      right: 10%;
      animation: orb-float 8s ease-in-out infinite;
    }

    &--2 {
      width: 160px;
      height: 160px;
      background: rgba(124, 58, 237, 0.4);
      bottom: -50px;
      left: 5%;
      animation: orb-float 10s ease-in-out infinite reverse;
    }
  }

  &__hero-grid {
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(255, 255, 255, 0.05) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255, 255, 255, 0.05) 1px, transparent 1px);
    background-size: 32px 32px;
    mask-image: linear-gradient(180deg, rgba(0, 0, 0, 0.6), transparent 80%);
  }

  &__hero-content {
    position: relative;
    z-index: 1;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $spacing-lg;
    flex-wrap: wrap;
  }

  &__hero-text {
    flex: 1;
    min-width: 240px;
  }

  &__hero-badge {
    display: inline-flex;
    align-items: center;
    gap: $spacing-xs;
    padding: 4px 12px;
    background: rgba(255, 215, 0, 0.15);
    border: 1px solid rgba(255, 215, 0, 0.4);
    border-radius: 20px;
    color: #ffd700;
    font-size: 12px;
    font-weight: 600;
    margin-bottom: $spacing-sm;
  }

  &__title {
    font-size: 30px;
    font-weight: 800;
    color: #fff;
    margin: 0 0 $spacing-xs;
    letter-spacing: 1px;
    text-shadow: 0 2px 8px rgba(0, 0, 0, 0.2);
  }

  &__subtitle {
    font-size: 14px;
    color: rgba(255, 255, 255, 0.85);
    margin: 0;
  }

  &__count {
    font-weight: 800;
    color: #ffd700;
  }

  &__hero-stats {
    display: flex;
    align-items: center;
    gap: $spacing-xl;
  }

  &__stat {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: $spacing-xs;
  }

  &__stat--score {
    padding: $spacing-sm $spacing-md;
    background: rgba(255, 255, 255, 0.1);
    border-radius: $radius-md;
    backdrop-filter: blur(8px);
    border: 1px solid rgba(255, 255, 255, 0.15);
  }

  &__stat-value {
    font-size: 32px;
    font-weight: 800;
    color: #ffd700;
    line-height: 1;
    text-shadow: 0 2px 8px rgba(255, 215, 0, 0.4);
  }

  &__stat-label {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.7);
  }

  // ── Legend ──
  &__legend {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: $spacing-md;
    flex-wrap: wrap;
    margin-bottom: $spacing-xl;
    padding: $spacing-sm $spacing-md;
    background: $color-bg-card;
    border: 1px solid $color-border;
    border-radius: $radius-md;
  }

  &__legend-group {
    display: flex;
    align-items: center;
    gap: $spacing-md;
    flex-wrap: wrap;
  }

  &__legend-title {
    font-size: 12px;
    font-weight: 700;
    color: $color-text-secondary;
    padding-right: $spacing-sm;
    border-right: 1px solid $color-divider;
  }

  &__legend-item {
    display: flex;
    align-items: center;
    gap: $spacing-xs;
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__legend-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;

    &--easy {
      background: $color-success;
      box-shadow: 0 0 6px rgba($color-success, 0.5);
    }

    &--medium {
      background: $color-warning;
      box-shadow: 0 0 6px rgba($color-warning, 0.5);
    }

    &--hard {
      background: $color-danger;
      box-shadow: 0 0 6px rgba($color-danger, 0.5);
    }
  }

  &__legend-mark {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 24px;
    height: 18px;
    padding: 0 4px;
    font-size: 10px;
    font-weight: 700;
    font-family: $font-family-code;
    border-radius: $radius-xs;
    background: rgba($color-primary, 0.1);
    color: $color-primary;
    border: 1px solid rgba($color-primary, 0.3);

    &--tf {
      border-style: dashed;
    }

    &--code {
      border-style: double;
      border-width: 2px;
    }
  }

  &__loading {
    padding: $spacing-xl 0;
  }

  // ── Board ──
  &__board {
    background:
      radial-gradient(ellipse at top, rgba(64, 158, 255, 0.04), transparent 60%), $color-bg-card;
    border: 1px solid $color-border;
    border-radius: $radius-lg;
    padding: $spacing-xl $spacing-lg;
    position: relative;
    overflow: hidden;
  }

  // Left-aligned, wrapping path
  &__path {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-start;
    align-items: flex-start;
    gap: $spacing-xs $spacing-xs;
  }
}

// ── Level Unit (node + trailing arrow) ──
.level-unit {
  display: flex;
  align-items: flex-start;

  &__arrow {
    display: flex;
    align-items: center;
    margin-top: 27px; // center on 64px circle
    margin-left: 2px;
    margin-right: 2px;
    flex-shrink: 0;
    width: 28px;
  }

  &__svg {
    width: 22px;
    height: 12px;
    display: block;
  }

  &__path {
    fill: none;
    stroke: $color-border;
    stroke-width: 2.5;
    stroke-linecap: round;
    stroke-dasharray: 4 4;
    transition: stroke 0.3s;

    &--passed {
      stroke: $color-success;
      stroke-dasharray: none;
    }
  }

  &__tip {
    width: 0;
    height: 0;
    border-top: 5px solid transparent;
    border-bottom: 5px solid transparent;
    border-left: 7px solid $color-border;
    margin-left: -2px;
    transition: border-color 0.3s;

    &--passed {
      border-left-color: $color-success;
    }
  }
}

// ── Level Node ──
.level-node {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: $spacing-xs;
  position: relative;
  padding: $spacing-sm;
  border-radius: $radius-lg;
  transition: transform 0.25s ease;
  width: 84px;
  flex-shrink: 0;

  &--clickable {
    cursor: pointer;

    &:hover {
      transform: translateY(-4px);

      .level-node__circle {
        box-shadow: 0 10px 24px rgba(64, 158, 255, 0.3);
      }

      .level-node__circle-inner {
        transform: scale(1.05);
      }
    }
  }

  &--locked {
    opacity: 0.45;
    cursor: not-allowed;
    filter: grayscale(0.6);
  }

  &__orbit {
    position: absolute;
    top: 14px;
    left: 50%;
    transform: translateX(-50%);
    width: 64px;
    height: 64px;
    pointer-events: none;
    animation: orbit-rotate 6s linear infinite;
  }

  &__particle {
    position: absolute;
    top: -2px;
    left: 50%;
    width: 6px;
    height: 6px;
    margin-left: -3px;
    border-radius: 50%;
    background: $color-primary;
    box-shadow: 0 0 8px $color-primary;

    &--2 {
      top: auto;
      bottom: -2px;
      background: #ffd700;
      box-shadow: 0 0 8px #ffd700;
    }
  }

  &__glow {
    position: absolute;
    top: 14px;
    left: 50%;
    transform: translateX(-50%);
    width: 64px;
    height: 64px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(64, 158, 255, 0.4), transparent 70%);
    animation: glow-pulse 2.4s ease-in-out infinite;
    pointer-events: none;

    &--delay {
      animation-delay: 1.2s;
    }
  }

  &__ring {
    position: absolute;
    top: 14px;
    left: 50%;
    transform: translateX(-50%);
    width: 64px;
    height: 64px;
    border-radius: 50%;
    border: 2px solid rgba($color-success, 0.3);
    animation: ring-pulse 3s ease-in-out infinite;
    pointer-events: none;
  }

  &__circle {
    @include flex-center;

    width: 64px;
    height: 64px;
    border-radius: 50%;
    position: relative;
    z-index: 1;
    transition: box-shadow 0.25s ease;
  }

  &__circle-inner {
    @include flex-center;

    width: 54px;
    height: 54px;
    border-radius: 50%;
    background: $color-bg-card;
    border: 2px solid $color-border;
    transition: transform 0.25s ease;
    position: relative;
    z-index: 1;
  }

  &--completed &__circle {
    box-shadow: 0 4px 14px rgba($color-success, 0.3);

    .level-node__circle-inner {
      background: linear-gradient(135deg, rgba($color-success, 0.18), rgba($color-success, 0.06));
      border-color: $color-success;
      color: $color-success;
    }
  }

  &--active &__circle {
    box-shadow: 0 4px 18px rgba($color-primary, 0.4);

    .level-node__circle-inner {
      background: linear-gradient(135deg, rgba($color-primary, 0.15), rgba($color-primary, 0.05));
      border-color: $color-primary;
      color: $color-primary;
    }
  }

  &--locked &__circle-inner {
    background: $color-bg-page;
  }

  &--true-false &__circle-inner {
    border-style: dashed;
  }

  &--code &__circle-inner {
    border-style: double;
    border-width: 3px;
  }

  &__type-icon {
    font-size: 13px;
    font-weight: 700;
    font-family: $font-family-code;
  }

  &__order {
    position: absolute;
    top: -2px;
    right: -2px;
    @include flex-center;

    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: $color-bg-card;
    border: 2px solid currentColor;
    font-size: 10px;
    font-weight: 800;
    font-family: $font-family-code;
    z-index: 2;
  }

  &--completed &__order {
    color: $color-success;
  }

  &--active &__order {
    color: $color-primary;
  }

  &__label {
    font-size: 11px;
    font-weight: 600;
    color: $color-text-primary;
    text-align: center;
    line-height: 1.3;
    min-height: 28px;
    display: flex;
    align-items: center;
  }

  &--locked &__label {
    color: $color-text-placeholder;
  }

  &__difficulty {
    display: flex;
    gap: 3px;
    min-height: 8px;
  }

  &__dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;

    &--easy {
      background: $color-success;
      box-shadow: 0 0 4px rgba($color-success, 0.6);
    }

    &--medium {
      background: $color-warning;
      box-shadow: 0 0 4px rgba($color-warning, 0.6);
    }

    &--hard {
      background: $color-danger;
      box-shadow: 0 0 4px rgba($color-danger, 0.6);
    }
  }

  &--locked &__difficulty {
    visibility: hidden;
  }

  &__score {
    position: absolute;
    top: 2px;
    left: 50%;
    transform: translateX(-50%);
    font-size: 9px;
    font-weight: 800;
    color: #fff;
    background: linear-gradient(
      135deg,
      $color-success,
      color.adjust($color-success, $lightness: -8%)
    );
    padding: 1px 6px;
    border-radius: 8px;
    z-index: 3;
    box-shadow: 0 2px 6px rgba($color-success, 0.4);
    white-space: nowrap;
  }
}

@keyframes glow-pulse {
  0%,
  100% {
    opacity: 0.3;
    transform: translateX(-50%) scale(1);
  }
  50% {
    opacity: 0.8;
    transform: translateX(-50%) scale(1.3);
  }
}

@keyframes ring-pulse {
  0%,
  100% {
    opacity: 0.4;
    transform: translateX(-50%) scale(1);
  }
  50% {
    opacity: 0.1;
    transform: translateX(-50%) scale(1.15);
  }
}

@keyframes orbit-rotate {
  from {
    transform: translateX(-50%) rotate(0deg);
  }
  to {
    transform: translateX(-50%) rotate(360deg);
  }
}

@keyframes orb-float {
  0%,
  100% {
    transform: translate(0, 0);
  }
  50% {
    transform: translate(20px, -15px);
  }
}

@media (max-width: 768px) {
  .level-map {
    &__hero {
      padding: $spacing-lg;
    }

    &__title {
      font-size: 24px;
    }

    &__hero-stats {
      gap: $spacing-md;
    }

    &__stat-value {
      font-size: 24px;
    }
  }

  .level-node {
    width: 72px;

    &__circle,
    &__orbit,
    &__glow,
    &__ring {
      width: 56px;
      height: 56px;
    }

    &__circle-inner {
      width: 48px;
      height: 48px;
    }
  }

  .level-unit {
    &__arrow {
      margin-top: 23px;
      width: 20px;
    }

    &__svg {
      width: 14px;
    }
  }
}
</style>
