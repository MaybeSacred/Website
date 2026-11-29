import { expect, test } from '@playwright/test'

test('tabs device readings, saves multiline values, and confirms deletion with retry', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  const objects = [
    {
      id: 'device-home', name: 'Garden Sensor', creation_date: '2026-01-01',
      tags: ['device'], user_data: { ip_address: 'sensor.local', notes: 'Original' },
      child_home_objects: ['child-home'],
      location: { x: -20, y: -14, z: 0 }, orientation: { x: 0, y: 0, z: 0, w: 1 },
    },
    {
      id: 'ordinary-home', name: 'Chair', creation_date: '2026-01-01',
      tags: ['Device'], user_data: {}, location: { x: -12.5, y: -5, z: 0 },
      orientation: { x: 0, y: 0, z: 0, w: 1 },
    },
    {
      id: 'child-home', name: 'Child sensor', creation_date: '2026-01-01',
      tags: [], user_data: {}, location: { x: -5, y: 0, z: 0 },
      orientation: { x: 0, y: 0, z: 0, w: 1 },
    },
  ]
  let reads = 0
  let reachable = true
  let deleteAttempts = 0
  let failDelete = true
  await page.route('http://sensor.local/**', async route => {
    if (new URL(route.request().url()).pathname === '/measurement') {
      reads++
      if (!reachable) return route.abort('failed')
      await route.fulfill({ json: { cpu_temperature: 38, temperature: 21, humidity: 55, moisture: 40 } })
    } else {
      await route.fulfill({ json: {
        general: {
          enable_dht20_sensor: true, enable_stemma_moisture_sensor: false,
          enable_sht30_sensor: false, enable_sht40_sensor: false, enable_moisture_temp_humidity: false,
          measurement_interval: 60, heartbeat_interval: 60, data_write_interval: 60,
        },
        network: { ingestion_server_port: 8000, network_ssid: 'Home', ingestion_server_url: 'server' },
        logging: { enable_logging: false, log_level: 1 }, version: 'test',
      } })
    }
  })
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname.replace(/^\/api(?=\/)/, '')
    if (path === '/home-objects/') await route.fulfill({ json: objects })
    else if (path === '/devices/') await route.fulfill({ json: [{
      id: 'sensor', name: 'Sensor', creation_date: '', device_status: {
        case: 'PROVISIONED', home_object_id: 'device-home', mac_address: 'mac',
      },
    }] })
    else if (path === '/home-objects/device-home/update') {
      Object.assign(objects[0]!, route.request().postDataJSON())
      await route.fulfill({ json: null })
    } else if (path === '/home-objects/device-home' && route.request().method() === 'DELETE') {
      deleteAttempts++
      if (failDelete) await route.fulfill({ status: 500, json: { detail: 'offline' } })
      else {
        objects.splice(0, 1)
        objects.splice(objects.findIndex(object => object.id === 'child-home'), 1)
        await route.fulfill({ status: 204 })
      }
    } else await route.fulfill({ json: [] })
  })
  await page.goto('/pi-website/')
  const canvas = page.locator('.konvajs-content')
  const details = page.locator('aside.object-details')
  await expect(canvas).toBeVisible()
  await canvas.click({ position: { x: 100, y: 120 } })
  await expect(details).toBeVisible()
  await expect(details.getByRole('tab')).toHaveText(['General', 'User Data', 'Device Data'])
  expect(reads).toBe(0)
  const name = await details.locator('#object-name-label').boundingBox()
  const edit = await details.getByRole('button', { name: 'Edit name' }).boundingBox()
  const close = await details.getByRole('button', { name: 'Close object details' }).boundingBox()
  expect(Math.abs((name!.y + name!.height / 2) - (close!.y + close!.height / 2))).toBeLessThan(2)
  expect(Math.abs((edit!.y + edit!.height / 2) - (close!.y + close!.height / 2))).toBeLessThan(2)
  expect(close!.x).toBeGreaterThan(edit!.x)
  await expect(details.locator('.object-details-header').getByRole('button', { name: 'Delete', exact: true })).toBeVisible()
  await details.getByRole('tab', { name: 'User Data', exact: true }).click()
  await expect(details.getByRole('button', { name: 'Connect device' })).toBeHidden()
  await expect(details.getByLabel('Value 2', { exact: true })).toHaveJSProperty('tagName', 'TEXTAREA')
  await details.getByLabel('Value 2', { exact: true }).fill('Line one\nLine two')
  await details.getByRole('tab', { name: 'Device Data', exact: true }).click()
  await expect(details.getByText('CPU Temperature: 38°C', { exact: true })).toBeVisible()
  await expect(details.getByText('Moisture: 40%', { exact: true })).toBeVisible()
  await expect(details.getByText('IP Address: sensor.local', { exact: true })).toBeVisible()
  await expect(details.getByLabel('Device online', { exact: true })).toBeVisible()
  await expect(details.getByRole('button', { name: 'Connect device' })).toHaveCount(0)
  await expect(details.locator('#measurement-ip')).toHaveCount(0)
  expect(reads).toBe(1)
  await details.getByRole('button', { name: 'Refresh', exact: true }).click()
  await expect.poll(() => reads).toBe(2)
  reachable = false
  await details.getByRole('button', { name: 'Refresh', exact: true }).click()
  await expect(details.getByLabel('Device offline', { exact: true })).toBeVisible()
  reachable = true
  await details.getByRole('button', { name: 'Refresh', exact: true }).click()
  await expect(details.getByLabel('Device online', { exact: true })).toBeVisible()
  await details.getByRole('tab', { name: 'User Data', exact: true }).click()
  await expect(details.getByLabel('Value 2', { exact: true })).toHaveValue('Line one\nLine two')
  await details.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(details.getByRole('status')).toContainText('Saved')
  expect(objects[0]!.user_data.notes).toBe('Line one\nLine two')
  await details.getByRole('button', { name: 'Close object details' }).click()
  await canvas.click({ position: { x: 250, y: 300 } })
  await expect(details.getByRole('tab', { name: 'Device Data' })).toHaveCount(0)
  await expect(details.getByRole('tab', { name: 'General', exact: true })).toHaveAttribute('aria-selected', 'true')
  await details.getByRole('button', { name: 'Close object details' }).click()
  await canvas.click({ position: { x: 100, y: 120 } })
  await details.getByRole('tab', { name: 'User Data', exact: true }).click()
  await expect(details.getByLabel('Value 2', { exact: true })).toHaveValue('Line one\nLine two')
  await details.getByRole('tab', { name: 'General', exact: true }).click()
  await details.getByRole('button', { name: 'Delete', exact: true }).click()
  const confirmation = page.getByRole('dialog', { name: 'Delete Garden Sensor?' })
  await expect(confirmation).toBeVisible()
  await expect(confirmation).toContainText('all child home objects at every level')
  await confirmation.getByRole('button', { name: 'Cancel', exact: true }).click()
  expect(deleteAttempts).toBe(0)
  await details.getByRole('button', { name: 'Delete', exact: true }).click()
  await confirmation.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(confirmation.getByRole('alert')).toContainText('HTTP 500')
  failDelete = false
  await confirmation.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(confirmation).toHaveCount(0)
  await expect(details).toHaveCount(0)
  expect(deleteAttempts).toBe(2)
  await canvas.click({ position: { x: 100, y: 120 } })
  await expect(details).toHaveCount(0)
  await canvas.click({ position: { x: 400, y: 400 } })
  await expect(details).toHaveCount(0)
  expect(errors).toEqual([])
})
