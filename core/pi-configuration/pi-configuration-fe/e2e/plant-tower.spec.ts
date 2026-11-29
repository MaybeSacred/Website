import { expect, test } from '@playwright/test'
import type { PlantTower, PlantTowerSection } from '../src/types/plantTower'
import type { HomeObject } from '../src/types/homeObject'
import type { Plant } from '../src/types/plant'

const emptySection = (): PlantTowerSection => ({
  color: '#FF016372',
  plant_slots: Array.from({ length: 6 }, () => ({ plants: [] })),
})

test('views backend sections, persists add/move/remove, and reloads without losing detail drafts', async ({ page }) => {
  let tower: PlantTower = {
    id: 'tower-id', parent_home_object: 'home-id',
    sections: [{ plant_slots: [{ plants: ['first-plant'] }] }, { plant_slots: [{ plants: ['second-plant'] }] }],
    metadata: { created_date: '2026-01-01', last_updated_date: '2026-01-01' },
  }
  const writes: PlantTowerSection[][] = []
  let failWrite = true
  await page.route('**/measurement', route => route.fulfill({ json: {} }))
  await page.route('**/data-ingestion/**', route => route.fulfill({ json: [] }))
  await page.route('**/api/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname.replace(/^\/api(?=\/)/, '')
    if (path === '/home-objects/') {
      await route.fulfill({ json: [{
        id: 'home-id', name: 'Garden tower', creation_date: '2026-01-01',
        tags: ['plant tower'], user_data: {}, location: { x: -20, y: -14, z: 0 },
        orientation: { x: 0, y: 0, z: 0, w: 1 },
      }, ...['first-plant', 'second-plant'].map((id, index) => ({
        id, name: index ? 'Mint' : 'Basil', creation_date: '2026-01-01',
        tags: ['plant'], user_data: {}, location: { x: -1000, y: -1000, z: 0 },
        orientation: { x: 0, y: 0, z: 0, w: 1 },
      }))] })
    } else if (path === '/plants/') {
      await route.fulfill({ json: ['first-plant', 'second-plant'].map(id => ({
        id, home_object_id: id, planted_date: '2026-01-01', expected_harvest_date: '2026-06-01', notes: null,
      })) })
    } else if (path === '/plant-towers/') {
      await route.fulfill({ json: [tower] })
    } else if (path === '/plant-towers/tower-id') {
      if (request.method() === 'PATCH') {
        if (failWrite) {
          await route.fulfill({ status: 409, json: { detail: 'Tower is busy' } })
          return
        }
        const sections: PlantTowerSection[] = request.postDataJSON().sections
        writes.push(sections)
        tower = { ...tower, sections }
      }
      await route.fulfill({ json: tower })
    } else {
      await route.fulfill({ json: [] })
    }
  })
  await page.goto('/pi-website/')
  const canvas = page.locator('.konvajs-content')
  const details = page.locator('aside.object-details')
  await expect(async () => {
    await canvas.click({ position: { x: 100, y: 120 } })
    await expect(details).toBeVisible()
  }).toPass()
  await details.getByRole('button', { name: 'Edit name' }).click()
  await details.getByLabel('Name', { exact: true }).fill('Unsaved name')
  await details.getByRole('button', { name: 'View plant tower' }).click()
  const modal = page.locator('dialog.tower-dialog')
  await expect(modal).toBeVisible()
  await expect(modal.locator('.tower-section')).toHaveCount(2)
  await modal.getByRole('button', { name: 'View section 2', exact: true }).click()
  await expect(modal.locator('.section-top-view')).toContainText('Mint')
  await expect(modal.getByAltText('Top-down view of section 2')).toBeVisible()
  await expect(modal.locator('img')).toHaveCount(4)
  expect(await modal.locator('img').evaluateAll(images =>
    images.every(image => image.complete && image.naturalWidth > 0),
  )).toBe(true)
  await modal.getByRole('button', { name: 'Move up', exact: true }).click()
  await expect(modal.getByRole('alert')).toContainText('Tower is busy')
  await expect(modal.getByRole('heading', { name: 'Section 2: top-down view' })).toBeVisible()
  failWrite = false
  await modal.getByRole('button', { name: 'Move up', exact: true }).click()
  await expect(modal.getByRole('heading', { name: 'Section 1: top-down view' })).toBeVisible()
  await expect(modal.locator('.section-top-view')).toContainText('Mint')
  await modal.getByRole('button', { name: 'Move down', exact: true }).click()
  await expect(modal.getByRole('heading', { name: 'Section 2: top-down view' })).toBeVisible()
  await modal.getByRole('button', { name: 'Add section', exact: true }).click()
  await expect(modal.locator('.tower-section')).toHaveCount(3)
  expect(tower.sections[2]).toEqual(emptySection())
  await modal.getByRole('button', { name: 'Remove section', exact: true }).click()
  await expect(modal.locator('.tower-section')).toHaveCount(2)
  await modal.getByRole('button', { name: 'Remove section', exact: true }).click()
  await expect(modal.getByRole('alert')).toContainText('permanently deletes')
  await modal.getByRole('button', { name: 'Cancel removal' }).click()
  expect(tower.sections).toHaveLength(2)
  await modal.getByRole('button', { name: 'Remove section', exact: true }).click()
  await modal.getByRole('button', { name: 'Confirm removal' }).click()
  await expect(modal.locator('.tower-section')).toHaveCount(1)
  await modal.getByRole('button', { name: 'Close', exact: true }).click()
  await expect(modal).toHaveCount(0)
  await expect(details.getByLabel('Name', { exact: true })).toHaveValue('Unsaved name')
  await details.getByRole('button', { name: 'View plant tower' }).click()
  await expect(modal.locator('.tower-section')).toHaveCount(1)
  await expect(modal.locator('.section-top-view')).toContainText('Basil')
  await modal.getByLabel('Section color', { exact: true }).selectOption('#FFEDAB73')
  await expect(modal.getByLabel('Section color', { exact: true })).toHaveValue('#FFEDAB73')
  await expect.poll(() => tower.sections[0]?.color).toBe('#FFEDAB73')
  const sideSvg = decodeURIComponent((await modal.locator('.tower-section img').getAttribute('src'))!.split(',')[1]!)
  expect(sideSvg).toContain('fill="#edab73"')
  await modal.getByRole('button', { name: 'Close', exact: true }).click()
  await details.getByRole('button', { name: 'View plant tower' }).click()
  await expect(modal.getByLabel('Section color', { exact: true })).toHaveValue('#FFEDAB73')
  expect(await modal.locator('img').evaluateAll(images =>
    images.every(image => image.complete && image.naturalWidth > 0),
  )).toBe(true)
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(modal.getByRole('button', { name: 'Add section', exact: true })).toBeVisible()
  expect(await modal.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
  await page.keyboard.press('Escape')
  await expect(modal).toHaveCount(0)
  expect(writes).toHaveLength(6)
})

test('creates a missing tower only after adding a section, then reloads it from the backend', async ({ page }) => {
  let tower: PlantTower | null = null
  let creates = 0
  await page.route('**/measurement', route => route.fulfill({ json: {} }))
  await page.route('**/data-ingestion/**', route => route.fulfill({ json: [] }))
  await page.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname.replace(/^\/api(?=\/)/, '')
    if (path === '/home-objects/') {
      await route.fulfill({ json: [{
        id: 'home-id', name: 'Empty tower', creation_date: '2026-01-01', tags: ['plant tower'],
        user_data: {}, location: { x: -20, y: -14, z: 0 }, orientation: { x: 0, y: 0, z: 0, w: 1 },
      }] })
    } else if (path === '/plant-towers/') {
      if (route.request().method() === 'POST') {
        creates++
        tower = {
          ...route.request().postDataJSON(), id: 'new-tower',
          metadata: { created_date: '2026-01-01', last_updated_date: '2026-01-01' },
        }
        await route.fulfill({ status: 201, json: tower })
      } else await route.fulfill({ json: tower ? [tower] : [] })
    } else if (path === '/plant-towers/new-tower') {
      await route.fulfill({ json: tower })
    } else await route.fulfill({ json: [] })
  })

  await page.goto('/pi-website/')
  const details = page.locator('aside.object-details')
  await expect(async () => {
    await page.locator('.konvajs-content').click({ position: { x: 100, y: 120 } })
    await expect(details).toBeVisible()
  }).toPass()
  await details.getByRole('button', { name: 'View plant tower' }).click()
  const modal = page.locator('dialog.tower-dialog')
  await expect(modal).toContainText('No plant tower is connected')
  await page.keyboard.press('Escape')
  await expect(modal).toHaveCount(0)
  expect(creates).toBe(0)
  await details.getByRole('button', { name: 'View plant tower' }).click()
  await modal.getByRole('button', { name: 'Add section', exact: true }).click()
  await expect(modal.locator('.tower-section')).toHaveCount(1)
  expect(creates).toBe(1)
  await modal.getByRole('button', { name: 'Close', exact: true }).click()
  await details.getByRole('button', { name: 'View plant tower' }).click()
  await expect(modal.locator('.tower-section')).toHaveCount(1)
  expect(creates).toBe(1)
})

test('selects all six pockets and persists named plant chips, renames, and removals', async ({ page }, testInfo) => {
    const parent: HomeObject = {
      id: 'garden-id', name: 'Herb tower', creation_date: '2026-01-01', tags: ['plant tower'],
      user_data: {}, location: { x: -20, y: -14, z: 0 }, orientation: { x: 0, y: 0, z: 0, w: 1 },
    }
    let plants: HomeObject[] = [{
      ...parent, id: 'basil-id', name: 'Basil', tags: ['plant'], location: { x: -1000, y: -1000, z: 0 },
    }]
    const records: Plant[] = [{
      id: 'basil-id', home_object_id: 'basil-id', planted_date: '2026-01-01',
      expected_harvest_date: '2026-06-01', notes: null,
    }]
    const section = emptySection()
    section.plant_slots[0]!.plants = ['basil-id']
    const tower: PlantTower = {
      id: 'herb-tower', parent_home_object: parent.id, sections: [section, emptySection()],
      metadata: { created_date: '2026-01-01', last_updated_date: '2026-01-01' },
    }
    const operations: string[] = []
    await page.route('**/measurement', route => route.fulfill({ json: {} }))
    await page.route('**/data-ingestion/**', route => route.fulfill({ json: [] }))
    await page.route('**/api/**', async route => {
      const request = route.request()
      const path = new URL(request.url()).pathname.replace(/^\/api(?=\/)/, '')
      if (path === '/home-objects/') {
        await route.fulfill({ json: [parent, ...plants] })
      } else if (path === '/plants/') {
        if (request.method() === 'POST') {
          operations.push('create-plant')
          const record: Plant = { ...request.postDataJSON(), id: `plant-${records.length}`, notes: null }
          expect(plants.some(object => object.id === record.home_object_id)).toBe(true)
          records.push(record)
          await route.fulfill({ status: 201, json: record })
        } else await route.fulfill({ json: records })
      } else if (/^\/home-objects\/[^/]+$/.test(path) && request.method() === 'POST') {
        operations.push('create-home-object')
        plants.push({ ...request.postDataJSON(), id: path.split('/').pop()!, creation_date: '2026-01-01' })
        await route.fulfill({ json: null })
      } else if (path === '/plant-towers/') {
        await route.fulfill({ json: [tower] })
      } else if (path === '/plant-towers/herb-tower') {
        await route.fulfill({ json: tower })
      } else if (path === '/plant-towers/herb-tower/sections/0/slots/5/plants') {
        operations.push('add')
        const plant = records.find(record => record.id === request.postDataJSON().plant_id)!
        expect(plant).toBeTruthy()
        tower.sections[0]!.plant_slots[5]!.plants.push(plant.id)
        await route.fulfill({ status: 201, json: plant })
      } else if (path.startsWith('/home-objects/') && path.endsWith('/update')) {
        operations.push('rename')
        const plant = plants.find(item => path === `/home-objects/${item.id}/update`)!
        plant.name = request.postDataJSON().name
        await route.fulfill({ json: null })
      } else if (request.method() === 'DELETE' && path.startsWith('/plant-towers/herb-tower/sections/0/slots/5/plants/')) {
        operations.push('remove')
        const id = path.split('/').pop()!
        plants = plants.filter(plant => plant.id !== id)
        tower.sections[0]!.plant_slots[5]!.plants = tower.sections[0]!.plant_slots[5]!.plants.filter(plant => plant !== id)
        await route.fulfill({ status: 204 })
      } else {
        await route.fulfill({ json: [] })
      }
    })
    await page.goto('/pi-website/')
    const details = page.locator('aside.object-details')
    await expect(async () => {
      await page.locator('.konvajs-content').click({ position: { x: 100, y: 120 } })
      await expect(details).toBeVisible()
    }).toPass()
    await details.getByRole('button', { name: 'View plant tower' }).click()
    const modal = page.locator('dialog.tower-dialog')
    await expect(modal.locator('.plant-chip')).toContainText('Basil')
    for (const theme of ['dark', 'light']) {
      await page.evaluate(theme => {
        document.documentElement.dataset.theme = theme
        document.documentElement.dataset.bsTheme = theme
      }, theme)
      const palette = await modal.evaluate(element => {
        const dialog = getComputedStyle(element)
        const select = getComputedStyle(element.querySelector('#tower-color')!)
        const names = getComputedStyle(element.querySelector('.pocket-plants')!)
        const option = getComputedStyle(element.querySelector('#tower-color option')!)
        return { text: dialog.color, background: dialog.backgroundColor, names: names.color,
          selectText: select.color, selectBackground: select.backgroundColor,
          optionText: option.color, optionBackground: option.backgroundColor, scheme: select.colorScheme }
      })
      expect(palette.names).toBe(palette.text)
      expect(palette.selectText).toBe(palette.text)
      expect(palette.selectBackground).toBe(palette.background)
      expect(palette.optionText).toBe(palette.text)
      expect(palette.optionBackground).toBe(palette.background)
      expect(palette.scheme).toBe(theme)
    }
    await expect(modal.locator('.plant-chip')).not.toContainText('basil-id')
    for (let slot = 1; slot <= 6; slot++) {
      const pocket = modal.getByRole('button', { name: `Select slot ${slot}`, exact: true })
      await pocket.click()
      await expect(pocket).toHaveAttribute('aria-pressed', 'true')
      await expect(modal.getByRole('heading', { name: `Slot ${slot} plants` })).toBeVisible()
    }
    await modal.getByLabel('Plant name', { exact: true }).fill(' Thyme ')
    await modal.getByLabel('Expected harvest date (optional)', { exact: true }).fill('2027-01-01')
    await modal.getByRole('button', { name: 'Add plant', exact: true }).click()
    await expect(modal.locator('.plant-chip')).toContainText('Thyme')
    await modal.getByLabel('Plant name', { exact: true }).fill('Sage')
    await modal.getByRole('button', { name: 'Add plant', exact: true }).click()
    await expect(modal.locator('.plant-chip')).toHaveCount(2)
    await modal.getByRole('button', { name: 'Edit Thyme', exact: true }).click()
    await modal.getByLabel('Plant name', { exact: true }).fill('Lemon thyme')
    await modal.getByRole('button', { name: 'Save plant name', exact: true }).click()
    await expect(modal.locator('.plant-chip').first()).toContainText('Lemon thyme')
    const names = modal.getByLabel('Slot 6 plant names', { exact: true })
    await expect(names.locator('span')).toHaveText(['Lemon thyme', 'Sage'])
    await expect(modal.getByLabel('Slot 1 plant names', { exact: true })).toHaveText('Basil')
    expect(await names.evaluate(element => {
      const style = getComputedStyle(element)
      const lines = Array.from(element.children).map(child => child.getBoundingClientRect())
      return style.color === getComputedStyle(element.closest('dialog')!).color && style.textAlign === 'center'
        && lines[1]!.top >= lines[0]!.bottom
    })).toBe(true)
    const imageBounds = await modal.getByAltText('Top-down view of section 1').boundingBox()
    const sectionBounds = await modal.locator('.section-top-view').boundingBox()
    expect(Math.abs((imageBounds!.x + imageBounds!.width / 2)
      - (sectionBounds!.x + sectionBounds!.width / 2))).toBeLessThan(1)
    expect((await modal.boundingBox())!.width).toBeGreaterThan(1000)
    const focusedPocket = modal.getByRole('button', { name: 'Select slot 6', exact: true })
    await focusedPocket.focus()
    expect(await focusedPocket.evaluate(element => getComputedStyle(element).outlineStyle)).toBe('none')
    await page.keyboard.press('Enter')
    await modal.screenshot({ path: testInfo.outputPath('slot-editor.png') })
    await modal.getByRole('button', { name: 'Close', exact: true }).click()
    await expect(modal).toHaveCount(0)
    await details.getByRole('button', { name: 'View plant tower' }).click()
    await modal.getByRole('button', { name: 'Select slot 6', exact: true }).click()
    await expect(modal.locator('.plant-chip')).toHaveCount(2)
    await expect(modal.locator('.plant-chip').first()).toContainText('Lemon thyme')
    await modal.getByRole('button', { name: 'Remove Sage', exact: true }).click()
    const confirmation = page.getByRole('dialog', { name: 'Remove plant from slot?', exact: true })
    await expect(confirmation).toBeVisible()
    await expect(confirmation.getByRole('button', { name: 'Cancel plant removal' })).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(confirmation).not.toBeVisible()
    await expect(modal).toBeVisible()
    await modal.getByRole('button', { name: 'Remove Sage', exact: true }).click()
    await modal.getByRole('button', { name: 'Cancel plant removal' }).click()
    await expect(confirmation).not.toBeVisible()
    expect(operations).toEqual(['create-home-object', 'create-plant', 'add',
      'create-home-object', 'create-plant', 'add', 'rename'])
    await modal.getByRole('button', { name: 'Remove Sage', exact: true }).click()
    await modal.getByRole('button', { name: 'Confirm plant removal' }).click()
    await expect(confirmation).not.toBeVisible()
    await expect(modal.locator('.plant-chip')).toHaveCount(1)
    await modal.getByRole('button', { name: 'View section 2', exact: true }).click()
    await expect(modal.locator('.plant-chip')).toHaveCount(0)
    await expect(modal.getByRole('heading', { name: 'Slot 1 plants' })).toBeVisible()
    await modal.getByRole('button', { name: 'View section 1', exact: true }).click()
    await modal.getByRole('button', { name: 'Select slot 6', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(modal.locator('.plant-chip')).toContainText('Lemon thyme')
    await page.setViewportSize({ width: 390, height: 844 })
    expect(await modal.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
    await modal.getByRole('button', { name: 'Close', exact: true }).click()
    await details.getByRole('button', { name: 'View plant tower' }).click()
    await modal.getByRole('button', { name: 'Select slot 6', exact: true }).click()
    await expect(modal.locator('.plant-chip')).toHaveCount(1)
    expect(operations).toEqual(['create-home-object', 'create-plant', 'add',
      'create-home-object', 'create-plant', 'add', 'rename', 'remove'])
  })
