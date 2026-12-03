<script setup lang="ts">
/**
 * 教师团队卡片（展示型组件）。
 *
 * 只负责渲染成员资料、勾选框与编辑 / 启停入口，数据变更由父页面处理。
 * 学生数来自后端按选课记录实时聚合，不在前端推算。
 */
import { Edit } from '@element-plus/icons-vue'

const props = defineProps<{
  /** 团队成员 */
  member: TeamMember
  /** 是否被批量操作勾选 */
  selected: boolean
}>()

const emit = defineEmits<{
  select: [value: boolean]
  toggle: []
  edit: []
}>()

const roleMap: Record<string, { label: string; tag: 'warning' | 'primary' }> = {
  leader: { label: '课程组长', tag: 'warning' },
  teacher: { label: '任课老师', tag: 'primary' },
}

/** 按姓名生成稳定的头像底色（仅用于区分，不承载语义） */
function avatarColor(name: string): string {
  const colors = ['#409EFF', '#67C23A', '#E6A23C', '#F56C6C', '#7C3AED', '#36CFC9']
  let hash = 0
  for (let i = 0; i < name.length; i++) {
    hash = name.charCodeAt(i) + ((hash << 5) - hash)
  }
  return colors[Math.abs(hash) % colors.length]
}

function onSelectChange(value: boolean | string | number) {
  emit('select', Boolean(value))
}
</script>

<template>
  <div
    class="member-card"
    :class="{
      'member-card--leader': props.member.role === 'leader',
      'member-card--selected': props.selected,
    }"
  >
    <el-checkbox
      v-if="props.member.role !== 'leader'"
      class="member-card__select"
      :model-value="props.selected"
      @change="onSelectChange"
    />

    <div class="member-card__top">
      <div class="member-card__avatar" :style="{ background: avatarColor(props.member.realName) }">
        {{ props.member.realName.charAt(0) }}
      </div>
      <div class="member-card__info">
        <div class="member-card__name-row">
          <span class="member-card__name">{{ props.member.realName }}</span>
          <el-tag :type="roleMap[props.member.role]?.tag" size="small" effect="dark">
            {{ roleMap[props.member.role]?.label }}
          </el-tag>
        </div>
        <span class="member-card__username">@{{ props.member.username }}</span>
      </div>
    </div>

    <div class="member-card__detail">
      <div class="member-card__row">
        <span class="member-card__label">负责班级</span>
        <div class="member-card__classes">
          <el-tag
            v-for="cls in props.member.classNames"
            :key="cls"
            size="small"
            effect="plain"
            class="member-card__class-tag"
          >
            {{ cls }}
          </el-tag>
          <span v-if="props.member.classNames.length === 0" class="member-card__empty">未分配</span>
        </div>
      </div>
      <div class="member-card__row">
        <span class="member-card__label">学生数</span>
        <span class="member-card__value">{{ props.member.studentCount }} 人</span>
      </div>
      <div v-if="props.member.email" class="member-card__row">
        <span class="member-card__label">邮箱</span>
        <span class="member-card__value member-card__email">{{ props.member.email }}</span>
      </div>
    </div>

    <div class="member-card__footer">
      <div class="member-card__footer-left">
        <el-tag :type="props.member.status === 'active' ? 'success' : 'info'" size="small">
          {{ props.member.status === 'active' ? '在职' : '已停用' }}
        </el-tag>
        <el-button
          v-if="props.member.role !== 'leader'"
          link
          type="primary"
          :icon="Edit"
          @click="emit('edit')"
        >
          编辑
        </el-button>
      </div>
      <el-switch
        v-if="props.member.role !== 'leader'"
        :model-value="props.member.status === 'active'"
        @change="emit('toggle')"
      />
    </div>
  </div>
</template>

<style lang="scss" scoped>
.member-card {
  position: relative;
  background: $color-bg-card;
  border: 1px solid $color-border;
  border-radius: $radius-md;
  padding: $spacing-lg;
  transition: all 0.25s ease;

  &:hover {
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
    transform: translateY(-2px);
  }

  &--leader {
    border-color: rgba($color-warning, 0.4);
    background: linear-gradient(135deg, rgba($color-warning, 0.04), $color-bg-card);
  }

  &--selected {
    border-color: $color-primary;
    box-shadow: 0 0 0 1px rgba($color-primary, 0.3);
  }

  &__select {
    position: absolute;
    top: $spacing-md;
    right: $spacing-md;
    z-index: 1;
  }

  &__top {
    display: flex;
    align-items: center;
    gap: $spacing-md;
    margin-bottom: $spacing-md;
    padding-right: $spacing-lg;
  }

  &__avatar {
    @include flex-center;

    width: 48px;
    height: 48px;
    border-radius: 50%;
    color: #fff;
    font-size: 20px;
    font-weight: 700;
    flex-shrink: 0;
  }

  &__info {
    flex: 1;
    min-width: 0;
  }

  &__name-row {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
  }

  &__name {
    font-size: 16px;
    font-weight: 700;
    color: $color-text-primary;
  }

  &__username {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__detail {
    display: flex;
    flex-direction: column;
    gap: $spacing-sm;
    padding: $spacing-sm 0;
    border-top: 1px solid $color-divider;
    border-bottom: 1px solid $color-divider;
    margin-bottom: $spacing-md;
  }

  &__row {
    display: flex;
    align-items: flex-start;
    gap: $spacing-sm;
  }

  &__label {
    font-size: 12px;
    color: $color-text-secondary;
    width: 60px;
    flex-shrink: 0;
    line-height: 24px;
  }

  &__classes {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    flex: 1;
  }

  &__class-tag {
    margin: 0;
  }

  &__empty {
    font-size: 12px;
    color: $color-text-placeholder;
    line-height: 24px;
  }

  &__value {
    font-size: 13px;
    color: $color-text-primary;
    line-height: 24px;
  }

  &__email {
    color: $color-text-secondary;
    word-break: break-all;
  }

  &__footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  &__footer-left {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
  }
}
</style>
