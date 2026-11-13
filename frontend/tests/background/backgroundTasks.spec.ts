import { expect, test } from '@playwright/test'
// Controlled HTTP transport; no real crawl, model request, or database mutation.
for (const kind of ['crawl', 'upload'] as const) {
  test(`${kind} continues across navigation and refresh, including completion while away`, async ({ page }) => {
    let complete = false
    let polls = 0
    let creates = 0
    const errors: string[] = []
    page.on('pageerror', error => errors.push(error.message))
    const snapshot = () => ({
      id: 'background-test', task_id: 'background-test', name: 'test',
      status: complete ? 'success' : 'running', progress: complete ? 100 : 42,
      stage: complete ? 'completed' : 'governing', message: complete ? '完成测试任务' : '持续治理中',
      created_at: new Date().toISOString(), logs: [], result: complete ? { report_id: 'report-test' } : {},
    })
    await page.route('**/api/v1/**', async route => {
      const path = new URL(route.request().url()).pathname.replace('/api/v1', '')
      const method = route.request().method()
      let data: unknown = {}
      if (path === '/auth/me') data = { id: 'task-owner', role: 'ROLE_ADMIN', display_name: '专家', account: 'test@example.com' }
      else if ((path === '/llm-updates/tasks' || path === '/ingestion/tasks') && method === 'POST') { creates++; await new Promise(resolve => setTimeout(resolve, 500)); data = snapshot() }
      else if (path === '/datasets/upload') data = { dataset_id: 'dataset-test', filename: 'inline.txt', record_count: 1 }
      else if (path === '/llm-updates/tasks/background-test' || path === '/tasks/background-test') { polls++; data = snapshot() }
      else if (path === '/cleaning/reports/report-test') data = { report_id: 'report-test', raw_count: 1, valid_count: 1, independent_evidence_cluster_count: 1 }
      else if (path === '/reviews' || path === '/evolution/review-candidates') data = []
      else if (path === '/data-provenance/overview') data = { jd: { total: 0 }, graphs: { version_count: 0 } }
      await route.fulfill({ json: { code: 0, message: 'success', data } })
    })
    await page.goto(kind === 'crawl' ? '/data/llm-update' : '/data/ingestion')
    if (kind === 'upload') await page.getByTestId('ingestion-text-input').fill('Python 工程师，负责系统开发')
    await page.getByTestId(kind === 'crawl' ? 'llm-update-submit' : 'create-ingestion-task').click()
    // Leave even before the create response arrives; the store must still register it.
    await page.getByTestId('nav--reviews').click()
    await expect.poll(() => polls).toBeGreaterThan(0)
    const before = polls
    await expect.poll(() => polls).toBeGreaterThan(before)
    await page.reload()
    await expect(page.getByTestId('background-tasks-open')).toContainText('1')
    complete = true
    await page.getByTestId('background-tasks-open').click()
    const drawer = page.getByRole('dialog', { name: '后台任务' })
    await expect(drawer).toBeVisible()
    await expect.poll(async () => (await drawer.boundingBox())?.height ?? 0).toBeGreaterThan(page.viewportSize()!.height * 0.9)
    expect(await drawer.evaluate(element => element.closest('.topbar') === null)).toBe(true)
    await expect(page.getByTestId(`background-task-${kind}`)).toContainText('已完成')
    await page.getByTestId(`background-task-${kind}`).getByRole('link', { name: '查看结果' }).click()
    if (kind === 'upload') await expect(page.getByTestId('cleaning-report')).toBeVisible()
    else await expect(page.getByTestId('llm-update-status')).toContainText('success')
    expect(creates).toBe(1)
    expect(errors).toEqual([])
  })
}

test('ends an upload task and removes the completed record', async ({ page }) => {
  let cancelled = false
  await page.addInitScript(() => sessionStorage.setItem('jobgraph:background-tasks:v1:task-owner', JSON.stringify([{ kind: 'upload', id: 'end-me' }])))
  await page.route('**/api/v1/**', async route => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '')
    let data: unknown = {}
    if (path === '/auth/me') data = { id: 'task-owner', role: 'ROLE_ADMIN', display_name: '专家', account: 'test@example.com' }
    else if (path === '/reviews' || path === '/evolution/review-candidates') data = []
    else if (path.startsWith('/tasks/end-me')) {
      if (path.endsWith('/cancel')) cancelled = true
      data = { id: 'end-me', name: '测试任务', status: cancelled ? 'cancelled' : 'running', progress: 35, created_at: new Date().toISOString(), logs: [] }
    }
    await route.fulfill({ json: { code: 0, message: 'success', data } })
  })
  await page.goto('/reviews')
  await page.getByTestId('background-tasks-open').click()
  await page.getByTestId('background-task-end').click()
  await expect(page.getByTestId('background-task-upload')).toContainText('已取消')
  expect(cancelled).toBe(true)
  await page.getByTestId('background-task-remove').click()
  await expect(page.getByTestId('background-task-upload')).toHaveCount(0)
})
