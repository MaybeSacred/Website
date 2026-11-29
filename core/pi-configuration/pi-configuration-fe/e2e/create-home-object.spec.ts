import { expect, test } from '@playwright/test'

test('names a home object before writing and keeps the modal open through errors and pending responses', async ({ page }) => {
  let writes = 0
  let release: (() => void) | undefined
  await page.route('**/api/**', async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: [] })
    writes++
    expect(route.request().postDataJSON().name).toBe('Garden')
    if (writes === 1) {
      return route.fulfill({ status: 422, json: { detail: 'Home object name already exists: Garden' } })
    }
    await new Promise<void>(resolve => { release = resolve })
    await route.fulfill({ json: null })
  })
  await page.goto('/pi-website/')
  await page.getByRole('button', { name: 'Add Home Object', exact: true }).click()
  const modal = page.getByRole('dialog', { name: 'New home object', exact: true })
  await expect(modal).toBeVisible()
  expect(writes).toBe(0)
  await expect(modal.getByRole('button', { name: 'Create home object', exact: true })).toBeDisabled()
  await modal.getByLabel('Name', { exact: true }).fill('  Garden  ')
  await modal.getByRole('button', { name: 'Create home object', exact: true }).click()
  await expect(modal.getByRole('alert')).toContainText('Home object name already exists: Garden')
  await expect(modal).toBeVisible()
  await expect(modal.getByLabel('Name', { exact: true })).toHaveValue('  Garden  ')
  await modal.getByRole('button', { name: 'Create home object', exact: true }).click()
  await expect.poll(() => writes).toBe(2)
  await expect(modal).toBeVisible()
  await expect(modal.getByRole('button', { name: 'Cancel', exact: true })).toBeDisabled()
  await page.keyboard.press('Escape')
  await expect(modal).toBeVisible()
  release!()
  await expect(modal).toBeHidden()
  expect(writes).toBe(2)
})
