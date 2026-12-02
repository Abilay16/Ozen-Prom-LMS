import { createRouter, createWebHistory } from 'vue-router'
import { appConfig } from '@/services/appConfig'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    // ─── Public site ─────────────────────────────────────
    {
      path: '/',
      component: () => import('@/layouts/PublicLayout.vue'),
      children: [
        { path: '', name: 'home', component: () => import('@/pages/public/HomePage.vue') },
        { path: 'about', name: 'about', component: () => import('@/pages/public/AboutPage.vue') },
        { path: 'services', name: 'services', component: () => import('@/pages/public/ServicesPage.vue') },
        { path: 'contacts', name: 'contacts', component: () => import('@/pages/public/ContactsPage.vue') },
        { path: 'faq', name: 'faq', component: () => import('@/pages/public/FaqPage.vue') },
      ],
    },

    // ─── Auth ─────────────────────────────────────────────
    {
      path: '/login',
      name: 'login',
      component: () => import('@/pages/auth/LoginPage.vue'),
    },

    // ─── Learner cabinet ──────────────────────────────────
    {
      path: '/my',
      component: () => import('@/layouts/LearnerLayout.vue'),
      meta: { requiresAuth: true, role: 'learner' },
      children: [
        { path: '', redirect: '/my/courses' },
        { path: 'courses', name: 'learner-courses', component: () => import('@/pages/learner/MyCoursesPage.vue') },
        { path: 'courses/:id', name: 'learner-course', component: () => import('@/pages/learner/CourseDetailPage.vue') },
        { path: 'test/:attemptId', name: 'learner-test', component: () => import('@/pages/learner/TestPage.vue') },
        { path: 'practice/:id', name: 'learner-practice', component: () => import('@/pages/learner/PracticeTestPage.vue') },
        { path: 'result/:attemptId', name: 'learner-result', component: () => import('@/pages/learner/ResultPage.vue') },
        { path: 'certificates', name: 'learner-certificates', component: () => import('@/pages/learner/CertificatesPage.vue') },
        { path: 'certificates/:id', name: 'learner-certificate-view', component: () => import('@/pages/learner/CertificateViewPage.vue') },
      ],
    },

    // ─── Admin panel ──────────────────────────────────────
    {
      path: '/admin',
      component: () => import('@/layouts/AdminLayout.vue'),
      meta: { requiresAuth: true, role: 'admin' },
      children: [
        { path: '', redirect: '/admin/dashboard' },
        { path: 'dashboard', name: 'admin-dashboard', component: () => import('@/pages/admin/DashboardPage.vue') },
        { path: 'users', name: 'admin-users', component: () => import('@/pages/admin/UsersPage.vue') },
        { path: 'asbr', name: 'admin-asbr', component: () => import('@/pages/admin/AsbrPage.vue') },
        { path: 'organizations', name: 'admin-orgs', component: () => import('@/pages/admin/OrganizationsPage.vue') },
        { path: 'batches', name: 'admin-batches', component: () => import('@/pages/admin/BatchesPage.vue') },
        { path: 'batches/:id', name: 'admin-batch-detail', component: () => import('@/pages/admin/BatchDetailPage.vue') },
        { path: 'courses', name: 'admin-courses', component: () => import('@/pages/admin/CoursesPage.vue') },
        { path: 'courses/:id', name: 'admin-course-detail', component: () => import('@/pages/admin/CourseDetailPage.vue') },
        { path: 'rules', name: 'admin-rules', component: () => import('@/pages/admin/RulesPage.vue') },
        { path: 'disciplines', name: 'admin-disciplines', component: () => import('@/pages/admin/DisciplinesPage.vue') },
        { path: 'positions', name: 'admin-positions', component: () => import('@/pages/admin/PositionsPage.vue') },
        { path: 'progress', name: 'admin-progress', component: () => import('@/pages/admin/ProgressPage.vue') },
        { path: 'renewals', name: 'admin-renewals', component: () => import('@/pages/admin/RenewalsPage.vue') },
        { path: 'exports', name: 'admin-exports', component: () => import('@/pages/admin/ExportsPage.vue') },
        { path: 'protocols', name: 'admin-protocols', component: () => import('@/pages/admin/ProtocolsPage.vue') },
        { path: 'protocols/:id', name: 'admin-protocol-detail', component: () => import('@/pages/admin/ProtocolDetailPage.vue') },
        { path: 'commission', name: 'admin-commission', component: () => import('@/pages/admin/CommissionPage.vue') },
        { path: 'certificates', name: 'admin-certificates', component: () => import('@/pages/admin/CertificatesPage.vue') },
        { path: 'certificates/:id', name: 'admin-certificate-view', component: () => import('@/pages/learner/CertificateViewPage.vue') },
        { path: 'med-exams', name: 'admin-med-exams', component: () => import('@/pages/admin/MedExamsPage.vue') },
      ],
    },

    // ─── Protocol print (standalone, no layout) ──────────
    {
      path: '/admin/protocols/:id/print',
      name: 'admin-protocol-print',
      component: () => import('@/pages/admin/ProtocolPrintView.vue'),
      meta: { requiresAuth: true, role: 'admin' },
    },

    // ─── Certificate print (standalone, no layout) ───────
    {
      path: '/print/certificate/:id',
      name: 'certificate-print',
      component: () => import('@/pages/learner/CertificateViewPage.vue'),
      meta: { requiresAuth: true, printMode: true },
    },

    // ─── Verify certificate (public) ─────────────────────
    {
      path: '/verify/worker/:token',
      name: 'verify-worker',
      component: () => import('@/pages/public/WorkerCardPage.vue'),
    },
    {
      path: '/verify/:id/protocol',
      name: 'verify-protocol',
      component: () => import('@/pages/public/VerifyProtocolPage.vue'),
    },
    {
      path: '/verify/:id',
      name: 'verify',
      component: () => import('@/pages/public/VerifyPage.vue'),
    },

    // ─── 404 ──────────────────────────────────────────────
    { path: '/:pathMatch(.*)*', name: 'not-found', component: () => import('@/pages/NotFoundPage.vue') },
  ],
})

// Pages that commission members are allowed to access
const COMMISSION_ALLOWED = ['/admin/protocols', '/admin/commission', '/admin/certificates']

// Pages a read-only org-viewer admin is allowed to access — everything else
// under /admin (disciplines, courses, exports, admin-users, settings...)
// isn't relevant to a single-organization read-only account, and the
// backend rejects writes for this role anyway even if a link were reachable.
const ORG_VIEWER_ALLOWED = ['/admin/dashboard', '/admin/users', '/admin/batches', '/admin/protocols', '/admin/certificates', '/admin/progress', '/admin/renewals']

router.beforeEach((to, from, next) => {
  const token = localStorage.getItem('access_token')
  const role = localStorage.getItem('role')
  const isCommission = localStorage.getItem('is_commission') === '1'
  const isOrgViewer = localStorage.getItem('is_org_viewer') === '1'

  // Корпоративная установка без публичного сайта учебного центра:
  // главная и «О нас» не нужны — сразу в кабинет или на вход.
  if (!appConfig.public_site_enabled && to.matched[0]?.path === '/') {
    if (token && role === 'admin') return next('/admin')
    if (token && role === 'learner') return next('/my')
    return next('/login')
  }

  // Guard: requires auth
  if (to.meta.requiresAuth) {
    if (!token) {
      return next('/login')
    }
    if (to.meta.role && to.meta.role !== role) {
      return next('/login')
    }
  }

  // Guard: commission members can only access allowed admin pages
  if (role === 'admin' && isCommission && to.path.startsWith('/admin')) {
    // Explicitly block mutation pages even if path prefix matches
    if (to.path === '/admin/protocols/new') {
      return next('/admin/protocols')
    }
    const allowed = COMMISSION_ALLOWED.some(p => to.path.startsWith(p))
    if (!allowed) {
      return next('/admin/protocols')
    }
  }

  // Guard: org viewers only see their own organization's data, on a fixed
  // set of read-only pages.
  if (role === 'admin' && isOrgViewer && to.path.startsWith('/admin')) {
    if (to.path === '/admin/protocols/new') {
      return next('/admin/dashboard')
    }
    const allowed = ORG_VIEWER_ALLOWED.some(p => to.path.startsWith(p))
    // Просмотр — да, создание — нет (/admin/protocols/new совпадает с /admin/protocols).
    if (!allowed || to.path.endsWith('/new')) {
      return next('/admin/dashboard')
    }
  }

  next()
})

router.afterEach(() => {
  sessionStorage.removeItem('chunk_reload_once')
})

// After a deploy, old JS chunk hashes no longer exist on the server, so a
// tab that's been open since before the deploy fails to dynamically import
// a route's chunk (nginx falls back to serving index.html for the missing
// file, which the browser then rejects as invalid JS). Reload once to pick
// up the current build instead of leaving the user stuck on a dead page.
router.onError((error) => {
  const msg = error?.message || ''
  const isChunkLoadError =
    /Failed to fetch dynamically imported module/i.test(msg) ||
    /error loading dynamically imported module/i.test(msg) ||
    /Importing a module script failed/i.test(msg)
  if (isChunkLoadError && !sessionStorage.getItem('chunk_reload_once')) {
    sessionStorage.setItem('chunk_reload_once', '1')
    window.location.reload()
  }
})

export default router
