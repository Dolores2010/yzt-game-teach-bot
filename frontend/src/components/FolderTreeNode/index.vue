<script setup lang="ts">
/**
 * 文件夹树递归节点：渲染单个文件夹及其子级，供作业查重「文件管理」侧栏使用。
 * 通过 emit 将 选择 / 新建子级 / 重命名 / 删除 事件冒泡给宿主页面处理。
 */
import { FolderOpened, Plus, Edit, Delete } from '@element-plus/icons-vue'

defineOptions({ name: 'FolderTreeNode' })

defineProps<{
  /** 当前节点对应的文件夹 */
  folder: AssignmentFolder
  /** 层级深度，用于缩进 */
  depth: number
  /** 当前选中的文件夹（用于高亮） */
  selectedFolder: AssignmentFolder | null
}>()

const emit = defineEmits<{
  select: [folder: AssignmentFolder]
  rename: [folder: AssignmentFolder]
  delete: [folder: AssignmentFolder]
  create: [parentFolder: AssignmentFolder]
}>()
</script>

<template>
  <div class="folder-tree-node">
    <div
      class="folder-tree-node__item"
      :class="{ 'is-active': selectedFolder?.folder_id === folder.folder_id }"
      :style="{ paddingLeft: `${depth * 16 + 8}px` }"
      @click="emit('select', folder)"
    >
      <el-icon class="folder-tree-node__icon"><FolderOpened /></el-icon>
      <span class="folder-tree-node__name">{{ folder.folder_name }}</span>
      <span class="folder-tree-node__actions">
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
    <FolderTreeNode
      v-for="child in folder.children || []"
      :key="child.folder_id"
      :folder="child"
      :depth="depth + 1"
      :selected-folder="selectedFolder"
      @select="emit('select', $event)"
      @rename="emit('rename', $event)"
      @delete="emit('delete', $event)"
      @create="emit('create', $event)"
    />
  </div>
</template>

<style scoped lang="scss">
.folder-tree-node {
  &__item {
    display: flex;
    align-items: center;
    gap: $spacing-xs;
    padding: $spacing-xs $spacing-sm;
    border-radius: $radius-sm;
    cursor: pointer;
    transition: all 0.3s;
    font-size: 13px;
    color: $color-text-primary;

    &:hover {
      background: rgba($color-primary, 0.06);
    }

    &.is-active {
      background: rgba($color-primary, 0.1);
      color: $color-primary;
      font-weight: 500;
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

    .folder-tree-node__item:hover & {
      opacity: 1;
    }

    button {
      display: inline-flex;
      align-items: center;
      padding: 2px;
      border: none;
      background: transparent;
      color: $color-text-secondary;
      border-radius: $radius-xs;
      cursor: pointer;
      transition: all 0.3s;

      &:hover {
        background: rgba($color-primary, 0.12);
        color: $color-primary;
      }
    }
  }
}
</style>
