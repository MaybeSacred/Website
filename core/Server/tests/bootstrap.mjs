import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { createServer } from 'node:net'
import { fileURLToPath } from 'node:url'
import { setTimeout } from 'node:timers/promises'
import { chromium } from '../../pi-configuration/pi-configuration-fe/node_modules/playwright/index.mjs'

const root = fileURLToPath(new URL('../../../', import.meta.url))
const probe = createServer()
probe.listen(0, '127.0.0.1')
await once(probe, 'listening')
const port = probe.address().port
await new Promise(resolve => probe.close(resolve))
const origin = `http://127.0.0.1:${port}`
const server = spawn('dotnet', [
  `${root}core/Server/bin/Debug/net8.0/Server.dll`,
  '--port', String(port), '--homefolder', `${root}public`,
], { stdio: ['ignore', 'pipe', 'pipe'] })
const exited = once(server, 'exit')
let logs = ''
server.stdout.on('data', chunk => { logs = (logs + chunk).slice(-20000) })
server.stderr.on('data', chunk => { logs = (logs + chunk).slice(-20000) })
let browser

try {
  let ready = false
  for (let attempt = 0; attempt < 100; attempt++) {
    assert.equal(server.exitCode, null, `Parent server exited:\n${logs}`)
    try {
      ready = (await fetch(`${origin}/`)).ok
    } catch (error) {
      if (error.cause?.code !== 'ECONNREFUSED') throw error
    }
    if (ready) break
    await setTimeout(100)
  }
  assert.ok(ready, `Parent server did not become ready:\n${logs}`)

  for (const [asset, marker] of [
    ['/bootstrap.min.css', 'Bootswatch v5.3.8'],
    ['/bootstrap.bundle.min.js', 'Bootstrap v5.3.8'],
  ]) {
    const response = await fetch(`${origin}${asset}`)
    assert.equal(response.status, 200, asset)
    assert.ok((await response.text()).includes(marker), `${asset} version`)
  }

  browser = await chromium.launch({ headless: true })
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  // Avoid unrelated external image/font requests; all theme assets remain real.
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin === origin && url.pathname.startsWith('/api/')) {
      return route.fulfill({ json: [] })
    }
    if (url.origin === origin) return route.continue()
    if (url.pathname === '/configuration') {
      return route.fulfill({ json: {
        general: {
          enable_dht20_sensor: false, enable_stemma_moisture_sensor: false,
          enable_sht30_sensor: false, enable_sht40_sensor: false, enable_moisture_temp_humidity: false,
          measurement_interval: 60, heartbeat_interval: 60, data_write_interval: 60,
        },
        network: { ingestion_server_port: 8000, network_ssid: '', ingestion_server_url: '' },
        logging: { enable_logging: false, log_level: 1 }, version: 'test',
      } })
    }
    if (url.port === '8000' || ['/measurement', '/configuration'].includes(url.pathname)
      || url.pathname.includes('/data-ingestion/')) {
      return route.fulfill({ json: ['/measurement', '/configuration'].includes(url.pathname) ? {} : [] })
    }
    return route.abort()
  })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  for (const path of ['/', '/about', '/all-programming-links', '/experimental', '/pi-website', '/pi-website/libraries', '/pi-website/graphs']) {
    const response = await page.goto(`${origin}${path}`)
    assert.equal(response.status(), 200, path)
    await page.waitForFunction(() => window.bootstrap?.Collapse?.VERSION === '5.3.8')
    assert.equal(await page.locator('script[src*="jquery"], script[src*="popper.js"], [data-toggle], [data-target], .sr-only, .form-inline').count(), 0)
    assert.equal(await page.locator('link[rel="stylesheet"]').evaluateAll(links =>
      links.filter(link => link.href.endsWith('/bootstrap.min.css')).length), 1)
    const theme = await page.locator('.navbar').evaluate(element => ({
      background: getComputedStyle(element).backgroundColor,
      mode: element.getAttribute('data-bs-theme'),
    }))
    assert.equal(theme.mode, 'dark')
    assert.equal(theme.background, 'rgb(26, 26, 26)', 'Preserve Lux black primary color')
    const button = await page.locator('.navbar button[type="submit"]').evaluate(element => ({
      radius: getComputedStyle(element).borderRadius,
      transform: getComputedStyle(element).textTransform,
    }))
    assert.equal(button.radius, '0px', 'Preserve square Lux buttons')
    assert.equal(button.transform, 'uppercase', 'Preserve Lux typography')
    assert.equal(await page.locator('#navbarNavAltMarkup').isVisible(), true)
    assert.equal(await page.getByRole('button', { name: 'Toggle navigation' }).isVisible(), false)
    const utilities = await page.evaluate(() => {
      const element = document.createElement('div')
      element.className = 'ms-2 ps-2 pe-1'
      document.body.append(element)
      const style = getComputedStyle(element)
      const result = [style.marginLeft, style.paddingLeft, style.paddingRight]
      element.remove()
      return result
    })
    assert.deepEqual(utilities, ['8px', '8px', '4px'])

    if (path !== '/experimental') {
      assert.equal(await page.locator('.linkSideBar a[href="/pi-website"]').textContent(), 'Smart Home')
      assert.equal(await page.locator('.linkSideBar a[href="/pi-website/libraries"]').textContent(), 'Smart Home Library')
      const themeToggle = page.locator('#site-theme-toggle')
      const search = page.getByRole('searchbox', { name: 'Search' })
      const searchButton = page.getByRole('button', { name: 'Search', exact: true })
      const checkSearchLayout = async () => {
        const [themeBounds, inputBounds, buttonBounds] = await Promise.all([
          themeToggle.boundingBox(), search.boundingBox(), searchButton.boundingBox(),
        ])
        assert.ok(themeBounds.x + themeBounds.width <= inputBounds.x)
        assert.ok(inputBounds.x + inputBounds.width <= buttonBounds.x)
        assert.ok(Math.abs(inputBounds.y + inputBounds.height / 2 - buttonBounds.y - buttonBounds.height / 2) < 1)
      }
      await checkSearchLayout()
      const current = await page.locator('html').getAttribute('data-bs-theme')
      await themeToggle.click()
      const next = current === 'dark' ? 'light' : 'dark'
      await page.waitForFunction(value => document.documentElement.dataset.bsTheme === value, next)
      assert.equal(await page.evaluate(() => localStorage.getItem('theme')), next)
      await page.reload()
      assert.equal(await page.locator('html').getAttribute('data-bs-theme'), next)
      if (path.startsWith('/pi-website')) {
        await page.waitForFunction(() => document.querySelector('#app')?.children.length > 0)
        assert.equal(await page.locator('img[alt="Vue logo"], #app .theme-toggle').count(), 0)
        const stylesheet = page.locator('link[href="/dist/assets/smart-home.css"]')
        assert.equal(await stylesheet.count(), 1, 'Embedded Vue stylesheet included')
        const cssResponse = await fetch(`${origin}/dist/assets/smart-home.css`)
        assert.equal(cssResponse.status, 200)
        assert.match(await cssResponse.text(), /--color-background:\s*var\(--bs-body-bg\)/)
        await page.waitForFunction(() => {
          const style = [...document.styleSheets].find(sheet => sheet.href?.endsWith('/dist/assets/smart-home.css'))
          return style?.cssRules.length > 0
        })
        const layout = await page.locator('#app').evaluate(element => {
          const appStyle = getComputedStyle(element)
          const bodyStyle = getComputedStyle(document.body)
          return { appDisplay: appStyle.display, padding: appStyle.padding,
            bodyDisplay: bodyStyle.display, font: bodyStyle.fontFamily,
            text: getComputedStyle(document.documentElement).getPropertyValue('--color-text').trim(),
            bootstrapText: getComputedStyle(document.documentElement).getPropertyValue('--bs-body-color').trim() }
        })
        assert.equal(layout.appDisplay, 'block')
        assert.equal(layout.padding, '0px')
        assert.equal(layout.bodyDisplay, 'block')
        assert.ok(!layout.font.includes('Inter'))
        assert.equal(layout.text, layout.bootstrapText)
        if (path === '/pi-website') {
          const control = await page.getByRole('button', { name: 'Add Home Object', exact: true }).evaluate(element => ({
            radius: getComputedStyle(element).borderRadius,
            transform: getComputedStyle(element).textTransform,
          }))
          assert.equal(control.radius, '0px')
          assert.equal(control.transform, 'uppercase')
        }
        assert.equal(await page.getByRole('heading', { name: 'Pi Config', exact: true }).count(), 0)
        await themeToggle.click()
        await page.waitForFunction(value => document.documentElement.dataset.bsTheme === value, current)
        if (path === '/pi-website') {
          await page.waitForFunction(value => document.querySelector('.konvajs-content canvas') !== null
            && document.documentElement.dataset.theme === value, current)
        }
      }
      await page.setViewportSize({ width: 390, height: 844 })
      await checkSearchLayout()
      await page.setViewportSize({ width: 1280, height: 900 })
    }

    await page.setViewportSize({ width: 390, height: 844 })
    const toggle = page.getByRole('button', { name: 'Toggle navigation' })
    const menu = page.locator('#navbarNavAltMarkup')
    assert.equal(await menu.isVisible(), false)
    await toggle.click()
    await page.waitForFunction(() => document.querySelector('#navbarNavAltMarkup').classList.contains('show'))
    assert.equal(await toggle.getAttribute('aria-expanded'), 'true')
    assert.equal(await menu.isVisible(), true)
    await toggle.click()
    await page.waitForFunction(() => !document.querySelector('#navbarNavAltMarkup').classList.contains('show')
      && !document.querySelector('#navbarNavAltMarkup').classList.contains('collapsing'))
    assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
    assert.equal(await menu.isVisible(), false)
    await page.setViewportSize({ width: 1280, height: 900 })
    console.log(`PASS ${path}: Lux theme, Bootstrap 5 utilities, desktop/mobile collapse`)
  }
  assert.deepEqual(errors, [], 'No browser runtime errors')
  console.log('PASS local Bootstrap/Bootswatch 5.3.8 assets and browser checks')
} finally {
  try {
    if (browser) await browser.close()
  } finally {
    if (server.exitCode === null) server.kill('SIGTERM')
    await exited
  }
}
