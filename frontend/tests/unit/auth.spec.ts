import { describe, expect, it } from 'vitest'
import {
  getCurrentUser,
  loginAccount,
  logoutAccount,
  registerAccount,
} from '@/api/auth'

describe('authentication API adapter', () => {
  it('registers only a personal user and restores the mock session', async () => {
    const result = await registerAccount({
      account: 'new-user@example.com',
      password: 'RolePulse2026!',
      display_name: '新用户',
      consent: true,
    })

    expect(result.user.role).toBe('ROLE_USER')
    expect((await getCurrentUser())?.display_name).toBe('新用户')
    await logoutAccount()
    expect(await getCurrentUser()).toBeNull()
  })

  it('derives organization roles from the authenticated account response', async () => {
    const result = await loginAccount({
      account: 'admin@rolepulse.cn',
      password: 'RolePulse2026!',
      login_type: 'organization',
      remember_me: false,
    })

    expect(result.user.role).toBe('ROLE_ADMIN')
  })
})
