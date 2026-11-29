import { expect, test } from '@playwright/test'
import type { HomeObjectDefinition } from '../src/types/homeObjectDefinition'

test('confirms definition deletion, displays in-use conflicts and clears selection after the last deletion', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  const definitions: HomeObjectDefinition[] = ['one', 'two'].map(id => ({
    id, name: id === 'one' ? 'Planter' : 'Sensor', description: null,
    descriptive_image: null, urls: [], symbol: null,
    metadata: { created_date: '', last_updated_date: '' },
  }))
  let attempts = 0
  let inUse = true
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname.replace(/^\/api(?=\/)/, '')
    if (path === '/home-object-definitions/') await route.fulfill({ json: definitions })
    else if (path.startsWith('/home-object-definitions/') && route.request().method() === 'DELETE') {
      attempts++
      if (inUse) {
        await route.fulfill({ status: 409, json: {
          detail: 'Clear home object definition references before deleting this definition',
        } })
      } else {
        definitions.splice(definitions.findIndex(item => item.id === path.split('/').pop()), 1)
        await route.fulfill({ status: 204 })
      }
    } else await route.fulfill({ json: [] })
  })
  await page.goto('/pi-website/?other=keep&show-definitions=true&definition=one')
  const manager = page.locator('dialog.definitions-dialog')
  const details = manager.getByRole('region', { name: 'Definition details' })
  const confirmation = manager.locator('[aria-labelledby="delete-definition-title"]')
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('Planter')
  await manager.getByRole('button', { name: 'Delete definition', exact: true }).click()
  await expect(confirmation).toBeVisible()
  await confirmation.getByRole('button', { name: 'Cancel', exact: true }).click()
  expect(attempts).toBe(0)
  await manager.getByRole('button', { name: 'Delete definition', exact: true }).click()
  await confirmation.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(confirmation.getByRole('alert')).toContainText('Clear home object definition references')
  inUse = false
  await confirmation.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(confirmation).toBeHidden()
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('Sensor')
  await expect(manager.getByRole('button', { name: 'Planter', exact: true })).toHaveCount(0)
  await expect(page).toHaveURL(/definition=two/)
  await manager.getByRole('button', { name: 'Delete definition', exact: true }).click()
  await confirmation.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(confirmation).toBeHidden()
  await expect(manager).toContainText('Select a definition or add a new one.')
  await expect(page).not.toHaveURL(/[?&]definition=/)
  expect(new URL(page.url()).searchParams.get('other')).toBe('keep')
  await page.reload()
  await expect(manager).toBeVisible()
  await expect(manager).not.toContainText('Definition not found.')
  expect(attempts).toBe(3)
  expect(errors).toEqual([])
})

test('associates a searched definition and restores its editor through URL and browser history', async ({ page }) => {
  const homeObject = {
    id: 'tower', name: 'My tower', tags: [], user_data: {}, creation_date: '', child_home_objects: [],
    location: { x: -20, y: -14, z: 0 }, orientation: { x: 0, y: 0, z: 0, w: 1 }, definition_id: null as string | null,
  }
  const definitions: HomeObjectDefinition[] = [
    { id: 'garden', name: 'Garden tower', description: 'Outdoor herbs',
      descriptive_image: 'https://example.com/description.png', urls: ['https://example.com/manual'],
      symbol: null, metadata: { created_date: '', last_updated_date: '' } },
    { id: 'sensor', name: 'Sensor', description: 'Indoor electronics',
      descriptive_image: null, urls: [], symbol: null, metadata: { created_date: '', last_updated_date: '' } },
  ]
  const definitionRequests: string[] = []
  await page.route('**/measurement', route => route.fulfill({ json: {} }))
  await page.route('**/data-ingestion/**', route => route.fulfill({ json: [] }))
  await page.route('**/api/**', async route => {
    const url = route.request().url()
    if (url.endsWith('/home-object-definitions/')) {
      definitionRequests.push(url)
      await route.fulfill({ json: definitions })
    } else if (url.endsWith('/home-objects/')) {
      await route.fulfill({ json: [homeObject] })
    } else if (url.endsWith('/home-objects/tower/update')) {
      const update = route.request().postDataJSON()
      if ('name' in update) {
        expect(update).toEqual({ name: 'Renamed tower' })
        homeObject.name = update.name
      } else {
        expect(update).toEqual({ definition_id: 'garden' })
        homeObject.definition_id = 'garden'
      }
      await route.fulfill({ json: homeObject })
    } else {
      await route.fulfill({ json: [] })
    }
  })
  await page.route('https://example.com/description.png', route => route.fulfill({
    contentType: 'image/png',
    body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64'),
  }))
  await page.goto('/pi-website/?other=keep')
  await expect.poll(() => definitionRequests.length).toBe(1)
  await expect(async () => {
    await page.locator('.konvajs-content').click({ position: { x: 100, y: 120 } })
    await expect(page.locator('#object-name-label')).toHaveText('My tower')
  }).toPass()
  await expect(page.getByText('Home object details', { exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: 'Edit name' }).click()
  await page.getByLabel('Name', { exact: true }).fill('Unsaved name')
  await page.getByRole('button', { name: 'Associate Definition', exact: true }).click()
  const picker = page.getByRole('dialog', { name: 'Associate home definition' })
  await picker.getByLabel('Search definitions').fill('  HERBS ')
  await expect(picker.getByText('Indoor electronics')).toHaveCount(0)
  await picker.getByRole('radio', { name: /Garden tower/ }).check()
  await picker.getByRole('button', { name: 'Confirm definition' }).click()
  await expect(picker).toHaveCount(0)
  await expect(page.locator('.associated-definition')).toContainText('Garden tower')
  await expect(page.getByRole('button', { name: 'Associate Definition', exact: true })).toHaveCount(0)
  await expect(page.locator('.associated-definition').getByRole('button', { name: 'Change Definition' })).toBeVisible()
  await expect(page.locator('.associated-definition img')).toBeVisible()
  await expect(page.locator('.associated-definition li a')).toHaveAttribute('href', 'https://example.com/manual')
  await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Unsaved name')
  await page.getByRole('link', { name: 'View/edit definition' }).click()
  await expect(page).toHaveURL(/show-definitions=true.*definition=garden/)
  const editor = page.locator('dialog.definitions-dialog')
  const details = editor.getByRole('region', { name: 'Definition details' })
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('Garden tower')
  await editor.getByRole('button', { name: 'Sensor', exact: true }).click()
  await expect(page).toHaveURL(/definition=sensor/)
  await page.goBack()
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('Garden tower')
  await editor.getByRole('button', { name: 'Close', exact: true }).click()
  await expect(page).toHaveURL(/\/pi-website\/\?other=keep$/)
  await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Unsaved name')
  await page.goBack()
  await expect(editor).toBeVisible()
  await page.goForward()
  await expect(editor).toHaveCount(0)
  await page.goBack()
  await page.reload()
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('Garden tower')
  expect(definitionRequests).toHaveLength(2)
  await editor.getByRole('button', { name: 'Close', exact: true }).click()
  await page.locator('.konvajs-content').click({ position: { x: 100, y: 120 } })
  await expect(page.locator('#object-name-label')).toHaveText('My tower')
  await page.getByRole('button', { name: 'Edit name' }).click()
  await page.getByLabel('Name', { exact: true }).fill('Renamed tower')
  await page.locator('.object-name-editor').getByRole('button', { name: 'Update', exact: true }).click()
  await expect(page.locator('#object-name-label')).toHaveText('Renamed tower')
  await expect(page.locator('#object-name')).toHaveCount(0)
})

test('loads definitions on page load, creates and selects, edits and uploads a 32px symbol', async ({ page }) => {
  const image = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64')
  const definitions: HomeObjectDefinition[] = [{
    id: 'one', name: 'Planter', description: 'Existing description',
    descriptive_image: '/api/descriptive.png', urls: [],
    symbol: { type: 'square', color: '#FF016372' },
    metadata: { created_date: '2026-01-01', last_updated_date: '2026-01-01' },
  }]
  let loads = 0
  let uploads = 0
  await page.route('**/measurement', route => route.fulfill({ json: {} }))
  await page.route('**/data-ingestion/**', route => route.fulfill({ json: [] }))
  await page.route('**/api/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname.replace(/^\/api(?=\/)/, '')
    if (path === '/home-object-definitions/') {
      if (request.method() === 'POST') {
        expect(request.postDataJSON().symbol).toEqual({ type: 'square', color: '#FF0D0DF2' })
        const created: HomeObjectDefinition = {
          ...definitions[0]!, id: 'new', name: request.postDataJSON().name,
          description: null, descriptive_image: null, symbol: request.postDataJSON().symbol,
        }
        definitions.push(created)
        await route.fulfill({ status: 201, json: created })
      } else {
        loads++
        await route.fulfill({ json: definitions })
      }
    } else if (path === '/home-object-definitions/new/descriptive-image' && request.method() === 'PUT') {
      const current = definitions.find(item => item.id === 'new')!
      current.descriptive_image = '/api/home-object-definitions/new/descriptive-image'
      await route.fulfill({ json: current })
    } else if (path === '/home-object-definitions/new/symbol-image' && request.method() === 'PUT') {
      uploads++
      const current = definitions.find(item => item.id === 'new')!
      current.symbol = { type: 'image', image: '/api/home-object-definitions/new/symbol-image' }
      await route.fulfill({ json: current })
    } else if (path.endsWith('/symbol-image') || path.endsWith('/descriptive-image') || path === '/descriptive.png') {
      await route.fulfill({ body: image, contentType: 'image/png' })
    } else if (path === '/home-object-definitions/new') {
      const current = definitions.find(item => item.id === 'new')!
      Object.assign(current, request.postDataJSON())
      await route.fulfill({ json: current })
    } else await route.fulfill({ json: [] })
  })
  await page.goto('/pi-website/')
  await expect.poll(() => loads).toBe(1)
  await page.getByRole('button', { name: 'View definitions', exact: true }).click()
  const modal = page.locator('dialog.definitions-dialog')
  const details = modal.getByRole('region', { name: 'Definition details' })
  await expect(modal).toBeVisible()
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('Planter')
  await expect(modal.getByAltText('Definition descriptive image')).toBeVisible()
  await modal.getByRole('button', { name: 'Add definition', exact: true }).click()
  const createDialog = modal.locator('[aria-labelledby="new-definition-title"]')
  const expectCentered = async () => {
    await expect.poll(async () => {
      const parent = await modal.boundingBox()
      const child = await createDialog.boundingBox()
      if (!parent || !child) return Infinity
      return Math.max(
        Math.abs(parent.x + parent.width / 2 - child.x - child.width / 2),
        Math.abs(parent.y + parent.height / 2 - child.y - child.height / 2),
      )
    }).toBeLessThan(1)
  }
  await expectCentered()
  await page.setViewportSize({ width: 600, height: 700 })
  await expectCentered()
  await createDialog.getByLabel('Name', { exact: true }).fill('New definition')
  await createDialog.getByRole('button', { name: 'Create definition', exact: true }).click()
  await expect(createDialog).not.toBeVisible()
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('New definition')
  await expect(modal.getByLabel('Map symbol', { exact: true })).toHaveValue('square')
  await expect(modal.getByLabel('Symbol color (#AARRGGBB)', { exact: true })).toHaveValue('#FF0D0DF2')
  await modal.getByLabel('Description', { exact: true }).fill('Draft description')
  await modal.getByLabel('Map symbol', { exact: true }).selectOption('star')
  await modal.getByLabel('Symbol color (#AARRGGBB)', { exact: true }).selectOption('#FF7828A8')
  await expect(modal.locator('svg.symbol-preview')).toHaveAttribute('fill', '#7828A8FF')
  await modal.getByLabel('New link URL', { exact: true }).fill('https://example.com/manual')
  await modal.getByRole('button', { name: 'Add link', exact: true }).click()
  await expect(modal.getByRole('link', { name: 'https://example.com/manual' })).toHaveAttribute('href', 'https://example.com/manual')
  await modal.getByRole('button', { name: 'Save definition', exact: true }).click()
  await expect(modal).toContainText('Definition saved.')
  expect(definitions.find(item => item.id === 'new')?.symbol).toEqual({ type: 'star', color: '#FF7828A8' })
  await modal.getByLabel('Or upload descriptive image', { exact: true }).setInputFiles({
    name: 'description.png', mimeType: 'image/png', buffer: image,
  })
  await expect(modal).toContainText('Descriptive image uploaded.')
  await expect(modal.getByAltText('Definition descriptive image')).toBeVisible()
  await modal.getByLabel('Map symbol', { exact: true }).selectOption('image')
  await modal.getByLabel('Description', { exact: true }).fill('Unsaved description')
  await modal.getByLabel('Upload symbol image', { exact: true }).setInputFiles({
    name: 'symbol.png', mimeType: 'image/png', buffer: image,
  })
  const preview = modal.getByAltText('Symbol preview')
  await expect(preview).toBeVisible()
  await expect(modal).toContainText('Symbol image uploaded.')
  await expect(modal.getByLabel('Description', { exact: true })).toHaveValue('Unsaved description')
  await expect.poll(() => preview.evaluate(element => {
    const rect = element.getBoundingClientRect()
    return { width: rect.width, height: rect.height }
  })).toEqual({ width: 32, height: 32 })
  expect(uploads).toBe(1)
  await modal.getByRole('button', { name: 'Save definition', exact: true }).click()
  await expect(modal).toContainText('Definition saved.')
  await modal.getByRole('button', { name: 'Close', exact: true }).click()
  await page.getByRole('button', { name: 'View definitions', exact: true }).click()
  await modal.getByRole('button', { name: 'New definition', exact: true }).click()
  await expect(modal.getByAltText('Symbol preview')).toBeVisible()
  expect(loads).toBe(1)
})
