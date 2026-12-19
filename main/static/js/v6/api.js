/* TruckMind v6 — Centralized API Client */
const API = {
  getCompany() {
    return localStorage.getItem('truckmind_company') || 'atlas';
  },
  setCompany(id) {
    localStorage.setItem('truckmind_company', id);
  },
  getRole() {
    return localStorage.getItem('truckmind_role') || 'maintenance';
  },
  setRole(role) {
    localStorage.setItem('truckmind_role', role);
  },
  async request(path, options = {}) {
    let url = path;
    if (!path.includes('company=')) {
      url += `${url.includes('?') ? '&' : '?'}company=${encodeURIComponent(this.getCompany())}`;
    }
    // Demo mode has no login: transmit the local role explicitly. Authenticated
    // sessions still use the server-side session role, never this query hint.
    if (!path.includes('role=')) {
      url += `&role=${encodeURIComponent(this.getRole())}`;
    }
    const opts = {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    };
    const res = await fetch(url, opts);
    const json = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = (json.error && json.error.message) || `Erreur HTTP ${res.status}`;
      throw new Error(msg);
    }
    return json;
  },
  get(path) { return this.request(path, { method: 'GET' }); },
  post(path, body = {}) { return this.request(path, { method: 'POST', body: JSON.stringify({ ...body, company_id: body.company_id || this.getCompany() }) }); },
  patch(path, body = {}) { return this.request(path, { method: 'PATCH', body: JSON.stringify({ ...body, company_id: body.company_id || this.getCompany() }) }); },
  del(path) { return this.request(path, { method: 'DELETE' }); },
};
