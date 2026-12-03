<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowDown, CircleCheck, Plus, SwitchButton } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { useTermStore } from '@/stores/term'
import { listAccounts, removeAccount } from '@/utils/storage'
import { RoleLabels } from '@/constants/roles'

interface AccountEntry {
  id: string
  user: User
  active: boolean
}

const router = useRouter()
const authStore = useAuthStore()
const termStore = useTermStore()

/** 账号池来自 localStorage，非响应式，进入下拉时重新读取 */
const accounts = ref<AccountEntry[]>([])

const currentName = computed(() => authStore.user?.realName ?? authStore.user?.username ?? '未登录')
const roleLabel = computed(() => RoleLabels[authStore.role] ?? '')
const roleTagType = computed(() => {
  if (authStore.role === 'leader') return 'warning'
  if (authStore.role === 'teacher') return 'primary'
  return 'success'
})

/** 各角色的首页，切换账号后整页跳到对应工作台 */
const ROLE_HOME: Record<string, string> = {
  student: '/student/levels',
  teacher: '/teacher/dashboard',
  leader: '/leader/course-material',
}

function accountName(user: User): string {
  return user.realName || user.username
}

function refresh(): void {
  accounts.value = listAccounts()
}

/** 其他标签页登录 / 退出会写 localStorage，本标签页同步刷新列表 */
function handleStorage(event: StorageEvent): void {
  if (event.key === null || event.key === 'yzt_accounts') refresh()
}

onMounted(() => {
  refresh()
  window.addEventListener('storage', handleStorage)
})

onUnmounted(() => {
  window.removeEventListener('storage', handleStorage)
})

/** 切换本标签页账号：只换本标签页，其他标签页的登录状态不受影响 */
function switchTo(account: AccountEntry): void {
  if (account.active) return
  if (!authStore.switchTo(account.id)) {
    ElMessage.error('该账号已失效，请重新登录')
    refresh()
    return
  }
  // 学期视角是标签页级的，换账号后重新按该账号可选的学期初始化
  termStore.reset()
  ElMessage.success(`已切换到 ${accountName(account.user)}`)
  // 整页跳转：清空上一个账号的所有页面状态，避免把教师数据带进学生视图
  window.location.href = ROLE_HOME[account.user.role] ?? '/'
}

/** 新标签页登录另一个账号：新标签页有独立的 sessionStorage，不会顶掉当前账号 */
function openLoginTab(): void {
  window.open('/login', '_blank', 'noopener')
}

async function handleLogout(): Promise<void> {
  try {
    await authStore.logout()
    termStore.reset()
    ElMessage.success('已退出当前账号')
    router.push('/login')
  } catch {
    ElMessage.error('退出登录失败')
  }
}

/** 下拉展开时重新读取账号池（其他标签页可能刚登录/退出） */
function handleVisibleChange(visible: boolean): void {
  if (visible) refresh()
}

/** 仅从本机账号池移除某个非当前账号（清理演示账号时用） */
function forgetAccount(account: AccountEntry): void {
  if (account.active) return
  if (!removeAccount(account.id)) {
    ElMessage.error('移除失败，请刷新后重试')
    return
  }
  refresh()
  ElMessage.success(`已从账号列表移除 ${accountName(account.user)}`)
}
</script>

<template>
  <el-dropdown trigger="click" @visible-change="handleVisibleChange">
    <div class="account-switcher__trigger">
      <span class="account-switcher__name">{{ currentName }}</span>
      <el-tag size="small" :type="roleTagType" class="account-switcher__role">
        {{ roleLabel }}
      </el-tag>
      <el-icon class="account-switcher__arrow"><ArrowDown /></el-icon>
    </div>

    <template #dropdown>
      <el-dropdown-menu class="account-switcher__menu">
        <div class="account-switcher__section">已登录账号</div>
        <el-dropdown-item
          v-for="account in accounts"
          :key="account.id"
          :disabled="account.active"
          @click="switchTo(account)"
        >
          <div class="account-switcher__item">
            <div class="account-switcher__item-main">
              <span class="account-switcher__item-name">{{ accountName(account.user) }}</span>
              <span class="account-switcher__item-meta">
                {{ RoleLabels[account.user.role] ?? account.user.role }} ·
                {{ account.user.username }}
              </span>
            </div>
            <el-icon v-if="account.active" class="account-switcher__active">
              <CircleCheck />
            </el-icon>
            <span
              v-else
              class="account-switcher__forget"
              title="从本机账号列表移除"
              @click.stop="forgetAccount(account)"
              >移除</span
            >
          </div>
        </el-dropdown-item>

        <el-dropdown-item divided @click="openLoginTab">
          <el-icon><Plus /></el-icon>
          <span>在新标签页登录其他账号</span>
        </el-dropdown-item>
        <el-dropdown-item @click="handleLogout">
          <el-icon><SwitchButton /></el-icon>
          <span>退出当前账号</span>
        </el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
</template>

<style lang="scss" scoped>
.account-switcher {
  &__trigger {
    display: flex;
    align-items: center;
    gap: $spacing-xs;
    padding: $spacing-xs $spacing-sm;
    border-radius: $radius-sm;
    cursor: pointer;
    transition: background 0.2s;

    &:hover {
      background: $color-bg-page;
    }
  }

  &__name {
    font-size: 14px;
    color: $color-text-primary;
    max-width: 120px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__arrow {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__menu {
    min-width: 220px;
  }

  &__section {
    padding: $spacing-xs $spacing-md;
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__item {
    display: flex;
    align-items: center;
    gap: $spacing-sm;
    width: 100%;
  }

  &__item-main {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-width: 0;
  }

  &__item-name {
    font-size: 14px;
    color: $color-text-primary;
  }

  &__item-meta {
    font-size: 12px;
    color: $color-text-secondary;
  }

  &__active {
    color: $color-success;
  }

  &__forget {
    font-size: 12px;
    color: $color-text-placeholder;

    &:hover {
      color: $color-danger;
    }
  }
}
</style>
