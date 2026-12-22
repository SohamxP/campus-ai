<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { Button, Tooltip, useColorScheme } from 'frappe-ui'
import { Menu, Moon, Sun, X } from '@lucide/vue'
import { authState } from '@/stores/auth'
import ConnectionNotice from './ConnectionNotice.vue'

defineProps<{
  compact?: boolean
}>()

const route = useRoute()
const router = useRouter()
const menuOpen = ref(false)
const { resolvedColorScheme, toggleColorScheme } = useColorScheme()
const isDark = computed(() => resolvedColorScheme.value === 'dark')

function go(path: string) {
  menuOpen.value = false
  router.push(path)
}
</script>

<template>
  <div class="public-shell">
    <a class="skip-link" href="#main-content">Skip to content</a>

    <header class="public-header">
      <div class="public-container header-inner">
        <RouterLink to="/welcome" class="brand" @click="menuOpen = false">
          <img src="/campus-mark.svg" alt="" width="24" height="24" />
          <span>CampusAI</span>
        </RouterLink>

        <nav class="desktop-nav" aria-label="Primary navigation">
          <RouterLink
            to="/welcome#workflow"
            class="nav-link"
          >
            Workflow
          </RouterLink>
          <RouterLink
            to="/welcome#preview"
            class="nav-link"
          >
            Preview
          </RouterLink>
          <RouterLink
            to="/engineering-lab"
            class="nav-link"
            :data-active="route.path.startsWith('/engineering-lab')"
          >
            Engineering Lab
          </RouterLink>
        </nav>

        <div class="header-actions">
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
          <template v-if="authState.user">
            <Button variant="solid" label="Open courses" class="desktop-only" @click="go('/')" />
          </template>
          <template v-else>
            <Button variant="ghost" label="Sign in" class="desktop-only" @click="go('/auth')" />
            <Button variant="solid" label="Get started" class="desktop-only" @click="go('/auth?mode=signup')" />
          </template>
          <Button
            class="mobile-only"
            variant="ghost"
            :aria-label="menuOpen ? 'Close menu' : 'Open menu'"
            :aria-expanded="menuOpen"
            @click="menuOpen = !menuOpen"
          >
            <template #icon>
              <X v-if="menuOpen" :size="18" />
              <Menu v-else :size="18" />
            </template>
          </Button>
        </div>
      </div>

      <nav v-if="menuOpen" class="mobile-menu" aria-label="Mobile navigation">
        <div class="public-container mobile-menu-inner">
          <RouterLink to="/welcome#workflow" class="mobile-link" @click="menuOpen = false">Workflow</RouterLink>
          <RouterLink to="/welcome#preview" class="mobile-link" @click="menuOpen = false">Preview</RouterLink>
          <RouterLink to="/engineering-lab" class="mobile-link" @click="menuOpen = false">Engineering Lab</RouterLink>
          <div class="mobile-menu-actions">
            <template v-if="authState.user">
              <Button variant="solid" label="Open courses" class="w-full" @click="go('/')" />
            </template>
            <template v-else>
              <Button variant="outline" label="Sign in" class="w-full" @click="go('/auth')" />
              <Button variant="solid" label="Get started" class="w-full" @click="go('/auth?mode=signup')" />
            </template>
          </div>
        </div>
      </nav>
    </header>

    <main id="main-content" tabindex="-1" class="public-main" :class="{ 'public-main--compact': compact }">
      <div class="public-container">
        <ConnectionNotice />
      </div>
      <slot />
    </main>

    <footer class="public-footer">
      <div class="public-container footer-inner">
        <div class="footer-brand">
          <img src="/campus-mark.svg" alt="" width="20" height="20" />
          <span class="footer-wordmark">CampusAI</span>
          <span class="footer-note">Grounded study workspace for course PDFs.</span>
        </div>
        <div class="footer-links">
          <RouterLink to="/engineering-lab" class="footer-link">Engineering Lab</RouterLink>
          <RouterLink to="/auth" class="footer-link">Sign in</RouterLink>
          <RouterLink to="/auth?mode=signup" class="footer-link">Create account</RouterLink>
        </div>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.public-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--surface-gray-1);
  color: var(--ink-gray-9);
}

.public-container {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 0 24px;
}

.public-header {
  position: sticky;
  top: 0;
  z-index: 30;
  background: var(--surface-base);
  border-bottom: 1px solid var(--outline-gray-1);
}

.header-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  height: 60px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  text-decoration: none;
  color: var(--ink-gray-9);
  font-size: 16px;
  font-weight: 650;
  letter-spacing: -0.025em;
  flex: none;
}

.desktop-nav {
  display: flex;
  align-items: center;
  gap: 24px;
}

.nav-link {
  text-decoration: none;
  font-size: 14px;
  font-weight: 500;
  color: var(--ink-gray-6);
  transition: color 0.12s ease;
}

.nav-link:hover,
.nav-link[data-active='true'] {
  color: var(--ink-gray-9);
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.mobile-only {
  display: none;
}

.mobile-menu {
  border-top: 1px solid var(--outline-gray-1);
  background: var(--surface-base);
}

.mobile-menu-inner {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-top: 12px;
  padding-bottom: 16px;
}

.mobile-link {
  padding: 10px 8px;
  border-radius: 6px;
  text-decoration: none;
  color: var(--ink-gray-8);
  font-size: 14px;
  font-weight: 500;
}

.mobile-link:hover {
  background: var(--surface-gray-2);
}

.mobile-menu-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  margin-top: 8px;
}

.public-main {
  flex: 1;
}

.public-main--compact {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 40px 0 64px;
}

.public-footer {
  border-top: 1px solid var(--outline-gray-1);
  background: var(--surface-base);
  padding: 24px 0;
}

.footer-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.footer-brand {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.footer-wordmark {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink-gray-9);
}

.footer-note {
  font-size: 13px;
  color: var(--ink-gray-6);
}

.footer-links {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 20px;
}

.footer-link {
  text-decoration: none;
  font-size: 13px;
  color: var(--ink-gray-6);
}

.footer-link:hover {
  color: var(--ink-gray-9);
}

@media (max-width: 760px) {
  .public-container {
    padding: 0 16px;
  }

  .desktop-nav,
  .desktop-only {
    display: none;
  }

  .mobile-only {
    display: inline-flex;
  }
}
</style>
