import { expect, test, type Page } from '@playwright/test'

async function loginAs(page: Page, type: 'candidate' | 'enterprise' | 'admin') {
  await page.goto('/login?mode=login')
  if (type !== 'candidate') {
    await page.getByTestId('auth-tab-organization').click()
  }
  const loginForm = page.getByTestId('auth-login-form')
  await loginForm.locator('input').nth(0).fill(
    type === 'candidate'
      ? 'candidate@example.com'
      : type === 'admin'
        ? 'admin@rolepulse.cn'
        : 'hr@rolepulse.cn',
  )
  await loginForm.locator('input[type="password"]').fill('RolePulse2026!')
  await page.getByTestId('auth-submit').click()
  await expect(page).not.toHaveURL(/\/login/)
}

test('public homepage introduces the platform before role selection', async ({ page }) => {
  await page.goto('/login')

  await expect(page.getByTestId('home-hero')).toBeVisible()
  await expect(page.getByTestId('home-graph-panel')).toBeVisible()
  await expect(page.getByTestId('opening-graph-splash')).toHaveCount(0)
  await expect(page.getByTestId('home-graph')).toBeVisible()
  await expect(page.getByTestId('home-scale')).toBeVisible()
  await expect(page.getByTestId('auth-window')).toHaveCount(0)

  const spotlight = page.locator('.hero-graph-card')
  await spotlight.hover({ position: { x: 40, y: 40 } })
  await expect(spotlight).toHaveAttribute('data-spotlight-active', 'true')

  await page.getByTestId('home-login').click()
  await expect(page).toHaveURL(/\/login\?mode=login/)
  await expect(page.getByTestId('auth-window')).toBeVisible()
  await expect(page.getByTestId('auth-login-form')).toBeVisible()
  await expect(page.getByTestId('auth-tab-personal')).toBeVisible()
  await expect(page.getByTestId('auth-tab-organization')).toBeVisible()
})

test('public landing page fits narrow mobile screens without a forced splash', async ({ page }) => {
  for (const viewport of [
    { width: 390, height: 844 },
    { width: 320, height: 568 },
  ]) {
    await page.setViewportSize(viewport)
    await page.goto('/login')
    await expect(page.getByTestId('home-hero')).toBeVisible()
    await expect(page.getByTestId('home-graph-panel')).toBeVisible()
    await expect(page.getByTestId('opening-graph-splash')).toHaveCount(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width)
  }
})

test('landing navigation, evidence selection and login transitions preserve the live graph', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto('/login')
  await expect(page.getByTestId('home-graph').locator('canvas').first()).toBeVisible()

  await page.getByTestId('home-nav-capabilities').click()
  await expect(page.locator('.landing-page')).toHaveClass(/is-scrolled/)
  await page.getByTestId('home-nav-evidence').click()
  const tabs = page.getByTestId('home-evidence-tabs').getByRole('tab')
  await expect(tabs).toHaveCount(3)
  await tabs.first().focus()
  await tabs.first().press('End')
  await expect(tabs.last()).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId('home-evidence-detail')).toHaveAttribute('aria-labelledby', 'evidence-tab-2')
  await tabs.last().press('Home')
  await expect(tabs.first()).toHaveAttribute('aria-selected', 'true')

  await page.getByTestId('home-login').click()
  await expect(page.getByTestId('auth-login-form')).toBeVisible()
  await expect(page.locator('html')).not.toHaveClass(/lenis/)
  await page.getByTestId('back-home').click()
  await expect(page.getByTestId('home-graph').locator('canvas').first()).toBeVisible()
  await expect(page.getByTestId('home-scale-图谱版本')).toBeVisible()
  expect(errors).toEqual([])
})

test('landing supports reduced motion and keeps mobile content readable', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/login')
  await expect(page.getByTestId('home-graph')).toBeVisible()
  await expect(page.locator('html')).not.toHaveClass(/lenis/)
  await page.getByTestId('home-capabilities').scrollIntoViewIfNeeded()
  await expect(page.getByTestId('home-capability-01')).toBeVisible()
  await expect(page.locator('.capability-card').first()).toHaveCSS('opacity', '1')
  await page.getByTestId('home-evidence').scrollIntoViewIfNeeded()
  await expect(page.getByTestId('home-evidence-detail')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('opens dashboard', async ({ page }) => {
  await loginAs(page, 'enterprise')
  await expect(page.getByTestId('app-brand')).toContainText('RolePulse')
  await expect(page.getByTestId('service-status')).toBeVisible()
  await page.getByTestId('nav--dashboard').click()
  await expect(page.getByTestId('dashboard-hero')).toContainText('证据摘录原文核对率')
  await expect(page.getByTestId('dashboard-hero')).not.toContainText('在用证据平均置信分')
  const detail = page.getByTestId('dashboard-role-detail')
  const first = await detail.locator('h3').innerText()
  await page.getByTestId('dashboard-role-select').click()
  await page.getByRole('option').nth(1).click()
  await expect(detail.locator('h3')).not.toHaveText(first)
  await page.getByTestId('dashboard-role-evidence').click()
  await expect(page.getByRole('dialog')).toContainText('证据审计')
})

test('personal user can register without selecting a privileged role', async ({ page }) => {
  await page.goto('/login?mode=login')
  await page.getByTestId('show-register').click()
  const form = page.getByTestId('auth-register-form')
  await form.locator('input').nth(0).fill('新注册用户')
  await form.locator('input').nth(1).fill('new-user@example.com')
  await form.locator('input[type="password"]').nth(0).fill('RolePulse2026!')
  await form.locator('input[type="password"]').nth(1).fill('RolePulse2026!')
  await form.locator('.el-checkbox__input').click()
  await expect(form.getByRole('checkbox')).toBeChecked()
  await page.getByTestId('register-submit').click()

  await expect(page).toHaveURL(/\/resumes/)
  await expect(page.getByTestId('nav--career-path')).toBeVisible()
  await expect(page.getByTestId('nav--reviews')).toHaveCount(0)
})

test('candidate only sees candidate workspace pages', async ({ page }) => {
  await loginAs(page, 'candidate')
  await expect(page.getByTestId('nav--resumes')).toBeVisible()
  await expect(page.getByTestId('nav--career-path')).toBeVisible()
  await expect(page.getByTestId('nav--reviews')).toHaveCount(0)

  await page.goto('/graph')
  await expect(page.getByTestId('knowledge-graph-sync')).toHaveCount(0)
  await expect(page.getByTestId('graph-loading-mode')).toContainText('三维星云已加载全部')
})

test('candidate resume upload starts parsing automatically', async ({ page }) => {
  await loginAs(page, 'candidate')
  await page.goto('/resumes')
  await expect(page.getByText('能力画像', { exact: true })).toHaveCount(0)

  const fileInput = page.getByTestId('resume-upload').locator('input[type="file"]')
  await fileInput.setInputFiles({
    name: 'candidate.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4\nPython ROS2 project'),
  })
  await page.getByTestId('upload-resume').click()

  await expect(page.getByTestId('resume-parse-progress')).toBeVisible({ timeout: 5000 })
  await expect(page.getByTestId('resume-skill-audit')).toBeVisible()
})

test('enterprise admin can start a new role application', async ({ page }) => {
  await loginAs(page, 'enterprise')
  await expect(page.getByTestId('nav--enterprise')).toBeVisible()
  await expect(page.getByTestId('nav--role-applications')).toBeVisible()
  await page.getByTestId('nav--role-applications').click()
  await expect(page.getByTestId('role-application-form')).toBeVisible()
  await expect(page.getByTestId('pending-application-count')).toBeVisible()
})

test('enterprise admin can use talent workspace', async ({ page }) => {
  await loginAs(page, 'enterprise')
  await expect(page).toHaveURL(/\/talent-pool/)
  await page.getByTestId('nav--enterprise').click()
  await expect(page.getByTestId('enterprise-job-profile')).toBeVisible()
  await page.getByTestId('analyze-enterprise-jd').click()
  await expect(page.getByTestId('enterprise-jd-analysis')).toBeVisible()
  await expect(page.getByTestId('enterprise-candidate-ranking')).toBeVisible()
})

test('expert administrator sees governance pages instead of HR workspace', async ({ page }) => {
  await loginAs(page, 'admin')
  await expect(page).toHaveURL(/\/admin/)
  await expect(page.getByTestId('admin-workspace')).toBeVisible()
  await expect(page.getByTestId('nav--reviews')).toBeVisible()
  await expect(page.getByTestId('nav--graph-governance')).toBeVisible()
  await expect(page.getByTestId('nav--enterprise')).toHaveCount(0)
  await expect(page.getByTestId('nav--role-applications')).toHaveCount(0)
  await expect(page.getByTestId('nav--resumes')).toHaveCount(0)

  await page.getByTestId('nav--graph-governance').click()
  await expect(page.getByTestId('graph-governance')).toBeVisible()
  await expect(page.getByTestId('graph-governance-table')).toBeVisible()
})

test('mobile users can scroll role-aware navigation without horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await loginAs(page, 'admin')

  const navScroller = page.locator('.nav-scroll .el-scrollbar__wrap')
  await expect(navScroller).toBeVisible()
  await expect.poll(() => navScroller.evaluate((element) => element.scrollWidth > element.clientWidth)).toBe(true)

  const reviewsLink = page.getByTestId('nav--reviews')
  await reviewsLink.scrollIntoViewIfNeeded()
  await expect(reviewsLink).toBeVisible()

  const governanceLink = page.getByTestId('nav--graph-governance')
  await governanceLink.scrollIntoViewIfNeeded()
  await expect(governanceLink).toBeVisible()
  await expect.poll(() => navScroller.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0)

  await expect(page.getByTestId('nav--enterprise')).toHaveCount(0)
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('switch identity clears the current session and opens the login form', async ({ page }) => {
  await loginAs(page, 'enterprise')
  await page.getByTestId('role-menu').click()
  await page.getByText('切换身份', { exact: true }).click()

  await expect(page).toHaveURL(/\/login\?mode=login/)
  await expect(page.getByTestId('auth-login-form')).toBeVisible()
})

test('enterprise admin can inspect evolution analysis', async ({ page }) => {
  await loginAs(page, 'enterprise')
  await page.goto('/evolution')

  await page.getByTestId('evolution-filter-trigger').click()
  await expect(page.getByTestId('evolution-job-select')).toBeVisible()
  await page.getByTestId('evolution-filter-trigger').click()
  await expect(page.getByTestId('evolution-diff-table')).toHaveCount(0)
  await page.getByTestId('evolution-toggle-skill-details').click()
  await expect(page.getByTestId('evolution-diff-table')).toBeVisible()
  await expect(page.getByTestId('evolution-event-event_001')).toBeVisible()

  await page.getByTestId('evolution-event-event_001').click()
  await expect(page.getByTestId('evolution-event-evidence-drawer')).toBeVisible()
  await expect(page.getByTestId('evidence-ev_001')).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByTestId('evolution-current-quarter').selectOption('2026-Q4')
  await expect(page.getByTestId('evolution-change-counts').locator('strong').first()).toHaveText('—')
  await expect(page.getByTestId('evolution-observation-skill_ros2')).toBeVisible()
  await expect(page.getByTestId('evolution-diff-table')).toContainText('ROS2')
  await page.getByTestId('evolution-current-quarter').selectOption('2026-Q3')
  await expect(page.getByTestId('evolution-event-event_001')).toBeVisible()
})

test('classic graph shows the current nodes and edges while the renderer loads', async ({ page }) => {
  let releaseRenderer!: () => void
  const rendererReady = new Promise<void>(resolve => { releaseRenderer = resolve })
  const rendererModule = /\/UnifiedG6Graph(?:\.vue(?:\?.*)?|-[^/]+\.js)$/
  await page.route(rendererModule, async route => {
    await rendererReady
    await route.continue()
  })

  await loginAs(page, 'candidate')
  await page.getByTestId('nav--graph').click()
  const classic = page.getByTestId('graph-mode-classic')
  const preview = page.getByTestId('classic-graph-preview')
  try {
    await classic.click()
    await expect(preview).toBeVisible()
    const count = await page.getByTestId('graph-visible-count').innerText()
    const counts = /当前\s*(\d+)\s*个节点\s*·\s*(\d+)\s*条关系/.exec(count)
    if (!counts) throw new Error(`Missing graph counts in ${count}`)
    const nodeCount = Number(counts[1])
    const edgeCount = Number(counts[2])
    expect(nodeCount).toBeGreaterThan(0)
    expect(edgeCount).toBeGreaterThan(0)
    await expect(preview.locator('circle')).toHaveCount(nodeCount)
    await expect(preview.locator('line')).toHaveCount(edgeCount)
  } finally {
    releaseRenderer()
  }

  const graph = page.getByTestId('knowledge-graph')
  const canvas = graph.locator('canvas').first()
  await expect(canvas).toBeVisible()
  await expect(preview).toBeHidden()
  const originalCanvas = await canvas.elementHandle()
  await page.getByTestId('graph-mode-nebula').click()
  await expect(page.getByTestId('nebula-3d-canvas')).toBeVisible()
  await classic.click()
  await expect(canvas).toBeVisible()
  await expect(preview).toBeHidden()
  expect(await canvas.evaluate((current, original) => current === original, originalCanvas)).toBe(true)
})

test('knowledge graph shows the complete 3D nebula and preserves classic two-hop search', async ({ page }) => {
  await loginAs(page, 'enterprise')
  await page.getByTestId('nav--graph').click()

  await expect(page.getByText('岗位知识图谱', { exact: true })).toBeVisible()
  await expect(page.getByTestId('unified-role-list')).toContainText('数据标注')
  await expect(page.getByTestId('unified-role-list')).toContainText('后端工程师')
  await expect(page.getByTestId('knowledge-graph')).toBeVisible()
  await expect(page.getByTestId('graph-mode-nebula')).toHaveClass(/active/)
  await expect(page.getByTestId('nebula-3d-canvas')).toBeVisible()
  await expect(page.locator('canvas[aria-label*="中心为岗位能力图谱"]')).toBeVisible()
  await expect(page.getByTestId('knowledge-graph')).toHaveAttribute('data-relation-state', 'hidden')
  await expect(page.getByTestId('knowledge-graph')).toHaveAttribute('data-rendered-relation-count', '0')
  await expect(page.getByTestId('knowledge-graph')).toHaveAttribute('data-label-state', 'hidden')
  await expect(page.locator('.three-node-label')).toHaveCount(0)
  await expect(page.getByTestId('nebula-theme-dark')).toHaveClass(/active/)
  await expect(page.getByTestId('knowledge-graph')).toHaveClass(/is-dark/)
  await page.getByTestId('nebula-theme-light').click()
  await expect(page.getByTestId('nebula-theme-light')).toHaveClass(/active/)
  await expect(page.getByTestId('knowledge-graph')).toHaveClass(/is-light/)
  await expect(page.locator('.graph-stage')).toHaveClass(/is-nebula-light/)
  await page.getByTestId('nebula-theme-dark').click()
  await expect(page.getByTestId('knowledge-graph')).toHaveClass(/is-dark/)
  await expect(page.getByTestId('knowledge-graph-sync')).toHaveCount(0)
  await expect(page.getByText('全量岗位能力三维星云')).toBeVisible()
  await expect(page.getByTestId('graph-loading-mode')).toContainText('三维星云已加载全部')
  const panoramaVisibleCount = await page.getByTestId('graph-visible-count').innerText()
  expect(Number(panoramaVisibleCount.match(/当前 (\d+) 个节点/)?.[1] ?? 0)).toBeGreaterThan(2)
  expect(Number(panoramaVisibleCount.match(/· (\d+) 条关系/)?.[1] ?? 0)).toBeGreaterThan(0)

  const selector = page.getByTestId('knowledge-graph-selector')
  await selector.click()
  await selector.locator('input').fill('后端工程师')
  await page.getByRole('option', { name: /^岗位 后端工程师/ }).click()
  await expect(page.getByText('全量三维星云中高亮“后端工程师”')).toBeVisible()
  await expect(page.getByTestId('nebula-selection')).toContainText('后端工程师')
  await expect(page.getByTestId('knowledge-graph')).toHaveAttribute('data-relation-state', 'highlighted')
  await expect(page.getByTestId('knowledge-graph')).toHaveAttribute('data-label-state', 'highlighted')
  expect(await page.locator('.three-node-label').count()).toBeGreaterThan(0)
  await expect(page.getByTestId('graph-visible-count')).toHaveText(panoramaVisibleCount)
  await page.getByTestId('nebula-clear-selection').click()
  await expect(page.getByText('全量岗位能力三维星云')).toBeVisible()
  await expect(page.locator('.three-node-label')).toHaveCount(0)

  await selector.click()
  await selector.locator('input').fill('Python')
  await page.getByRole('option').filter({ hasText: /^技能Python/ }).click()
  await expect(page.getByTestId('knowledge-graph')).toHaveAttribute(
    'data-rendered-relation-count',
    /^[1-9]\d*$/,
  )
  const renderedRelationCount = Number(
    await page.getByTestId('knowledge-graph').getAttribute('data-rendered-relation-count'),
  )
  const totalRelationCount = Number(panoramaVisibleCount.match(/· (\d+) 条关系/)?.[1] ?? 0)
  expect(renderedRelationCount).toBeGreaterThan(0)
  expect(renderedRelationCount).toBeLessThan(totalRelationCount)
  await page.getByTestId('nebula-clear-selection').click()

  await page.getByTestId('graph-mode-classic').click()
  await expect(page.getByTestId('graph-mode-classic')).toHaveClass(/active/)
  await expect(page.getByTestId('knowledge-graph')).toBeVisible()
  const classicOverviewCount = await page.getByTestId('graph-visible-count').innerText()
  await selector.click()
  await selector.locator('input').fill('后端工程师')
  await page.getByRole('option', { name: /^岗位 后端工程师/ }).click()
  await expect(page.getByText('岗位“后端工程师”的两级关系')).toBeVisible()
  await expect(page.getByText('当前岗位', { exact: true })).toBeVisible()
  await expect(page.getByTestId('graph-loading-mode')).toContainText('原始 v2.0 详情')
  await expect(page.getByTestId('graph-responsibility-details')).toContainText('核心职责')
  await expect(page.getByTestId('graph-responsibility-details')).toContainText('设计与实现后端 API')

  await selector.click()
  await selector.locator('input').fill('Python')
  await page.getByRole('option').filter({ hasText: /^技能Python/ }).click()
  await expect(page.getByText('技能“Python”的两级关系')).toBeVisible()
  await expect(page.getByTestId('graph-search-impact')).toContainText('相关职责')
  await expect(page.getByTestId('graph-search-impact')).toContainText('设计与实现后端 API')
  await expect(page.locator('.node-legend')).not.toContainText('岗位职责')
  const skillVisibleCount = await page.getByTestId('graph-visible-count').innerText()
  expect(Number(skillVisibleCount.match(/当前 (\d+) 个节点/)?.[1] ?? 0)).toBeGreaterThan(3)
  expect(Number(skillVisibleCount.match(/· (\d+) 条关系/)?.[1] ?? 0)).toBeGreaterThan(2)

  await selector.click()
  await selector.locator('input').fill('设计与实现后端 API')
  await page.getByRole('option', { name: /设计与实现后端 API/ }).click()
  await expect(page.getByText('职责“设计与实现后端 API”的两级关系')).toBeVisible()
  await expect(page.locator('.node-legend')).not.toContainText('岗位职责')
  await expect(page.getByTestId('graph-responsibility-details')).toContainText('设计与实现后端 API')

  await page.getByTestId('graph-back-catalog').click()
  await expect(page.getByText('真实岗位能力星图')).toBeVisible()
  await expect(page.getByTestId('graph-visible-count')).toHaveText(classicOverviewCount)
  await expect(page.getByTestId('graph-back-catalog')).toHaveCount(0)
})

test('expert administrator edits, deletes, and rolls back graph nodes through immutable versions', async ({ page }) => {
  await loginAs(page, 'admin')
  await page.goto('/graph')
  await page.getByTestId('graph-mode-classic').click()

  const selector = page.getByTestId('knowledge-graph-selector')
  await selector.click()
  await selector.locator('input').fill('后端工程师')
  await page.getByRole('option', { name: /^岗位 后端工程师/ }).click()
  await expect(page.getByTestId('graph-node-management')).toBeVisible()

  await page.getByTestId('graph-node-edit').click()
  await expect(page.getByTestId('graph-node-editor')).toBeVisible()
  const nodeNameInput = page.getByRole('textbox', { name: '*节点名称' })
  await nodeNameInput.fill('后端平台工程师')
  await nodeNameInput.press('Tab')
  await expect(nodeNameInput).toHaveValue('后端平台工程师')
  await page.getByTestId('graph-node-save').click()
  await expect(page.locator('.selected-role-title h2')).toHaveText('后端平台工程师')

  await page.locator('details.technical-details > summary').click()
  await expect(page.getByTestId('graph-version-history')).toContainText('2 个版本')
  await page.getByTestId('graph-rollback-submit').click()
  await page.getByRole('button', { name: '创建回退版本' }).click()
  await expect(page.locator('.selected-role-title h2')).toHaveText('后端工程师')
  await expect(page.getByTestId('graph-version-history')).toContainText('3 个版本')

  await selector.click()
  await selector.locator('input').fill('设计与实现后端 API')
  await page.getByRole('option', { name: /设计与实现后端 API/ }).click()
  await expect(page.getByTestId('graph-node-inspector')).toContainText('设计与实现后端 API')
  await expect(page.getByTestId('graph-node-management')).toBeVisible()
  await page.getByTestId('graph-node-delete').click()
  await page.getByRole('button', { name: '确认删除' }).click()
  await expect(page.getByTestId('graph-responsibility-details')).not.toContainText(
    '设计与实现后端 API',
  )
})

test('candidate can open a focused growth path from matching', async ({ page }) => {
  await loginAs(page, 'candidate')
  await page.goto('/matching')
  await page.getByTestId('matching-submit-button').click()
  await expect(page.getByTestId('matching-rank-1')).toBeVisible()
  await page.getByTestId('career-path-button-1').click()

  await expect(page).toHaveURL(/career-path/)
  await expect(page.getByTestId('career-missing-skills')).toBeVisible()
  await expect(page.getByTestId('career-learning-order')).toBeVisible()
  await page.getByTestId('career-learning-guide-0').click()
  await expect(page.getByTestId('career-learning-guide-dialog')).toBeVisible()
  await expect(page.getByTestId('career-learning-guide-loading')).toContainText('正在生成')
  await expect(page.getByTestId('career-learning-guide-summary')).toContainText('总学习时间')
  await expect(page.getByTestId('career-learning-guide-stage-0')).toContainText('学习内容')
  await expect(page.getByText('完成后你将获得', { exact: true })).toBeVisible()
})

test('expert traces a governed JD from its source to its duplicate evidence', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await loginAs(page, 'admin')
  await page.getByTestId('nav--data').click()
  await expect(page).toHaveURL(/\/data$/)
  const overviewHero = page.getByTestId('data-center-overview-hero')
  await expect(overviewHero.getByTestId('data-tab-overview')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('data-center-metric-jd')).toHaveText('480')
  await expect(overviewHero.getByTestId('data-center-metric-sources')).toHaveCount(0)
  await expect(page.getByTestId('data-center-metric-companies')).toHaveText('53')
  await expect(page.getByTestId('data-center-metric-graphs')).toHaveText('24')
  await expect(page.getByTestId('data-center-metric-versions')).toHaveText('31')
  await expect(page.getByTestId('data-center').getByText('JD 清洗结果', { exact: true })).toHaveCount(0)
  const companyRing = page.getByTestId('data-center-company-ring')
  await expect(companyRing).toHaveCSS('background-image', /conic-gradient/)
  await expect(companyRing).toContainText('424')
  const companyRows = page.getByTestId('data-center-company-category')
  await expect(companyRows).toHaveCount(50)
  await expect(companyRows.first()).toContainText('17.45%')
  await expect(companyRows.last()).toContainText('示例来源公司 47')
  const sourceCategory = page.getByTestId('data-center-source-category').filter({ hasText: '企业招聘渠道' })
  await expect(sourceCategory).toContainText('282')
  await expect(sourceCategory).toContainText('58.8%')
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.getByTestId('data-tab-tasks').click()
  await expect(page).toHaveURL(/\/data\/provenance$/)
  await expect(page.getByTestId('data-tab-tasks')).toHaveAttribute('aria-current', 'page')
  await expect(page.getByTestId('provenance-records')).toBeVisible()
  await page.getByTestId('provenance-risk-duplicate').click()
  await expect(page.getByTestId('provenance-record-row')).toHaveCount(1)
  await page.getByTestId('provenance-toggle-receipt').click()
  await expect(page.getByTestId('storage-receipt-status')).toHaveText('已入库并核验')
  await page.getByTestId('storage-receipt-details').click()
  await expect(page.getByTestId('storage-receipt-samples')).toContainText('demo_01')
  await page.getByTestId('storage-receipt-recheck').click()
  await expect(page.getByTestId('storage-receipt-status')).toHaveText('已入库并核验')
  await page.getByTestId('provenance-tab-flow').click()
  await expect(page.getByTestId('provenance-stage-database_incremental')).toBeVisible()
  await expect(page.getByTestId('provenance-normalization-failed')).toContainText('标准化失败')
  const rules = page.getByTestId('provenance-toggle-rules')
  await expect(rules).toHaveText('系统判定规则')
  const rulesContent = page.getByText('系统支持的判定规则', { exact: true })
  await expect(rulesContent).toBeHidden()
  await rules.click()
  await expect(rulesContent).toBeVisible()
  await page.getByTestId('provenance-tab-sources').click()
  await expect(page.getByTestId('provenance-source-donut')).toBeVisible()
  await expect(page.getByTestId('provenance-source-legend-item')).toContainText('示例企业招聘页')
  await expect(page.getByTestId('provenance-source-legend-item')).toContainText('100%')
  const fields = page.getByTestId('provenance-complete-fields')
  const fieldDefinition = page.getByText('核心字段包含来源、企业、原始岗位名、原始文本和来源链接。', { exact: true })
  await expect(fieldDefinition).toBeHidden()
  await fields.hover()
  await expect(fieldDefinition).toBeVisible()
  await page.getByTestId('provenance-source-chart').getByRole('heading').hover()
  await expect(fieldDefinition).toBeHidden()
  await fields.focus()
  await expect(fieldDefinition).toBeVisible()
  await fields.blur()
  await expect(fieldDefinition).toBeHidden()
  await expect(page.getByText('当前系统的接入方式', { exact: true })).toHaveCount(0)
  await expect(page.getByText('example.com', { exact: true })).toBeHidden()
  await page.getByTestId('provenance-toggle-source-details').click()
  await expect(page.getByText('example.com', { exact: true })).toBeVisible()
  await page.getByTestId('provenance-filter-source').click()
  await page.getByTestId('provenance-status-select').selectOption('exact_duplicate')
  await page.getByTestId('provenance-open-record').click()
  await expect(page.getByTestId('provenance-record-detail')).toContainText('发布时间')
  await expect(page.getByTestId('provenance-duplicate')).toContainText('demo_01')
  await expect(page.getByTestId('provenance-source-link')).toHaveAttribute('href', 'https://example.com/jobs/backend')
  await page.keyboard.press('Escape')
  await page.getByTestId('provenance-back-to-overview').click()
  await expect(page.getByTestId('data-center')).toBeVisible()
  expect(errors).toEqual([])
})

test('HR uses both data intake modes and follows tasks in one workspace', async ({ page }) => {
  await loginAs(page, 'enterprise')
  await page.getByTestId('nav--data').click()
  await expect(page).toHaveURL(/\/data\/ingestion$/)
  await expect(page.getByTestId('nav--data-ingestion')).toHaveCount(0)
  await expect(page.getByTestId('nav--data-llm-update')).toHaveCount(0)
  await expect(page.getByTestId('data-tab-overview')).toHaveCount(0)

  const jd = page.getByTestId('ingestion-text-input')
  await jd.fill('后端开发工程师，负责构建 Python API。')
  await page.getByTestId('data-mode-crawl').click()
  await expect(page).toHaveURL(/\/data\/llm-update$/)
  await page.getByTestId('llm-update-submit').click()
  await page.getByTestId('data-mode-upload').click()
  await expect(jd).toHaveValue('后端开发工程师，负责构建 Python API。')
  await page.getByTestId('create-ingestion-task').click()
  await page.getByTestId('data-tab-tasks').click()
  await expect(page.getByTestId('data-workspace-task-upload')).toContainText('已完成')
  await expect(page.getByTestId('data-workspace-task-crawl')).toBeVisible()
  await expect(page.getByTestId('data-provenance')).toHaveCount(0)
  await expect(page.getByTestId('nav--data')).toHaveClass(/active/)
})

test('administrator filters expired JDs, archives and restores a selected record', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await loginAs(page, 'admin')
  await page.goto('/data')
  await page.getByTestId('data-center-open-jds').click()
  const library = page.getByTestId('jd-library')
  await library.getByTestId('jd-library-freshness').click()
  await page.getByRole('option', { name: '过期', exact: true }).click()
  const table = library.getByTestId('jd-library-table')
  await expect(table.getByText('过期', { exact: true })).toHaveCount(1)
  await table.locator('tbody .el-checkbox').first().click()
  await library.getByTestId('jd-library-archive').click()
  await expect(page.getByTestId('jd-library-confirm')).toBeDisabled()
  await page.getByTestId('jd-library-reason').fill('招聘信息已过期')
  await page.getByTestId('jd-library-confirm').click()
  await expect(library.getByTestId('state-empty')).toBeVisible()

  await library.getByTestId('jd-library-status').click()
  await page.getByRole('option', { name: '已下架', exact: true }).click()
  await expect(table.getByText('招聘信息已过期')).toBeVisible()
  await table.locator('tbody .el-checkbox').first().click()
  await library.getByTestId('jd-library-restore').click()
  await page.getByTestId('jd-library-confirm').click()
  await expect(library.getByTestId('state-empty')).toBeVisible()

  await library.getByTestId('jd-library-status').click()
  await page.getByRole('option', { name: '未下架', exact: true }).click()
  await expect(table.getByText('过期', { exact: true })).toBeVisible()
  expect(errors).toEqual([])
})

test('administrator corrects standardized JD fields and sees the saved data', async ({ page }) => {
  await loginAs(page, 'admin')
  await page.goto('/data')
  await page.getByTestId('data-center-open-jds').click()
  const library = page.getByTestId('jd-library')
  const edit = library.getByTestId('jd-library-edit').first()
  await edit.scrollIntoViewIfNeeded()
  const editBounds = await edit.boundingBox()
  const provenanceBounds = await library.getByTestId('jd-library-provenance').first().boundingBox()
  expect(provenanceBounds!.x - (editBounds!.x + editBounds!.width)).toBeGreaterThanOrEqual(12)
  await edit.click()
  await expect(page.getByLabel('岗位名称', { exact: true })).toBeVisible()
  await expect(page.getByLabel('公司名称', { exact: true })).toBeVisible()
  await expect(page.getByLabel('城市', { exact: true })).toBeVisible()
  await page.getByTestId('jd-library-edit-title').fill('平台研发工程师')
  await page.getByTestId('jd-library-edit-city').fill('深圳')
  const save = page.getByTestId('jd-library-edit-save')
  await expect(save).toBeDisabled()
  await page.getByTestId('jd-library-edit-reason').fill('核对原始招聘信息')
  await save.click()
  const row = library.getByRole('row').filter({ hasText: '平台研发工程师' })
  await expect(row).toContainText('深圳')
  await row.getByTestId('jd-library-edit').click()
  await expect(page.getByTestId('jd-library-edit-title')).toHaveValue('平台研发工程师')
  await expect(page.getByTestId('jd-library-edit-city')).toHaveValue('深圳')
  await expect(save).toBeDisabled()
  await page.getByTestId('jd-library-edit-cancel').click()
  await expect(save).toHaveCount(0)
})

test('personal archive is private and talent pool is restricted to organizations', async ({ page }) => {
  await loginAs(page, 'candidate')
  await page.goto('/resumes')
  await expect(page.getByTestId('resume-archive')).toBeVisible()
  await expect(page.getByTestId('resume-archive')).toContainText('仅本人可见')
  await expect(page.getByTestId('archive-new')).toBeVisible()
  await page.goto('/talent-pool')
  await expect(page).toHaveURL(/\/resumes/)
})

test('HR and expert have a consent-only talent pool entry', async ({ page }) => {
  for (const role of ['enterprise', 'admin'] as const) {
    await page.context().clearCookies()
    await page.goto('/login?mode=login')
    await page.evaluate(() => { localStorage.clear(); sessionStorage.clear() })
    await loginAs(page, role)
    await page.goto('/talent-pool')
    await expect(page.getByTestId('talent-pool')).toBeVisible()
    await expect(page.getByTestId('talent-pool')).toContainText('仅展示本人主动授权的简历')
  }
})

test('candidate dossier survives outside clicks, Escape and reload on desktop and tablet', async ({ page }) => {
  const path = '/talent-pool/resume_example'
  await page.route('**/api/v1/enterprise/workspace/resume_example', route => route.fulfill({
    json: { code: 200, message: 'ok', data: {
      resume: { resume_id: 'resume_example', filename: 'bulk_high_rich_002.txt', candidate_name: '陈予安', candidate_title: '数据工程师', is_demo: true, talent_pool_visible: true },
      profile: { basic_info: {}, skills: [], education: [], experience: [], projects: [] },
    } },
  }))
  await loginAs(page, 'enterprise')
  for (const width of [1440, 768]) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto(path)
    const dossier = page.getByTestId('candidate-page')
    await expect(dossier.getByRole('heading', { name: '陈予安' })).toBeVisible()
    await dossier.getByText('数据工程师', { exact: true }).click()
    await page.keyboard.press('Escape')
    await expect(dossier.getByTestId('gap-job')).toBeVisible()
    await page.reload()
    await expect(dossier).toContainText('陈予安')
    await expect(dossier).not.toContainText('rich_002')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await dossier.getByTestId('candidate-back').click()
    await expect(page.getByTestId('talent-pool')).toBeVisible()
  }
})

test('candidate opens a published skill trend from a role on a tablet', async ({ page }) => {
  await page.setViewportSize({width: 834, height: 1112})
  await loginAs(page, 'candidate')
  await page.goto('/graph?q=后端工程师')
  const skillTag = page.getByTestId('role-trend-skill_python').first()
  await expect(skillTag).toBeVisible()
  await skillTag.click()
  const detail = page.getByTestId('skill-weight-trend')
  await expect(detail).toContainText('后端工程师 · Python')
  await expect(detail.getByTestId('market-empty')).toBeVisible()
  await detail.getByTestId('show-weight-history').click()
  await expect(detail).toContainText('v1 · 权重 1')
  await expect(page.getByTestId('skill-timeline')).toHaveCount(0)
  await page.goto('/skill-weights')
  await expect(page).toHaveURL(/\/resumes/)
})

test('expert publishes an evidenced weight update and sees it in graph history', async ({ page }) => {
  await loginAs(page, 'admin')
  await page.goto('/skill-weights?role=role_backend_engineer')
  await page.getByTestId('edit-weight-skill_python').fill('0.9')
  await page.getByTestId('weight-reason').fill('教学样例：依据服务端接口岗位要求核定 Python 权重。')
  const publish = page.getByTestId('publish-weights')
  await expect(publish).toBeDisabled()
  await page.locator('fieldset input[type=checkbox]').first().check()
  await publish.click()
  await page.getByRole('button', { name:'确认发布', exact:true }).click()
  await expect(page.getByRole('status').filter({hasText: '已发布'})).toContainText('v2')
  await page.getByRole('button', {name:'查看Python的趋势'}).click()
  await expect(page.getByTestId('skill-weight-trend')).toContainText('v2 · 权重 0.9')
})
