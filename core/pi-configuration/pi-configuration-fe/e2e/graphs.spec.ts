import { expect, test } from '@playwright/test'

test('moves graphs off the map and supports direct URLs and navigation history', async ({ page }) => {
  let measurements = 0
  await page.route('**/api/**', route => route.fulfill({
    json: route.request().url().endsWith('/devices/') ? [{
      id: 'sensor', name: 'Sensor', creation_date: '',
      device_status: { case: 'PROVISIONED', mac_address: 'aa:bb:cc:dd:ee:ff', home_object_id: 'home' },
    }] : [],
  }))
  await page.route('**/api/data-ingestion/**', async route => {
    measurements++
    await route.fulfill({ json: [] })
  })
  await page.goto('/pi-website/')
  const navigation = page.getByRole('navigation', { name: 'Main navigation' })
  await expect(page.locator('.konvajs-content')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Devices', exact: true })).toBeVisible()
  expect(measurements).toBe(0)
  await navigation.getByRole('link', { name: 'Graphs', exact: true }).click()
  await expect(page).toHaveURL(/\/pi-website\/graphs$/)
  await expect(page.getByRole('heading', { name: 'Graphs', exact: true })).toBeVisible()
  await expect(page.locator('main canvas')).toBeVisible()
  await expect(page.locator('.konvajs-content')).toHaveCount(0)
  await expect.poll(() => measurements).toBe(1)
  await page.goBack()
  await expect(page.locator('.konvajs-content')).toBeVisible()
  await page.goForward()
  await expect(page.getByRole('heading', { name: 'Graphs', exact: true })).toBeVisible()
  await page.reload()
  await expect(page.locator('main canvas')).toBeVisible()
  await expect.poll(() => measurements).toBe(3)
  await navigation.getByRole('link', { name: 'Map', exact: true }).click()
  await expect(page.locator('.konvajs-content')).toBeVisible()
})
