import { chromium } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

const base = process.env.DEMO_BASE_URL ?? 'http://127.0.0.1:5173'
const outDir = resolve(process.cwd(), '..', 'samples')
mkdirSync(outDir, { recursive: true })

const browser = await chromium.launch()
const context = await browser.newContext({
  viewport: { width: 1560, height: 1000 },
  deviceScaleFactor: 1,
  locale: 'zh-CN',
})

const login = await context.request.post(`${base}/api/v1/auth/login`, {
  data: {
    account: process.env.DEMO_ACCOUNT ?? 'candidate@rolepulse.cn',
    password: process.env.DEMO_PASSWORD ?? 'RolePulse123',
    login_type: 'personal',
    remember_me: false,
  },
})
if (!login.ok()) throw new Error(`login failed: ${login.status()} ${await login.text()}`)

const page = await context.newPage()
const errors = []
page.on('console', (message) => {
  if (message.type() === 'error') errors.push(message.text())
})
page.on('pageerror', (error) => errors.push(String(error)))

await page.goto(`${base}/resumes`, { waitUntil: 'domcontentloaded' })
await page.waitForSelector('[data-testid="resume-quality-header"]', { timeout: 90_000 })
await page.waitForTimeout(600)

await page.screenshot({ path: `${outDir}/resume-review-overview.png`, fullPage: true })
console.log('captured review overview')

// Open the evidence drawer from the first project.
const evidenceButton = page.locator('[data-testid^="evidence-project-"]').first()
if (await evidenceButton.count()) {
  await evidenceButton.click()
  await page.waitForSelector('[data-testid="resume-evidence-drawer"]', { timeout: 15_000 })
  await page.waitForTimeout(500)
  await page.screenshot({ path: `${outDir}/resume-evidence-drawer.png` })
  console.log('captured evidence drawer')
  await page.keyboard.press('Escape')
  await page.waitForTimeout(400)
}

// Confirm one project and show the review state change.
const confirmButton = page.locator('[data-testid^="confirm-project-"]').first()
if (await confirmButton.count()) {
  await confirmButton.click()
  await page.waitForTimeout(900)
  await page.screenshot({ path: `${outDir}/resume-after-confirm.png`, fullPage: true })
  console.log('captured after confirm')
}

console.log('console errors:', errors.length ? errors : 'none')
await browser.close()
