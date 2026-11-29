import { expect, test } from '@playwright/test'

test('connects a device from home object details and supports cancel, Escape, and retry', async ({ page }) => {
  const writes: unknown[] = []
  let failWrite = true
  await page.route('**/measurement', route => route.fulfill({ json: {} }))
  await page.route('**/data-ingestion/**', route => route.fulfill({ json: [] }))
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname.replace(/^\/api(?=\/)/, '')
    if (path === '/home-objects/') {
      await route.fulfill({ json: [{
        id: 'home-id', name: 'Living Room', creation_date: '2026-01-01',
        tags: ['indoor', 'device'], user_data: { model: 'Sensor' }, location: { x: -20, y: -14, z: 0 },
        orientation: { x: 0, y: 0, z: 0, w: 1 },
      }] })
    } else if (path === '/devices/') {
      await route.fulfill({ json: [{
        id: 'sensor-id', name: 'Sensor one', creation_date: '2026-01-01',
        device_status: { case: 'UNPROVISIONED' },
      }] })
    } else if (path === '/devices/Sensor%20one/provision') {
      writes.push(route.request().postDataJSON())
      await route.fulfill({ status: failWrite ? 422 : 200, json: null })
    } else {
      await route.fulfill({ json: [] })
    }
  })
  await page.goto('/pi-website/')
  const canvas = page.locator('.konvajs-content')
  await expect(canvas).toBeVisible()
  const details = page.locator('aside.object-details')
  await expect(async () => {
    await canvas.click({ position: { x: 100, y: 120 } })
    await expect(details).toBeVisible()
  }).toPass()
  const bounds = await details.boundingBox()
  expect(bounds!.width).toBeCloseTo(Math.max(420, page.viewportSize()!.width * 0.3), 0)
  expect(page.viewportSize()!.width - bounds!.x - bounds!.width).toBeLessThanOrEqual(9)
  const tag = await details.getByLabel('Tag 1', { exact: true }).boundingBox()
  const removeTag = await details.getByRole('button', { name: 'Remove tag 1' }).boundingBox()
  expect(removeTag!.x).toBeGreaterThan(tag!.x + tag!.width)
  await details.getByRole('tab', { name: 'User Data', exact: true }).click()
  const key = await details.getByLabel('Key 1', { exact: true }).boundingBox()
  const value = await details.getByLabel('Value 1', { exact: true }).boundingBox()
  const removeData = await details.getByRole('button', { name: 'Remove user data 1' }).boundingBox()
  expect(value!.y).toBeGreaterThanOrEqual(key!.y + key!.height)
  expect(value!.x).toBeCloseTo(key!.x, 0)
  expect(removeData!.x).toBeGreaterThan(key!.x + key!.width)
  await details.getByRole('tab', { name: 'General', exact: true }).click()
  await page.setViewportSize({ width: 300, height: 844 })
  expect((await details.boundingBox())!.width).toBeGreaterThanOrEqual(420)
  await page.setViewportSize({ width: 1280, height: 720 })
  await details.getByLabel('Tag 1', { exact: true }).click()
  await expect(details).toBeVisible()
  await page.locator('body').click({ position: { x: 1, y: 1 } })
  await expect(details).toHaveCount(0)
  await canvas.click({ position: { x: 100, y: 120 } })
  await expect(details).toBeVisible()
  await details.getByRole('button', { name: 'Edit name' }).click()
  await details.getByLabel('Name', { exact: true }).fill('Unsaved edit')
  await details.getByRole('tab', { name: 'Device Data', exact: true }).click()
  await expect(details.getByRole('heading', { name: 'Pi Data', exact: true })).toHaveCount(0)
  await expect(details.getByRole('button', { name: 'Refresh', exact: true })).toHaveCount(0)
  await details.getByRole('button', { name: 'Connect device' }).click()
  const modal = page.locator('dialog.provision-dialog')
  await expect(modal).toBeVisible()
  await expect(modal.getByLabel('MAC address')).toHaveClass(/form-control/)
  await expect(modal.getByRole('button', { name: 'Connect device' })).toHaveClass(/btn-primary/)
  await modal.getByLabel('Device', { exact: true }).selectOption('sensor-id')
  await modal.getByLabel('MAC address').fill('AA:BB:CC:DD:EE:FF')
  await modal.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(modal).toHaveCount(0)
  expect(writes).toEqual([])
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('Unsaved edit')
  await details.getByRole('button', { name: 'Connect device' }).click()
  await expect(modal).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(modal).toHaveCount(0)
  await expect(details).toBeVisible()
  expect(writes).toEqual([])
  await details.getByRole('button', { name: 'Connect device' }).click()
  await modal.getByLabel('Device', { exact: true }).selectOption('sensor-id')
  await modal.getByLabel('MAC address').fill(' AA:BB:CC:DD:EE:FF ')
  await modal.getByRole('button', { name: 'Connect device' }).click()
  await expect(modal.getByRole('alert')).toContainText('HTTP 422')
  await expect(modal.getByLabel('MAC address')).toHaveValue(' AA:BB:CC:DD:EE:FF ')
  failWrite = false
  await modal.getByRole('button', { name: 'Connect device' }).click()
  await expect(modal).toHaveCount(0)
  await expect(details.getByText('Device Sensor one connected.', { exact: true })).toBeVisible()
  await expect(details.getByRole('button', { name: 'Connect device' })).toHaveCount(0)
  await expect(details.getByRole('heading', { name: 'Pi Data', exact: true })).toBeVisible()
  await expect(details.getByRole('button', { name: 'Refresh', exact: true })).toBeVisible()
  await expect(page.locator('li')).toContainText('Sensor one - AA:BB:CC:DD:EE:FF')
  expect(writes).toEqual([
    { mac_address: 'AA:BB:CC:DD:EE:FF', home_object_id: 'home-id' },
    { mac_address: 'AA:BB:CC:DD:EE:FF', home_object_id: 'home-id' },
  ])
})
