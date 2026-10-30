import test from 'node:test'
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

globalThis.window = new JSDOM('').window
const { renderMarkdown } = await import('../src/utils/markdown.js')

test('AI markdown removes unquoted event attributes and executable links', () => {
  const html = renderMarkdown('<a href="javascript:alert(1)" onclick=alert(1)>link</a><img src=x onerror=alert(1)>')
  assert.doesNotMatch(html, /javascript:|onclick|onerror|<img/i)
})

test('markdown keeps tables, code and safe links while excluding active embeds', () => {
  const html = renderMarkdown('| 费用 | 金额 |\n| --- | --- |\n| 交通 | 12.75 |\n\n`code` [safe](https://example.com) <iframe src="https://example.com"></iframe><svg onload=alert(1)></svg>')
  assert.match(html, /<table>/)
  assert.match(html, /<code>code<\/code>/)
  assert.match(html, /href="https:\/\/example.com"/)
  assert.doesNotMatch(html, /iframe|svg|onload/)
})
