import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';

export const pageLoad = new Trend('page_load_ms', true);
export const pageOk = new Rate('page_ok');

const ERROR_TEXT = /something went wrong|unexpected application error|page not found/i;
export const READY = 'main h1, main h2, main table, h1'; // same "page has content" sign as the smoke test

// Runs an action, waits until the page shows content, records time + ok/failed under the page name.
export async function timed(page, name, action, readySelector = READY) {
  const start = Date.now();
  let ok = false;
  try {
    await action();
    await page.locator(readySelector).first().waitFor({ state: 'visible', timeout: 30000 });
    const path = page.url().replace(/^https?:\/\/[^/]+/, '');
    const body = (await page.locator('body').textContent()) || '';
    ok = !/^\/(login|403)(\?|$)/.test(path) && !ERROR_TEXT.test(body);
    if (!ok) console.warn(`${name}: landed on ${path} or error text shown`);
  } catch (e) {
    console.warn(`${name}: ${e}`);
  }
  pageLoad.add(Date.now() - start, { page: name, ok: String(ok) });
  pageOk.add(ok, { page: name });
  check(ok, { [`${name} opened`]: (v) => v });
  return ok;
}

// random pause like a real user reading the screen
export async function think(page, minMs = 1000, maxMs = 3000) {
  await page.waitForTimeout(minMs + Math.floor(Math.random() * (maxMs - minMs)));
}
