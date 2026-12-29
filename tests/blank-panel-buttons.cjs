const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const { spawn } = require('node:child_process')
const { randomUUID } = require('node:crypto')
const { once } = require('node:events')
const { mkdtempSync, rmSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { join } = require('node:path')
const { createInterface } = require('node:readline')

function luminance(color) {
  const rgb = color.match(/\d+(?:\.\d+)?/g).map(Number)
  const linear = rgb.slice(0, 3).map(value => {
    const srgb = value / 255
    return srgb <= 0.04045 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
}

function contrast(a, b) {
  const values = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (values[0] + 0.05) / (values[1] + 0.05)
}

const appearance = button => button.evaluate(el => {
  const css = getComputedStyle(el)
  return {
    text: css.color,
    fill: css.backgroundColor,
    opacity: css.opacity,
    cursor: css.cursor,
    focusVisible: el.matches(':focus-visible'),
    outline: css.outlineColor,
    outlineStyle: css.outlineStyle,
    outlineWidth: parseFloat(css.outlineWidth),
    outlineOffset: parseFloat(css.outlineOffset)
  }
})

function readable(css, label) {
  assert.equal(css.opacity, '1', label)
  assert.match(css.fill, /^rgb\(/, label + ' has an opaque surface')
  const ratio = contrast(css.text, css.fill)
  assert(ratio >= 4.5, label + ' text contrast is ' + ratio.toFixed(2) + ':1')
}

async function test() {
  const dir = mkdtempSync(join(tmpdir(), 'model-view-buttons-'))
  const panel = spawn('python3', ['smaller-talk/panel.py', '--store', join(dir, 'store')], {
    stdio: ['pipe', 'pipe', 'inherit'],
    env: { ...process.env, HOME: dir }
  })
  const exited = once(panel, 'exit')
  const lines = createInterface({ input: panel.stdout })
  let browser
  let releaseImport
  try {
    const ready = once(lines, 'line', { signal: AbortSignal.timeout(5000) })
    panel.stdin.write(JSON.stringify({ type: 'open', protocol: 1, project: dir, chat: randomUUID() }) + '\n')
    const [line] = await ready
    const { type, url } = JSON.parse(line)
    assert.equal(type, 'ready')
    const origin = new URL(url).origin

    browser = await chromium.launch({ channel: 'chrome' })
    const page = await browser.newPage({ viewport: { width: 320, height: 520 } })
    page.setDefaultTimeout(5000)
    const external = []
    await page.route('**/*', route => {
      if (new URL(route.request().url()).origin === origin) return route.continue()
      external.push(route.request().resourceType())
      return route.abort()
    })
    const importGate = new Promise(resolve => { releaseImport = resolve })
    await page.route(url + 'import', async route => {
      await importGate
      await route.continue()
    })

    await page.goto(url)
    const main = page.getByRole('main')
    const start = main.getByRole('button', { name: 'Add model to draft' })
    const importer = main.getByRole('button', { name: 'Import STL or 3MF' })
    const buttons = [start, importer]
    const rests = []
    await main.getByRole('heading', { name: 'Start a model in this chat' }).waitFor()
    for (const button of buttons) {
      await page.keyboard.press('Tab')
      const css = await appearance(button)
      assert(css.focusVisible, 'Tab shows focus on ' + await button.innerText())
      assert.equal(css.outlineStyle, 'solid')
      assert(css.outlineWidth >= 2 && css.outlineOffset > 0)
      // Use the darkest stop of the blank panel gradient.
      assert(contrast(css.outline, 'rgb(230, 237, 242)') >= 3)
      readable(css, 'Keyboard-focused button')
    }

    for (const button of buttons) {
      const label = await button.innerText()
      const base = await appearance(button)
      rests.push(base)
      readable(base, label + ' at rest')
      await button.hover()
      const hover = await appearance(button)
      readable(hover, label + ' on hover')
      assert.notEqual(hover.fill, base.fill, label + ' hover feedback')
      await page.mouse.down()
      const pressed = await appearance(button)
      readable(pressed, label + ' while pressed')
      assert.notEqual(pressed.fill, hover.fill, label + ' press feedback')
      assert.notEqual(pressed.fill, base.fill, label + ' pressed differs from rest')
      await page.mouse.move(0, 100)
      await page.mouse.up()
    }

    // Hold the real import request so both buttons stay disabled while checked.
    await page.locator('#meshFile').setInputFiles({
      name: 'invalid.3mf', mimeType: 'application/octet-stream', buffer: Buffer.from('invalid')
    })
    await main.getByText('Importing locally…').waitFor()
    for (const [index, button] of buttons.entries()) {
      assert(await button.isDisabled())
      const disabled = await appearance(button)
      readable(disabled, 'Disabled button')
      assert.notEqual(disabled.fill, rests[index].fill)
      assert.equal(disabled.cursor, 'not-allowed')
      await button.hover()
      assert.deepEqual(await appearance(button), disabled)
      await page.mouse.down()
      assert.deepEqual(await appearance(button), disabled)
      await page.mouse.up()
      await page.mouse.move(0, 100)
    }
    releaseImport()
    await main.getByText(/Cannot read this mesh/).waitFor()
    for (const button of buttons) assert(await button.isEnabled())
    assert.deepEqual(external, [], 'Panel attempted to load external resources')
    console.log('Blank panel button contrast, hover, press, keyboard focus and disabled states passed')
  } finally {
    releaseImport?.()
    try {
      await browser?.close()
    } finally {
      lines.close()
      panel.stdin.end()
      if (panel.exitCode === null) panel.kill()
      await exited
      rmSync(dir, { recursive: true, force: true })
    }
  }
}

test().catch(error => {
  console.error(error)
  process.exitCode = 1
})
