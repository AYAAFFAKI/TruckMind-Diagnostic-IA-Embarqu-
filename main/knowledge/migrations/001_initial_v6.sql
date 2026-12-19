-- ═══════════════════════════════════════════════════════════════════
-- TruckMind v6 — Migration 001 : Relational Multi-Company Schema
-- Multi-company ready — one active company at a time
-- ═══════════════════════════════════════════════════════════════════

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS companies (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    code        TEXT NOT NULL UNIQUE,
    ville_siege TEXT,
    is_demo     INTEGER NOT NULL DEFAULT 1,
    description TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS vehicles (
    vehicule_id          TEXT PRIMARY KEY,
    company_id           TEXT NOT NULL,
    immatriculation      TEXT,
    marque               TEXT NOT NULL DEFAULT 'Volvo',
    modele               TEXT NOT NULL DEFAULT 'FH/FM',
    annee_fabrication    INTEGER,
    heures_utilisation   INTEGER,
    kilometrage_km       REAL DEFAULT 0,
    capacite_charge_t    REAL,
    categorie_age        TEXT,
    facteur_age          REAL,
    valeur_achat_mad     REAL,
    valeur_actuelle_mad  REAL,
    statut_operationnel  TEXT NOT NULL DEFAULT 'disponible'
                         CHECK (statut_operationnel IN ('disponible','en_mission','en_maintenance','immobilise','hors_service')),
    chauffeur_id         TEXT,
    data_origin          TEXT NOT NULL DEFAULT 'real',
    created_at           TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS vehicle_status_history (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicule_id   TEXT NOT NULL,
    company_id    TEXT NOT NULL,
    ancien_statut TEXT,
    nouveau_statut TEXT NOT NULL,
    raison        TEXT,
    changed_at    TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (vehicule_id) REFERENCES vehicles(vehicule_id) ON DELETE CASCADE,
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS drivers (
    chauffeur_id             TEXT PRIMARY KEY,
    company_id               TEXT NOT NULL,
    employe_id               TEXT,
    nom                      TEXT NOT NULL,
    experience_annees        REAL,
    permis_numero            TEXT,
    permis_categorie         TEXT,
    permis_date_expiration   TEXT,
    salaire_base_mensuel_mad REAL,
    prime_activite_mad       REAL,
    statut_disponibilite     TEXT NOT NULL DEFAULT 'disponible'
                             CHECK (statut_disponibilite IN ('disponible','en_mission','repos','indisponible')),
    data_origin              TEXT NOT NULL DEFAULT 'real',
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS employees (
    employe_id   TEXT PRIMARY KEY,
    company_id   TEXT NOT NULL,
    nom          TEXT NOT NULL,
    departement  TEXT,
    poste        TEXT,
    data_origin  TEXT NOT NULL DEFAULT 'real',
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

-- Universal reference tables (shared across all companies)
CREATE TABLE IF NOT EXISTS routes (
    route_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    route_nom       TEXT UNIQUE,
    origine         TEXT,
    destination     TEXT,
    distance_km     REAL,
    duree_estimee_h REAL,
    type_itineraire TEXT
);

CREATE TABLE IF NOT EXISTS knowledge (
    dtc      TEXT PRIMARY KEY,
    symptome TEXT,
    systeme  TEXT,
    piece    TEXT,
    gravite  TEXT
);

CREATE TABLE IF NOT EXISTS thresholds (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    parametre       TEXT NOT NULL,
    colonne_csv     TEXT,
    valeur_min      REAL,
    valeur_max      REAL,
    valeur_critique REAL,
    sens_critique   TEXT,
    unite           TEXT,
    lampe           TEXT,
    niveau_alerte   TEXT,
    action          TEXT,
    source          TEXT,
    UNIQUE(parametre, niveau_alerte)
);

CREATE TABLE IF NOT EXISTS maintenance (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id             TEXT NOT NULL,
    vehicule_id            TEXT NOT NULL,
    dtc                    TEXT,
    date                   TEXT,
    action                 TEXT,
    type_maintenance       TEXT NOT NULL DEFAULT 'preventive'
                           CHECK (type_maintenance IN ('preventive','corrective')),
    priorite               TEXT NOT NULL DEFAULT 'normale'
                           CHECK (priorite IN ('critique','haute','normale','basse')),
    etat_freins            TEXT,
    qualite_huile          REAL,
    anomalie_detectee      INTEGER,
    entretien_necessaire   INTEGER,
    score_predictif        REAL,
    niveau_risque          TEXT,
    historique_pannes      INTEGER,
    temperature_moteur     REAL,
    pression_pneus         REAL,
    consommation_carburant REAL,
    etat_batterie          REAL,
    niveaux_vibration      REAL,
    cout_estime_mad        REAL,
    data_origin            TEXT NOT NULL DEFAULT 'real',
    FOREIGN KEY (company_id)  REFERENCES companies(id),
    FOREIGN KEY (vehicule_id) REFERENCES vehicles(vehicule_id) ON DELETE CASCADE,
    FOREIGN KEY (dtc)         REFERENCES knowledge(dtc)
);

CREATE TABLE IF NOT EXISTS maintenance_alerts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    maintenance_id INTEGER NOT NULL,
    threshold_id   INTEGER NOT NULL,
    valeur_mesuree REAL,
    depassement    TEXT,
    FOREIGN KEY (maintenance_id) REFERENCES maintenance(id) ON DELETE CASCADE,
    FOREIGN KEY (threshold_id)   REFERENCES thresholds(id)
);

CREATE TABLE IF NOT EXISTS trips (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id              TEXT NOT NULL,
    trajet_id_externe       TEXT,
    vehicule_id             TEXT NOT NULL,
    chauffeur_id            TEXT,
    employe_id              TEXT,
    route_id                INTEGER,
    date                    TEXT,
    charge_reelle_t         REAL,
    type_marchandise        TEXT,
    facteur_marchandise     REAL,
    marchandise_dangereuse  INTEGER,
    conditions_meteo        TEXT,
    conditions_route        TEXT,
    delais_livraison_h      REAL,
    distance_estimee_km     REAL,
    carburant_estime_litres REAL,
    cout_carburant_mad      REAL,
    revenu_estime_mad       REAL,
    impact_efficacite       REAL,
    data_origin             TEXT NOT NULL DEFAULT 'real',
    FOREIGN KEY (company_id)   REFERENCES companies(id),
    FOREIGN KEY (vehicule_id)  REFERENCES vehicles(vehicule_id) ON DELETE CASCADE,
    FOREIGN KEY (chauffeur_id) REFERENCES drivers(chauffeur_id),
    FOREIGN KEY (employe_id)   REFERENCES employees(employe_id),
    FOREIGN KEY (route_id)     REFERENCES routes(route_id)
);

CREATE TABLE IF NOT EXISTS fleet_costs (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id               TEXT NOT NULL,
    vehicule_id              TEXT NOT NULL,
    cout_entretien_mad       REAL,
    cout_carburant_total_mad REAL,
    valeur_achat_mad         REAL,
    valeur_actuelle_mad      REAL,
    rentabilite_nette_mad    REAL,
    temps_arret_entretien_h  REAL,
    data_origin              TEXT NOT NULL DEFAULT 'real',
    FOREIGN KEY (company_id)  REFERENCES companies(id),
    FOREIGN KEY (vehicule_id) REFERENCES vehicles(vehicule_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS missions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id          TEXT NOT NULL,
    reference           TEXT NOT NULL UNIQUE,
    vehicule_id         TEXT NOT NULL,
    chauffeur_id        TEXT,
    employe_id          TEXT,
    route_id            INTEGER,
    origine             TEXT NOT NULL,
    destination         TEXT NOT NULL,
    distance_estimee_km REAL NOT NULL DEFAULT 0,
    duree_estimee_h     REAL NOT NULL DEFAULT 0,
    date_depart         TEXT NOT NULL,
    date_arrivee_prevue TEXT,
    statut              TEXT NOT NULL DEFAULT 'planifiee'
                        CHECK (statut IN ('planifiee','en_attente','en_cours','terminee','annulee','en_retard')),
    type_cargaison      TEXT NOT NULL DEFAULT 'generale',
    charge_t            REAL NOT NULL DEFAULT 0,
    client_nom          TEXT,
    client_strategique  INTEGER NOT NULL DEFAULT 0,
    cout_estime_mad     REAL NOT NULL DEFAULT 0,
    revenu_estime_mad   REAL NOT NULL DEFAULT 0,
    notes               TEXT,
    is_simulated        INTEGER NOT NULL DEFAULT 0,
    scenario_id         TEXT,
    progress_percent    REAL NOT NULL DEFAULT 0,
    distance_parcourue_km REAL NOT NULL DEFAULT 0,
    current_lat         REAL,
    current_lon         REAL,
    current_speed_kmh   REAL NOT NULL DEFAULT 0,
    remaining_eta_h     REAL,
    sensors_json        TEXT,
    last_telemetry_at   TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (company_id)   REFERENCES companies(id),
    FOREIGN KEY (vehicule_id)  REFERENCES vehicles(vehicule_id),
    FOREIGN KEY (chauffeur_id) REFERENCES drivers(chauffeur_id),
    FOREIGN KEY (employe_id)   REFERENCES employees(employe_id),
    FOREIGN KEY (route_id)     REFERENCES routes(route_id)
);

CREATE TABLE IF NOT EXISTS trip_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id  INTEGER NOT NULL,
    company_id  TEXT NOT NULL,
    event_type  TEXT NOT NULL,
    description TEXT NOT NULL,
    lat         REAL,
    lon         REAL,
    source      TEXT NOT NULL DEFAULT 'real' CHECK (source IN ('real','estimated','simulated')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (mission_id) REFERENCES missions(id) ON DELETE CASCADE,
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS expenses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id  TEXT NOT NULL,
    vehicule_id TEXT,
    mission_id  INTEGER,
    categorie   TEXT NOT NULL,
    montant_mad REAL NOT NULL,
    nature      TEXT NOT NULL DEFAULT 'estimated' CHECK (nature IN ('real','estimated','simulated')),
    description TEXT,
    date        TEXT NOT NULL DEFAULT (date('now')),
    FOREIGN KEY (company_id)  REFERENCES companies(id),
    FOREIGN KEY (vehicule_id) REFERENCES vehicles(vehicule_id) ON DELETE SET NULL,
    FOREIGN KEY (mission_id)  REFERENCES missions(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS revenues (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id  TEXT NOT NULL,
    vehicule_id TEXT,
    mission_id  INTEGER,
    montant_mad REAL NOT NULL,
    nature      TEXT NOT NULL DEFAULT 'estimated' CHECK (nature IN ('real','estimated','simulated')),
    description TEXT,
    date        TEXT NOT NULL DEFAULT (date('now')),
    FOREIGN KEY (company_id)  REFERENCES companies(id),
    FOREIGN KEY (vehicule_id) REFERENCES vehicles(vehicule_id) ON DELETE SET NULL,
    FOREIGN KEY (mission_id)  REFERENCES missions(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS notification_groups (
    alerte_id   TEXT PRIMARY KEY,
    company_id  TEXT NOT NULL,
    vehicule_id TEXT,
    famille     TEXT NOT NULL,
    niveau      TEXT NOT NULL CHECK (niveau IN ('CRITIQUE','WARNING','INFO','OK')),
    statut      TEXT NOT NULL DEFAULT 'active' CHECK (statut IN ('active','lue','traitee','non_repondue')),
    nb_emails   INTEGER NOT NULL DEFAULT 0,
    nb_appels   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (company_id)  REFERENCES companies(id),
    FOREIGN KEY (vehicule_id) REFERENCES vehicles(vehicule_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    alerte_id       TEXT,
    company_id      TEXT NOT NULL,
    vehicule_id     TEXT,
    categorie       TEXT NOT NULL DEFAULT 'maintenance',
    famille         TEXT NOT NULL DEFAULT 'systeme',
    niveau          TEXT NOT NULL CHECK (niveau IN ('CRITIQUE','WARNING','INFO','OK')),
    titre           TEXT NOT NULL,
    message         TEXT NOT NULL,
    origine         TEXT NOT NULL DEFAULT 'systeme',
    raison_decision TEXT,
    is_read         INTEGER NOT NULL DEFAULT 0,
    is_resolved     INTEGER NOT NULL DEFAULT 0,
    is_simulated    INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (alerte_id)   REFERENCES notification_groups(alerte_id) ON DELETE SET NULL,
    FOREIGN KEY (company_id)  REFERENCES companies(id),
    FOREIGN KEY (vehicule_id) REFERENCES vehicles(vehicule_id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS quality_evaluations (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       TEXT NOT NULL,
    company_id   TEXT,
    alerte_id    TEXT,
    canal        TEXT,
    urgence      REAL,
    clarte       REAL,
    pertinence   REAL,
    fiabilite    REAL,
    globale      REAL,
    source_texte TEXT,
    defauts_json TEXT,
    evaluated_at TEXT,
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS conversations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id TEXT NOT NULL,
    title      TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('user','assistant','system')),
    content         TEXT NOT NULL,
    sources_json    TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reports_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id  TEXT,
    report_type TEXT NOT NULL,
    filename    TEXT NOT NULL,
    run_id      TEXT,
    vehicule_id TEXT,
    nature      TEXT NOT NULL DEFAULT 'reference' CHECK (nature IN ('reference','generated')),
    size_bytes  INTEGER DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id   TEXT,
    entity_type  TEXT NOT NULL,
    entity_id    TEXT,
    action       TEXT NOT NULL,
    details_json TEXT,
    actor_role   TEXT DEFAULT 'system',
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

-- Indexes for performance & multi-company isolation
CREATE INDEX IF NOT EXISTS idx_vehicles_company_status ON vehicles(company_id, statut_operationnel);
CREATE INDEX IF NOT EXISTS idx_drivers_company ON drivers(company_id, statut_disponibilite);
CREATE INDEX IF NOT EXISTS idx_employees_company ON employees(company_id);
CREATE INDEX IF NOT EXISTS idx_maintenance_company_veh ON maintenance(company_id, vehicule_id);
CREATE INDEX IF NOT EXISTS idx_maintenance_score ON maintenance(score_predictif);
CREATE INDEX IF NOT EXISTS idx_trips_company_veh ON trips(company_id, vehicule_id);
CREATE INDEX IF NOT EXISTS idx_fleet_costs_company_veh ON fleet_costs(company_id, vehicule_id);
CREATE INDEX IF NOT EXISTS idx_missions_company_status ON missions(company_id, statut);
CREATE INDEX IF NOT EXISTS idx_notifications_company ON notifications(company_id, is_read, created_at);
CREATE INDEX IF NOT EXISTS idx_notifications_alerte ON notifications(alerte_id);
CREATE INDEX IF NOT EXISTS idx_audit_company ON audit_logs(company_id, entity_type);
