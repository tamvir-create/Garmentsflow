// Talks to the FastAPI backend. Every call goes to /api/... on the same origin.
export class ApiError extends Error {
  constructor(message, status = 0, details = []) {
    super(message);
    this.status = status;
    this.details = details;
  }
}

function buildUrl(path, query) {
  const params = new URLSearchParams();
  Object.entries(query || {}).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') params.set(k, v); });
  const qs = params.toString();
  return '/api' + path + (qs ? '?' + qs : '');
}

async function request(method, path, { query, body, form } = {}) {
  const opts = { method, headers: { 'X-Requested-With': 'GarmentFlow' }, credentials: 'same-origin' };
  if (form) opts.body = form;
  else if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(buildUrl(path, query), opts); }
  catch { throw new ApiError('Cannot reach the GARMENT FLOW backend. Please restart the application.', 0); }
  if (res.status === 401 && path !== '/auth/login') window.dispatchEvent(new Event('gf:unauthorized'));
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(data?.error?.message || `Request failed (${res.status})`, res.status, data?.error?.details || []);
  }
  return res.json();
}

export const api = {
  get: (path, query) => request('GET', path, { query }),
  post: (path, body) => request('POST', path, { body: body ?? {} }),
  put: (path, body) => request('PUT', path, { body: body ?? {} }),
  del: (path) => request('DELETE', path),
  upload: (path, form) => request('POST', path, { form }),
};

/** Download a file produced by the backend (Excel). Errors are reported instead of saving a JSON error file. */
export async function download(path, query) {
  let res;
  try { res = await fetch(buildUrl(path, query), { credentials: 'same-origin' }); }
  catch { throw new ApiError('Cannot reach the GARMENT FLOW backend.', 0); }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(data?.error?.message || 'Download failed', res.status, data?.error?.details || []);
  }
  const blob = await res.blob();
  const match = /filename="([^"]+)"/.exec(res.headers.get('Content-Disposition') || '');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = match ? match[1] : 'export.xlsx';
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
}
