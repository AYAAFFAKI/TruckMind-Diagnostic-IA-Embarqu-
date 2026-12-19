/* TruckMind v6 — Authenticated Multi-Company SPA Controller */
const ROLE_VIEWS = {
  manager: ['dashboard','companies','fleet','drivers','employees','missions','logistics','map','scenarios','maintenance','finance','notifications','quality','ai','reports','settings'],
  maintenance: ['dashboard','fleet','map','maintenance','notifications','ai','reports','settings'],
  logistique: ['dashboard','fleet','drivers','missions','logistics','map','notifications','ai','reports','settings'],
  finance: ['dashboard','finance','reports','ai','settings'],
};

const ROLE_ACCENT = {
  manager: '#F59E0B',
  maintenance: '#34D399',
  logistique: '#60A5FA',
  finance: '#F59E0B',
};

const VIEW_GUIDE = {
  dashboard: 'Vue globale des indicateurs clés (flotte, disponibilité, maintenance, finance et alertes).',
  companies: 'Informations de votre entreprise active et volumes associés.',
  fleet: 'Liste des véhicules de votre entreprise : recherche, filtres, ajout, suppression et estimation de tournée.',
  drivers: 'Répertoire des chauffeurs de votre entreprise et suivi de leur disponibilité.',
  employees: 'Annuaire des employés affectés à votre entreprise.',
  missions: 'Création et pilotage des missions avec contrôle strict des statuts côté serveur.',
  logistics: 'Supervision des trajets, distances, délais moyens et recommandations d’affectation.',
  map: 'Carte interactive du Maroc (positions simulées) reliée au camion en mouvement.',
  scenarios: 'Laboratoire réservé au Manager : injectez des scénarios (logistique, trafic, maintenance, finance, sécurité) en direct sur le camion.',
  maintenance: 'Maintenance prédictive, recherche dans les 3 071 codes DTC et les 22 seuils Volvo FH/FM.',
  notifications: 'Centre de notifications : cliquez sur une ligne pour voir les détails et ouvrir le rapport PDF généré en fin de trajet.',
  finance: 'Analyse financière en MAD distinguant données SQLite réelles et estimations de référence.',
  quality: 'Indicateurs de qualité opérationnelle des messages d’alerte (urgence, clarté, pertinence, fiabilité).',
  ai: 'Assistant IA RAG (LangGraph + SQL filtré + ChromaDB + Groq) avec historique persistant de vos conversations.',
  reports: 'Rapports PDF opérationnels générés en fin de trajet et téléchargeables en toute sécurité.',
  settings: 'Paramètres métier configurables (prix carburant, vitesse, limites) et préférences audio.',
};

const TM = {
  user: null,
  currentView: 'dashboard',
  charts: [],
  map: null,
  simMarker: null,
  simTimer: null,
  fleetPage: 1,
  fleetSearch: '',
  fleetStatus: '',
  scenarioDomain: 'tous',
  activeConvId: null,
  activeChatMessages: [],
  chatHistoryList: [],
  tourIndex: -1,
  tourSteps: [],

  esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  },
  mad(v) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
    return `${Number(v).toLocaleString('fr-FR', {maximumFractionDigits: 0})} MAD`;
  },
  toast(msg) {
    const el = document.getElementById('tm-toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(this._t);
    this._t = setTimeout(() => el.classList.remove('show'), 3200);
  },
  openModal(title, html) {
    document.getElementById('tm-modal-title').textContent = title;
    document.getElementById('tm-modal-body').innerHTML = html;
    document.getElementById('tm-modal').classList.add('open');
  },
  closeModal() {
    document.getElementById('tm-modal').classList.remove('open');
  },
  statusBadge(s) {
    const map = {
      disponible: 'ok', terminee: 'ok', OK: 'ok',
      en_mission: 'info', en_cours: 'info', planifiee: 'info', INFO: 'info',
      en_attente: 'warn', en_retard: 'warn', WARNING: 'warn', immobilise: 'warn',
      en_maintenance: 'crit', hors_service: 'crit', annulee: 'crit', CRITIQUE: 'crit',
    };
    return `<span class="tm-badge ${map[s] || 'origin'}">${this.esc(s)}</span>`;
  },
  destroyCharts() { this.charts.forEach(c => c.destroy()); this.charts = []; },
  stopMapPolling() { if (this.simTimer) { clearInterval(this.simTimer); this.simTimer = null; } },

  /* ── Authentication ───────────────────────────────────────────── */
  async submitLogin() {
    const username = document.getElementById('login-username').value.trim();
    const password = document.getElementById('login-password').value;
    const errEl = document.getElementById('login-error');
    errEl.style.display = 'none';
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error((json.error && json.error.message) || 'Connexion échouée');
      this.applySession(json.data.user);
      this.navigate('dashboard');
    } catch (e) {
      errEl.textContent = e.message;
      errEl.style.display = 'block';
    }
  },
  async logout() {
    await fetch('/api/auth/logout', { method: 'POST' });
    this.user = null;
    this.activeConvId = null;
    this.activeChatMessages = [];
    document.getElementById('tm-login-screen').style.display = 'flex';
    document.getElementById('tm-session-badge').style.display = 'none';
    document.getElementById('btn-logout').style.display = 'none';
  },
  applySession(user) {
    this.user = user;
    API.setCompany(user.company_id);
    API.setRole(user.role);
    document.getElementById('tm-login-screen').style.display = 'none';
    document.getElementById('tm-session-badge').style.display = 'inline-block';
    document.getElementById('btn-logout').style.display = 'inline-block';
    document.getElementById('hdr-company-name').textContent = user.company_name;
    document.getElementById('hdr-role-name').textContent = user.role;
    document.documentElement.style.setProperty('--accent-primary', ROLE_ACCENT[user.role] || '#F59E0B');
    const allowed = ROLE_VIEWS[user.role] || ['dashboard'];
    document.querySelectorAll('.tm-nav-item').forEach(btn => {
      btn.classList.toggle('hidden-role', !allowed.includes(btn.dataset.view));
    });
  },

  async refreshNotifBadge() {
    if (!this.user) return;
    try {
      const res = await API.get('/api/notifications?limit=1');
      const badge = document.getElementById('hdr-notif-badge');
      const unread = (res.meta && res.meta.unread_count) || 0;
      const crit = (res.meta && res.meta.critical_unread) || 0;
      badge.textContent = unread;
      badge.style.display = unread > 0 ? 'inline-block' : 'none';
      badge.classList.toggle('blink', crit > 0);
    } catch (_) {}
  },

  async navigate(view) {
    if (!this.user) return;
    const allowed = ROLE_VIEWS[this.user.role] || ['dashboard'];
    if (!allowed.includes(view)) view = 'dashboard';
    this.stopMapPolling();
    this.destroyCharts();
    this.currentView = view;
    document.querySelectorAll('.tm-nav-item').forEach(b => b.classList.toggle('active', b.dataset.view === view));
    const el = document.getElementById('tm-content');
    el.innerHTML = `<div class="tm-empty">Chargement…</div>`;
    try {
      await this[`render_${view}`].call(this, el);
    } catch (err) {
      el.innerHTML = `<div class="tm-card"><div class="tm-badge crit">ERREUR</div><p style="margin-top:8px">${this.esc(err.message)}</p></div>`;
    }
    this.refreshNotifBadge();
    setTimeout(() => this.maybeAutoTour(view), 250);
  },

  /* ── Interactive Element Spotlight Tour (per page) ────────────── */
  _pageTourSteps(view) {
    const map = {
      dashboard: [
        { sel: '.tm-kpi-grid', text: 'Ces cartes affichent en temps réel les KPI clés de votre entreprise uniquement.' },
        { sel: '.tm-grid-2', text: 'Ces graphiques synthétisent l’état de la flotte, la maintenance, la finance et la qualité.' },
      ],
      fleet: [
        { sel: '.tm-page-head .tm-btn', text: 'Cliquez ici pour ajouter un nouveau véhicule à votre flotte.' },
        { sel: '#f-search', text: 'Recherchez un véhicule par identifiant ou immatriculation, ou filtrez par statut.' },
        { sel: '.tm-table', text: 'Cliquez sur « Détails » pour voir les coûts et estimer une prochaine tournée.' },
      ],
      missions: [
        { sel: '.tm-page-head .tm-btn', text: 'Créez une mission : dès que vous la passez en « Démarrer », le camion apparaît sur la Carte Maroc.' },
        { sel: '.tm-table', text: 'Suivez et pilotez chaque transition de statut (contrôlée côté serveur).' },
      ],
      map: [
        { sel: '#tm-map', text: 'Chaque camion en mission a sa propre couleur. Passez la souris dessus pour voir ses infos, cliquez pour injecter un scénario ou générer son rapport PDF.' },
        { sel: '#sim-dest', text: 'Choisissez une destination puis cliquez sur « Démarrer » pour lancer un trajet simulé.' },
      ],
      scenarios: [
        { sel: '.tm-filter-pills', text: 'Filtrez les scénarios par domaine : Logistique (trafic, retard, surcharge), Maintenance, Finance ou Sécurité.' },
        { sel: '.tm-grid-3', text: 'Cliquez sur « Injecter sur le camion » pour déclencher immédiatement le scénario sur le camion en mouvement.' },
      ],
      notifications: [
        { sel: '.tm-table', text: 'Vos notifications sont filtrées selon votre rôle. Cliquez sur une ligne pour ouvrir ses détails et son rapport PDF éventuel.' },
      ],
      ai: [
        { sel: '.tm-chat-history', text: 'Retrouvez ici toutes vos conversations passées (conservées même si vous changez de page).' },
        { sel: '#ai-input', text: 'Posez une question sur un véhicule précis (ex: V0333), sa rentabilité, un code DTC ou les camions disponibles.' },
      ],
      settings: [
        { sel: '#set-gaz', text: 'Ajustez ici les paramètres métier utilisés pour les estimations de coût.' },
      ],
    };
    return map[view] || [{ sel: '.tm-page-head', text: VIEW_GUIDE[view] || 'Découvrez cette section.' }];
  },
  maybeAutoTour(view) {
    try {
      const done = JSON.parse(localStorage.getItem('truckmind_page_tours_done') || '{}');
      if (!done[view]) {
        done[view] = true;
        localStorage.setItem('truckmind_page_tours_done', JSON.stringify(done));
        this.startTour(view);
      }
    } catch (_) {}
  },
  startTour(viewOverride) {
    if (!this.user) return;
    const v = viewOverride || this.currentView;
    this.tourSteps = this._pageTourSteps(v);
    this.tourIndex = 0;
    this._renderTourBanner();
  },
  _renderTourBanner() {
    document.querySelectorAll('.tm-tour-highlight').forEach(el => el.classList.remove('tm-tour-highlight'));
    const step = this.tourSteps[this.tourIndex];
    if (!step) return this.endTour();
    const target = document.querySelector(step.sel);
    if (target) {
      target.classList.add('tm-tour-highlight');
      target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    const banner = document.getElementById('tm-tour-banner');
    banner.style.display = 'block';
    document.getElementById('tour-step-lbl').textContent = `Guide de la page (${this.tourIndex + 1}/${this.tourSteps.length})`;
    document.getElementById('tour-step-text').textContent = step.text;
  },
  nextTourStep() {
    if (this.tourIndex < this.tourSteps.length - 1) {
      this.tourIndex++;
      this._renderTourBanner();
    } else {
      this.endTour();
      this.toast('Guide de la page terminé !');
    }
  },
  endTour() {
    this.tourIndex = -1;
    document.querySelectorAll('.tm-tour-highlight').forEach(el => el.classList.remove('tm-tour-highlight'));
    document.getElementById('tm-tour-banner').style.display = 'none';
  },

  /* ── 1. Dashboard ─────────────────────────────────────────────── */
  async render_dashboard(el) {
    const res = await API.get('/api/dashboard/overview');
    const k = res.data.kpis, ch = res.data.charts;
    el.innerHTML = `
      <div class="tm-page-head">
        <div>
          <h1 class="tm-page-title">Tableau de bord — ${this.esc(this.user.company_name)}</h1>
          <div class="tm-page-sub">Espace <b>${this.esc(this.user.role)}</b> · Données strictement isolées à votre entreprise</div>
        </div>
      </div>
      <div class="tm-kpi-grid">
        <div class="tm-card"><div class="tm-kpi-label">Véhicules totaux</div><div class="tm-kpi-val">${k.vehicules_total}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Disponibilité flotte</div><div class="tm-kpi-val ok">${k.taux_disponibilite_pct}%</div></div>
        <div class="tm-card"><div class="tm-kpi-label">En maintenance</div><div class="tm-kpi-val danger">${k.vehicules_en_maintenance}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Chauffeurs</div><div class="tm-kpi-val info">${k.chauffeurs_total}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Missions actives</div><div class="tm-kpi-val info">${k.missions_actives}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Alertes critiques</div><div class="tm-kpi-val danger">${k.alertes_critiques}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Dépenses totales</div><div class="tm-kpi-val warn">${this.mad(k.depenses_totales_mad)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Rentabilité nette</div><div class="tm-kpi-val ${k.rentabilite_nette_mad >= 0 ? 'ok' : 'danger'}">${this.mad(k.rentabilite_nette_mad)}</div></div>
      </div>
      <div class="tm-grid-2">
        <div class="tm-card"><div class="tm-card-title">Répartition véhicules par statut</div><div class="tm-chart-box"><canvas id="ch-veh"></canvas></div></div>
        <div class="tm-card"><div class="tm-card-title">Maintenance préventive vs corrective</div><div class="tm-chart-box"><canvas id="ch-maint"></canvas></div></div>
        <div class="tm-card"><div class="tm-card-title">Finance (MAD) — Entretien / Carburant / Revenus</div><div class="tm-chart-box"><canvas id="ch-fin"></canvas></div></div>
        <div class="tm-card"><div class="tm-card-title">Indicateurs de qualité opérationnelle</div><div class="tm-chart-box"><canvas id="ch-qual"></canvas></div></div>
      </div>`;
    if (window.Chart) {
      Chart.defaults.color = '#9DB2C6'; Chart.defaults.borderColor = '#24364A';
      this.charts.push(new Chart(document.getElementById('ch-veh'), {
        type: 'doughnut',
        data: { labels: ['Disponibles','En mission','En maintenance','Immobilisés'], datasets: [{ data: [ch.vehicules_par_statut.disponibles, ch.vehicules_par_statut.en_mission, ch.vehicules_par_statut.en_maintenance, ch.vehicules_par_statut.immobilises], backgroundColor: ['#34D399','#60A5FA','#F87171','#FBBF24'] }] },
        options: { maintainAspectRatio: false }
      }));
      this.charts.push(new Chart(document.getElementById('ch-maint'), {
        type: 'bar',
        data: { labels: ['Préventive','Corrective'], datasets: [{ label: 'Interventions', data: [ch.maintenance_par_type.preventive, ch.maintenance_par_type.corrective], backgroundColor: ['#34D399','#F59E0B'] }] },
        options: { maintainAspectRatio: false, plugins: { legend: { display: false } } }
      }));
      this.charts.push(new Chart(document.getElementById('ch-fin'), {
        type: 'bar',
        data: { labels: ['Entretien','Carburant','Revenus estimés'], datasets: [{ label: 'MAD', data: [ch.finance_repartition.entretien_mad, ch.finance_repartition.carburant_mad, ch.finance_repartition.revenus_mad], backgroundColor: ['#F87171','#F59E0B','#34D399'] }] },
        options: { maintainAspectRatio: false, plugins: { legend: { display: false } } }
      }));
      const qd = ch.qualite_dimensions || {};
      this.charts.push(new Chart(document.getElementById('ch-qual'), {
        type: 'radar',
        data: { labels: ['Urgence','Clarté','Pertinence','Fiabilité','Globale'], datasets: [{ label: 'Score moyen', data: [qd.urgence||0, qd.clarte||0, qd.pertinence||0, qd.fiabilite||0, qd.globale||0], borderColor: '#60A5FA', backgroundColor: 'rgba(96,165,250,0.2)' }] },
        options: { maintainAspectRatio: false, scales: { r: { beginAtZero: true } } }
      }));
    }
  },

  /* ── 2. Company info ──────────────────────────────────────────── */
  async render_companies(el) {
    const res = await API.get('/api/companies');
    const c = res.data.find(x => x.id === this.user.company_id) || res.data[0];
    el.innerHTML = `
      <div class="tm-page-head"><div><h1 class="tm-page-title">${this.esc(c.name)}</h1><div class="tm-page-sub">Votre session est verrouillée sur cette entreprise</div></div></div>
      <div class="tm-kpi-grid">
        <div class="tm-card"><div class="tm-kpi-label">Siège</div><div class="tm-kpi-val info" style="font-size:18px">${this.esc(c.ville_siege||'—')}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Véhicules</div><div class="tm-kpi-val">${c.nb_vehicules}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Chauffeurs</div><div class="tm-kpi-val">${c.nb_chauffeurs}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Employés</div><div class="tm-kpi-val">${c.nb_employes}</div></div>
      </div>`;
  },

  /* ── 3. Fleet ─────────────────────────────────────────────────── */
  async render_fleet(el) {
    const qs = `?page=${this.fleetPage}&per_page=18&q=${encodeURIComponent(this.fleetSearch)}&statut=${encodeURIComponent(this.fleetStatus)}`;
    const res = await API.get(`/api/vehicles${qs}`);
    const total = res.meta.total, pages = Math.max(1, Math.ceil(total / res.meta.per_page));
    el.innerHTML = `
      <div class="tm-page-head">
        <div><h1 class="tm-page-title">Flotte (${total} véhicules)</h1></div>
        <button class="tm-btn" onclick="TM.openNewVehicleModal()">+ Nouveau véhicule</button>
      </div>
      <div class="tm-card" style="margin-bottom:14px;display:flex;gap:8px;flex-wrap:wrap">
        <input class="tm-input" id="f-search" placeholder="Rechercher ID, immatriculation…" value="${this.esc(this.fleetSearch)}" onkeydown="if(event.key==='Enter'){TM.fleetSearch=this.value;TM.fleetPage=1;TM.navigate('fleet');}">
        <select class="tm-select" id="f-status" onchange="TM.fleetStatus=this.value;TM.fleetPage=1;TM.navigate('fleet');">
          <option value="">Tous statuts</option>
          ${['disponible','en_mission','en_maintenance','immobilise','hors_service'].map(s => `<option value="${s}" ${this.fleetStatus===s?'selected':''}>${s}</option>`).join('')}
        </select>
        <button class="tm-btn secondary" onclick="TM.fleetSearch=document.getElementById('f-search').value;TM.fleetPage=1;TM.navigate('fleet');">Filtrer</button>
      </div>
      <div class="tm-card tm-table-wrap">
        <table class="tm-table">
          <thead><tr><th>ID</th><th>Immatriculation</th><th>Modèle</th><th>KM</th><th>Score Max</th><th>Statut</th><th>Actions</th></tr></thead>
          <tbody>${res.data.map(v => `
            <tr>
              <td><b>${this.esc(v.vehicule_id)}</b></td><td>${this.esc(v.immatriculation||'—')}</td>
              <td>${this.esc(v.marque)} ${this.esc(v.modele)}</td><td>${Number(v.kilometrage_km||0).toLocaleString('fr-FR')}</td>
              <td><span class="tm-badge ${v.score_max>0.8?'crit':v.score_max>0.5?'warn':'ok'}">${Number(v.score_max||0).toFixed(2)}</span></td>
              <td>${this.statusBadge(v.statut_operationnel)}</td>
              <td><button class="tm-btn secondary sm" onclick="TM.openVehicleDetail('${this.esc(v.vehicule_id)}')">Détails</button>
                  <button class="tm-btn danger sm" onclick="TM.deleteVehicle('${this.esc(v.vehicule_id)}')">Suppr.</button></td>
            </tr>`).join('') || '<tr><td colspan="7" class="tm-empty">Aucun véhicule.</td></tr>'}</tbody>
        </table>
      </div>
      <div style="display:flex;justify-content:center;gap:10px;margin-top:14px;align-items:center">
        <button class="tm-btn secondary sm" ${this.fleetPage<=1?'disabled':''} onclick="TM.fleetPage--;TM.navigate('fleet')">← Précédent</button>
        <span>Page ${this.fleetPage} / ${pages}</span>
        <button class="tm-btn secondary sm" ${this.fleetPage>=pages?'disabled':''} onclick="TM.fleetPage++;TM.navigate('fleet')">Suivant →</button>
      </div>`;
  },
  openNewVehicleModal() {
    this.openModal('Nouveau véhicule', `
      <div class="tm-form-grid">
        <div class="tm-field"><label>ID *</label><input class="tm-input" id="nv-id" placeholder="V9001"></div>
        <div class="tm-field"><label>Immatriculation</label><input class="tm-input" id="nv-imm" placeholder="12345-A-06"></div>
        <div class="tm-field"><label>Marque</label><input class="tm-input" id="nv-mrq" value="Volvo"></div>
        <div class="tm-field"><label>Modèle</label><input class="tm-input" id="nv-mod" value="FH16"></div>
        <div class="tm-field"><label>Kilométrage</label><input class="tm-input" id="nv-km" type="number" value="0"></div>
        <div class="tm-field"><label>Capacité (t)</label><input class="tm-input" id="nv-cap" type="number" value="36"></div>
      </div><button class="tm-btn" onclick="TM.submitNewVehicle()">Créer</button>`);
  },
  async submitNewVehicle() {
    try {
      await API.post('/api/vehicles', { vehicule_id: document.getElementById('nv-id').value, immatriculation: document.getElementById('nv-imm').value, marque: document.getElementById('nv-mrq').value, modele: document.getElementById('nv-mod').value, kilometrage_km: document.getElementById('nv-km').value, capacite_charge_t: document.getElementById('nv-cap').value });
      this.closeModal(); this.toast('Véhicule créé.'); this.navigate('fleet');
    } catch (e) { this.toast(e.message); }
  },
  async deleteVehicle(vid) {
    if (!confirm(`Supprimer ${vid} ?`)) return;
    try { await API.del(`/api/vehicles/${vid}`); this.toast('Supprimé.'); this.navigate('fleet'); } catch (e) { this.toast(e.message); }
  },
  async openVehicleDetail(vid) {
    const res = await API.get(`/api/vehicles/${vid}`);
    const v = res.data.vehicle, c = res.data.costs || {};
    this.openModal(`Fiche véhicule ${vid}`, `
      <p style="margin-bottom:10px">${this.statusBadge(v.statut_operationnel)} · <b>${this.esc(v.immatriculation||'—')}</b></p>
      <div class="tm-kpi-grid" style="margin-bottom:12px">
        <div class="tm-card"><div class="tm-kpi-label">Entretien</div><div class="tm-kpi-val warn" style="font-size:15px">${this.mad(c.entretien_mad)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Carburant</div><div class="tm-kpi-val warn" style="font-size:15px">${this.mad(c.carburant_mad)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Rentabilité</div><div class="tm-kpi-val ok" style="font-size:15px">${this.mad(c.rentabilite_mad)}</div></div>
      </div>
      <div class="tm-card-title">Estimer prochaine tournée</div>
      <div class="tm-form-grid">
        <div class="tm-field"><label>Destination</label><select class="tm-select" id="est-dest">${['Casablanca','Rabat','Tétouan','Fès','Marrakech','Agadir','Meknès','Oujda','Kénitra'].map(d=>`<option>${d}</option>`).join('')}</select></div>
        <div class="tm-field"><label>Cargaison</label><select class="tm-select" id="est-type"><option value="generale">Générale</option><option value="refrigeree">Réfrigérée</option></select></div>
        <div class="tm-field"><label>Charge (t)</label><input class="tm-input" id="est-charge" type="number" value="20"></div>
      </div>
      <button class="tm-btn sm" onclick="TM.runTourEstimate('${this.esc(vid)}')">Estimer</button><div id="est-result" style="margin-top:10px"></div>`);
  },
  async runTourEstimate(vid) {
    const res = await API.post('/api/simulator/estimate', { vehicule_id: vid, destination: document.getElementById('est-dest').value, type_cargaison: document.getElementById('est-type').value, charge_t: document.getElementById('est-charge').value });
    const e = res.data;
    document.getElementById('est-result').innerHTML = `<div class="tm-card" style="background:var(--bg-1)">Distance : <b>${e.distance_km} km</b> · Durée : <b>${e.duree_formatee}</b> · Carburant : <b>${this.mad(e.cout_carburant_mad)}</b> · Risques : <b>${this.mad(e.cout_risques_mad)}</b> · Risque : <b>${e.risque_estime}</b></div>`;
  },

  /* ── 4. Drivers & 5. Employees ────────────────────────────────── */
  async render_drivers(el) {
    const res = await API.get('/api/drivers');
    el.innerHTML = `<div class="tm-page-head"><h1 class="tm-page-title">Chauffeurs (${res.data.length})</h1></div><div class="tm-card tm-table-wrap"><table class="tm-table"><thead><tr><th>ID</th><th>Nom</th><th>Exp.</th><th>Permis</th><th>Trajets</th><th>Statut</th></tr></thead><tbody>${res.data.map(d=>`<tr><td><b>${this.esc(d.chauffeur_id)}</b></td><td>${this.esc(d.nom)}</td><td>${d.experience_annees} ans</td><td>${this.esc(d.permis_categorie)}</td><td>${d.nb_trajets}</td><td>${this.statusBadge(d.statut_disponibilite)}</td></tr>`).join('')}</tbody></table></div>`;
  },
  async render_employees(el) {
    const res = await API.get('/api/employees');
    el.innerHTML = `<div class="tm-page-head"><h1 class="tm-page-title">Employés (${res.data.length})</h1></div><div class="tm-card tm-table-wrap"><table class="tm-table"><thead><tr><th>ID</th><th>Nom</th><th>Département</th><th>Poste</th></tr></thead><tbody>${res.data.map(e=>`<tr><td><b>${this.esc(e.employe_id)}</b></td><td>${this.esc(e.nom)}</td><td>${this.esc(e.departement)}</td><td>${this.esc(e.poste)}</td></tr>`).join('')}</tbody></table></div>`;
  },

  /* ── 6. Missions ──────────────────────────────────────────────── */
  async render_missions(el) {
    const res = await API.get('/api/missions');
    el.innerHTML = `
      <div class="tm-page-head"><h1 class="tm-page-title">Missions (${res.data.length})</h1><button class="tm-btn" onclick="TM.openNewMissionModal()">+ Nouvelle mission</button></div>
      <div class="tm-card tm-table-wrap"><table class="tm-table"><thead><tr><th>Réf.</th><th>Véhicule</th><th>Trajet</th><th>Distance</th><th>Coût est.</th><th>Statut</th><th>Actions</th></tr></thead><tbody>
        ${res.data.map(m=>`<tr><td><b>${this.esc(m.reference)}</b></td><td>${this.esc(m.vehicule_id)}</td><td>${this.esc(m.origine)} → ${this.esc(m.destination)}</td><td>${m.distance_estimee_km} km</td><td>${this.mad(m.cout_estime_mad)}</td><td>${this.statusBadge(m.statut)}</td><td>
          ${m.statut==='planifiee'?`<button class="tm-btn sm" onclick="TM.transitionMission(${m.id},'en_cours')">Démarrer</button>`:''}
          ${m.statut==='en_cours'?`<button class="tm-btn sm" onclick="TM.transitionMission(${m.id},'terminee')">Terminer</button>`:''}
          ${['planifiee','en_attente','en_cours'].includes(m.statut)?`<button class="tm-btn danger sm" onclick="TM.transitionMission(${m.id},'annulee')">Annuler</button>`:''}
        </td></tr>`).join('') || '<tr><td colspan="7" class="tm-empty">Aucune mission.</td></tr>'}
      </tbody></table></div>`;
  },
  async openNewMissionModal() {
    const [vr, dr] = await Promise.all([API.get('/api/vehicles?statut=disponible&per_page=30'), API.get('/api/drivers')]);
    this.openModal('Créer une mission', `<div class="tm-form-grid">
      <div class="tm-field"><label>Véhicule</label><select class="tm-select" id="m-veh">${vr.data.map(v=>`<option value="${v.vehicule_id}">${v.vehicule_id}</option>`).join('')}</select></div>
      <div class="tm-field"><label>Chauffeur</label><select class="tm-select" id="m-drv"><option value="">—</option>${dr.data.map(d=>`<option value="${d.chauffeur_id}">${this.esc(d.nom)}</option>`).join('')}</select></div>
      <div class="tm-field"><label>Origine</label><select class="tm-select" id="m-orig">${['Tanger','Casablanca','Rabat','Tétouan','Fès','Marrakech','Agadir','Meknès','Oujda','Kénitra'].map(c=>`<option>${c}</option>`).join('')}</select></div>
      <div class="tm-field"><label>Destination</label><select class="tm-select" id="m-dest">${['Casablanca','Rabat','Tétouan','Fès','Marrakech','Agadir','Meknès','Oujda','Kénitra','Tanger'].map(c=>`<option>${c}</option>`).join('')}</select></div>
      <div class="tm-field"><label>Charge (t)</label><input class="tm-input" id="m-chg" type="number" value="20"></div>
    </div><button class="tm-btn" onclick="TM.submitNewMission()">Créer</button>`);
  },
  async submitNewMission() {
    try { await API.post('/api/missions', { vehicule_id: document.getElementById('m-veh').value, chauffeur_id: document.getElementById('m-drv').value||null, origine: document.getElementById('m-orig').value, destination: document.getElementById('m-dest').value, charge_t: document.getElementById('m-chg').value }); this.closeModal(); this.toast('Mission créée.'); this.navigate('missions'); } catch (e) { this.toast(e.message); }
  },
  async transitionMission(id, statut) {
    try { await API.patch(`/api/missions/${id}/status`, { statut }); this.toast(`Statut : ${statut}`); this.navigate('missions'); } catch (e) { this.toast(e.message); }
  },

  /* ── 7. Logistics ─────────────────────────────────────────────── */
  async render_logistics(el) {
    const res = await API.get('/api/logistics/overview');
    const m = res.data.missions, t = res.data.trips_historique;
    el.innerHTML = `<div class="tm-page-head"><h1 class="tm-page-title">Logistique</h1></div>
      <div class="tm-kpi-grid">
        <div class="tm-card"><div class="tm-kpi-label">Trajets historiques</div><div class="tm-kpi-val">${t.nb_trajets}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Distance moyenne</div><div class="tm-kpi-val info">${t.distance_moy_km||0} km</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Délai moyen</div><div class="tm-kpi-val warn">${t.delai_moy_h||0} h</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Missions en cours</div><div class="tm-kpi-val ok">${m.en_cours||0}</div></div>
      </div>`;
  },

  /* ── 8. Multi-Truck Interactive Morocco Map (10+ trucks) ──────── */
  async render_map(el) {
    const [scRes, fleetRes, vehRes] = await Promise.all([
      API.get('/api/simulator/scenarios'),
      API.get('/api/simulator/fleet'),
      API.get('/api/vehicles?per_page=100'),
    ]);
    this._mapScenarios = scRes.data || [];
    const fleet = fleetRes.data || [];
    const vehs = vehRes.data || [];
    const cities = ['Tanger','Tétouan','Kénitra','Rabat','Casablanca','Fès','Meknès','Marrakech','Agadir','Oujda'];
    el.innerHTML = `<div class="tm-page-head"><div><h1 class="tm-page-title">Carte Maroc & Simulateur multi-camions</h1>
      <div class="tm-page-sub"><span class="tm-badge warn">POSITIONS SIMULÉES</span> Lancez autant de camions que souhaité (10+) · Survolez un marqueur pour ses infos</div></div></div>
      <div class="tm-card" style="margin-bottom:12px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <select class="tm-select" id="sim-truck" title="Véhicule">${vehs.map(v=>`<option value="${this.esc(v.vehicule_id)}">${this.esc(v.vehicule_id)} (${this.esc(v.immatriculation||'')})</option>`).join('')}</select>
        <select class="tm-select" id="sim-orig" title="Origine">${cities.map(c=>`<option value="${c}">${c}</option>`).join('')}</select>
        <span style="color:var(--text-1)">→</span>
        <select class="tm-select" id="sim-dest" title="Destination">${cities.map((c,i)=>`<option value="${c}" ${i===4?'selected':''}>${c}</option>`).join('')}</select>
        <button class="tm-btn" onclick="TM.simAction('start')">+ Lancer ce camion</button>
        <button class="tm-btn danger secondary" onclick="TM.simAction('reset')">Tout réinitialiser</button>
      </div>
      <div class="tm-card" style="margin-bottom:12px" id="sim-bar"></div><div id="tm-map"></div>`;
    this._mapMarkers = {};
    this._updateFleetLegend(fleet);
    if (window.L) {
      this.map = L.map('tm-map').setView([33.2, -6.5], 6);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap' }).addTo(this.map);
      this._syncMapMarkers(fleet);
      this.simTimer = setInterval(async () => {
        if (document.hidden || this.currentView !== 'map') return;
        try {
          const r = await API.get('/api/simulator/fleet');
          const list = r.data || [];
          this._syncMapMarkers(list);
          this._updateFleetLegend(list);
          list.forEach(d => {
            if (d.auto_report) {
              this.toast(`Trajet ${d.truck_id} terminé ! Rapport PDF prêt.`);
              this.refreshNotifBadge();
            }
          });
        } catch (_) {}
      }, 2500);
    }
  },
  _updateFleetLegend(fleet) {
    const bar = document.getElementById('sim-bar'); if (!bar) return;
    if (!fleet.length) { bar.innerHTML = 'Aucun camion actif. Démarrez une mission ou un trajet simulé.'; return; }
    bar.innerHTML = fleet.map(t => `<span style="display:inline-flex;align-items:center;gap:6px;margin-right:14px;font-size:12px">
      <span style="width:10px;height:10px;border-radius:50%;background:${t.color || '#60A5FA'};display:inline-block"></span>
      <b>${this.esc(t.truck_id)}</b> ${this.esc(t.origine)}→${this.esc(t.destination)} (${t.progress_percent}%)${t.mission_id ? ` · <span title="Mission persistée en SQLite">#${this.esc(t.mission_id)}</span>` : ''}
    </span>`).join('');
  },
  _syncMapMarkers(fleet) {
    fleet.forEach(t => {
      const tip = `<b>${this.esc(t.truck_id)}</b> · ${this.esc(t.origine)} → ${this.esc(t.destination)}<br>Prog: ${t.progress_percent}% · Vitesse: ${t.speed_kmh} km/h<br>Scénario: ${this.esc(t.scenario_label || t.scenario_id)}`;
      const isManager = this.user && this.user.role === 'manager';
      const scOpts = (this._mapScenarios || []).slice(0, 12).map(s => `<option value="${this.esc(s.id)}">${this.esc(s.label)}</option>`).join('');
      const popup = `<div style="min-width:210px;color:#0A1722">
        <b>${this.esc(t.truck_id)}</b> (${this.esc(t.journey_status)})<br>
        ${this.esc(t.origine)} → ${this.esc(t.destination)} (${t.progress_percent}%)<br>
        Temp: ${t.temperature_moteur}°C · Pneus: ${t.pression_pneus} PSI<br>
        ${isManager ? `<div style="margin-top:6px"><select id="pop-sc-${this.esc(t.truck_id)}" style="width:100%;margin-bottom:4px">${scOpts}</select>
        <button onclick="TM.injectOnTruck('${this.esc(t.truck_id)}')" style="padding:3px 8px;cursor:pointer">${tmIcon('scenarios', true)} Injecter scénario</button></div>` : ''}
        <button onclick="TM.genTruckReport('${this.esc(t.truck_id)}')" style="margin-top:6px;padding:3px 8px;cursor:pointer">${tmIcon('reports', true)} Rapport PDF</button>
      </div>`;
      if (this._mapMarkers[t.truck_id]) {
        const m = this._mapMarkers[t.truck_id];
        m.setLatLng([t.position.lat, t.position.lon]);
        m.setTooltipContent(tip);
      } else {
        const m = L.circleMarker([t.position.lat, t.position.lon], { radius: 9, color: '#fff', weight: 2, fillColor: t.color || '#60A5FA', fillOpacity: 0.95 }).addTo(this.map);
        m.bindTooltip(tip, { direction: 'top' });
        m.bindPopup(popup);
        this._mapMarkers[t.truck_id] = m;
      }
    });
  },
  async injectOnTruck(truckId) {
    const sel = document.getElementById(`pop-sc-${truckId}`);
    if (!sel) return;
    await API.post('/api/simulator/inject', { truck_id: truckId, scenario_id: sel.value });
    this.toast(`Scénario injecté sur ${truckId} !`);
  },
  async genTruckReport(truckId) {
    const res = await API.post(`/api/simulator/truck-report/${encodeURIComponent(truckId)}`);
    const fname = res.data.filename;
    this.toast(`Rapport PDF prêt pour ${truckId} !`);
    window.open(`/api/reports/download/${encodeURIComponent(fname)}`, '_blank');
  },
  async simAction(act) {
    if (act === 'start') {
      const truck_id = document.getElementById('sim-truck').value;
      const origine = document.getElementById('sim-orig').value;
      const destination = document.getElementById('sim-dest').value;
      await API.post('/api/simulator/start', { truck_id, origine, destination });
      this.toast(`Camion ${truck_id} lancé : ${origine} → ${destination}`);
    } else {
      await API.post(`/api/simulator/${act}`);
      this.toast('Simulateur réinitialisé.');
    }
    this.navigate('map');
  },

  /* ── 8b. Live Scenarios Lab (Manager ONLY, ANY active truck) ── */
  async render_scenarios(el) {
    const [scRes, fleetRes] = await Promise.all([API.get('/api/simulator/scenarios'), API.get('/api/simulator/fleet')]);
    const fleet = fleetRes.data || [];
    if (!this.selectedScenarioTruck || !fleet.some(t => t.truck_id === this.selectedScenarioTruck)) {
      this.selectedScenarioTruck = fleet.length ? fleet[0].truck_id : 'V0001';
    }
    const sim = fleet.find(t => t.truck_id === this.selectedScenarioTruck) || {
      truck_id: this.selectedScenarioTruck, origine: '—', destination: '—', journey_status: 'idle',
      progress_percent: 0, speed_kmh: 0, temperature_moteur: 86, pression_pneus: 110,
      freins_usure_percent: 24, etat_batterie: 92, load_tonnes: 18, ecart_trajet_km: 0,
    };
    const all = scRes.data || [];
    const doms = ['tous', 'logistique', 'maintenance', 'finance', 'securite'];
    const filtered = this.scenarioDomain === 'tous' ? all : all.filter(s => {
      const ds = (s.domaines || []).map(x => x.toLowerCase());
      return ds.includes(this.scenarioDomain) || String(s.kind || '').toLowerCase() === this.scenarioDomain;
    });
    el.innerHTML = `
      <div class="tm-page-head">
        <div><h1 class="tm-page-title">Laboratoire de scénarios (${filtered.length}/${all.length})</h1>
        <div class="tm-page-sub">Réservé au Manager · Choisissez n'importe quel camion actif lancé depuis Missions ou Carte Maroc</div></div>
        <div class="tm-actions">
          <select class="tm-select" id="sc-truck-select" onchange="TM.selectedScenarioTruck=this.value;TM.navigate('scenarios')" title="Camion cible">
            ${fleet.map(t => `<option value="${this.esc(t.truck_id)}" ${t.truck_id===sim.truck_id?'selected':''}>${this.esc(t.truck_id)} · ${this.esc(t.origine)} → ${this.esc(t.destination)} (${t.progress_percent}%)</option>`).join('') || '<option value="V0001">V0001 (inactif)</option>'}
          </select>
          <button class="tm-btn secondary" onclick="TM.navigate('map')">Voir carte</button>
          <button class="tm-btn danger" onclick="API.post('/api/simulator/reset').then(()=>{TM.toast('Flotte simulée réinitialisée.');TM.navigate('scenarios');})">Reset</button>
        </div>
      </div>
      <div class="tm-filter-pills">
        ${doms.map(d => `<button class="tm-pill ${this.scenarioDomain===d?'active':''}" onclick="TM.scenarioDomain='${d}';TM.navigate('scenarios')">${d.toUpperCase()}</button>`).join('')}
      </div>
      <div class="tm-card" style="margin-bottom:14px">
        <div class="tm-card-title">Camion ciblé : ${this.esc(sim.truck_id)} (${this.esc(sim.origine)} → ${this.esc(sim.destination)}) ${this.statusBadge(sim.journey_status)}</div>
        <div style="display:flex;gap:14px;flex-wrap:wrap;font-family:var(--font-mono);font-size:12px">
          <span>Prog: <b>${sim.progress_percent}%</b></span><span>Vitesse: <b>${sim.speed_kmh} km/h</b></span>
          <span>Temp: <b>${sim.temperature_moteur}°C</b></span><span>Pneus: <b>${sim.pression_pneus} PSI</b></span>
          <span>Freins: <b>${sim.freins_usure_percent}%</b></span><span>Batterie: <b>${sim.etat_batterie}%</b></span>
          <span>Charge: <b>${sim.load_tonnes} t</b></span><span>Écart route: <b>${sim.ecart_trajet_km||0} km</b></span>
        </div>
      </div>
      <div class="tm-grid-3">${filtered.map(s=>`
        <div class="tm-card" style="display:flex;flex-direction:column;justify-content:space-between;gap:10px">
          <div>
            <div class="tm-card-title" style="margin-bottom:6px">${this.esc(s.label)}</div>
            <div style="margin-bottom:6px">${(s.domaines||[]).map(dm=>`<span class="tm-badge info" style="margin-right:4px">${this.esc(dm)}</span>`).join('')}</div>
            <p style="font-size:12px;color:var(--text-1)">${this.esc(s.description||'Scénario opérationnel')}</p>
          </div>
          <button class="tm-btn sm" onclick="TM.injectScenario('${this.esc(s.id)}')">${tmIcon('scenarios', true)} Injecter sur ${this.esc(sim.truck_id)}</button>
        </div>`).join('')}</div>`;
  },
  async injectScenario(sid) {
    const truck_id = this.selectedScenarioTruck || 'V0001';
    await API.post('/api/simulator/inject', { truck_id, scenario_id: sid });
    this.toast(`Scénario ${sid} injecté sur ${truck_id} !`); this.navigate('scenarios');
  },

  /* ── 9. Maintenance ───────────────────────────────────────────── */
  async render_maintenance(el) {
    const [mRes, tRes] = await Promise.all([API.get('/api/maintenance'), API.get('/api/thresholds')]);
    el.innerHTML = `<div class="tm-page-head"><div><h1 class="tm-page-title">Maintenance & DTC</h1><div class="tm-page-sub">3 071 codes DTC universels · ${tRes.data.length} seuils Volvo FH/FM</div></div></div>
      <div class="tm-card" style="margin-bottom:14px;display:flex;gap:8px"><input class="tm-input" id="dtc-q" placeholder="Ex: P0118, P0301, frein…" style="flex:1" onkeydown="if(event.key==='Enter')TM.searchDTC()"><button class="tm-btn" onclick="TM.searchDTC()">Rechercher</button></div>
      <div id="dtc-res"></div>
      <div class="tm-card tm-table-wrap"><table class="tm-table"><thead><tr><th>Véhicule</th><th>DTC</th><th>Date</th><th>Type</th><th>Score</th><th>Priorité</th></tr></thead>
      <tbody>${mRes.data.slice(0,25).map(m=>`<tr><td><b>${this.esc(m.vehicule_id)}</b></td><td>${this.esc(m.dtc||'—')}</td><td>${this.esc(m.date||'—')}</td><td>${this.esc(m.type_maintenance)}</td><td>${Number(m.score_predictif||0).toFixed(2)}</td><td>${this.statusBadge(m.priorite==='critique'?'CRITIQUE':m.priorite==='haute'?'WARNING':'OK')}</td></tr>`).join('')}</tbody></table></div>`;
  },
  async searchDTC() {
    const q = document.getElementById('dtc-q').value.trim();
    const res = await API.get(`/api/knowledge/search?q=${encodeURIComponent(q)}`);
    document.getElementById('dtc-res').innerHTML = `<div class="tm-card" style="margin-bottom:14px"><table class="tm-table"><thead><tr><th>Code</th><th>Symptôme</th><th>Système</th><th>Pièce</th><th>Gravité</th></tr></thead><tbody>${res.data.slice(0,15).map(r=>`<tr><td><b>${this.esc(r.dtc)}</b></td><td>${this.esc(r.symptome)}</td><td>${this.esc(r.systeme)}</td><td>${this.esc(r.piece)}</td><td>${this.esc(r.gravite)}</td></tr>`).join('')}</tbody></table></div>`;
  },

  /* ── 10. Finance ──────────────────────────────────────────────── */
  async render_finance(el) {
    const [sumRes, profRes] = await Promise.all([API.get('/api/finance/summary'), API.get('/api/finance/profitability?limit=12')]);
    const f = sumRes.data.fleet;
    el.innerHTML = `<div class="tm-page-head"><h1 class="tm-page-title">Finance & Rentabilité (MAD)</h1></div>
      <div class="tm-kpi-grid">
        <div class="tm-card"><div class="tm-kpi-label">Entretien</div><div class="tm-kpi-val warn">${this.mad(f.cout_entretien_mad)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Carburant</div><div class="tm-kpi-val warn">${this.mad(f.cout_carburant_mad)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Revenus estimés</div><div class="tm-kpi-val ok">${this.mad(f.revenus_estimes_mad)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Rentabilité nette</div><div class="tm-kpi-val ${f.rentabilite_nette_mad>=0?'ok':'danger'}">${this.mad(f.rentabilite_nette_mad)}</div></div>
      </div>
      <div class="tm-card tm-table-wrap"><div class="tm-card-title">Rentabilité par véhicule</div><table class="tm-table"><thead><tr><th>Véhicule</th><th>Entretien</th><th>Carburant</th><th>Rentabilité</th></tr></thead>
      <tbody>${profRes.data.map(v=>`<tr><td><b>${this.esc(v.vehicule_id)}</b></td><td>${this.mad(v.cout_entretien_mad)}</td><td>${this.mad(v.cout_carburant_mad)}</td><td>${this.mad(v.rentabilite_nette_mad)}</td></tr>`).join('')}</tbody></table></div>`;
  },

  /* ── 11. Notifications (clickable detail modal + PDF link) ─────── */
  async render_notifications(el) {
    const res = await API.get('/api/notifications');
    this._notifsCache = res.data || [];
    el.innerHTML = `<div class="tm-page-head"><h1 class="tm-page-title">Notifications (${res.meta.unread_count} non lues)</h1><div class="tm-page-sub">Cliquez sur une notification pour afficher les détails complets</div></div>
      <div class="tm-card tm-table-wrap"><table class="tm-table"><thead><tr><th>Niveau</th><th>Titre</th><th>Véhicule</th><th>Date</th><th>Statut</th></tr></thead>
      <tbody>${this._notifsCache.map((n,i)=>`
        <tr class="tm-notif-row" style="opacity:${n.is_resolved?'0.6':'1'}" onclick="TM.openNotifDetail(${i})">
          <td>${this.statusBadge(n.niveau)}</td>
          <td><b>${this.esc(n.titre)}</b></td>
          <td>${this.esc(n.vehicule_id||'—')}</td>
          <td>${this.esc(String(n.created_at||'').slice(0,16))}</td>
          <td>${n.is_resolved?'<span class="tm-badge ok">Traitée</span>':'<span class="tm-badge warn">Active</span>'}</td>
        </tr>`).join('') || '<tr><td colspan="5" class="tm-empty">Aucune notification.</td></tr>'}
      </tbody></table></div>`;
  },
  async openNotifDetail(idx) {
    const n = this._notifsCache[idx]; if (!n) return;
    if (!n.is_read) { try { await API.post(`/api/notifications/${n.id}/read`); this.refreshNotifBadge(); } catch (_) {} }
    const pdfMatch = String(n.raison_decision || '').startsWith('PDF:') ? n.raison_decision.slice(4) : null;
    this.openModal(n.titre, `
      <p style="margin-bottom:10px">${this.statusBadge(n.niveau)} · Catégorie : <b>${this.esc(n.categorie)}</b> · Origine : <b>${this.esc(n.origine)}</b></p>
      <div class="tm-card" style="background:var(--bg-1);margin-bottom:12px">
        <p style="margin-bottom:8px">${this.esc(n.message)}</p>
        <div style="font-size:12px;color:var(--text-1)">Véhicule : <b>${this.esc(n.vehicule_id||'—')}</b> · Alerte : <code>${this.esc(n.alerte_id||'—')}</code> · Date : ${this.esc(n.created_at||'—')}</div>
        ${n.raison_decision && !pdfMatch ? `<div style="font-size:12px;margin-top:6px">Justification : <code>${this.esc(n.raison_decision)}</code></div>` : ''}
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        ${pdfMatch ? `<a class="tm-btn" href="/api/reports/download/${encodeURIComponent(pdfMatch)}" target="_blank">${tmIcon('reports', true)} Ouvrir le rapport PDF</a>` : ''}
        ${!n.is_resolved ? `<button class="tm-btn secondary" onclick="API.post('/api/notifications/${n.id}/resolve').then(()=>{TM.closeModal();TM.toast('Notification traitée.');TM.navigate('notifications');})">Marquer comme traitée</button>` : '<span class="tm-badge ok">Déjà traitée</span>'}
      </div>`);
  },

  /* ── 12. Operational Quality (clean, no test jargon) ──────────── */
  async render_quality(el) {
    const ov = await API.get('/api/quality/overview');
    const d = ov.data.dimensions || {};
    el.innerHTML = `<div class="tm-page-head"><div><h1 class="tm-page-title">Qualité opérationnelle des alertes</h1><div class="tm-page-sub">Indicateurs de clarté et de fiabilité des messages générés pour l'exploitation</div></div></div>
      <div class="tm-kpi-grid">
        <div class="tm-card"><div class="tm-kpi-label">Urgence</div><div class="tm-kpi-val info">${d.urgence ?? '—'}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Clarté</div><div class="tm-kpi-val info">${d.clarte ?? '—'}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Pertinence</div><div class="tm-kpi-val info">${d.pertinence ?? '—'}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Fiabilité</div><div class="tm-kpi-val info">${d.fiabilite ?? '—'}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Score global</div><div class="tm-kpi-val ok">${d.globale ?? '—'}</div></div>
      </div>
      <div class="tm-card"><p style="color:var(--text-1);line-height:1.6">Les indicateurs ci-dessus synthétisent la qualité des communications opérationnelles (précision de l'urgence, lisibilité, pertinence de l'action et conformité aux données techniques).</p></div>`;
  },

  /* ── 13. AI Assistant (rich markdown, colors, delete & copy) ──── */
  formatChatMarkdown(raw) {
    const text = String(raw ?? '');
    const lines = text.split(/\r?\n/);
    return lines.map(line => {
      let safe = this.esc(line);
      safe = safe.replace(/\*\*(.+?)\*\*/g, '<strong class="tm-md-bold">$1</strong>');
      safe = safe.replace(/`([^`]+)`/g, '<code class="tm-md-code">$1</code>');
      if (/^#{1,3}\s+/.test(line.trim())) {
        return `<div class="tm-md-h">${safe.replace(/^#{1,3}\s+/, '')}</div>`;
      }
      if (/^(WARNING|⚠️|ATTENTION)/i.test(line.trim())) {
        return `<div class="tm-md-warn">${safe}</div>`;
      }
      if (/CRITIQUE|ARR[ÊE]T IMM[ÉE]DIAT|ROUGE/i.test(line)) {
        return `<div class="tm-md-crit">${safe}</div>`;
      }
      if (/^(\*|•|-)\s+/.test(line.trim())) {
        return `<div class="tm-md-bullet">• ${safe.replace(/^\s*(\*|•|-)\s+/, '')}</div>`;
      }
      if (/^(OK|DISPONIBLE|VERT)\b/i.test(line.trim())) {
        return `<div class="tm-md-ok">${safe}</div>`;
      }
      return safe || '<br>';
    }).join('\n');
  },
  async render_ai(el) {
    const [st, hist] = await Promise.all([API.get('/api/status'), API.get('/api/history')]);
    this.chatHistoryList = hist.data || [];
    el.innerHTML = `
      <div class="tm-page-head">
        <div><h1 class="tm-page-title">Assistant IA & RAG</h1><div class="tm-page-sub">${this.esc(this.user.company_name)} · ${st.data.llm_configured?'<span class="tm-badge ok">GROQ ACTIF</span>':'<span class="tm-badge warn">GROQ NON CONFIGURÉ</span>'}</div></div>
        <button class="tm-btn sm" onclick="TM.newConversation()">+ Nouvelle conversation</button>
      </div>
      <div class="tm-chat-layout">
        <div class="tm-chat-history">
          <div style="font-size:11px;color:var(--text-3);text-transform:uppercase;margin-bottom:4px">Historique</div>
          ${this.chatHistoryList.map(c => `
            <div class="tm-hist-row">
              <button class="tm-hist-item ${this.activeConvId===c.id?'active':''}" style="flex:1" onclick="TM.loadConversation(${c.id})">${this.esc(c.title)}</button>
              <button class="tm-hist-del" title="Supprimer" onclick="TM.deleteConversation(${c.id})">${tmIcon('trash', true)}</button>
            </div>`).join('') || '<div style="font-size:12px;color:var(--text-3)">Aucune conversation</div>'}
        </div>
        <div class="tm-card tm-chat-box" style="height:100%">
          <div class="tm-chat-log" id="ai-log"></div>
          <div class="tm-chat-bar">
            <input class="tm-input" id="ai-input" placeholder="Ex: Quelle est la rentabilité nette du véhicule V0333 ?" style="flex:1" onkeydown="if(event.key==='Enter')TM.sendAI()">
            <button class="tm-btn" onclick="TM.sendAI()">Envoyer</button>
          </div>
        </div>
      </div>`;
    this.renderChatMessages();
  },
  newConversation() {
    this.activeConvId = null;
    this.activeChatMessages = [];
    this.renderChatMessages();
  },
  async deleteConversation(id) {
    if (!confirm('Supprimer cette conversation ?')) return;
    await API.del(`/api/history/${id}`);
    if (this.activeConvId === id) { this.activeConvId = null; this.activeChatMessages = []; }
    this.toast('Conversation supprimée.');
    this.navigate('ai');
  },
  loadConversation(id) {
    const conv = this.chatHistoryList.find(c => c.id === id); if (!conv) return;
    this.activeConvId = id;
    this.activeChatMessages = (conv.messages || []).map(m => ({ role: m.role, content: m.content }));
    this.renderChatMessages();
  },
  renderChatMessages() {
    const log = document.getElementById('ai-log'); if (!log) return;
    if (!this.activeChatMessages.length) {
      log.innerHTML = `<div class="tm-msg assistant">Posez une question sur vos véhicules disponibles, ceux en maintenance, la rentabilité d'un véhicule précis (ex: <b>V0333</b>), un code DTC (ex: <code>P0118</code>) ou les alertes.</div>`;
      return;
    }
    log.innerHTML = this.activeChatMessages.map((m, i) => {
      const cls = m.role === 'user' ? 'user' : (m.role === 'system' ? 'error' : 'assistant');
      const body = m.role === 'user' ? this.esc(m.content) : this.formatChatMarkdown(m.content);
      const copyBtn = m.role === 'assistant' ? `<div class="tm-msg-meta"><button class="tm-copy-btn" onclick="navigator.clipboard.writeText(TM.activeChatMessages[${i}].content);TM.toast('Copié !')">Copier</button></div>` : '';
      return `<div class="tm-msg ${cls}">${body}${copyBtn}</div>`;
    }).join('');
    log.scrollTop = log.scrollHeight;
  },
  async sendAI() {
    const inp = document.getElementById('ai-input');
    const q = inp.value.trim(); if (!q) return;
    inp.value = '';
    this.activeChatMessages.push({ role: 'user', content: q });
    this.renderChatMessages();
    const res = await API.post('/api/chat', { message: q, conversation_id: this.activeConvId });
    const d = res.data;
    this.activeConvId = d.conversation_id;
    if (d.answer) {
      this.activeChatMessages.push({ role: 'assistant', content: d.answer });
    } else {
      this.activeChatMessages.push({ role: 'system', content: d.error });
      if (d.sql_context) this.activeChatMessages.push({ role: 'assistant', content: `Contexte SQL vérifié :\n${d.sql_context}` });
    }
    this.renderChatMessages();
  },

  /* ── 14. Operational PDF Reports (no test jargon) ─────────────── */
  async render_reports(el) {
    const res = await API.get('/api/reports');
    el.innerHTML = `<div class="tm-page-head"><div><h1 class="tm-page-title">Rapports PDF (${res.data.length})</h1><div class="tm-page-sub">Rapports opérationnels de flotte, finance et trajets</div></div>
      <div class="tm-actions">
        <button class="tm-btn" onclick="TM.generatePDF('flotte')">Générer rapport Flotte</button>
        <button class="tm-btn secondary" onclick="TM.generatePDF('finance')">Générer rapport Finance</button>
      </div></div>
      <div class="tm-card tm-table-wrap"><table class="tm-table"><thead><tr><th>Fichier</th><th>Type</th><th>Véhicule</th><th>Origine</th><th>Action</th></tr></thead>
      <tbody>${res.data.map(r=>`<tr><td><b>${this.esc(r.filename)}</b></td><td>${this.esc(r.report_type)}</td><td>${this.esc(r.vehicule_id||'—')}</td><td><span class="tm-badge origin">${this.esc(r.nature)}</span></td><td><a class="tm-btn secondary sm" href="/api/reports/download/${encodeURIComponent(r.filename)}" target="_blank">Ouvrir PDF</a></td></tr>`).join('')}</tbody></table></div>`;
  },
  async generatePDF(type) {
    await API.post('/api/reports/generate', { type });
    this.toast(`Rapport PDF (${type}) généré.`); this.navigate('reports');
  },

  /* ── 15. Real Settings Page ───────────────────────────────────── */
  async render_settings(el) {
    const res = await API.get('/api/settings');
    const p = res.data.params || {};
    el.innerHTML = `<div class="tm-page-head"><h1 class="tm-page-title">Paramètres</h1></div>
      <div class="tm-grid-2">
        <div class="tm-card">
          <div class="tm-card-title">Compte connecté</div>
          <p style="margin-bottom:6px"><b>Utilisateur :</b> ${this.esc(this.user.username)}</p>
          <p style="margin-bottom:6px"><b>Entreprise :</b> ${this.esc(this.user.company_name)}</p>
          <p style="margin-bottom:12px"><b>Rôle :</b> ${this.esc(this.user.role)}</p>
          <button class="tm-btn secondary sm" onclick="TM.startTour()">Lancer le guide interactif</button>
        </div>
        <div class="tm-card">
          <div class="tm-card-title">Paramètres métier (estimations)</div>
          <div class="tm-form-grid">
            <div class="tm-field"><label>Prix gazole (MAD/L)</label><input class="tm-input" id="set-gaz" type="number" step="0.1" value="${p.prix_gazole_mad_l??11}"></div>
            <div class="tm-field"><label>Conso (L/km)</label><input class="tm-input" id="set-conso" type="number" step="0.01" value="${p.conso_l_par_km??0.3}"></div>
            <div class="tm-field"><label>Vitesse nominale (km/h)</label><input class="tm-input" id="set-vit" type="number" value="${p.vitesse_nominale_kmh??60}"></div>
            <div class="tm-field"><label>Limite légale (t)</label><input class="tm-input" id="set-lim" type="number" value="${p.limite_legale_t??36}"></div>
          </div>
          <button class="tm-btn sm" onclick="TM.saveSettings()">Enregistrer</button>
        </div>
      </div>`;
  },
  async saveSettings() {
    await API.post('/api/settings', {
      prix_gazole_mad_l: document.getElementById('set-gaz').value,
      conso_l_par_km: document.getElementById('set-conso').value,
      vitesse_nominale_kmh: document.getElementById('set-vit').value,
      limite_legale_t: document.getElementById('set-lim').value,
    });
    this.toast('Paramètres enregistrés.');
  },
};

document.addEventListener('DOMContentLoaded', async () => {
  // Hydrate all static SVG icons
  if (window.tmIcon) {
    document.querySelectorAll('[data-icon]').forEach(el => {
      el.innerHTML = window.tmIcon(el.getAttribute('data-icon'));
    });
  }
  document.getElementById('btn-toggle-sidebar').addEventListener('click', () => {
    document.getElementById('tm-sidebar').classList.toggle('collapsed');
  });
  document.querySelectorAll('.tm-nav-item').forEach(btn => {
    btn.addEventListener('click', () => TM.navigate(btn.dataset.view));
  });
  try {
    const res = await fetch('/api/auth/me');
    const json = await res.json();
    if (json.data && json.data.authenticated) {
      TM.applySession(json.data.user);
      const legacyView = window.location.pathname === '/simulator'
        ? 'map'
        : (window.location.pathname === '/notifications' ? 'notifications' : 'dashboard');
      TM.navigate(legacyView);
    }
  } catch (_) {}
});
