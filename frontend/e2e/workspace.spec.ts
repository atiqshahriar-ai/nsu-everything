import { expect, test, type Page } from '@playwright/test'
import { mkdir, rm, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { dayKey } from '../src/lib/display'

const captures = process.env.NSU_SCREENSHOTS_DIR || resolve('..', 'ui-previews')

async function login(page: Page, identity: 'Alice' | 'Bob' = 'Alice') {
  await page.goto('/')
  await page.getByRole('button', { name: 'Enter demo as ' + identity }).click()
  await expect(
    page.getByRole('heading', { name: new RegExp('Welcome back, ' + identity) }),
  ).toBeVisible()
}

async function shoot(page: Page, name: string) {
  await mkdir(captures, { recursive: true })
  await page.evaluate(() => document.fonts.ready)
  await page.mouse.move(1, 1)
  await page.screenshot({ path: resolve(captures, name), animations: 'disabled' })
}

async function fits(page: Page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(1)
}

test('dashboard, academic terms, workspace and tenant separation', async ({ page }) => {
  await login(page)
  await expect(page.getByText('Synthetic demo workspace')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'My courses' })).toBeVisible()
  await shoot(page, 'desktop-dashboard-1440x900.png')
  await page.getByLabel('Academic term').selectOption({ label: 'Fictional previous term' })
  await expect(page.getByRole('link', { name: /Computing Foundations/ })).toBeVisible()
  await page.getByLabel('Academic term').selectOption({ label: 'Current term' })
  await page.getByRole('link', { name: /DEMO101.*Algorithms/ }).click()
  const target = page.url()
  await expect(page.getByRole('heading', { name: /Algorithms/ })).toBeVisible()
  await page.getByRole('button', { name: 'Materials', exact: true }).click()
  await expect(page.getByText('Graphs and trees study guide')).toBeVisible()
  await expect(page.getByText(/file · restricted/)).toBeVisible()
  await expect(page.getByRole('link', { name: 'Open source' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Assessments', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Assignments and recorded scores' })).toBeVisible()
  await expect(page.getByText('0 / 10', { exact: false })).toBeVisible()
  await shoot(page, 'desktop-course-workspace.png')
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await page.getByRole('button', { name: 'Sign out' }).click()
  await login(page, 'Bob')
  await page.goto(target)
  await expect(page.getByRole('alert')).toContainText('This record is unavailable.')
})

test('demo onboarding and account preferences', async ({ page }) => {
  await login(page, 'Bob')
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await page.getByLabel('Workspace accent').selectOption('Sage')
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'sage')
  await page.getByLabel('Allow AI processing').check()
  await page.getByRole('button', { name: 'Save preferences' }).click()
  await expect(page.getByText('Preferences saved')).toBeVisible()
  await page.getByText('Delete workspace data', { exact: true }).click()
  await page.getByLabel('Type DELETE to confirm').fill('DELETE')
  await page.getByRole('button', { name: 'Delete workspace', exact: true }).click()
  await page.getByRole('button', { name: 'Enter demo as Bob' }).click()
  await expect(page.getByRole('heading', { name: 'Set up your workspace' })).toBeVisible()
  await page.getByLabel('Display name').fill('Fictional Onboarding')
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page.getByRole('heading', { name: 'Welcome back, Fictional.' })).toBeVisible()
  await page.getByRole('link', { name: 'Courses', exact: true }).click()
  await page.getByRole('button', { name: 'New term' }).click()
  await page.getByLabel('Term name').fill('Fictional onboarding term')
  await page.getByRole('button', { name: 'Add term' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Term added' })).toBeVisible()
  await page.getByRole('link', { name: 'Connected Accounts', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Gmail', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Google Classroom', exact: true })).toBeVisible()
})

test('synchronization and recovery keep the application usable', async ({ page }) => {
  await login(page)
  await page.getByRole('link', { name: 'Connected Accounts', exact: true }).click()
  const card = page
    .locator('article')
    .filter({ has: page.getByRole('heading', { name: 'RDS3', exact: true }) })
  await card.getByRole('button', { name: 'Connect fictional snapshot' }).click()
  await card.getByRole('button', { name: 'Sync now' }).click()
  await expect(card.getByText('Job completed')).toBeVisible({ timeout: 15_000 })
  const marker = process.env.NSU_E2E_MOCK_SWITCH
  if (!marker)
    throw new Error('Run the integration tests through scripts.e2e_stack to exercise provider recovery.')
  try {
    await writeFile(marker, 'offline')
    await card.getByRole('button', { name: 'Sync now' }).click()
    await expect(card.getByText(/fictional RDS3 service is unavailable/)).toBeVisible({
      timeout: 15_000,
    })
    await expect(card.getByText('failed', { exact: true })).toBeVisible()
  } finally {
    await rm(marker, { force: true })
  }
  await expect(card.getByText('Job completed')).toBeVisible({ timeout: 30_000 })
  await expect(card.getByText('connected', { exact: true })).toBeVisible()
  await shoot(page, 'desktop-connected-accounts.png')
})

test('AI inbox analysis, explicit confirmation and date-only calendar event', async ({ page }) => {
  await login(page)
  await page.getByRole('link', { name: 'Smart Inbox', exact: true }).click()
  await page.getByRole('textbox', { name: 'Search messages' }).fill('fictional exam notice')
  await page.getByRole('button', { name: 'Apply inbox filters' }).click()
  await page.getByRole('link', { name: /Fictional exam notice/ }).click()
  await expect(page.getByText(/Topics: Graphs and Trees/)).toBeVisible()
  await page.getByRole('button', { name: 'Analyze with AI' }).click()
  await expect(page.getByRole('heading', { name: 'AI analysis' })).toBeVisible({ timeout: 18_000 })
  await shoot(page, 'desktop-smart-inbox.png')
  await page.getByLabel('Add confirmed event to calendar').check()
  await page.getByRole('button', { name: 'Confirm suggestion' }).click()
  await page.getByRole('link', { name: 'Open confirmed calendar event' }).click()
  await expect(page.getByRole('heading', { name: 'Fictional exam notice', exact: true })).toBeVisible()
  await expect(page.getByText(/· All day/).first()).toBeVisible()
})

test('outline upload, confirmed policy, attendance and grade scenarios', async ({ page }) => {
  await login(page)
  await page.getByRole('link', { name: 'Grades & Attendance', exact: true }).click()
  await page.getByRole('link', { name: 'Course policy', exact: true }).click()
  await page.getByLabel('PDF or UTF-8 text file').setInputFiles({
    name: 'fictional-outline.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from(
      'quiz: 95% (3 assessments, best 2)\nAttendance: 5 marks, 24 equal sessions\nGrade A: 90%\nGrade B: 80%\nGrade F: 0%',
    ),
  })
  await page.getByRole('button', { name: 'Analyze outline' }).click()
  await expect(page.getByRole('button', { name: 'Confirm verified policy' })).toBeVisible({
    timeout: 18_000,
  })
  await page.getByRole('button', { name: 'Confirm verified policy' }).click()
  await expect(page.getByText('confirmed · active', { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Grades & Attendance', exact: true }).click()
  await expect(page.getByText('0.2083', { exact: true })).toBeVisible()
  await page.getByLabel('Graph traversal lab hypothetical score').fill('8')
  await page.getByLabel('Target grade').selectOption('B')
  await page.getByRole('button', { name: 'Run grade simulation' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Hypothetical' })).toBeVisible()
  await page.getByText('Attendance impact simulator', { exact: true }).click()
  await page.getByLabel('Additional attended').fill('2')
  await page.getByRole('button', { name: 'Project attendance' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'eligible denominator 5' })).toBeVisible()
  await shoot(page, 'desktop-academic-progress.png')
})

test('study plan generation, acceptance and task completion', async ({ page }) => {
  await login(page)
  await page.getByRole('link', { name: 'Study Planner', exact: true }).click()
  await page.getByRole('button', { name: 'New study plan' }).click()
  await page.getByLabel('Study goal').fill('Review graph concepts')
  await page.getByLabel(/DEMO101 ·/).check()
  await page.getByRole('button', { name: 'Generate study plan' }).click()
  await expect(page.getByRole('button', { name: 'Accept plan' })).toBeVisible({ timeout: 18_000 })
  await page.getByRole('button', { name: 'Accept plan' }).click()
  await expect(page.getByRole('heading', { name: 'Active plan progress' })).toBeVisible()
  await page.getByLabel('Active plan only').check()
  await page.getByRole('button', { name: 'Complete', exact: true }).click()
  await expect(page.getByText('1 / 1', { exact: true })).toBeVisible()
})

test('authorized import, calendar editing and notifications', async ({ page }) => {
  await login(page)
  await page.getByRole('link', { name: 'Utilities', exact: true }).click()
  await page.getByLabel('CSV or JSON file').setInputFiles('public/templates/authorized-example.csv')
  await page.getByRole('button', { name: 'Preview records' }).click()
  await page
    .getByLabel('Map DEMO101 · Example term')
    .selectOption({ label: 'DEMO101 · অ্যালগরিদম · Algorithms · Fictional current term' })
  await page.getByRole('button', { name: 'Validate mappings' }).click()
  await page.getByLabel('I have permission and verified every').check()
  await page.getByRole('button', { name: 'Import records', exact: true }).click()
  await expect(page.getByText('Authorized records imported')).toBeVisible()
  await page.getByRole('link', { name: 'Academic Analytics', exact: true }).click()
  await page.getByLabel('Target term').fill('Example term')
  await page.getByLabel('Verified grade points').fill('A=4.0\nB=3.0')
  await page.getByLabel('I verified the credit rules').check()
  await page.getByLabel('My relevant course history is complete').check()
  await page.getByRole('button', { name: 'Calculate GPA scenario' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Term GPA 4 · CGPA 3.5' })).toBeVisible()
  await page.getByRole('link', { name: 'Calendar', exact: true }).click()
  await page.getByRole('button', { name: 'Week', exact: true }).click()
  await page.getByRole('button', { name: 'Agenda', exact: true }).click()
  await page.getByRole('button', { name: 'New event' }).click()
  await page.getByLabel('Event title').fill('Fictional acceptance deadline')
  await page.getByLabel('Event date').fill(dayKey())
  await page.getByRole('combobox', { name: 'Kind', exact: true }).selectOption('deadline')
  await page.getByRole('button', { name: 'Save event' }).click()
  await expect(page.getByRole('heading', { name: 'Fictional acceptance deadline' })).toBeVisible()
  await page.getByRole('button', { name: 'Edit event' }).click()
  await page.getByLabel('Event title').fill('Fictional deadline updated')
  await page.getByRole('button', { name: 'Save event' }).click()
  await expect(page.getByRole('heading', { name: 'Fictional deadline updated' })).toBeVisible()
  await page.getByRole('link', { name: /^Notifications/ }).click()
  const notice = page.getByRole('listitem').filter({ hasText: 'Fictional deadline updated' })
  await notice.getByRole('button', { name: 'Mark read', exact: true }).click()
  await expect(notice.getByRole('button', { name: 'Mark unread' })).toBeVisible()
  await notice.getByRole('link', { name: 'Fictional deadline updated' }).click()
  await page.getByRole('button', { name: 'Delete event' }).click()
  await page.getByRole('button', { name: 'Confirm deletion' }).click()
  await expect(page.getByRole('heading', { name: 'Fictional deadline updated' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Month', exact: true }).click()
  const calendarTitle = page.locator('.calendar-toolbar h2')
  const currentMonth = await calendarTitle.textContent()
  await page.getByRole('button', { name: 'Next period' }).click()
  await expect(calendarTitle).not.toHaveText(currentMonth || '')
  await page.getByRole('button', { name: 'Previous period' }).click()
  await expect(calendarTitle).toHaveText(currentMonth || '')
  await shoot(page, 'desktop-calendar.png')
})

for (const viewport of [
  { width: 390, height: 844 },
  { width: 360, height: 800 },
]) {
  test('mobile workspace at ' + viewport.width + '×' + viewport.height, async ({ page }) => {
    await page.setViewportSize(viewport)
    await login(page)
    await fits(page)
    await shoot(page, 'mobile-dashboard-' + viewport.width + 'x' + viewport.height + '.png')
    const mobile = page.getByRole('navigation', { name: 'Mobile navigation' })
    await mobile.getByRole('link', { name: 'Inbox', exact: true }).click()
    await page.getByRole('link', { name: /Fictional exam notice/ }).click()
    await expect(page.getByRole('link', { name: 'Back to messages' })).toBeVisible()
    await fits(page)
    await shoot(page, 'mobile-inbox-' + viewport.width + 'x' + viewport.height + '.png')
    await mobile.getByRole('link', { name: 'Calendar', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Today', exact: true })).toBeVisible()
    await fits(page)
    await shoot(page, 'mobile-calendar-' + viewport.width + 'x' + viewport.height + '.png')
    await page.getByRole('button', { name: 'Open navigation' }).click()
    await page
      .getByRole('navigation', { name: 'Main navigation' })
      .getByRole('link', { name: 'Grades & Attendance' })
      .click()
    await expect(page.getByRole('heading', { name: 'Assessment components' })).toBeVisible()
    await fits(page)
    await shoot(page, 'mobile-progress-' + viewport.width + 'x' + viewport.height + '.png')
  })
}
