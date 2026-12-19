// Where a load test may run. Only environments with allowed: true can be used.
// TEST stays blocked until dev/ops approve a load test there (shared server).
export const ENVIRONMENTS = {
  local03: { name: 'LOCAL_03 (this machine)', baseUrl: 'http://localhost:8080', allowed: true },
  test: { name: 'TEST (shared)', baseUrl: '', allowed: false }, // fill baseUrl + set allowed only after approval
};

export function getEnv() {
  const key = __ENV.TARGET || 'local03';
  const env = ENVIRONMENTS[key];
  if (!env) throw new Error(`Unknown TARGET "${key}". Use one of: ${Object.keys(ENVIRONMENTS).join(', ')}`);
  if (!env.allowed || !env.baseUrl) throw new Error(`TARGET "${key}" is not approved for load tests (see config/environments.js)`);
  return { key, ...env };
}
