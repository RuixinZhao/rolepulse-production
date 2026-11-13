import { defineConfig, devices } from '@playwright/test'
export default defineConfig({
  outputDir: '/tmp/jobgraph-background-test-results',
  testDir: './tests/background',
  testMatch: 'backgroundTasks.spec.ts',
  webServer: {
    command: 'pnpm dev --port 4175',
    url: 'http://127.0.0.1:4175',
    env: { VITE_USE_MOCK: 'false' },
    reuseExistingServer: false,
  },
  use: { baseURL: 'http://127.0.0.1:4175', ...devices['Desktop Chrome'] },
})
