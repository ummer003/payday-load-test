import { timed } from './measure.js';

// Same login steps as D:/Payday/smoke-test (screen only).
// On a failed login: screenshot + text on screen + status of the login reply (when the browser saw one) go to the log.
export async function login(page, env, user) {
  const replies = [];
  const popups = [];
  try {
    page.on('response', (r) => { if (/\/auth\/|\/login/i.test(r.url()) && r.request().method() === 'POST') replies.push(`${r.status()} ${r.url().replace(/^https?:\/\/[^/]+/, '')}`); });
  } catch (e) { /* older k6 without page.on('response') */ }

  const ok = await timed(page, 'login', async () => {
    await page.goto(`${env.baseUrl}/login`);
    await page.locator('input[type="email"], input[name="email"]').first().fill(user.email);
    await page.locator('input[placeholder="Enter your password"]').fill(user.password);
    await page.locator('button[type="submit"]').first().click();
    const until = Date.now() + 30000;
    while (/\/login(\?|$)/.test(page.url()) && Date.now() < until) {
      // pop-ups go fast: note any message seen while waiting (e.g. the server's sign-in limit)
      const t = ((await page.locator('body').textContent()) || '').replace(/\s+/g, ' ');
      const m = t.match(/(too many[^.]*\.?[^.]*\.?|invalid[^.]*|locked[^.]*|error[^.]*)/i);
      if (m && !popups.includes(m[0].trim())) popups.push(m[0].trim().slice(0, 120));
      await page.waitForTimeout(250);
    }
  });

  if (!ok) {
    const who = user.email.replace(/@.*/, '');
    const text = ((await page.locator('body').textContent()) || '').replace(/\s+/g, ' ').slice(0, 300);
    console.warn(`login FAILED for ${who}: url ${page.url()} | login replies: ${replies.join(', ') || 'none seen'} | pop-ups: ${popups.join(' / ') || 'none seen'} | screen: ${text}`);
    if (__ENV.OUT_DIR) {
      try { await page.screenshot({ path: `${__ENV.OUT_DIR}/login-failed-${who}-${Date.now()}.png`, fullPage: true }); } catch (e) { /* ignore */ }
    }
  }
  return ok;
}
