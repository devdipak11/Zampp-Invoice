import { expect, test } from '@playwright/test'

test('reset → happy path auto-approves → bank change is held as critical', async ({ page, request }) => {
  expect((await request.post('/api/demo/reset')).ok()).toBeTruthy()

  // Scenario 01 from the Process page
  await page.goto('/new')
  const row01 = page.locator('li', { hasText: 'Happy path — packaging supplier' })
  await row01.getByRole('button', { name: 'Run' }).click()
  await expect(page).toHaveURL(/\/runs\/\d+$/)
  await expect(page.getByText('Approved automatically.', { exact: false })).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('section').getByText('Auto-approved').first()).toBeVisible()
  // all nine stages rendered
  for (const stage of ['Receive', 'Read document', 'Extract', 'Validate', 'Vendor check', 'Duplicate check', 'PO & receipt match', 'Decide', 'Explain & act']) {
    await expect(page.getByText(stage, { exact: true }).first()).toBeVisible()
  }
  await page.getByRole('button', { name: 'ERP payload' }).click()
  await expect(page.getByRole('dialog').getByText('vendor master (never the invoice)')).toBeVisible()
  await page.keyboard.press('Escape')

  // Scenario 07: changed bank details
  await page.goto('/new')
  await page.locator('li', { hasText: 'EC4 — changed bank details' }).getByRole('button', { name: 'Run' }).click()
  await expect(page.getByText('Held for review (critical risk).', { exact: false })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText('· critical').first()).toBeVisible()
  await expect(page.getByText('The question for you')).toBeVisible()
  await page.getByRole('button', { name: 'Bank change verification' }).click()
  await expect(page.getByRole('dialog').getByText('accounts@orionelectricals.example')).toBeVisible()
  await page.keyboard.press('Escape')

  // It tops the review queue
  await page.goto('/review')
  await expect(page.locator('article, div').filter({ hasText: 'Orion Electricals is asking to be paid' }).first()).toBeVisible()

  // Dashboard reconciles
  await page.goto('/')
  await expect(page.getByText('Invoices processed')).toBeVisible()
  await expect(page.getByRole('cell', { name: /SGP\/26-27\/0142/ })).toBeVisible()
})
