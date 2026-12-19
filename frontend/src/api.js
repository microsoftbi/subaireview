const BASE = '/api'

async function request(path, options = {}) {
  const res = await fetch(BASE + path, options)
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = body.detail || JSON.stringify(body)
    } catch { /* ignore */ }
    throw new Error(detail)
  }
  return res.json()
}

export const api = {
  health: () => request('/health'),
  getSettings: () => request('/settings'),
  updateSettings: (data) => request('/settings', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  }),
  rules: () => request('/rules'),
  updateRule: (ruleId, prompt) => request(`/rules/${ruleId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt }),
  }),
  resetRule: (ruleId) => request(`/rules/${ruleId}/reset`, { method: 'POST' }),
  listDocuments: () => request('/documents'),
  getDocument: (id) => request(`/documents/${id}`),
  deleteDocument: (id) => request(`/documents/${id}`, { method: 'DELETE' }),
  startReview: (id) => request(`/documents/${id}/review`, { method: 'POST' }),
  getReport: (id) => request(`/documents/${id}/report`),
  getLogs: (id) => request(`/documents/${id}/logs`),
  getSections: (id) => request(`/documents/${id}/sections`),
  seed: () => request('/seed', { method: 'POST' }),

  upload(file) {
    const form = new FormData()
    form.append('file', file)
    return request('/documents', { method: 'POST', body: form })
  },
}

export function fmtSize(bytes) {
  if (!bytes) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

export const VERDICT_LABEL = {
  pass: '符合',
  fail: '不符合',
  warn: '需人工复核',
  na: '不适用',
}
