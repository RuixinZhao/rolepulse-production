import { apiDelete, apiGet, apiPost, mockOrRequest, wait } from './client'

export type BackendRole = 'ROLE_USER' | 'ROLE_HR' | 'ROLE_EXPERT' | 'ROLE_ADMIN'
export type LoginType = 'personal' | 'organization'

export interface AuthUser {
  id: string
  display_name: string
  account: string
  account_type: 'email' | 'phone'
  role: BackendRole
  enterprise_id: string | null
  must_change_password: boolean
}

export interface AuthSession {
  id: string
  current?: boolean
  remember_me?: boolean
  client_ip?: string | null
  device?: string
  created_at?: string
  last_active_at?: string
  expires_at: string
}

interface AuthResult {
  user: AuthUser
  session: AuthSession
}

export interface LoginPayload {
  account: string
  password: string
  login_type: LoginType
  remember_me: boolean
}

export interface RegisterPayload {
  account: string
  password: string
  display_name: string
  consent: boolean
}

const mockSessionKey = 'rolepulse-mock-user'

function readMockUser(): AuthUser | null {
  if (typeof window === 'undefined') return null
  const value = window.sessionStorage.getItem(mockSessionKey)
  if (!value) return null
  try {
    return JSON.parse(value) as AuthUser
  } catch {
    window.sessionStorage.removeItem(mockSessionKey)
    return null
  }
}

function writeMockUser(user: AuthUser | null) {
  if (typeof window === 'undefined') return
  if (user) window.sessionStorage.setItem(mockSessionKey, JSON.stringify(user))
  else window.sessionStorage.removeItem(mockSessionKey)
}

let mockUser: AuthUser | null = readMockUser()

function mockAccountType(account: string): 'email' | 'phone' {
  return account.includes('@') ? 'email' : 'phone'
}

function mockOrganizationRole(account: string): BackendRole {
  if (account.toLowerCase().includes('admin')) return 'ROLE_ADMIN'
  return 'ROLE_HR'
}

function createMockResult(user: AuthUser, rememberMe: boolean): AuthResult {
  mockUser = user
  writeMockUser(user)
  return {
    user,
    session: {
      id: `mock-session-${user.id}`,
      expires_at: new Date(Date.now() + (rememberMe ? 14 : 1) * 24 * 60 * 60 * 1000).toISOString(),
    },
  }
}

export async function loginAccount(payload: LoginPayload): Promise<AuthResult> {
  return mockOrRequest(
    async () => {
      await wait(240)
      const account = payload.account.trim()
      if (!account || payload.password.length < 6) throw new Error('账号或密码错误')
      const role = payload.login_type === 'personal' ? 'ROLE_USER' : mockOrganizationRole(account)
      return createMockResult({
        id: `mock-${role.toLowerCase()}`,
        display_name: role === 'ROLE_USER' ? '个人用户' : role === 'ROLE_HR' ? '企业 HR' : '专家管理员',
        account,
        account_type: mockAccountType(account),
        role,
        enterprise_id: role === 'ROLE_HR' ? 'enterprise_demo' : null,
        must_change_password: false,
      }, payload.remember_me)
    },
    () => apiPost<AuthResult>('/auth/login', payload),
  )
}

export async function registerAccount(payload: RegisterPayload): Promise<AuthResult> {
  return mockOrRequest(
    async () => {
      await wait(280)
      if (!payload.consent) throw new Error('请先同意用户协议和隐私政策')
      return createMockResult({
        id: `mock-user-${Date.now()}`,
        display_name: payload.display_name.trim(),
        account: payload.account.trim(),
        account_type: mockAccountType(payload.account),
        role: 'ROLE_USER',
        enterprise_id: null,
        must_change_password: false,
      }, false)
    },
    () => apiPost<AuthResult>('/auth/register', payload),
  )
}

export async function getCurrentUser(): Promise<AuthUser | null> {
  return mockOrRequest(
    async () => {
      mockUser = readMockUser()
      return mockUser
    },
    async () => {
      try {
        return await apiGet<AuthUser>('/auth/me')
      } catch {
        return null
      }
    },
  )
}

export async function logoutAccount(): Promise<void> {
  return mockOrRequest(
    async () => {
      mockUser = null
      writeMockUser(null)
    },
    async () => {
      await apiPost<{ logged_out: boolean }>('/auth/logout')
    },
  )
}

export async function getLoginSessions(): Promise<AuthSession[]> {
  return mockOrRequest(
    async () => [],
    () => apiGet<AuthSession[]>('/auth/sessions'),
  )
}

export async function revokeLoginSession(sessionId: string): Promise<void> {
  return mockOrRequest(
    async () => undefined,
    async () => {
      await apiDelete<{ revoked: boolean }>(`/auth/sessions/${sessionId}`)
    },
  )
}
