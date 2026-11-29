import { expect, test } from '@playwright/test'

test('preview uses Lux without Vue starter layout and follows Bootstrap color modes', async ({ page }) => {
  await page.route('**/api/**', route => route.fulfill({ json: [] }))
  await page.goto('/pi-website/')
  const button = page.getByRole('button', { name: 'Add Home Object', exact: true })
  await expect(button).toBeVisible()
  await expect(button).toHaveCSS('border-radius', '0px')
  await expect(button).toHaveCSS('text-transform', 'uppercase')
  await expect(page.locator('body')).toHaveCSS('display', 'block')
  await expect(page.locator('#app')).toHaveCSS('display', 'block')
  await expect(page.locator('#app')).toHaveCSS('padding', '0px')
  for (const canvas of await page.locator('.konvajs-content canvas').all()) {
    await expect(canvas).toHaveCSS('letter-spacing', 'normal')
    await expect(canvas).toHaveCSS('word-spacing', '0px')
    const width = await canvas.evaluate(element => {
      const context = (element as HTMLCanvasElement).getContext('2d')!
      context.save()
      context.font = '14px Arial'
      const measured = context.measureText('Garden Sensor').width
      context.restore()
      return measured
    })
    expect(width).toBeLessThan(110)
  }
  for (const mode of ['light', 'dark']) {
    await page.evaluate(value => {
      localStorage.setItem('theme', value)
    }, mode)
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-bs-theme', mode)
    const palette = await page.locator('html').evaluate(element => {
      const style = getComputedStyle(element)
      return [style.getPropertyValue('--color-background').trim(),
        style.getPropertyValue('--bs-body-bg').trim()]
    })
    expect(palette[0]).toBe(palette[1])
  }
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.locator('#app')).toHaveCSS('display', 'block')
  await expect(button).toHaveCSS('border-radius', '0px')
})
