import { createRouter, createWebHistory } from 'vue-router'
import { authState, initAuth } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      name: 'dashboard',
      component: () => import('@/views/DashboardView.vue'),
      meta: { requiresAuth: true, title: 'My courses' },
    },
    {
      path: '/courses/:courseId',
      name: 'course',
      component: () => import('@/views/CourseView.vue'),
      meta: { requiresAuth: true, title: 'Course workspace' },
      props: true,
    },
    {
      path: '/welcome',
      name: 'welcome',
      component: () => import('@/views/LandingView.vue'),
      meta: { title: 'Welcome' },
    },
    {
      path: '/auth',
      name: 'auth',
      component: () => import('@/views/AuthView.vue'),
      meta: { title: 'Sign in' },
    },
    {
      path: '/auth/reset-password',
      name: 'reset-password',
      component: () => import('@/views/AuthView.vue'),
      meta: { title: 'Reset password', resetMode: true },
    },
    {
      path: '/engineering-lab',
      name: 'lab-home',
      component: () => import('@/views/LabView.vue'),
      meta: { title: 'Engineering Lab', labSection: 'overview' },
    },
    {
      path: '/engineering-lab/retrieval',
      name: 'lab-retrieval',
      component: () => import('@/views/LabView.vue'),
      meta: { title: 'Retrieval Lab', labSection: 'retrieval' },
    },
    {
      path: '/engineering-lab/vectors',
      name: 'lab-vectors',
      component: () => import('@/views/LabView.vue'),
      meta: { title: 'Vector Search Lab', labSection: 'vectors' },
    },
    {
      path: '/engineering-lab/ingestion',
      name: 'lab-ingestion',
      component: () => import('@/views/LabView.vue'),
      meta: { title: 'Ingestion Lab', labSection: 'ingestion' },
    },
    {
      path: '/engineering-lab/reliability',
      name: 'lab-reliability',
      component: () => import('@/views/LabView.vue'),
      meta: { title: 'Reliability Lab', labSection: 'reliability' },
    },
    {
      path: '/engineering-lab/architecture',
      name: 'lab-architecture',
      component: () => import('@/views/LabView.vue'),
      meta: { title: 'Architecture Lab', labSection: 'architecture' },
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/welcome',
    },
  ],
})

router.beforeEach(async to => {
  await initAuth()
  if (to.meta.requiresAuth && !authState.user) {
    return {
      path: '/auth',
      query: to.fullPath && to.fullPath !== '/' ? { next: to.fullPath } : undefined,
    }
  }
  return true
})

router.afterEach(to => {
  const pageTitle = typeof to.meta.title === 'string' ? to.meta.title : 'CampusAI'
  document.title = pageTitle === 'CampusAI' ? pageTitle : `${pageTitle} · CampusAI`
})

export default router
