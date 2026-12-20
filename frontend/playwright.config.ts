import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  timeout: 90_000,
  reporter: 'list',
  use: {
    baseURL: process.env.NSU_E2E_URL || 'http://127.0.0.1:5173',
    browserName: 'chromium',
    actionTimeout: 12_000,
    launchOptions: {
      executablePath: process.env.NSU_CHROMIUM || undefined,
    },
    viewport: { width: 1440, height: 900 },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
})
