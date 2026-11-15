import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { AuthUser } from '@/api/auth'
import router, { routePermissions } from '@/router'
import { useAppStore } from '@/stores/app'

const users: Record<'candidate' | 'enterprise' | 'admin', AuthUser> = {
  candidate: {
    id: 'candidate-1',
    display_name: '候选人',
    account: 'candidate@example.com',
    account_type: 'email',
    role: 'ROLE_USER',
    enterprise_id: null,
    must_change_password: false,
  },
  enterprise: {
    id: 'hr-1',
    display_name: '企业 HR',
    account: 'hr@example.com',
    account_type: 'email',
    role: 'ROLE_HR',
    enterprise_id: 'enterprise-1',
    must_change_password: false,
  },
  admin: {
    id: 'admin-1',
    display_name: '专家管理员',
    account: 'admin@example.com',
    account_type: 'email',
    role: 'ROLE_ADMIN',
    enterprise_id: null,
    must_change_password: false,
  },
}

describe('route permissions', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('redirects an anonymous user to login with the requested path', async () => {
    const store = useAppStore()
    store.sessionChecked = true

    await router.push('/matching')

    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.redirect).toBe('/matching')
  })

  it('sends a signed-in user away from unauthorized routes', async () => {
    const store = useAppStore()
    store.authUser = users.candidate
    store.sessionChecked = true

    await router.push('/reviews')

    expect(router.currentRoute.value.path).toBe('/resumes')
    expect(document.title).toBe('简历解析 · RolePulse')
  })

  it('uses the role-specific home when an authenticated user opens login', async () => {
    const store = useAppStore()
    store.authUser = users.admin
    store.sessionChecked = true

    await router.push('/login')

    expect(router.currentRoute.value.path).toBe('/admin')
    expect(routePermissions.graph).toEqual(['candidate', 'enterprise_admin', 'admin'])
    expect(routePermissions.graphGovernance).toEqual(['admin'])
    expect(routePermissions.dataCenter).toEqual(['admin'])
    await router.push('/data/tasks?batch=task_123')
    expect(router.currentRoute.value.fullPath).toBe('/data/provenance?batch=task_123')
  })

  it.each(['enterprise', 'admin'] as const)('opens only the authorized pool for %s from an old resume link', async (role) => {
    const store = useAppStore()
    store.authUser = users[role]
    store.sessionChecked = true
    await router.push('/resumes?resume=private-id')
    expect(router.currentRoute.value.fullPath).toBe('/talent-pool')
  })

  it('opens data ingestion for HR while preserving the batch permission boundary', async () => {
    const store = useAppStore()
    store.authUser = users.enterprise
    store.sessionChecked = true

    await router.push('/data')
    expect(router.currentRoute.value.name).toBe('ingestion')
    await router.push('/data/tasks')
    expect(router.currentRoute.value.name).toBe('dataTasks')
    await router.push('/data/provenance?batch=task_123')
    expect(router.currentRoute.value.name).toBe('enterpriseWorkspace')
  })
})
