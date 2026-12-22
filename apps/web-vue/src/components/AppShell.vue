<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Badge, Button, Dropdown, Tooltip, useColorScheme } from 'frappe-ui'
import {
  BookOpen,
  FlaskConical,
  Home,
  LogOut,
  Menu,
  Moon,
  Sun,
  X,
} from '@lucide/vue'
import { authState, signOut } from '@/stores/auth'
import ConnectionNotice from './ConnectionNotice.vue'

defineProps<{
  breadcrumb?: string
}>()

const route = useRoute()
const router = useRouter()
const mobileOpen = ref(false)
const { resolvedColorScheme, toggleColorScheme } = useColorScheme()

const isDark = computed(() => resolvedColorScheme.value === 'dark')
const userEmail = computed(() => authState.user?.email || '')
const userInitials = computed(() => {
  if (!userEmail.value) return 'G'
  return userEmail.value.slice(0, 2).toUpperCase()
})

const navItems = [
  { label: 'My courses', to: '/', icon: Home, match: (path: string) => path === '/' || path.startsWith('/courses/') },
  { label: 'Engineering Lab', to: '/engineering-lab', icon: FlaskConical, match: (path: string) => path.startsWith('/engineering-lab') },
  { label: 'Overview', to: '/welcome', icon: BookOpen, match: (path: string) => path === '/welcome' },
]

const accountOptions = computed(() => {
  if (!authState.user) {
    return [{ label: 'Sign in', onClick: () => router.push('/auth') }]
  }
  return [
    { label: userEmail.value || 'Account', onClick: () => {} },
    { label: 'Sign out', onClick: handleSignOut },
  ]
})

async function handleSignOut() {
  const ok = await signOut()
  if (ok) {
    mobileOpen.value = false
    router.replace('/auth')
  }
}

function go(path: string) {
  mobileOpen.value = false
  router.push(path)
}
</script>

<template>
  <div class="shell">
    <a class="skip-link" href="#main-content">Skip to content</a>

    <aside class="sidebar" aria-label="Primary navigation">
      <button type="button" class="brand" @click="go(authState.user ? '/' : '/welcome')">
        <img src="/campus-mark.svg" alt="" width="24" height="24" />
        <span>CampusAI</span>
      </button>

      <nav class="side-nav">
        <button
          v-for="item in navItems"
          :key="item.to"
          type="button"
          class="side-item"
          :data-active="item.match(route.path)"
          :aria-current="item.match(route.path) ? 'page' : undefined"
          @click="go(item.to)"
        >
          <component :is="item.icon" :size="16" />
          <span>{{ item.label }}</span>
        </button>
      </nav>

      <div class="sidebar-footer">
        <Badge theme="gray" variant="subtle" label="Frappe UI" />
        <div class="footer-actions">
          <Tooltip :text="isDark ? 'Switch to light mode' : 'Switch to dark mode'">
            <Button
              variant="ghost"
              :aria-label="isDark ? 'Switch to light mode' : 'Switch to dark mode'"
              @click="toggleColorScheme"
            >
              <template #icon>
                <Sun v-if="isDark" :size="16" />
                <Moon v-else :size="16" />
              </template>
            </Button>
          </Tooltip>
          <Button
            v-if="authState.user"
            variant="ghost"
            aria-label="Sign out"
            @click="handleSignOut"
          >
            <template #icon>
              <LogOut :size="16" />
            </template>
          </Button>
        </div>
        <div v-if="authState.user" class="account-row">
          <span class="avatar" aria-hidden="true">{{ userInitials }}</span>
          <span class="account-email" :title="userEmail">{{ userEmail }}</span>
        </div>
        <Button v-else variant="subtle" label="Sign in" class="w-full" @click="go('/auth')" />
      </div>
    </aside>

    <div class="shell-main">
      <header class="topbar">
        <div class="topbar-left">
          <Button
            class="mobile-menu-btn"
            variant="ghost"
            :aria-label="mobileOpen ? 'Close navigation' : 'Open navigation'"
            :aria-expanded="mobileOpen"
            @click="mobileOpen = !mobileOpen"
          >
            <template #icon>
              <X v-if="mobileOpen" :size="18" />
              <Menu v-else :size="18" />
            </template>
          </Button>
          <button type="button" class="mobile-brand" @click="go(authState.user ? '/' : '/welcome')">
            <img src="/campus-mark.svg" alt="" width="22" height="22" />
            <span>CampusAI</span>
          </button>
          <span class="breadcrumb">{{ breadcrumb || route.meta.title || 'Workspace' }}</span>
        </div>

        <div class="topbar-right">
          <Tooltip :text="isDark ? 'Light mode' : 'Dark mode'">
            <Button
              variant="ghost"
              :aria-label="isDark ? 'Switch to light mode' : 'Switch to dark mode'"
              @click="toggleColorScheme"
            >
              <template #icon>
                <Sun v-if="isDark" :size="16" />
                <Moon v-else :size="16" />
              </template>
            </Button>
          </Tooltip>
          <Dropdown :options="accountOptions" placement="bottom-end">
            <template #default>
              <Button variant="outline" :label="authState.user ? userInitials : 'Account'" />
            </template>
          </Dropdown>
        </div>
      </header>

      <nav v-if="mobileOpen" class="mobile-drawer" aria-label="Mobile navigation">
        <button
          v-for="item in navItems"
          :key="item.to"
          type="button"
          class="side-item"
          :data-active="item.match(route.path)"
          @click="go(item.to)"
        >
          <component :is="item.icon" :size="16" />
          <span>{{ item.label }}</span>
        </button>
        <Button
          v-if="authState.user"
          variant="subtle"
          theme="red"
          label="Sign out"
          class="mt-2 w-full"
          @click="handleSignOut"
        />
        <Button
          v-else
          variant="solid"
          label="Sign in"
          class="mt-2 w-full"
          @click="go('/auth')"
        />
      </nav>

      <main id="main-content" tabindex="-1" class="shell-content">
        <ConnectionNotice />
        <slot />
      </main>
    </div>
  </div>
</template>

<style scoped>
.shell {
  display: grid;
  grid-template-columns: 232px minmax(0, 1fr);
  min-height: 100vh;
  background: var(--surface-gray-1);
  color: var(--ink-gray-9);
}

.sidebar {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding: 16px 12px;
  background: var(--surface-base);
  border-right: 1px solid var(--outline-gray-1);
  position: sticky;
  top: 0;
  height: 100vh;
}

.brand,
.mobile-brand {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  border: 0;
  background: transparent;
  color: var(--ink-gray-9);
  font-size: 16px;
  font-weight: 650;
  letter-spacing: -0.025em;
  cursor: pointer;
  padding: 6px 8px;
  border-radius: 8px;
  text-align: left;
}

.brand:hover,
.mobile-brand:hover {
  background: var(--surface-gray-2);
}

.side-nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.side-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--ink-gray-6);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  text-align: left;
  transition: background-color 0.12s ease, color 0.12s ease;
}

.side-item:hover {
  background: var(--surface-gray-2);
  color: var(--ink-gray-9);
}

.side-item[data-active='true'] {
  background: var(--surface-gray-2);
  color: var(--ink-gray-9);
  font-weight: 600;
}

.sidebar-footer {
  margin-top: auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px solid var(--outline-gray-1);
}

.footer-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}

.account-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.avatar {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  border-radius: 999px;
  background: var(--surface-gray-2);
  color: var(--ink-gray-8);
  font-size: 11px;
  font-weight: 600;
  flex: none;
}

.account-email {
  font-size: 12px;
  color: var(--ink-gray-6);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.shell-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  height: 54px;
  padding: 0 20px;
  background: var(--surface-base);
  border-bottom: 1px solid var(--outline-gray-1);
}

.topbar-left,
.topbar-right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.breadcrumb {
  font-size: 14px;
  font-weight: 550;
  color: var(--ink-gray-8);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mobile-menu-btn,
.mobile-brand,
.mobile-drawer {
  display: none;
}

.shell-content {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px 20px 48px;
}

@media (max-width: 820px) {
  .shell {
    grid-template-columns: minmax(0, 1fr);
  }

  .sidebar {
    display: none;
  }

  .mobile-menu-btn {
    display: inline-flex;
  }

  .mobile-brand {
    display: inline-flex;
    padding: 4px;
  }

  .breadcrumb {
    display: none;
  }

  .topbar {
    padding: 0 12px;
  }

  .mobile-drawer {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 12px;
    background: var(--surface-base);
    border-bottom: 1px solid var(--outline-gray-1);
  }

  .shell-content {
    padding: 20px 14px 40px;
  }
}
</style>
