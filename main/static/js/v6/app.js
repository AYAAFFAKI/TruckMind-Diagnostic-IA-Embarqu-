/* TruckMind v6 — Authenticated Multi-Company SPA Controller */
const ROLE_VIEWS = {
  manager: ['dashboard','companies','fleet','drivers','employees','missions','logistics','map','scenarios','maintenance','finance','notifications','quality','ai','reports','settings'],
  maintenance: ['dashboard','fleet','map','maintenance','notifications','ai','reports','settings'],
  logistique: ['dashboard','fleet','drivers','missions','logistics','map','notifications','ai','reports','settings'],
  finance: ['dashboard','finance','notifications','reports','ai','settings'],
};

const ROLE_ACCENT = {
  manager: '#F59E0B',
  maintenance: '#34D399',
  logistique: '#60A5FA',
  finance: '#F59E0B',
};

const COMPANY_LABELS = {
  atlas: 'Transport Atlas',
  logimaroc: 'LogiMaroc',
  transnord: 'TransNord',
};

const ROLE_LABELS = {
  maintenance: 'Maintenance',
  logistique: 'Logistique',
  finance: 'Finance',
  manager: 'Manager',
};

const FAMILLE_LABELS = {
  moteur: 'Moteur', freins: 'Freins', pneus: 'Pneus', batterie: 'Batterie',
  surcharge: 'Surcharge', retard_livraison: 'Retard livraison', chaine_froid: 'Chaîne du froid',
  carburant: 'Carburant', rapport: 'Rapport', securite: 'Sécurité', maintenance: 'Maintenance', logistique: 'Logistique',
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
  authenticated: false,
  onboardingIndex: 0,
  currentView: 'dashboard',
  charts: [],
  map: null,
  simMarker: null,
  simTimer: null,
  fleetPage: 1,
  fleetSearch: '',
  fleetStatus: '',
  notifLevel: '',
  notifFamily: '',
  notifPeriod: 'all',
  notifUnreadOnly: false,
  scenarioDomain: 'tous',
  mapDisplayFilter: 'active_critique',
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
  openModal(title, html, wide = false) {
    document.getElementById('tm-modal-title').textContent = title;
    document.getElementById('tm-modal-body').innerHTML = html;
    document.querySelector('#tm-modal .tm-modal').classList.toggle('wide', wide);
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
  activeSimSnaps(rows) { return (rows || []).filter(t => t.journey_status === 'running'); },

  /* ── Local role/company profile + optional authentication ─────── */
  companyLabel(id) {
    return COMPANY_LABELS[id] || id;
  },
  localProfile() {
    const cid = API.getCompany();
    const role = API.getRole();
    return {
      id: 0,
      username: 'mode_demo_local',
      company_id: cid,
      company_name: this.companyLabel(cid),
      role,
      full_name: 'Mode démonstration local',
    };
  },
  applyLocalProfile() {
    this.applySession(this.localProfile(), false);
  },
  showLogin() {
    const screen = document.getElementById('tm-login-screen');
    const errEl = document.getElementById('login-error');
    errEl.style.display = 'none';
    screen.style.display = 'flex';
    setTimeout(() => document.getElementById('login-username')?.focus(), 30);
  },
  closeLogin() {
    document.getElementById('tm-login-screen').style.display = 'none';
    document.getElementById('login-error').style.display = 'none';
    const password = document.getElementById('login-password');
    if (password) password.value = '';
  },
  handleAuthButton() {
    if (this.authenticated) {
      this.logout();
    } else {
      this.showLogin();
    }
  },
  async submitLogin() {
    if (this._loginPending) return;
    const username = document.getElementById('login-username').value.trim();
    const password = document.getElementById('login-password').value;
    const errEl = document.getElementById('login-error');
    const submitBtn = document.getElementById('login-submit');
    errEl.style.display = 'none';
    if (!username || !password) {
      errEl.textContent = 'Nom d’utilisateur et mot de passe requis.';
      errEl.style.display = 'block';
      return;
    }
    this._loginPending = true;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Connexion…';
    }
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error((json.error && json.error.message) || 'Connexion échouée');
      document.getElementById('login-username').value = '';
      document.getElementById('login-password').value = '';
      this.applySession(json.data.user, true);
      this.navigate('dashboard');
    } catch (e) {
      errEl.textContent = e.message;
      errEl.style.display = 'block';
    } finally {
      this._loginPending = false;
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Se connecter';
      }
    }
  },
  async logout() {
    const previousUser = this.user;
    try { await fetch('/api/auth/logout', { method: 'POST' }); } catch (_) {}
    this.activeConvId = null;
    this.activeChatMessages = [];
    if (previousUser) {
      API.setRole(previousUser.role);
      API.setCompany(previousUser.company_id);
    }
    this.applyLocalProfile();
    this.navigate('dashboard');
    this.showLogin();
    this.toast('Session déconnectée — connectez-vous ou continuez en mode démonstration.');
  },
  applySession(user, authenticated = true) {
    this.user = user;
    this.authenticated = authenticated;
    if (!authenticated) {
      API.setCompany(user.company_id);
      API.setRole(user.role);
    }
    document.getElementById('tm-login-screen').style.display = 'none';
    document.getElementById('tm-session-badge').style.display = 'inline-block';
    const authBtn = document.getElementById('btn-logout');
    const authLabel = document.getElementById('auth-label');
    const authIcon = document.getElementById('auth-icon');
    const authText = authenticated ? 'Déconnexion' : 'Connexion';
    authBtn.style.display = 'inline-flex';
    authBtn.title = authenticated ? 'Déconnexion de la session entreprise' : 'Connexion espace entreprise';
    authBtn.setAttribute('aria-label', authBtn.title);
    if (authLabel) authLabel.textContent = authText;
    if (authIcon && window.tmIcon) authIcon.innerHTML = window.tmIcon(authenticated ? 'logout' : 'login', true);
    document.getElementById('hdr-company-name').textContent = user.company_name;
    document.getElementById('hdr-role-name').textContent = user.role;
    document.documentElement.style.setProperty('--accent-primary', ROLE_ACCENT[user.role] || '#F59E0B');
    const roleSelect = document.getElementById('hdr-role-select');
    const companySelect = document.getElementById('hdr-company-select');
    if (roleSelect) {
      roleSelect.value = user.role;
      roleSelect.disabled = authenticated;
      roleSelect.title = authenticated ? 'Rôle verrouillé par la session authentifiée' : 'Choisir votre rôle métier';
    }
    if (companySelect) {
      companySelect.value = user.company_id;
      companySelect.disabled = authenticated;
      companySelect.title = authenticated ? 'Entreprise verrouillée par la session authentifiée' : "Choisir l'entreprise active";
    }
    const allowed = ROLE_VIEWS[user.role] || ['dashboard'];
    document.querySelectorAll('.tm-nav-item').forEach(btn => {
      btn.classList.toggle('hidden-role', !allowed.includes(btn.dataset.view));
    });
  },
  changeRole(role) {
    if (this.authenticated || !ROLE_LABELS[role]) return;
    API.setRole(role);
    this.applyLocalProfile();
    this.navigate('dashboard');
    this.toast(`Rôle actif : ${ROLE_LABELS[role]}`);
  },
  changeCompany(cid) {
    if (this.authenticated || !COMPANY_LABELS[cid]) return;
    API.setCompany(cid);
    this.activeConvId = null;
    this.activeChatMessages = [];
    this.applyLocalProfile();
    this.navigate('dashboard');
    this.toast(`Entreprise active : ${this.companyLabel(cid)}`);
  },

  /* ── Onboarding premier lancement (5 étapes, sans login) ──────── */
  _onboardingSteps() {
    const role = API.getRole();
    const cid = API.getCompany();
    const disabled = this.authenticated ? 'disabled' : '';
    return [
      { icon: 'dashboard', title: 'Bienvenue dans TruckMind', text: 'Votre copilote IA pour la gestion de flotte, la maintenance prédictive, la logistique et la finance.' },
      { icon: 'ai', title: 'Chat IA / RAG', text: 'Posez vos questions techniques : l’assistant interroge les 3 071 codes DTC, les maintenances SQLite et les extraits documentaires ChromaDB.' },
      { icon: 'map', title: 'Simulateur & Carte Maroc', text: 'Visualisez les camions en temps réel, lancez des trajets simulés et injectez des scénarios sur 9 capteurs.' },
      { icon: 'notifications', title: 'Notifications décisionnelles', text: 'Recevez les alertes critiques avec leur niveau, leur contexte, leur justification et les rapports PDF associés.' },
      {
        icon: 'settings', title: 'Choisissez votre rôle et votre entreprise', text: 'Ces choix sont stockés localement dans votre navigateur. Aucun compte n’est nécessaire pour la démonstration.',
        html: `<div class="tm-form-grid" style="margin-top:14px">
          <div class="tm-field"><label>Je suis</label><select class="tm-select" id="ob-role" ${disabled}>
            ${Object.entries(ROLE_LABELS).map(([v,l]) => `<option value="${v}" ${v===role?'selected':''}>${l}</option>`).join('')}
          </select></div>
          <div class="tm-field"><label>Entreprise</label><select class="tm-select" id="ob-company" ${disabled}>
            ${Object.entries(COMPANY_LABELS).map(([v,l]) => `<option value="${v}" ${v===cid?'selected':''}>${l}</option>`).join('')}
          </select></div>
        </div>${this.authenticated ? '<p style="font-size:12px;color:var(--text-1)">Session authentifiée active : le rôle et l’entreprise sont verrouillés par le serveur.</p>' : ''}`
      },
    ];
  },
  openOnboarding(force = false) {
    if (!force && localStorage.getItem('truckmind_onboarding_done') === 'true') return;
    this.onboardingIndex = 0;
    this.renderOnboardingStep();
    document.getElementById('tm-onboarding').classList.add('open');
  },
  renderOnboardingStep() {
    const steps = this._onboardingSteps();
    const step = steps[this.onboardingIndex] || steps[0];
    document.getElementById('onboarding-title').textContent = `${step.title} — étape ${this.onboardingIndex + 1}/5`;
    document.getElementById('onboarding-body').innerHTML = `
      <div class="tm-onboarding-hero">
        <div class="tm-onboarding-icon">${tmIcon(step.icon)}</div>
        <div>
          <div class="tm-onboarding-step-title">${this.esc(step.title)}</div>
          <div class="tm-onboarding-step-text">${this.esc(step.text)}</div>
        </div>
      </div>${step.html || ''}`;
    document.getElementById('onboarding-progress').innerHTML = `<div class="tm-onboarding-dots">${steps.map((_,i) => `<span class="tm-onboarding-dot ${i===this.onboardingIndex?'active':''}"></span>`).join('')}</div>`;
    document.getElementById('onboarding-prev').disabled = this.onboardingIndex === 0;
    document.getElementById('onboarding-next').textContent = this.onboardingIndex === steps.length - 1 ? 'Commencer →' : 'Suivant →';
  },
  prevOnboardingStep() {
    if (this.onboardingIndex > 0) {
      this.onboardingIndex--;
      this.renderOnboardingStep();
    }
  },
  nextOnboardingStep() {
    if (this.onboardingIndex < this._onboardingSteps().length - 1) {
      this.onboardingIndex++;
      this.renderOnboardingStep();
    } else {
      this.finishOnboarding();
    }
  },
  finishOnboarding() {
    if (!this.authenticated) {
      const role = document.getElementById('ob-role')?.value || API.getRole();
      const cid = document.getElementById('ob-company')?.value || API.getCompany();
      API.setRole(role);
      API.setCompany(cid);
      this.applyLocalProfile();
    }
    localStorage.setItem('truckmind_onboarding_done', 'true');
    document.getElementById('tm-onboarding').classList.remove('open');
    this.navigate('dashboard');
    this.toast('TruckMind est prêt.');
  },
  skipOnboarding() {
    localStorage.setItem('truckmind_onboarding_done', 'true');
    document.getElementById('tm-onboarding').classList.remove('open');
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
        { sel: '.tm-truck-grid', text: 'Cliquez sur une carte camion pour ouvrir sa télémétrie, ses alertes et l’estimation de prochaine tournée.' },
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
      if (localStorage.getItem('truckmind_onboarding_done') !== 'true') return;
      // Les guides détaillés restent disponibles depuis Paramètres, sans masquer
      // automatiquement les pages opérationnelles après l'onboarding.
      if (localStorage.getItem('truckmind_auto_page_tours') !== 'true') return;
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
    const safeGet = path => API.get(path).catch(() => ({ data: {} }));
    const [res, finRes, logRes, qualRes, fleetStatsRes, topRiskRes] = await Promise.all([
      API.get('/api/dashboard/overview'),
      safeGet('/api/finance/summary'),
      safeGet('/api/logistics/overview'),
      safeGet('/api/quality/overview'),
      safeGet('/api/fleet/stats'),
      safeGet('/api/fleet/top-risk?limit=10'),
    ]);
    const k = res.data.kpis, ch = res.data.charts;
    const role = this.user.role || 'maintenance';
    const fin = finRes.data || {};
    const ff = fin.fleet || {};
    const refFin = fin.reference_incidents || {};
    const logRef = ((logRes.data || {}).reference_logistique) || {};
    const qual = qualRes.data || {};
    const qualRef = (qual.reference && qual.reference.resume) || {};
    const pct = v => v === null || v === undefined ? 'N/D' : `${v}%`;
    const num = (v, suffix = '') => v === null || v === undefined ? 'N/D' : `${v}${suffix}`;
    const card = (label, value, cls = '') => `<div class="tm-card"><div class="tm-kpi-label">${label}</div><div class="tm-kpi-val ${cls}">${value}</div></div>`;
    const cardsByRole = {
      manager: [
        card('Véhicules totaux', k.vehicules_total),
        card('Disponibilité flotte', `${k.taux_disponibilite_pct}%`, 'ok'),
        card('Livraisons à l’heure [proxy]', pct(logRef.pct_livraisons_a_heure_proxy), 'info'),
        card('Coût incidents / run', this.mad(refFin.moyen_par_run_mad), 'warn'),
        card('Qualité globale textes', num(qual.dimensions && qual.dimensions.globale), 'ok'),
        card('Alertes critiques', k.alertes_critiques, 'danger'),
        card('Rentabilité nette', this.mad(k.rentabilite_nette_mad), k.rentabilite_nette_mad >= 0 ? 'ok' : 'danger'),
      ],
      maintenance: [
        card('Alertes critiques actives', k.alertes_critiques, 'danger'),
        card('Score prédictif moyen', num(k.score_predictif_moyen), 'warn'),
        card('Véhicules en maintenance', k.vehicules_en_maintenance, 'danger'),
        card('Notifications non lues', k.notifications_non_lues, 'warn'),
        card('Qualité globale textes', num(qual.dimensions && qual.dimensions.globale), 'ok'),
        card('Adéquation au contexte', num(qualRef.qualite_adequation_moy), 'info'),
        card('Replis gabarit', qual.nb_replis_gabarit ?? '—', 'warn'),
        card('Textes avec défaut', qual.nb_textes_defauts ?? '—', (qual.nb_textes_defauts || 0) ? 'danger' : 'ok'),
      ],
      logistique: [
        card('Missions actives', k.missions_actives, 'info'),
        card('Missions en retard', k.missions_en_retard, 'danger'),
        card('Livraisons à l’heure [proxy]', pct(logRef.pct_livraisons_a_heure_proxy), 'ok'),
        card('Retard moyen', num(logRef.retard_moyen_min, ' min'), 'warn'),
        card('ETA moyen actif', num(logRef.eta_moyen_actif_h, ' h'), 'info'),
        card('Attente moyenne / run', num(logRef.temps_attente_moyen_min, ' min'), 'warn'),
        card('Délai 1ère action', num(logRef.delai_premiere_action_moy_min, ' min'), 'ok'),
      ],
      finance: [
        card('Coût total estimé', this.mad(ff.cout_total_mad ?? k.depenses_totales_mad), 'warn'),
        card('Revenus estimés', this.mad(ff.revenus_estimes_mad ?? k.revenus_estimes_mad), 'ok'),
        card('Rentabilité nette', this.mad(ff.rentabilite_nette_mad ?? k.rentabilite_nette_mad), (ff.rentabilite_nette_mad ?? k.rentabilite_nette_mad) >= 0 ? 'ok' : 'danger'),
        card('Coût incidents / run', this.mad(refFin.moyen_par_run_mad), 'warn'),
        card('Amendes (réf.)', this.mad((fin.reference_indicateurs || {}).amendes_mad), 'danger'),
        card('Pénalités (réf.)', this.mad((fin.reference_indicateurs || {}).penalites_mad), 'warn'),
        card('Réparations (réf.)', this.mad((fin.reference_indicateurs || {}).reparations_mad), 'info'),
        card('Temps d’arrêt', num(ff.temps_arret_h, ' h'), 'info'),
        card('Valeur flotte', this.mad(ff.valeur_flotte_actuelle_mad), 'info'),
      ],
    };
    const qd = ch.qualite_dimensions || {};
    const chartDefsByRole = {
      manager: [
        { id: 'ch-veh', title: 'Flotte — statuts', type: 'doughnut', labels: ['Disponibles','En mission','En maintenance','Immobilisés'], data: [ch.vehicules_par_statut.disponibles, ch.vehicules_par_statut.en_mission, ch.vehicules_par_statut.en_maintenance, ch.vehicules_par_statut.immobilises], colors: ['#34D399','#60A5FA','#F87171','#FBBF24'] },
        { id: 'ch-maint', title: 'Maintenance — types', type: 'bar', labels: ['Préventive','Corrective'], data: [ch.maintenance_par_type.preventive, ch.maintenance_par_type.corrective], colors: ['#34D399','#F59E0B'] },
        { id: 'ch-fin', title: 'Finance — MAD', type: 'bar', labels: ['Entretien','Carburant','Revenus estimés'], data: [ch.finance_repartition.entretien_mad, ch.finance_repartition.carburant_mad, ch.finance_repartition.revenus_mad], colors: ['#F87171','#F59E0B','#34D399'] },
        { id: 'ch-qual', title: 'Qualité — 5 dimensions', type: 'radar', labels: ['Urgence','Clarté','Pertinence','Fiabilité','Globale'], data: [qd.urgence||0, qd.clarte||0, qd.pertinence||0, qd.fiabilite||0, qd.globale||0], colors: ['rgba(96,165,250,0.25)'] },
      ],
      maintenance: [
        { id: 'ch-maint', title: 'Maintenance préventive vs corrective', type: 'bar', labels: ['Préventive','Corrective'], data: [ch.maintenance_par_type.preventive, ch.maintenance_par_type.corrective], colors: ['#34D399','#F59E0B'] },
        { id: 'ch-qual', title: 'Qualité des textes d’alerte', type: 'radar', labels: ['Urgence','Clarté','Pertinence','Fiabilité','Globale'], data: [qd.urgence||0, qd.clarte||0, qd.pertinence||0, qd.fiabilite||0, qd.globale||0], colors: ['rgba(52,211,153,0.25)'] },
      ],
      logistique: [
        { id: 'ch-missions', title: 'Missions — statuts', type: 'doughnut', labels: ['Actives','Terminées','En retard'], data: [k.missions_actives, k.missions_terminees, k.missions_en_retard], colors: ['#60A5FA','#34D399','#F87171'] },
        { id: 'ch-alerts', title: 'Alertes de référence — traitement', type: 'bar', labels: ['Traitées','Non répondues','Actives'], data: [logRef.alertes_traitees||0, logRef.alertes_non_repondues||0, logRef.alertes_actives||0], colors: ['#34D399','#FBBF24','#F87171'] },
      ],
      finance: [
        { id: 'ch-fin', title: 'Finance (MAD) — Entretien / Carburant / Revenus', type: 'bar', labels: ['Entretien','Carburant','Revenus estimés'], data: [ch.finance_repartition.entretien_mad, ch.finance_repartition.carburant_mad, ch.finance_repartition.revenus_mad], colors: ['#F87171','#F59E0B','#34D399'] },
      ],
    };
    const cards = cardsByRole[role] || cardsByRole.maintenance;
    const defs = chartDefsByRole[role] || chartDefsByRole.maintenance;
    const finRows = (fin.nominal_vs_reel || []).slice(0, 8).map(r => `<tr><td>${this.esc(r.poste)}</td><td>${this.mad(r.nominal_mad)}</td><td>${this.mad(r.reel_mad)}</td><td>${this.mad(r.ecart_mad)}</td><td><span class="tm-badge origin">${this.esc(r.data_origin)}</span></td></tr>`).join('');
    const financeTable = role === 'finance' && finRows ? `<div class="tm-card tm-table-wrap" style="margin-top:14px"><div class="tm-card-title">Nominal vs Réel — coûts par famille</div><table class="tm-table"><thead><tr><th>Poste</th><th>Nominal</th><th>Réel</th><th>Écart</th><th>Origine</th></tr></thead><tbody>${finRows}</tbody></table></div>` : '';
    const logNote = role === 'logistique' ? `<div class="tm-card" style="margin-top:14px;color:var(--text-1);font-size:12px;line-height:1.6"><b>Note de mesure :</b> ${this.esc(logRef.note || '')}</div>` : '';
    const fleetGlobal = (fleetStatsRes.data && fleetStatsRes.data.global) || {};
    const riskRows = ((topRiskRes.data && topRiskRes.data.vehicles) || []).map(r => {
      const score = Number(r.score_max || 0);
      const cls = score > 0.8 ? 'crit' : (score > 0.5 ? 'warn' : 'ok');
      return `<tr><td><b>${this.esc(r.vehicule_id)}</b></td><td><span class="tm-badge ${cls}">${score.toFixed(2)}</span></td><td>${this.esc(r.niveau_risque || '—')}</td><td>${r.nb_interventions ?? '—'}</td><td>${r.nb_anomalies ?? 0}</td><td>${this.esc(String(r.derniere_intervention || '—'))}</td></tr>`;
    }).join('');
    const memorySection = (role === 'manager' || role === 'maintenance') ? `
      <div class="tm-card" style="margin-top:14px"><div class="tm-card-title">Mémoire décisionnelle de référence <span class="tm-badge origin">20 runs figés</span></div>
        <div class="tm-kpi-grid" style="margin-bottom:0">
          <div><div class="tm-kpi-label">Emails envoyés</div><div class="tm-kpi-val info" style="font-size:18px">${qualRef.nb_emails ?? '—'}</div></div>
          <div><div class="tm-kpi-label">Appels effectués</div><div class="tm-kpi-val info" style="font-size:18px">${qualRef.nb_appels ?? '—'}</div></div>
          <div><div class="tm-kpi-label">WAIT (attente anti-spam)</div><div class="tm-kpi-val warn" style="font-size:18px">${qualRef.action_WAIT ?? '—'}</div></div>
          <div><div class="tm-kpi-label">NO_ACTION</div><div class="tm-kpi-val" style="font-size:18px">${qualRef.action_NO_ACTION ?? '—'}</div></div>
          <div><div class="tm-kpi-label">Réponses reçues</div><div class="tm-kpi-val ok" style="font-size:18px">${qualRef.nb_reponses ?? '—'}</div></div>
        </div>
      </div>` : '';
    const fleetSection = (role === 'manager' || role === 'maintenance') ? `
      <div class="tm-card" style="margin-top:14px"><div class="tm-card-title">Flotte — maintenance prédictive SQLite</div>
        <div class="tm-kpi-grid" style="margin-bottom:12px">
          <div><div class="tm-kpi-label">Enregistrements maintenance</div><div class="tm-kpi-val" style="font-size:18px">${fleetGlobal.total ?? '—'}</div></div>
          <div><div class="tm-kpi-label">Critique / élevé / modéré / faible</div><div style="font-size:13px;color:var(--text-1);margin-top:8px"><span class="tm-badge crit">Critique ${fleetGlobal.nb_critique ?? 0}</span> <span class="tm-badge warn">Élevé ${fleetGlobal.nb_eleve ?? 0}</span> <span class="tm-badge info">Modéré ${fleetGlobal.nb_modere ?? 0}</span> <span class="tm-badge ok">Faible ${fleetGlobal.nb_faible ?? 0}</span></div></div>
          <div><div class="tm-kpi-label">Anomalies détectées</div><div class="tm-kpi-val warn" style="font-size:18px">${fleetGlobal.nb_anomalies ?? '—'}</div></div>
          <div><div class="tm-kpi-label">Entretiens nécessaires</div><div class="tm-kpi-val danger" style="font-size:18px">${fleetGlobal.nb_entretien ?? '—'}</div></div>
        </div>
        <div class="tm-table-wrap"><table class="tm-table"><thead><tr><th>Véhicule</th><th>Score max</th><th>Niveau</th><th>Interventions</th><th>Anomalies</th><th>Dernière intervention</th></tr></thead><tbody>${riskRows || '<tr><td colspan="6" class="tm-empty">Aucun véhicule à risque.</td></tr>'}</tbody></table></div>
      </div>` : '';
    el.innerHTML = `
      <div class="tm-page-head">
        <div>
          <h1 class="tm-page-title">Tableau de bord — ${this.esc(this.user.company_name)}</h1>
          <div class="tm-page-sub">Vue <b>${this.esc(ROLE_LABELS[role] || role)}</b> · données isolées par entreprise</div>
        </div>
      </div>
      <div class="tm-kpi-grid">${cards.join('')}</div>
      <div class="tm-grid-2">${defs.map(d => `<div class="tm-card"><div class="tm-card-title">${d.title}</div><div class="tm-chart-box"><canvas id="${d.id}"></canvas></div></div>`).join('')}</div>
      ${financeTable}${logNote}${memorySection}${fleetSection}`;
    if (window.Chart) {
      Chart.defaults.color = '#9DB2C6'; Chart.defaults.borderColor = '#24364A';
      defs.forEach(d => {
        const canvas = document.getElementById(d.id);
        if (!canvas) return;
        const dataset = { label: d.title, data: d.data, backgroundColor: d.colors, borderColor: d.type === 'radar' ? '#60A5FA' : d.colors, borderWidth: 1 };
        const options = { maintainAspectRatio: false, plugins: { legend: { display: d.type === 'doughnut' } } };
        if (d.type === 'radar') options.scales = { r: { beginAtZero: true } };
        this.charts.push(new Chart(canvas, { type: d.type, data: { labels: d.labels, datasets: [dataset] }, options }));
      });
    }
  },

  /* ── 2. Company info ──────────────────────────────────────────── */
  async render_companies(el) {
    const res = await API.get('/api/companies');
    const c = res.data.find(x => x.id === this.user.company_id) || res.data[0];
    el.innerHTML = `
      <div class="tm-page-head"><div><h1 class="tm-page-title">${this.esc(c.name)}</h1><div class="tm-page-sub">Entreprise actuellement sélectionnée — les données sont filtrées côté serveur</div></div></div>
      <div class="tm-kpi-grid">
        <div class="tm-card"><div class="tm-kpi-label">Siège</div><div class="tm-kpi-val info" style="font-size:18px">${this.esc(c.ville_siege||'—')}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Véhicules</div><div class="tm-kpi-val">${c.nb_vehicules}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Chauffeurs</div><div class="tm-kpi-val">${c.nb_chauffeurs}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Employés</div><div class="tm-kpi-val">${c.nb_employes}</div></div>
      </div>`;
  },

  vehicleCard(v) {
    const live = v.live;
    const score = Number(v.score_max || 0);
    const health = score > 0.8 ? 'crit' : (score > 0.5 ? 'warn' : 'ok');
    const liveAlerts = (live && live.alerts) || [];
    const alertCount = liveAlerts.length || Number(v.nb_anomalies || 0);
    const moving = live && live.journey_status === 'running';
    const stateLabel = moving ? 'En mouvement' : (v.statut_operationnel === 'en_mission' ? 'En mission' : (v.statut_operationnel === 'disponible' ? "À l'arrêt" : v.statut_operationnel));
    const route = live && live.journey_status !== 'idle' ? `${live.origine} → ${live.destination}` : 'Aucune route active';
    const etaMin = live && live.remaining_eta_h ? Math.max(0, Math.round(Number(live.remaining_eta_h) * 60)) : null;
    const speed = live && moving ? `${Number(live.speed_kmh || 0).toFixed(0)} km/h` : '—';
    const alertCls = liveAlerts.some(a => a.niveau === 'CRITIQUE') ? 'crit blink' : (alertCount ? 'warn' : 'ok');
    return `<article class="tm-truck-card health-${health} ${moving ? 'live' : ''}" onclick="TM.openVehicleDetail('${this.esc(v.vehicule_id)}')">
      <div class="tm-truck-top">
        <div><div class="tm-truck-id">${this.esc(v.vehicule_id)}</div><div class="tm-truck-sub">${this.esc(v.marque)} ${this.esc(v.modele)} · ${this.esc(v.immatriculation || '—')}</div></div>
        <span class="tm-badge ${alertCls}">${alertCount ? `${alertCount} alerte${alertCount > 1 ? 's' : ''}` : 'OK'}</span>
      </div>
      <div class="tm-truck-route">${moving ? '<span class="tm-badge info">LIVE</span> ' : ''}${this.esc(route)}</div>
      <div class="tm-truck-metrics">
        <span>État : <b>${this.esc(stateLabel)}</b></span>
        <span>Vitesse : <b>${speed}</b></span>
        <span>ETA : <b>${etaMin !== null ? `${etaMin} min` : '—'}</b></span>
        <span>Score : <b class="tm-badge ${health === 'crit' ? 'crit' : health === 'warn' ? 'warn' : 'ok'}">${score.toFixed(2)}</b></span>
      </div>
      <div class="tm-truck-actions">
        <span style="font-size:11px;color:var(--text-3)">${Number(v.kilometrage_km || 0).toLocaleString('fr-FR')} km</span>
        <button class="tm-btn danger sm" onclick="event.stopPropagation();TM.deleteVehicle('${this.esc(v.vehicule_id)}')">Suppr.</button>
      </div>
    </article>`;
  },

  /* ── 3. Fleet ─────────────────────────────────────────────────── */
  async render_fleet(el) {
    const qs = `?page=${this.fleetPage}&per_page=18&q=${encodeURIComponent(this.fleetSearch)}&statut=${encodeURIComponent(this.fleetStatus)}`;
    const res = await API.get(`/api/vehicles${qs}`);
    let liveSnaps = [];
    try {
      liveSnaps = this.activeSimSnaps((await API.get('/api/simulator/fleet?limit=100')).data || []);
    } catch (_) {}
    const liveById = Object.fromEntries(liveSnaps.map(snap => [snap.truck_id, snap]));
    res.data.forEach(v => { v.live = liveById[v.vehicule_id] || null; });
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
      <div class="tm-truck-grid">
        ${res.data.map(v => this.vehicleCard(v)).join('') || '<div class="tm-empty">Aucun véhicule.</div>'}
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
  _fmtSensor(value, digits = 1) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
    return Number(value).toFixed(digits).replace(/\.0$/, '');
  },
  _brakeFallback(value) {
    if (typeof value === 'number') return value;
    return { bon: 25, moyen: 60, mauvais: 85 }[String(value || '').toLowerCase()] ?? null;
  },
  vehicleTelemetryHtml(v, latest, live) {
    const pick = (key, fallback = null) => live && live[key] !== undefined && live[key] !== null ? live[key] : fallback;
    const source = live ? 'Télémétrie simulée live' : 'Dernier relevé SQLite';
    const rawPressure = pick('pression_pneus', latest.pression_pneus);
    const pressureNum = rawPressure === null || rawPressure === undefined ? 999 : Number(rawPressure);
    const rawBattery = pick('etat_batterie', latest.etat_batterie);
    const batteryNum = rawBattery === null || rawBattery === undefined ? 100 : Number(rawBattery);
    const sensors = [
      { label: 'Vitesse', value: live ? live.speed_kmh : null, unit: 'km/h', state: 'ok' },
      { label: live ? 'Charge trajet' : 'Capacité', value: pick('load_tonnes', v.capacite_charge_t), unit: 't', state: Number(pick('load_tonnes', v.capacite_charge_t) || 0) > 36 ? 'crit' : 'ok' },
      { label: live ? 'Distance trajet' : 'Kilométrage', value: pick('distance_covered_km', v.kilometrage_km), unit: 'km', state: 'ok' },
      { label: 'Température moteur', value: pick('temperature_moteur', latest.temperature_moteur), unit: '°C', state: Number(pick('temperature_moteur', latest.temperature_moteur) || 0) > 105 ? 'crit' : (Number(pick('temperature_moteur', latest.temperature_moteur) || 0) > 95 ? 'warn' : 'ok') },
      { label: 'Pression pneus', value: rawPressure, unit: 'psi', state: pressureNum < 90 ? 'crit' : (pressureNum < 100 ? 'warn' : 'ok') },
      { label: 'Usure freins', value: pick('freins_usure_percent', this._brakeFallback(latest.etat_freins)), unit: '%', state: Number(pick('freins_usure_percent', this._brakeFallback(latest.etat_freins)) || 0) > 80 ? 'crit' : (Number(pick('freins_usure_percent', this._brakeFallback(latest.etat_freins)) || 0) > 60 ? 'warn' : 'ok') },
      { label: 'Batterie', value: rawBattery, unit: '%', state: batteryNum < 20 ? 'crit' : (batteryNum < 40 ? 'warn' : 'ok') },
      { label: 'Vibrations', value: pick('niveaux_vibration', latest.niveaux_vibration), unit: 'g', state: Number(pick('niveaux_vibration', latest.niveaux_vibration) || 0) > 6 ? 'crit' : (Number(pick('niveaux_vibration', latest.niveaux_vibration) || 0) > 4 ? 'warn' : 'ok') },
      { label: 'Consommation', value: pick('consommation_carburant', latest.consommation_carburant), unit: 'L/100km', state: Number(pick('consommation_carburant', latest.consommation_carburant) || 0) > 38 ? 'crit' : (Number(pick('consommation_carburant', latest.consommation_carburant) || 0) > 33 ? 'warn' : 'ok') },
    ];
    return `<div style="margin-bottom:10px"><span class="tm-badge ${live ? 'info' : 'origin'}">${source}</span>${live ? ' <span class="tm-badge origin">data_origin=simulated</span>' : ''}</div>
      <div class="tm-sensor-grid">${sensors.map(s => `<div class="tm-sensor ${s.state === 'crit' ? 'bad' : s.state === 'warn' ? 'warn' : ''}"><div class="tm-sensor-label">${s.label}</div><div class="tm-sensor-value">${this._fmtSensor(s.value)} <small>${s.unit}</small></div></div>`).join('')}</div>`;
  },
  _vehicleAlertLevel(raw) {
    const x = String(raw || 'INFO').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase();
    if (x.includes('CRIT') || x.includes('ARR')) return 'CRITIQUE';
    if (x.includes('WARN') || x.includes('SURV')) return 'WARNING';
    if (x.includes('NORMAL') || x === 'OK') return 'OK';
    return 'INFO';
  },
  vehicleAlertsHtml(dbAlerts, liveAlerts) {
    const liveRows = (liveAlerts || []).map(a => ({ date: 'Live', alerte: a.message || a.rule_id, niveau: this._vehicleAlertLevel(a.niveau), valeur: a.rule_id || '', origine: 'simulated' }));
    const histRows = (dbAlerts || []).map(a => ({ date: a.date || '—', alerte: `${a.parametre || 'seuil'} (${a.lampe || '—'})`, niveau: this._vehicleAlertLevel(a.niveau_alerte), valeur: `${a.valeur_mesuree ?? '—'} / +${a.depassement ?? '—'}`, origine: 'sqlite' }));
    const rows = liveRows.concat(histRows);
    if (!rows.length) return '<div class="tm-empty">Aucune alerte enregistrée pour ce véhicule.</div>';
    return `<div style="display:flex;justify-content:flex-end;margin-bottom:8px"><select class="tm-select" id="vehicle-alert-filter" onchange="TM.filterVehicleAlerts(this.value)">
      <option value="">Tous niveaux</option><option value="CRITIQUE">CRITIQUE</option><option value="WARNING">WARNING</option><option value="INFO">INFO</option><option value="OK">OK</option>
    </select></div><div class="tm-table-wrap"><table class="tm-table"><thead><tr><th>Date</th><th>Alerte</th><th>Niveau</th><th>Valeur / dépassement</th><th>Origine</th></tr></thead><tbody>
      ${rows.map(r => `<tr data-level="${r.niveau}"><td>${this.esc(String(r.date).slice(0, 19))}</td><td>${this.esc(r.alerte)}</td><td>${this.statusBadge(r.niveau)}</td><td>${this.esc(String(r.valeur))}</td><td><span class="tm-badge origin">${r.origine}</span></td></tr>`).join('')}
    </tbody></table></div>`;
  },
  filterVehicleAlerts(level) {
    document.querySelectorAll('#vehicle-tab-alerts tr[data-level]').forEach(row => {
      row.style.display = !level || row.dataset.level === level ? '' : 'none';
    });
  },
  async openVehicleDetail(vid) {
    const res = await API.get(`/api/vehicles/${vid}`);
    let live = null;
    try {
      const snaps = this.activeSimSnaps((await API.get('/api/simulator/fleet')).data || []);
      live = snaps.find(s => s.truck_id === vid) || null;
    } catch (_) {}
    let reports = [];
    try {
      reports = (await API.get(`/api/reports?type=trajet_pdf&q=${encodeURIComponent(vid)}`)).data || [];
    } catch (_) {}
    const v = res.data.vehicle, c = res.data.costs || {};
    const maint = res.data.maintenance || [];
    const latest = maint[0] || {};
    const score = Math.max(0, ...maint.map(m => Number(m.score_predictif || 0)));
    const scoreCls = score > 0.8 ? 'crit' : (score > 0.5 ? 'warn' : 'ok');
    const cities = ['Tanger', 'Casablanca', 'Rabat', 'Tétouan', 'Fès', 'Marrakech', 'Agadir', 'Meknès', 'Oujda', 'Kénitra'];
    const canStartTour = v.statut_operationnel === 'disponible' && (!live || live.journey_status !== 'running');
    const reportHtml = reports.length
      ? `<a class="tm-btn secondary sm" target="_blank" href="/api/reports/download/${encodeURIComponent(reports[0].filename)}">Voir le rapport PDF</a>`
      : '<span class="tm-badge origin">Aucun rapport disponible</span>';
    this.openModal(`Fiche véhicule ${vid}`, `
      <div style="display:flex;justify-content:space-between;gap:12px;align-items:flex-start;margin-bottom:12px;flex-wrap:wrap">
        <div>
          <div style="font-size:22px;font-weight:800;color:var(--text-2)">${this.esc(v.vehicule_id)} <span style="font-size:12px;color:var(--text-1)">${this.esc(v.marque)} ${this.esc(v.modele)}</span></div>
          <div style="margin-top:5px">${this.statusBadge(v.statut_operationnel)} · <b>${this.esc(v.immatriculation || '—')}</b></div>
        </div>
        <div style="min-width:190px">
          <div class="tm-kpi-label">Score santé prédictif</div>
          <div style="display:flex;align-items:center;gap:8px"><div class="tm-progress" style="flex:1"><div class="fill ${scoreCls === 'crit' ? 'crit' : ''}" style="width:${Math.round(score * 100)}%"></div></div><span class="tm-badge ${scoreCls}">${score.toFixed(2)}</span></div>
        </div>
      </div>
      <div style="display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap">${reportHtml}<span class="tm-badge origin">${live ? 'Camion live détecté' : 'Pas de flux live actif'}</span></div>
      <div class="tm-tabs">
        <button class="tm-tab active" data-vtab="telemetry" onclick="TM.switchVehicleTab('telemetry')">Télémétrie</button>
        <button class="tm-tab" data-vtab="alerts" onclick="TM.switchVehicleTab('alerts')">Alertes</button>
        <button class="tm-tab" data-vtab="tour" onclick="TM.switchVehicleTab('tour')">Destination / tournée</button>
      </div>
      <div id="vehicle-tab-telemetry">${this.vehicleTelemetryHtml(v, latest, live)}</div>
      <div id="vehicle-tab-alerts" style="display:none">${this.vehicleAlertsHtml(res.data.alerts || [], live ? live.alerts : [])}</div>
      <div id="vehicle-tab-tour" style="display:none">
        <div class="tm-card-title">Choisir la prochaine destination (estimation)</div>
        <div class="tm-form-grid">
          <div class="tm-field"><label>Origine</label><select class="tm-select" id="est-origin">${cities.map(d => `<option ${d === 'Tanger' ? 'selected' : ''}>${d}</option>`).join('')}</select></div>
          <div class="tm-field"><label>Destination</label><select class="tm-select" id="est-dest">${cities.filter(d => d !== 'Tanger').map(d => `<option>${d}</option>`).join('')}</select></div>
          <div class="tm-field"><label>Type de cargaison</label><select class="tm-select" id="est-type"><option value="generale">Générale</option><option value="refrigeree">Réfrigérée</option></select></div>
          <div class="tm-field"><label>Poids chargé : <b id="est-charge-val">20 t</b></label><input id="est-charge" type="range" min="0" max="40" step="1" value="20" oninput="document.getElementById('est-charge-val').textContent=this.value+' t'"></div>
          <div class="tm-field"><label>Client stratégique</label><label style="display:flex;align-items:center;gap:8px;margin-top:8px"><input id="est-client" type="checkbox"> Oui</label></div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
          <button class="tm-btn sm" onclick="TM.runTourEstimate('${this.esc(vid)}')">Estimer la tournée</button>
          <button class="tm-btn secondary sm" id="btn-start-tour" data-can-start="${canStartTour ? '1' : '0'}" disabled onclick="TM.startVehicleTour('${this.esc(vid)}')">Démarrer cette tournée</button>
        </div>
        ${canStartTour ? '' : '<div class="tm-alert-banner warn">Le démarrage est réservé à un camion disponible et non déjà en mouvement.</div>'}
        <div id="est-result" style="margin-top:12px"></div>
      </div>
      <div class="tm-kpi-grid" style="margin-top:14px;margin-bottom:0">
        <div class="tm-card"><div class="tm-kpi-label">Entretien</div><div class="tm-kpi-val warn" style="font-size:15px">${this.mad(c.entretien_mad)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Carburant</div><div class="tm-kpi-val warn" style="font-size:15px">${this.mad(c.carburant_mad)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Rentabilité</div><div class="tm-kpi-val ok" style="font-size:15px">${this.mad(c.rentabilite_mad)}</div></div>
      </div>`, true);
  },
  switchVehicleTab(tab) {
    ['telemetry', 'alerts', 'tour'].forEach(name => {
      const panel = document.getElementById(`vehicle-tab-${name}`);
      if (panel) panel.style.display = name === tab ? 'block' : 'none';
    });
    document.querySelectorAll('[data-vtab]').forEach(btn => btn.classList.toggle('active', btn.dataset.vtab === tab));
  },
  _tourPayload(vid) {
    return {
      vehicule_id: vid,
      origine: document.getElementById('est-origin').value,
      destination: document.getElementById('est-dest').value,
      type_cargaison: document.getElementById('est-type').value,
      charge_t: Number(document.getElementById('est-charge').value || 0),
      client_strategique: document.getElementById('est-client').checked,
    };
  },
  async runTourEstimate(vid) {
    try {
      const payload = this._tourPayload(vid);
      const res = await API.post('/api/simulator/estimate', payload);
      const e = res.data;
      this.lastTourEstimate = { vid, payload, estimation: e };
      const alertes = (e.alertes_probables || []).map(a => `<li>${this.esc(a)}</li>`).join('') || '<li>Aucune alerte probable détectée</li>';
      document.getElementById('est-result').innerHTML = `<div class="tm-card" style="background:var(--bg-1)">
        <div class="tm-card-title">Estimation [ESTIMATION] — ${this.esc(e.origine)} → ${this.esc(e.destination)}</div>
        <div class="tm-table-wrap"><table class="tm-table"><tbody>
          <tr><td>Distance estimée</td><td><b>${e.distance_km} km</b></td></tr>
          <tr><td>Durée estimée</td><td><b>${this.esc(e.duree_formatee)}</b></td></tr>
          <tr><td>Coût carburant</td><td><b>${this.mad(e.cout_carburant_mad)}</b></td></tr>
          <tr><td>Coût risques</td><td><b>${this.mad(e.cout_risques_mad)}</b></td></tr>
          <tr><td>Risque estimé</td><td><b>${this.esc(e.risque_estime)}</b></td></tr>
        </tbody></table></div>
        <div style="margin-top:8px"><b>Alertes probables</b><ul style="margin:6px 0 0 18px;color:var(--text-1)">${alertes}</ul></div>
        <div style="font-size:11px;color:var(--text-3);margin-top:8px">${this.esc(e.disclaimer || 'Estimation de démonstration.')}</div>
      </div>`;
      const startBtn = document.getElementById('btn-start-tour');
      startBtn.disabled = startBtn.dataset.canStart !== '1';
    } catch (err) { this.toast(err.message); }
  },
  async startVehicleTour(vid) {
    try {
      if (!this.lastTourEstimate || this.lastTourEstimate.vid !== vid) {
        await this.runTourEstimate(vid);
      }
      const payload = (this.lastTourEstimate && this.lastTourEstimate.payload) || this._tourPayload(vid);
      await API.post('/api/simulator/start', {
        truck_id: vid,
        origine: payload.origine,
        destination: payload.destination,
        load_tonnes: payload.charge_t,
        type_cargaison: payload.type_cargaison,
        client_strategique: payload.client_strategique,
        scenario_id: 'S01',
      });
      this.closeModal();
      this.toast(`Tournée simulée démarrée pour ${vid}.`);
      this.navigate('map');
    } catch (err) { this.toast(err.message); }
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
    const r = res.data.reference_logistique || {};
    const pc = v => v === null || v === undefined ? 'N/D' : `${v}%`;
    const nn = (v, suffix = '') => v === null || v === undefined ? 'N/D' : `${v}${suffix}`;
    el.innerHTML = `<div class="tm-page-head"><div><h1 class="tm-page-title">Logistique</h1><div class="tm-page-sub">Données SQLite actives + indicateurs de référence v5.1.1 clairement marqués</div></div></div>
      <div class="tm-kpi-grid">
        <div class="tm-card"><div class="tm-kpi-label">Livraisons à l'heure [proxy]</div><div class="tm-kpi-val ok">${pc(r.pct_livraisons_a_heure_proxy)}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Retard moyen</div><div class="tm-kpi-val warn">${nn(r.retard_moyen_min,' min')}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Attente moyenne / run</div><div class="tm-kpi-val warn">${nn(r.temps_attente_moyen_min,' min')}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">ETA moyen actif</div><div class="tm-kpi-val info">${nn(r.eta_moyen_actif_h,' h')}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Missions en cours</div><div class="tm-kpi-val info">${m.en_cours||0}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Trajets historiques</div><div class="tm-kpi-val">${t.nb_trajets}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Distance moyenne</div><div class="tm-kpi-val info">${t.distance_moy_km||0} km</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Délai moyen historique</div><div class="tm-kpi-val warn">${t.delai_moy_h||0} h</div></div>
      </div>
      <div class="tm-grid-2" style="margin-top:14px">
        <div class="tm-card"><div class="tm-card-title">Alertes de référence</div><div style="line-height:1.9;color:var(--text-1)">
          Total : <b>${r.alertes_total ?? '—'}</b><br>Traitées : <b>${r.alertes_traitees ?? '—'}</b><br>Non répondues : <b>${r.alertes_non_repondues ?? '—'}</b><br>Actives : <b>${r.alertes_actives ?? '—'}</b><br>Délai moyen avant première action : <b>${nn(r.delai_premiere_action_moy_min,' min')}</b>
        </div></div>
        <div class="tm-card"><div class="tm-card-title">Note de mesure</div><p style="color:var(--text-1);line-height:1.65;font-size:13px">${this.esc(r.note || '')}</p><span class="tm-badge origin">${this.esc(r.data_origin || 'unavailable')}</span></div>
      </div>`;
  },

  /* ── 8. Multi-Truck Interactive Morocco Map (10+ trucks) ──────── */
  async render_map(el) {
    const [scRes, fleetRes, vehRes, riskRes, activeRes] = await Promise.all([
      API.get('/api/simulator/scenarios'),
      API.get('/api/simulator/fleet'),
      API.get('/api/vehicles?per_page=100'),
      API.get('/api/vehicles?per_page=100&sort=score_max&order=desc'),
      API.get('/api/vehicles?per_page=100&statut=en_mission'),
    ]);
    this._mapScenarios = scRes.data || [];
    const fleet = this.activeSimSnaps(fleetRes.data);
    const vehs = vehRes.data || [];
    const mapVehById = new Map();
    (activeRes.data || []).concat(riskRes.data || []).forEach(v => mapVehById.set(v.vehicule_id, v));
    const mapVehs = Array.from(mapVehById.values());
    const cities = ['Tanger','Tétouan','Kénitra','Rabat','Casablanca','Fès','Meknès','Marrakech','Agadir','Oujda'];
    el.innerHTML = `<div class="tm-page-head"><div><h1 class="tm-page-title">Carte Maroc & Simulateur multi-camions</h1>
      <div class="tm-page-sub"><span class="tm-badge warn">POSITIONS SIMULÉES</span> Lancez autant de camions que souhaité (10+) · Survolez un marqueur pour ses infos</div></div></div>
      <div class="tm-card tm-map-controls" style="margin-bottom:12px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <select class="tm-select" id="sim-truck" title="Véhicule">${vehs.map(v=>`<option value="${this.esc(v.vehicule_id)}">${this.esc(v.vehicule_id)} (${this.esc(v.immatriculation||'')})</option>`).join('')}</select>
        <select class="tm-select" id="sim-orig" title="Origine">${cities.map(c=>`<option value="${c}">${c}</option>`).join('')}</select>
        <span style="color:var(--text-1)">→</span>
        <select class="tm-select" id="sim-dest" title="Destination">${cities.map((c,i)=>`<option value="${c}" ${i===4?'selected':''}>${c}</option>`).join('')}</select>
        <button class="tm-btn" onclick="TM.simAction('start')">+ Lancer ce camion</button>
        <select class="tm-select" id="map-filter" title="Filtrer les camions statiques" onchange="TM.mapDisplayFilter=this.value;TM.navigate('map')">
          ${[['active_critique','Actifs + critiques'],['active_only','Actifs seulement'],['critique','Critiques seulement'],['risque','Actifs + à risque'],['tous','Tous (échantillon)']].map(([v,l]) => `<option value="${v}" ${this.mapDisplayFilter===v?'selected':''}>${l}</option>`).join('')}
        </select>
        <span class="tm-badge origin" id="map-filter-count">—</span>
        <button class="tm-btn danger secondary" onclick="TM.simAction('reset')">Tout réinitialiser</button>
      </div>
      <div class="tm-card" style="margin-bottom:12px" id="sim-bar"></div><div id="tm-map"></div>`;
    this._mapMarkers = {};
    this._staticMarkers = {};
    this._mapStaticVehs = mapVehs;
    this._liveIdsKey = (fleet || []).map(t => t.truck_id).sort().join('|');
    this._updateFleetLegend(fleet);
    if (window.L) {
      this.map = L.map('tm-map').setView([33.2, -6.5], 6);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap' }).addTo(this.map);
      this._addStaticFleetMarkers(mapVehs, fleet);
      this._addMapLegend();
      this._syncMapMarkers(fleet);
      this.simTimer = setInterval(async () => {
        if (document.hidden || this.currentView !== 'map') return;
        try {
          const r = await API.get('/api/simulator/fleet');
          const allSnaps = r.data || [];
          const list = this.activeSimSnaps(allSnaps);
          const liveKey = list.map(t => t.truck_id).sort().join('|');
          if (liveKey !== this._liveIdsKey) {
            this._liveIdsKey = liveKey;
            this._refreshStaticFleetMarkers(list);
          }
          this._syncMapMarkers(list);
          this._updateFleetLegend(list);
          allSnaps.forEach(d => {
            if (d.auto_report) {
              this.toast(`Trajet ${d.truck_id} terminé ! Rapport PDF prêt.`);
              this.refreshNotifBadge();
            }
          });
        } catch (_) {}
      }, 2500);
    }
  },
  _staticTruckPosition(v, index) {
    const coords = {
      'Tanger': [35.7595, -5.8340], 'Tétouan': [35.5729, -5.3628], 'Kénitra': [34.2610, -6.5802],
      'Rabat': [34.0209, -6.8416], 'Casablanca': [33.5731, -7.5898], 'Fès': [34.0181, -5.0078],
      'Meknès': [33.8935, -5.5473], 'Marrakech': [31.6295, -7.9811], 'Agadir': [30.4278, -9.5981], 'Oujda': [34.6814, -1.9086],
    };
    const names = Object.keys(coords);
    const numericId = parseInt(String(v.vehicule_id || '').replace(/\D/g, ''), 10) || index + 1;
    const base = coords[names[numericId % names.length]];
    const angle = ((numericId * 137.5) % 360) * Math.PI / 180;
    const radius = 0.055 + (numericId % 5) * 0.022;
    return [base[0] + Math.sin(angle) * radius, base[1] + Math.cos(angle) * radius, names[numericId % names.length]];
  },
  _refreshStaticFleetMarkers(liveFleet) {
    Object.values(this._staticMarkers || {}).forEach(marker => this.map && this.map.removeLayer(marker));
    this._staticMarkers = {};
    this._addStaticFleetMarkers(this._mapStaticVehs || [], liveFleet || []);
  },
  _addStaticFleetMarkers(vehs, liveFleet) {
    const liveIds = new Set((liveFleet || []).map(t => t.truck_id));
    const mode = this.mapDisplayFilter || 'active_critique';
    const isMission = v => v.statut_operationnel === 'en_mission';
    const isCritical = v => Number(v.score_max || 0) > 0.8;
    const isRisk = v => Number(v.score_max || 0) > 0.5;
    const predicates = {
      active_critique: v => isMission(v) || isCritical(v),
      active_only: v => isMission(v),
      critique: v => isCritical(v),
      risque: v => isMission(v) || isRisk(v),
      tous: () => true,
    };
    const caps = { active_critique: 25, active_only: 25, critique: 35, risque: 45, tous: 60 };
    const filtered = (vehs || [])
      .filter(predicates[mode] || predicates.active_critique)
      .filter(v => !liveIds.has(v.vehicule_id))
      .sort((a, b) => (Number(isMission(b)) - Number(isMission(a))) || (Number(b.score_max || 0) - Number(a.score_max || 0)))
      .slice(0, caps[mode] || 25);
    const countEl = document.getElementById('map-filter-count');
    if (countEl) countEl.textContent = `${filtered.length} camion${filtered.length > 1 ? 's' : ''} affiché${filtered.length > 1 ? 's' : ''}`;
    filtered.forEach((v, index) => {
      if (liveIds.has(v.vehicule_id)) return;
      const [lat, lon, city] = this._staticTruckPosition(v, index);
      const score = Number(v.score_max || 0);
      const color = score > 0.8 ? '#F87171' : (score > 0.5 ? '#FBBF24' : '#34D399');
      const state = v.statut_operationnel === 'en_mission' ? 'En mission' : (v.statut_operationnel === 'disponible' ? "À l'arrêt" : v.statut_operationnel);
      const tip = `<b>${this.esc(v.vehicule_id)}</b> — ${Number(v.nb_anomalies || 0)} anomalie(s)<br>${this.esc(city)} · ${this.esc(state)} · Score ${score.toFixed(2)}`;
      const marker = L.circleMarker([lat, lon], { radius: 5, color: '#0A1722', weight: 1, fillColor: color, fillOpacity: 0.76 }).addTo(this.map);
      marker.bindTooltip(tip, { direction: 'top' });
      marker.on('click', () => this.openVehicleDetail(v.vehicule_id));
      this._staticMarkers[v.vehicule_id] = marker;
    });
  },
  _addMapLegend() {
    if (!window.L || !this.map) return;
    const legend = L.control({ position: 'bottomright' });
    legend.onAdd = () => {
      const div = L.DomUtil.create('div');
      div.style.cssText = 'background:rgba(10,23,34,.88);color:#F4F8FB;padding:9px 10px;border-radius:8px;border:1px solid #24364A;font-size:11px;line-height:1.7';
      div.innerHTML = '<b>Légende flotte</b><br><span style="color:#34D399">●</span> Santé normale<br><span style="color:#FBBF24">●</span> Warning (0.5–0.8)<br><span style="color:#F87171">●</span> Critique (&gt;0.8)<br><span style="color:#60A5FA">●</span> Camion live animé';
      return div;
    };
    legend.addTo(this.map);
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
    const activeIds = new Set((fleet || []).map(t => t.truck_id));
    Object.keys(this._mapMarkers || {}).forEach(id => {
      if (!activeIds.has(id)) {
        this.map && this.map.removeLayer(this._mapMarkers[id]);
        delete this._mapMarkers[id];
      }
    });
    (fleet || []).forEach(t => {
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
        <button onclick="TM.openVehicleDetail('${this.esc(t.truck_id)}')" style="margin-top:6px;padding:3px 8px;cursor:pointer">Fiche camion complète</button>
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
  _notifTimestamp(n) {
    const raw = String(n.created_at || '').replace(' ', 'T');
    const t = Date.parse(raw);
    return Number.isNaN(t) ? 0 : t;
  },
  _notificationGroups(rows) {
    let filtered = rows || [];
    if (this.notifPeriod !== 'all') {
      const now = Date.now();
      const cutoff = this.notifPeriod === 'today'
        ? new Date().setHours(0, 0, 0, 0)
        : now - 7 * 24 * 3600 * 1000;
      filtered = filtered.filter(n => this._notifTimestamp(n) >= cutoff);
    }
    const byKey = new Map();
    filtered.forEach(n => {
      const key = n.alerte_id || `notif-${n.id}`;
      if (!byKey.has(key)) {
        byKey.set(key, { ...n, children: [n], decision_count: 1, unresolved_count: n.is_resolved ? 0 : 1 });
      } else {
        const g = byKey.get(key);
        g.children.push(n);
        g.decision_count += 1;
        g.unresolved_count += n.is_resolved ? 0 : 1;
        if (!g.is_resolved) g.is_resolved = n.is_resolved ? g.is_resolved : 0;
      }
    });
    return Array.from(byKey.values());
  },
  async render_notifications(el) {
    const params = new URLSearchParams();
    if (this.notifLevel) params.set('niveau', this.notifLevel);
    if (this.notifFamily) params.set('famille', this.notifFamily);
    if (this.notifUnreadOnly) params.set('unread', '1');
    const suffix = params.toString() ? `?${params.toString()}` : '';
    const res = await API.get(`/api/notifications${suffix}`);
    const rawRows = res.data || [];
    this._notifsCache = this._notificationGroups(rawRows);
    const families = Array.from(new Set(Object.keys(FAMILLE_LABELS).concat(rawRows.map(n => n.famille).filter(Boolean))));
    el.innerHTML = `<div class="tm-page-head"><div><h1 class="tm-page-title">Notifications (${res.meta.unread_count} non lues)</h1><div class="tm-page-sub">Alertes groupées par identifiant, avec filtres métier et accusés de traitement locaux/serveur</div></div></div>
      <div class="tm-card" style="margin-bottom:14px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
        <select class="tm-select" onchange="TM.notifLevel=this.value;TM.navigate('notifications')">
          <option value="">Tous niveaux</option>${['CRITIQUE','WARNING','INFO','OK'].map(x => `<option ${this.notifLevel===x?'selected':''}>${x}</option>`).join('')}
        </select>
        <select class="tm-select" onchange="TM.notifFamily=this.value;TM.navigate('notifications')">
          <option value="">Toutes familles</option>${families.map(f => `<option value="${this.esc(f)}" ${this.notifFamily===f?'selected':''}>${this.esc(FAMILLE_LABELS[f] || f)}</option>`).join('')}
        </select>
        <select class="tm-select" onchange="TM.notifPeriod=this.value;TM.navigate('notifications')">
          <option value="all" ${this.notifPeriod==='all'?'selected':''}>Toute période</option>
          <option value="today" ${this.notifPeriod==='today'?'selected':''}>Aujourd'hui</option>
          <option value="7d" ${this.notifPeriod==='7d'?'selected':''}>7 derniers jours</option>
        </select>
        <label style="display:flex;gap:6px;align-items:center;color:var(--text-1);font-size:12px"><input type="checkbox" ${this.notifUnreadOnly?'checked':''} onchange="TM.notifUnreadOnly=this.checked;TM.navigate('notifications')"> Non vues seulement</label>
      </div>
      <div class="tm-card tm-table-wrap"><table class="tm-table"><thead><tr><th>Niveau</th><th>Alerte groupée</th><th>Famille</th><th>Véhicule</th><th>Date</th><th>Statut</th></tr></thead>
      <tbody>${this._notifsCache.map((n,i)=>`
        <tr class="tm-notif-row" style="opacity:${n.unresolved_count?'1':'0.62'}" onclick="TM.openNotifDetail(${i})">
          <td>${this.statusBadge(n.niveau)}</td>
          <td><b>${this.esc(n.titre)}</b>${n.decision_count>1?`<div style="font-size:11px;color:var(--text-3)">${n.decision_count} décisions / événements</div>`:''}</td>
          <td>${this.esc(FAMILLE_LABELS[n.famille] || n.famille || '—')}</td>
          <td>${this.esc(n.vehicule_id||'—')}</td>
          <td>${this.esc(String(n.created_at||'').slice(0,16))}</td>
          <td>${n.unresolved_count?'<span class="tm-badge warn">Active</span>':'<span class="tm-badge ok">Traitée</span>'}</td>
        </tr>`).join('') || '<tr><td colspan="6" class="tm-empty">Aucune notification pour ces filtres.</td></tr>'}
      </tbody></table></div>`;
  },
  async openNotifDetail(idx) {
    const n = this._notifsCache[idx]; if (!n) return;
    const children = n.children || [n];
    await Promise.all(children.filter(x => !x.is_read).map(x => API.post(`/api/notifications/${x.id}/read`).then(() => { x.is_read = 1; }).catch(() => null)));
    this.refreshNotifBadge();
    const pdfMatch = String(n.raison_decision || '').startsWith('PDF:') ? n.raison_decision.slice(4) : null;
    const sorted = children.slice().sort((a,b) => String(a.created_at || '').localeCompare(String(b.created_at || '')));
    const chain = sorted.map((x, i) => `<div style="display:flex;gap:8px;margin:7px 0;align-items:flex-start">
      <span class="tm-badge ${i===0?'info':'origin'}">${i===0?'OUVERTURE':'ÉVÉNEMENT'}</span>
      <div><div style="font-size:13px">${this.esc(x.titre)}</div><div style="font-size:11px;color:var(--text-3)">${this.esc(String(x.created_at || '—').slice(0,19))}</div></div>
    </div>`).join('');
    const excerpt = String(n.message || '').slice(0, 220);
    this.openModal(n.titre, `
      <p style="margin-bottom:10px">${this.statusBadge(n.niveau)} · Famille : <b>${this.esc(FAMILLE_LABELS[n.famille] || n.famille || '—')}</b> · Origine : <b>${this.esc(n.origine)}</b></p>
      <div class="tm-grid-2" style="margin-bottom:12px">
        <div class="tm-card" style="background:var(--bg-1)"><div class="tm-kpi-label">Mémoire de l'alerte</div><div style="font-size:13px;line-height:1.7">${children.length} décision(s)/événement(s)<br>${children.filter(x => !x.is_read).length} non lu(s)<br>Statut : <b>${n.unresolved_count ? 'active' : 'traitée'}</b></div></div>
        <div class="tm-card" style="background:var(--bg-1)"><div class="tm-kpi-label">Dernier texte</div><div style="font-size:13px;font-style:italic;color:var(--text-1);line-height:1.55">${this.esc(excerpt)}${String(n.message || '').length > 220 ? '…' : ''}</div></div>
      </div>
      <div class="tm-card" style="background:var(--bg-1);margin-bottom:12px"><div class="tm-kpi-label" style="margin-bottom:6px">Chaîne des décisions</div>${chain}</div>
      <div style="font-size:12px;color:var(--text-1);margin-bottom:12px">Véhicule : <b>${this.esc(n.vehicule_id||'—')}</b> · Alerte : <code>${this.esc(n.alerte_id||'—')}</code>${n.raison_decision && !pdfMatch ? `<br>Raison de la dernière décision : <code>${this.esc(n.raison_decision)}</code>` : ''}</div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        ${pdfMatch ? `<a class="tm-btn" href="/api/reports/download/${encodeURIComponent(pdfMatch)}" target="_blank">${tmIcon('reports', true)} Ouvrir le rapport PDF</a>` : ''}
        ${n.unresolved_count ? `<button class="tm-btn secondary" onclick="TM.resolveNotificationGroup(${idx})">Marquer comme traitée</button>` : '<span class="tm-badge ok">Déjà traitée</span>'}
      </div>`);
  },
  async resolveNotificationGroup(idx) {
    const n = this._notifsCache[idx]; if (!n) return;
    await Promise.all((n.children || [n]).map(x => API.post(`/api/notifications/${x.id}/resolve`).catch(() => null)));
    this.closeModal();
    this.toast('Notification groupée marquée comme traitée.');
    this.navigate('notifications');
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
        <div class="tm-card"><div class="tm-kpi-label">Adéquation au contexte</div><div class="tm-kpi-val info">${(ov.data.reference && ov.data.reference.resume && ov.data.reference.resume.qualite_adequation_moy) ?? '—'}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Replis gabarit</div><div class="tm-kpi-val warn">${ov.data.nb_replis_gabarit ?? '—'}</div></div>
        <div class="tm-card"><div class="tm-kpi-label">Textes avec défaut</div><div class="tm-kpi-val ${ov.data.nb_textes_defauts ? 'danger' : 'ok'}">${ov.data.nb_textes_defauts ?? '—'}</div></div>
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
          <div style="display:flex;gap:8px;flex-wrap:wrap"><button class="tm-btn secondary sm" onclick="TM.openOnboarding(true)">Revoir l’onboarding</button><button class="tm-btn secondary sm" onclick="TM.startTour()">Lancer le guide interactif</button></div>
        </div>
        <div class="tm-card">
          <div class="tm-card-title">Paramètres métier (estimations)</div>
          <div class="tm-form-grid">
            <div class="tm-field"><label>Prix gazole (MAD/L)</label><input class="tm-input" id="set-gaz" type="number" step="0.1" value="${p.prix_gazole_mad_l??11}"></div>
            <div class="tm-field"><label>Conso (L/km)</label><input class="tm-input" id="set-conso" type="number" step="0.01" value="${p.conso_l_par_km??0.3}"></div>
            <div class="tm-field"><label>Vitesse nominale (km/h)</label><input class="tm-input" id="set-vit" type="number" value="${p.vitesse_nominale_kmh??60}"></div>
            <div class="tm-field"><label>Limite légale (t)</label><input class="tm-input" id="set-lim" type="number" value="${p.limite_legale_t??36}"></div>
          </div>
          <label style="display:flex;align-items:center;gap:8px;margin:10px 0;color:var(--text-1);font-size:12px"><input id="set-auto-tours" type="checkbox" ${localStorage.getItem('truckmind_auto_page_tours')==='true'?'checked':''}> Afficher automatiquement les guides de page après l’onboarding</label>
          <button class="tm-btn sm" onclick="TM.saveSettings()">Enregistrer</button>
        </div>
      </div>`;
  },
  async saveSettings() {
    localStorage.setItem('truckmind_auto_page_tours', document.getElementById('set-auto-tours')?.checked ? 'true' : 'false');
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
  // On narrow screens the sidebar is an off-canvas overlay: start collapsed so
  // it never covers or compresses the operational content.
  if (window.matchMedia && window.matchMedia('(max-width: 900px)').matches) {
    document.getElementById('tm-sidebar').classList.add('collapsed');
  }
  // Hydrate all static SVG icons
  if (window.tmIcon) {
    document.querySelectorAll('[data-icon]').forEach(el => {
      el.innerHTML = window.tmIcon(el.getAttribute('data-icon'));
    });
  }
  document.getElementById('btn-toggle-sidebar').addEventListener('click', () => {
    document.getElementById('tm-sidebar').classList.toggle('collapsed');
  });
  document.addEventListener('keydown', evt => {
    const loginScreen = document.getElementById('tm-login-screen');
    if (evt.key === 'Escape' && loginScreen && loginScreen.style.display !== 'none') {
      TM.closeLogin();
    }
  });
  document.querySelectorAll('.tm-nav-item').forEach(btn => {
    btn.addEventListener('click', () => TM.navigate(btn.dataset.view));
  });
  let authenticated = false;
  try {
    const res = await fetch('/api/auth/me');
    const json = await res.json();
    if (json.data && json.data.authenticated) {
      TM.applySession(json.data.user, true);
      authenticated = true;
    }
  } catch (_) {}
  if (!authenticated) {
    // Spec v6: the demo can be used immediately; no login is required.
    TM.applyLocalProfile();
  }
  const legacyView = window.location.pathname === '/simulator'
    ? 'map'
    : (window.location.pathname === '/notifications' ? 'notifications' : 'dashboard');
  TM.navigate(legacyView);
  if (localStorage.getItem('truckmind_onboarding_done') !== 'true') {
    setTimeout(() => TM.openOnboarding(), 350);
  }
});
