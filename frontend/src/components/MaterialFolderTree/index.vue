<script setup lang="ts">
/**
 * 课程资料文件夹树递归节点：渲染单个文件夹及其子级，供「课程资料管理」左侧栏使用。
 * 与查重用的 FolderTreeNode 独立（类型为 MaterialFolder），新增「双击进入」语义：
 * - 单击 -> select（选中高亮，供改名/删除/下载）
 * - 双击 -> enter（进入该文件夹，驱动右侧主区导航）
 * 通过 emit 将 选择 / 进入 / 新建子级 / 重命名 / 删除 事件冒泡给宿主页面处理。
 */
import { FolderOpened, Plus, Edit, Delete } from '@element-plus/icons-vue'

defineOptions({ name: 'MaterialFolderTree' })

defineProps<{
  /** 当前节点对应的文件夹 */
  folder: MaterialFolder
  /** 层级深度，用于缩进 */
  depth: number
  /** 当前选中的文件夹（用于高亮） */
  selectedFolder: MaterialFolder | null
  /** 只读模式（归档学期）：隐藏新建/重命名/删除入口，仅保留浏览 */
  readonly?: boolean
}>()

const emit = defineEmits<{
  select: [folder: MaterialFolder]
  enter: [folder: MaterialFolder]
  rename: [folder: MaterialFolder]
  delete: [folder: MaterialFolder]
  create: [parentFolder: MaterialFolder]
}>()
</script>

<template>
  <div class="material-folder-tree">
    <div
      class="material-folder-tree__item"
      :class="{ 'is-active': selectedFolder?.folder_id === folder.folder_id }"
      :style="{ paddingLeft: `${depth * 16 + 8}px` }"
      @click="emit('select', folder)"
      @dblclick="emit('enter', folder)"
    >
      <el-icon class="material-folder-tree__icon"><FolderOpened /></el-icon>
      <span class="material-folder-tree__name">{{ folder.folder_name }}</span>
      <span v-if="!readonly" class="material-folder-tree__actions">
        <button type="button" title="新建子文件夹" @click.stop="emit('create', folder)">
          <el-icon><Plus /></el-icon>
        </button>
        <button type="button" title="重命名" @click.stop="emit('rename', folder)">
          <el-icon><Edit /></el-icon>
        </button>
        <button type="button" title="删除" @click.stop="emit('delete', folder)">
          <el-icon><Delete /></el-icon>
        </button>
      </span>
    </div>
    <MaterialFolderTree
      v-for="child in folder.children || []"
      :key="child.folder_id"
      :folder="child"
      :depth="depth + 1"
      :selected-folder="selectedFolder"
      :readonly="readonly"
      @select="emit('select', $event)"
      @enter="emit('enter', $event)"
      @rename="emit('rename', $event)"
      @delete="emit('delete', $event)"
      @create="emit('create', $event)"
    />
  </div>
</template>

<style scoped lang="scss">
.material-folder-tree {
  &__item {
    display: flex;
    align-items: center;
    gap: $spacing-xs;
    padding: $spacing-xs $spacing-sm;
    border-radius: $radius-sm;
    cursor: pointer;
    font-size: 13px;
    color: $color-text-primary;
    transition: all 0.3s;
    user-select: none;

    &:hover {
      background: rgba($color-primary, 0.06);
    }

    &.is-active {
      font-weight: 500;
      color: $color-primary;
      background: rgba($color-primary, 0.1);
    }
  }

  &__icon {
    flex-shrink: 0;
    font-size: 16px;
  }

  &__name {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__actions {
    display: flex;
    gap: 4px;
    opacity: 0;
    transition: opacity 0.3s;

    .material-folder-tree__item:hover & {
      opacity: 1;
    }

    button {
      display: inline-flex;
      align-items: center;
      padding: 2px;
      color: $color-text-secondary;
      cursor: pointer;
      background: transparent;
      border: none;
      border-radius: $radius-xs;
      transition: all 0.3s;

      &:hover {
        color: $color-primary;
        background: rgba($color-primary, 0.12);
      }
    }
  }
}
</style>
