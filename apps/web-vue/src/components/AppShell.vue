<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Avatar, Button, Dropdown, Tooltip, useColorScheme } from 'frappe-ui'
import {
  BookOpen,
  Clock,
  FlaskConical,
  Home,
  LogOut,
  Menu,
  Moon,
  Plus,
  Sun,
  X,
} from '@lucide/vue'
import { authState, signOut } from '@/stores/auth'
import { coursesState, markCourseOpened } from '@/stores/courses'
import type { Course } from '@/lib/api'
import { courseTone } from '@/lib/dashboard.mjs'
import ConnectionNotice from './ConnectionNotice.vue'

const props = defineProps<{
  breadcrumb?: string
  activeCourse?: Course
  activeSection?: 'all' | 'recent'
}>()

const emit = defineEmits<{
  'create-course': []
  'select-section': [section: 'all' | 'recent']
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

const isDashboard = computed(() => route.name === 'dashboard')
const currentSection = computed<'all' | 'recent'>(() => {
  if (props.activeSection) return props.activeSection
  return route.query.section === 'recent' ? 'recent' : 'all'
})

const sidebarCourses = computed(() => {
  if (!authState.user) return []
  const byId = new Map(coursesState.courses.map(c => [c.id, c]))
  if (props.activeCourse?.user_id === authState.user.id) {
    byId.set(props.activeCourse.id, props.activeCourse)
  }
  const ordered = coursesState.recentIds
    .map(id => byId.get(id))
    .filter((c): c is NonNullable<typeof c> => Boolean(c))
  const seen = new Set(ordered.map(c => c.id))
  for (const c of byId.values()) {
    if (!seen.has(c.id)) ordered.push(c)
  }
  return ordered.slice(0, 8)
})

const accountOptions = computed(() => {
  if (!authState.user) {
    return [{ label: 'Sign in', onClick: () => router.push('/auth') }]
  }
  return [
    {
      group: 'Account',
      options: [
        { label: userEmail.value || 'Signed in', disabled: true },
        { label: isDark.value ? 'Light mode' : 'Dark mode', icon: isDark.value ? Sun : Moon, onClick: toggleColorScheme },
        { label: 'Sign out', icon: LogOut, theme: 'red' as const, onClick: handleSignOut },
      ],
    },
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

function goSection(section: 'all' | 'recent') {
  mobileOpen.value = false
  if (isDashboard.value) {
    emit('select-section', section)
    if (section === 'recent') {
      router.replace({ path: '/', query: { section: 'recent' } })
    } else {
      router.replace({ path: '/' })
    }
  } else {
    router.push(section === 'recent' ? { path: '/', query: { section: 'recent' } } : '/')
  }
}

function openCourse(courseId: string) {
  mobileOpen.value = false
  if (authState.user?.id) {
    markCourseOpened(authState.user.id, courseId)
  }
  router.push(`/courses/${encodeURIComponent(courseId)}`)
}

function handleNewCourse() {
  mobileOpen.value = false
  if (isDashboard.value) {
    emit('create-course')
  } else {
    router.push({ path: '/', query: { action: 'new' } })
  }
}

const utilityItems = [
  { label: 'Engineering Lab', to: '/engineering-lab', icon: FlaskConical, match: (path: string) => path.startsWith('/engineering-lab') },
  { label: 'Overview', to: '/welcome', icon: BookOpen, match: (path: string) => path === '/welcome' },
]

function toneDotClass(courseId: string) {
  const tone = courseTone(courseId)
  return `tone-dot tone-dot--${tone}`
}
</script>

<template>
  <div class="shell">
    <a class="skip-link" href="#main-content">Skip to content</a>

    <aside class="sidebar" aria-label="Primary navigation">
      <button type="button" class="brand" @click="go(authState.user ? '/' : '/welcome')">
        <img src="/campus-mark.svg" alt="" width="22" height="22" />
        <span>CampusAI</span>
      </button>

      <div class="nav-scroll">
        <div v-if="authState.user" class="nav-group">
          <div class="nav-label">Workspace</div>
          <nav class="side-nav" aria-label="Workspace views">
            <button
              type="button"
              class="side-item"
              :data-active="isDashboard && currentSection === 'all'"
              :aria-current="isDashboard && currentSection === 'all' ? 'page' : undefined"
              @click="goSection('all')"
            >
              <Home :size="15" />
              <span>My courses</span>
            </button>
            <button
              type="button"
              class="side-item"
              :data-active="isDashboard && currentSection === 'recent'"
              :aria-current="isDashboard && currentSection === 'recent' ? 'page' : undefined"
              @click="goSection('recent')"
            >
              <Clock :size="15" />
              <span>Recently opened</span>
            </button>
          </nav>
        </div>

        <div v-if="authState.user" class="nav-group">
          <div class="nav-label-row">
            <span class="nav-label">Courses</span>
            <Tooltip text="New course">
              <Button
                variant="ghost"
                size="sm"
                aria-label="New course"
                @click="handleNewCourse"
              >
                <template #icon>
                  <Plus :size="14" />
                </template>
              </Button>
            </Tooltip>
          </div>
          <nav v-if="sidebarCourses.length" class="side-nav" aria-label="Courses">
            <button
              v-for="course in sidebarCourses"
              :key="course.id"
              type="button"
              class="side-item side-item--course"
              :data-active="route.params.courseId === course.id"
              :aria-current="route.params.courseId === course.id ? 'page' : undefined"
              :title="course.name"
              @click="openCourse(course.id)"
            >
              <span :class="toneDotClass(course.id)" aria-hidden="true" />
              <span class="min-w-0">
                <span class="block truncate">{{ course.name }}</span>
                <span v-if="course.code" class="course-code block truncate">{{ course.code }}</span>
              </span>
            </button>
          </nav>
          <p v-else-if="isDashboard && !coursesState.loading" class="nav-empty">
            No courses yet
          </p>
        </div>

        <div class="nav-group">
          <div class="nav-label">Explore</div>
          <nav class="side-nav" aria-label="Additional links">
            <button
              v-for="item in utilityItems"
              :key="item.to"
              type="button"
              class="side-item"
              :data-active="item.match(route.path)"
              :aria-current="item.match(route.path) ? 'page' : undefined"
              @click="go(item.to)"
            >
              <component :is="item.icon" :size="15" />
              <span>{{ item.label }}</span>
            </button>
          </nav>
        </div>
      </div>

      <div class="sidebar-footer">
        <div v-if="authState.user" class="account-row">
          <Avatar :label="userInitials" size="sm" theme="gray" shape="circle" />
          <span class="account-email" :title="userEmail">{{ userEmail }}</span>
          <Tooltip text="Sign out">
            <Button
              variant="ghost"
              size="sm"
              aria-label="Sign out"
              @click="handleSignOut"
            >
              <template #icon>
                <LogOut :size="14" />
              </template>
            </Button>
          </Tooltip>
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
            <img src="/campus-mark.svg" alt="" width="20" height="20" />
            <span>CampusAI</span>
          </button>
          <span class="breadcrumb">{{ breadcrumb || route.meta.title || 'Workspace' }}</span>
        </div>

        <div class="topbar-right">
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
          <Dropdown :options="accountOptions" side="bottom" align="end">
            <template #default>
              <Button variant="outline" size="sm" :label="authState.user ? userInitials : 'Account'" />
            </template>
          </Dropdown>
        </div>
      </header>

      <nav v-if="mobileOpen" class="mobile-drawer" aria-label="Mobile navigation">
        <template v-if="authState.user">
          <button
            type="button"
            class="side-item"
            :data-active="isDashboard && currentSection === 'all'"
            @click="goSection('all')"
          >
            <Home :size="15" />
            <span>My courses</span>
          </button>
          <button
            type="button"
            class="side-item"
            :data-active="isDashboard && currentSection === 'recent'"
            @click="goSection('recent')"
          >
            <Clock :size="15" />
            <span>Recently opened</span>
          </button>
          <div v-if="sidebarCourses.length" class="mobile-course-list">
            <div class="nav-label px-2 pb-1 pt-2">Courses</div>
            <button
              v-for="course in sidebarCourses.slice(0, 6)"
              :key="course.id"
              type="button"
              class="side-item side-item--course"
              :title="course.name"
              :aria-current="route.params.courseId === course.id ? 'page' : undefined"
              :data-active="route.params.courseId === course.id"
              @click="openCourse(course.id)"
            >
              <span :class="toneDotClass(course.id)" aria-hidden="true" />
              <span class="min-w-0">
                <span class="block truncate">{{ course.name }}</span>
                <span v-if="course.code" class="course-code block truncate">{{ course.code }}</span>
              </span>
            </button>
          </div>
        </template>
        <div class="mobile-utility">
          <button
            v-for="item in utilityItems"
            :key="item.to"
            type="button"
            class="side-item"
            :data-active="item.match(route.path)"
            @click="go(item.to)"
          >
            <component :is="item.icon" :size="15" />
            <span>{{ item.label }}</span>
          </button>
        </div>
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

      <main id="main-content" tabindex="-1" class="shell-content" :class="{ 'shell-content--study': route.name === 'course' }">
        <ConnectionNotice />
        <slot />
      </main>
    </div>
  </div>
</template>

<style scoped>
.shell {
  display: grid;
  grid-template-columns: 228px minmax(0, 1fr);
  min-height: 100vh;
  background: var(--surface-gray-1);
  color: var(--ink-gray-9);
}

.sidebar {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px 10px 12px;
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
  font-size: 15px;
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

.nav-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding-top: 4px;
}

.nav-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.nav-label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-right: 2px;
}

.nav-label {
  padding: 0 8px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--ink-gray-6);
}

.nav-empty {
  margin: 2px 8px 0;
  font-size: 12px;
  color: var(--ink-gray-6);
}

.side-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.side-item {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  min-width: 0;
  padding: 7px 9px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--ink-gray-6);
  font-size: 13.5px;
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

.side-item--course {
  color: var(--ink-gray-8);
  font-size: 13px;
  padding: 6px 9px;
}

.course-code {
  font-size: 11.5px;
  font-weight: 400;
  color: var(--ink-gray-6);
}

.tone-dot {
  width: 7px;
  height: 7px;
  border-radius: 999px;
  flex: none;
}

.tone-dot--blue {
  background: var(--ink-blue-6, #2563eb);
}

.tone-dot--green {
  background: var(--ink-green-6, #16a34a);
}

.tone-dot--amber {
  background: var(--ink-amber-6, #d97706);
}

.tone-dot--violet {
  background: var(--ink-violet-6, #7c3aed);
}

.sidebar-footer {
  padding-top: 10px;
  border-top: 1px solid var(--outline-gray-1);
}

.account-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 2px 4px;
}

.account-email {
  flex: 1;
  min-width: 0;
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
  height: 52px;
  padding: 0 22px;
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
  font-size: 13.5px;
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
  padding: 24px 22px 48px;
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
    gap: 2px;
    padding: 10px 12px 14px;
    background: var(--surface-base);
    border-bottom: 1px solid var(--outline-gray-1);
  }

  .mobile-course-list,
  .mobile-utility {
    margin-top: 6px;
    padding-top: 6px;
    border-top: 1px solid var(--outline-gray-1);
  }

  .shell-content {
    padding: 18px 14px 40px;
  }
}
.shell-content--study {
  padding-bottom: 0;
}
</style>
