import { createRouter, createWebHistory } from 'vue-router'
import MainLayout from '@/layouts/MainLayout.vue'
import { dataCenterTitle } from '@/views/data-provenance/copy'
import { useAppStore, type UserRole } from '@/stores/app'

declare module 'vue-router' {
  interface RouteMeta {
    title?: string
    roles?: UserRole[]
    public?: boolean
  }
}

export const routePermissions: Record<string, UserRole[]> = {
  dashboard: ['enterprise_admin', 'admin'],
  adminWorkspace: ['admin'],
  enterpriseWorkspace: ['enterprise_admin'],
  talentPool: ['enterprise_admin', 'admin'],
  roleApplications: ['enterprise_admin'],
  dataWorkspace: ['enterprise_admin', 'admin'],
  ingestion: ['enterprise_admin', 'admin'],
  dataCenter: ['admin'],
  dataProvenance: ['admin'],
  llmUpdate: ['enterprise_admin', 'admin'],
  emergingRoles: ['enterprise_admin', 'admin'],
  jobDetail: ['candidate', 'enterprise_admin', 'admin'],
  evolution: ['enterprise_admin', 'admin'],
  graph: ['candidate', 'enterprise_admin', 'admin'],
  graphAgent: ['enterprise_admin', 'admin'],
  graphGovernance: ['admin'],
  skillWeights: ['admin'],
  resumes: ['candidate'],
  matching: ['candidate'],
  careerPath: ['candidate'],
  reviews: ['admin'],
}

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/login/LoginView.vue'),
      meta: { title: '登录', public: true },
    },
    {
      path: '/',
      component: MainLayout,
      redirect: '/dashboard',
      children: [
        { path: 'dashboard', name: 'dashboard', component: () => import('@/views/dashboard/DashboardView.vue'), meta: { title: '系统总览', roles: routePermissions.dashboard } },
        { path: 'admin', name: 'adminWorkspace', component: () => import('@/views/admin/AdminWorkspaceView.vue'), meta: { title: '专家治理台', roles: routePermissions.adminWorkspace } },
        { path: 'talent-pool', name: 'talentPool', component: () => import('@/views/enterprise/TalentPoolView.vue'), meta: { title: '人才库', roles: routePermissions.talentPool },
          children: [{ path: ':resumeId', name: 'talentCandidate', props: true,
            component: () => import('@/views/enterprise/TalentCandidateView.vue'),
            meta: { title: '候选人档案', roles: routePermissions.talentPool } }],
        },
        { path: 'enterprise', name: 'enterpriseWorkspace', component: () => import('@/views/enterprise/EnterpriseWorkspaceView.vue'), meta: { title: '企业人才工作台', roles: routePermissions.enterpriseWorkspace } },
        { path: 'role-applications', name: 'roleApplications', component: () => import('@/views/role-applications/RoleApplicationsView.vue'), meta: { title: '新增岗位申请', roles: routePermissions.roleApplications } },
        {
          path: 'data',
          name: 'dataWorkspace',
          component: () => import('@/views/data-provenance/DataWorkspaceView.vue'),
          meta: { title: dataCenterTitle, roles: routePermissions.dataWorkspace },
          children: [
            { path: '', name: 'dataCenter', component: () => import('@/views/data-provenance/DataCenterView.vue'), meta: { roles: routePermissions.dataCenter } },
            { path: 'ingestion', name: 'ingestion', component: () => import('@/views/ingestion/IngestionView.vue'), meta: { roles: routePermissions.ingestion } },
            { path: 'llm-update', name: 'llmUpdate', component: () => import('@/views/llm-update/LlmUpdateView.vue'), meta: { roles: routePermissions.llmUpdate } },
            {
              path: 'tasks',
              name: 'dataTasks',
              component: () => import('@/views/data-provenance/DataTasksView.vue'),
              children: [
                {
                  path: '/data/provenance',
                  name: 'dataProvenance',
                  props: (route) => ({ requestedBatchId: typeof route.query.batch === 'string' ? route.query.batch : undefined }),
                  component: () => import('@/views/data-provenance/DataProvenanceView.vue'),
                  meta: { roles: routePermissions.dataProvenance },
                },
              ],
            },
          ],
        },
        { path: 'emerging-roles', name: 'emergingRoles', component: () => import('@/views/emerging-roles/EmergingRolesView.vue'), meta: { title: '新岗位雷达', roles: routePermissions.emergingRoles } },
        { path: 'jobs/:jobId', name: 'jobDetail', component: () => import('@/views/jobs/JobDetailView.vue'), meta: { title: '岗位详情', roles: routePermissions.jobDetail } },
        { path: 'evolution', name: 'evolution', component: () => import('@/views/evolution/EvolutionView.vue'), meta: { title: '岗位能力演化', roles: routePermissions.evolution } },
        { path: 'graph', name: 'graph', component: () => import('@/views/graph/GraphView.vue'), meta: { title: '全景能力图谱', roles: routePermissions.graph } },
        { path: 'graph-agent', name: 'graphAgent', component: () => import('@/views/graph-agent/GraphAgentView.vue'), meta: { title: '图谱 Agent', roles: routePermissions.graphAgent } },
        { path: 'skill-weights', name: 'skillWeights', component: () => import('@/views/skill-weights/WeightCenter.vue'), meta: { title: '技能权重动态更新中心', roles: routePermissions.skillWeights } },
        { path: 'graph-governance', name: 'graphGovernance', component: () => import('@/views/graph-governance/GraphGovernanceView.vue'), meta: { title: '图谱治理', roles: routePermissions.graphGovernance } },
        { path: 'resumes', name: 'resumes', component: () => import('@/views/resumes/ResumesView.vue'), meta: { title: '简历解析', roles: routePermissions.resumes } },
        { path: 'matching', name: 'matching', component: () => import('@/views/matching/MatchingView.vue'), meta: { title: '人岗匹配', roles: routePermissions.matching } },
        { path: 'career-path', name: 'careerPath', component: () => import('@/views/career-path/CareerPathView.vue'), meta: { title: '路径规划', roles: routePermissions.careerPath } },
        { path: 'reviews', name: 'reviews', component: () => import('@/views/reviews/ReviewsView.vue'), meta: { title: '专家审核', roles: routePermissions.reviews } },
      ],
    },
    { path: '/:pathMatch(.*)*', redirect: '/login' },
  ],
})

router.beforeEach(async (to) => {
  const appStore = useAppStore()
  await appStore.restoreSession()
  if (to.meta.public) {
    return appStore.isAuthenticated ? appStore.homePath : true
  }

  if (!appStore.isAuthenticated || !appStore.activeRole) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }

  if (to.name === 'dataCenter' && appStore.activeRole === 'enterprise_admin') {
    return { name: 'ingestion', query: to.query, hash: to.hash }
  }
  if (to.name === 'dataTasks' && appStore.activeRole === 'admin') {
    return { name: 'dataProvenance', query: to.query, hash: to.hash }
  }
  if (['resumes', 'matching', 'careerPath'].includes(String(to.name)) && appStore.activeRole !== 'candidate') {
    return { name: 'talentPool' }
  }
  const roles = to.meta.roles
  if (roles && !roles.includes(appStore.activeRole)) {
    return appStore.homePath
  }

  return true
})

router.afterEach((to) => {
  document.title = `${String(to.meta.title ?? '工作台')} · RolePulse`
})

export default router
