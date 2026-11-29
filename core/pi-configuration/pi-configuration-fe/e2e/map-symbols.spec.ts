import { expect, test } from '@playwright/test'

test('draws a one-foot image at default scale and scales it with zoom while preserving selection', async ({ page }) => {
  let imageLoads = 0
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname.replace(/^\/api(?=\/)/, '')
    await route.fulfill({ json: path === '/home-objects/' ? [{
      id: 'object', name: 'Image object', tags: [], user_data: {}, definition_id: 'definition',
      location: { x: -20, y: -14, z: 0 }, orientation: { x: 0, y: 0, z: 0, w: 1 },
    }] : path === '/home-object-definitions/' ? [{
      id: 'definition', name: 'Image definition', description: null, descriptive_image: null, urls: [],
      symbol: { type: 'image', image: 'http://localhost:5173/map-symbol.svg' },
      metadata: { created_date: '', last_updated_date: '' },
    }] : [] })
  })
  await page.route('http://localhost:5173/map-symbol.svg', async route => {
    imageLoads++
    await route.fulfill({ contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="#ff0000"/></svg>' })
  })
  await page.goto('/pi-website/')
  const canvas = page.locator('.konvajs-content')
  const redBounds = () => canvas.locator('canvas').evaluateAll(canvases => {
    const points: { x: number; y: number }[] = []
    for (const element of canvases) {
      if (!(element instanceof HTMLCanvasElement)) continue
      const context = element.getContext('2d')!
      const pixels = context.getImageData(0, 0, element.width, element.height).data
      for (let y = 50; y < 190; y++) for (let x = 30; x < 170; x++) {
        const offset = (y * element.width + x) * 4
        if (pixels[offset]! > 240 && pixels[offset + 1]! < 10 && pixels[offset + 2]! < 10) points.push({ x, y })
      }
    }
    if (!points.length) return null
    return { width: Math.max(...points.map(point => point.x)) - Math.min(...points.map(point => point.x)) + 1,
      height: Math.max(...points.map(point => point.y)) - Math.min(...points.map(point => point.y)) + 1 }
  })
  await expect.poll(redBounds).toEqual({ width: 20, height: 20 })
  await canvas.click({ position: { x: 100, y: 120 } })
  await expect(page.locator('#object-name-label')).toHaveText('Image object')
  await canvas.hover({ position: { x: 100, y: 120 } })
  for (let index = 0; index < 70; index++) await page.mouse.wheel(0, -100)
  await expect.poll(redBounds).toEqual({ width: 100, height: 100 })
  expect(imageLoads).toBe(1)
})
