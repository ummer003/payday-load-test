import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { timed, think } from '../lib/measure.js';

// Search box on the Clients, Projects and Employees lists. Read-only, nothing is saved.
// The search word is taken from the first row on screen (its first word of 3+ letters), so no environment-specific
// data is needed. Then a word that matches nothing ("zzqx...") is searched too (empty-result path).
// Time = from typing until the list has finished updating (network idle).
export const searchTime = new Trend('search_ms', true);
export const searchOk = new Rate('search_ok');

const LISTS = [
  ['clients', '/clients'],
  ['projects', '/projects'],
  ['employees', '/employees'],
];
const BOX = 'input[placeholder*="earch" i]';
const ROWS = 'tbody tr';

async function firstWord(page) {
  try {
    const text = ((await page.locator(`${ROWS} td`).first().textContent()) || '').trim();
    const words = text.split(/\s+/).filter((w) => w.length >= 3);
    return words.length ? words[0] : '';
  } catch (e) { return ''; }
}

async function rowCount(page) {
  try { return await page.locator(ROWS).count(); } catch (e) { return 0; }
}

async function firstRow(page) {
  try { return (((await page.locator(ROWS).first().textContent()) || '')).toLowerCase(); } catch (e) { return ''; }
}

// The app keeps talking to the server in the background, so "network idle" never comes. Instead: poll the rows until
// they show the expected result (match = first row contains the word; no match = first row does not contain it).
async function searchFor(page, name, term, expectRows) {
  let ok = false;
  try {
    const box = page.locator(BOX).first();
    await box.fill('');
    await page.waitForTimeout(1500); // let the full list come back
    const t0 = Date.now();
    await box.fill(term);
    const want = term.toLowerCase();
    let n = 0;
    let first = '';
    while (Date.now() - t0 < 20000) {
      await page.waitForTimeout(250);
      n = await rowCount(page);
      first = await firstRow(page);
      if (expectRows ? n > 0 && first.includes(want) : !first.includes(want)) { ok = true; break; }
    }
    searchTime.add(Date.now() - t0, { page: name, kind: expectRows ? 'match' : 'nomatch', ok: String(ok) });
    if (!ok) console.warn(`search ${name} "${term}": ${n} rows, first row "${first.slice(0, 60)}"`);
  } catch (e) {
    console.warn(`search ${name} "${term}": ${e}`);
  }
  searchOk.add(ok, { page: name });
  check(ok, { [`${name} search ${expectRows ? 'finds' : 'finds nothing for'} "${term}"`]: (v) => v });
  return ok;
}

export async function searchFlow(page, env) {
  for (const [name, path] of LISTS) {
    const opened = await timed(page, name, () => page.goto(`${env.baseUrl}${path}`));
    if (!opened) { searchOk.add(false, { page: name }); check(false, { [`${name} list opened for the search`]: (v) => v }); continue; }
    for (let t = 0; t < 80 && (await rowCount(page)) === 0; t++) await page.waitForTimeout(250); // wait for the rows (max 20 s)
    const term = await firstWord(page);
    if (!term) { console.warn(`search ${name}: no row to take a search word from`); searchOk.add(false, { page: name }); check(false, { [`${name} has a row to search for`]: (v) => v }); continue; }
    await think(page);
    await searchFor(page, name, term, true);
    await think(page);
    await searchFor(page, name, 'zzqxjv', false);
    await think(page);
  }
}
