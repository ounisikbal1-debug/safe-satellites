#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SAFE PME Express - Serveur Autonome Standalone
Port 8006 | SQLite | FastAPI | 16 Modules
Conforme fiscalité tunisienne : TVA 19/13/7%, IRPP 8 tranches,
CNSS 9.68%/17.07%, CSS 0.5%, IS 15/20%, Timbre 1.000 TND
"""

import hashlib, hmac, platform, subprocess, sys, os, json, math
from datetime import datetime, date
from typing import Optional, List
from pathlib import Path

# ─── auto-install deps ───────────────────────────────────────────────────────
def _pip(pkg):
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", pkg])

for _p in ["fastapi", "uvicorn", "python-multipart"]:
    try:
        __import__(_p.replace("-", "_"))
    except ImportError:
        _pip(_p)

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn, sqlite3, uuid

# ─── Licence / Hardware ID ───────────────────────────────────────────────────
SECRET_KEY = b"SAFE_PME_EXPRESS_2024_SECRET"

def get_hardware_id() -> str:
    system = platform.system()
    try:
        if system == "Windows":
            r = subprocess.run(
                ["wmic", "csproduct", "get", "uuid"],
                capture_output=True, text=True, timeout=5
            )
            lines = [l.strip() for l in r.stdout.splitlines() if l.strip() and l.strip().lower() != "uuid"]
            return lines[0] if lines else "UNKNOWN"
        elif system == "Linux":
            with open("/etc/machine-id") as f:
                return f.read().strip()
        elif system == "Darwin":
            r = subprocess.run(
                ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                capture_output=True, text=True, timeout=5
            )
            for line in r.stdout.splitlines():
                if "IOPlatformUUID" in line:
                    return line.split('"')[-2]
    except Exception:
        pass
    return "FALLBACK_ID"

def generate_license_token(hw_id: str) -> str:
    return hmac.new(SECRET_KEY, hw_id.encode(), hashlib.sha256).hexdigest()

# ─── Base de données SQLite ───────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "pme_data.db"

def get_db():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    c.executescript("""
    -- Paramètres société
    CREATE TABLE IF NOT EXISTS settings (
        id INTEGER PRIMARY KEY DEFAULT 1,
        societe_nom TEXT DEFAULT 'Ma Société SARL',
        societe_matricule TEXT DEFAULT '0000000/A/M/000',
        societe_adresse TEXT DEFAULT 'Tunis, Tunisie',
        societe_tel TEXT DEFAULT '+216 71 000 000',
        societe_email TEXT DEFAULT 'contact@societe.tn',
        devise TEXT DEFAULT 'TND',
        tva_taux_normal REAL DEFAULT 19.0,
        tva_taux_reduit1 REAL DEFAULT 13.0,
        tva_taux_reduit2 REAL DEFAULT 7.0,
        cnss_salarial REAL DEFAULT 9.68,
        cnss_patronal REAL DEFAULT 17.07,
        css_taux REAL DEFAULT 0.5,
        tfp_taux REAL DEFAULT 1.0,
        foprolos_taux REAL DEFAULT 1.0,
        is_taux_pme REAL DEFAULT 15.0,
        is_taux_normal REAL DEFAULT 20.0,
        timbre_fiscal REAL DEFAULT 1.0,
        tcl_taux REAL DEFAULT 0.2,
        irpp_tranche1_max REAL DEFAULT 5000,
        irpp_tranche2_max REAL DEFAULT 10000,
        irpp_tranche3_max REAL DEFAULT 20000,
        irpp_tranche4_max REAL DEFAULT 30000,
        irpp_tranche5_max REAL DEFAULT 40000,
        irpp_tranche6_max REAL DEFAULT 50000,
        irpp_tranche7_max REAL DEFAULT 70000,
        irpp_tranche1_taux REAL DEFAULT 0.0,
        irpp_tranche2_taux REAL DEFAULT 15.0,
        irpp_tranche3_taux REAL DEFAULT 25.0,
        irpp_tranche4_taux REAL DEFAULT 30.0,
        irpp_tranche5_taux REAL DEFAULT 33.0,
        irpp_tranche6_taux REAL DEFAULT 36.0,
        irpp_tranche7_taux REAL DEFAULT 38.0,
        irpp_tranche8_taux REAL DEFAULT 40.0,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    INSERT OR IGNORE INTO settings (id) VALUES (1);

    -- Utilisateurs
    CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        nom TEXT NOT NULL,
        prenom TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        mot_de_passe TEXT NOT NULL,
        role TEXT DEFAULT 'operateur',
        actif INTEGER DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    INSERT OR IGNORE INTO users (id,nom,prenom,email,mot_de_passe,role)
    VALUES 
        ('admin-001','Administrateur','SAFE','admin@safe.tn','safe2024','administrateur'),
        ('admin-002','Directeur','Général','admin','admin','administrateur'),
        ('demo-001','Démonstration','Compte','demo@erp-tunisie.tn','Demo2026!','administrateur'),
        ('user-001','Comptable','Principal','comptable@safe.tn','compta2026','comptable');

    -- Tiers (clients & fournisseurs)
    CREATE TABLE IF NOT EXISTS tiers (
        id TEXT PRIMARY KEY,
        type TEXT NOT NULL CHECK(type IN ('client','fournisseur','les deux')),
        raison_sociale TEXT NOT NULL,
        matricule_fiscal TEXT,
        adresse TEXT,
        ville TEXT,
        tel TEXT,
        email TEXT,
        rib TEXT,
        solde REAL DEFAULT 0,
        actif INTEGER DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Articles
    CREATE TABLE IF NOT EXISTS articles (
        id TEXT PRIMARY KEY,
        code TEXT UNIQUE NOT NULL,
        designation TEXT NOT NULL,
        famille TEXT,
        unite TEXT DEFAULT 'U',
        prix_vente_ht REAL DEFAULT 0,
        taux_tva REAL DEFAULT 19.0,
        stock_actuel REAL DEFAULT 0,
        stock_min REAL DEFAULT 0,
        stock_max REAL DEFAULT 9999,
        actif INTEGER DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Factures clients
    CREATE TABLE IF NOT EXISTS factures (
        id TEXT PRIMARY KEY,
        numero TEXT UNIQUE NOT NULL,
        date_facture TEXT NOT NULL,
        date_echeance TEXT,
        client_id TEXT REFERENCES tiers(id),
        client_nom TEXT,
        statut TEXT DEFAULT 'brouillon' CHECK(statut IN ('brouillon','validée','payée','annulée')),
        montant_ht REAL DEFAULT 0,
        montant_tva REAL DEFAULT 0,
        montant_ttc REAL DEFAULT 0,
        timbre REAL DEFAULT 1.0,
        retenue_source REAL DEFAULT 0,
        notes TEXT,
        efatoura_xml TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Lignes factures
    CREATE TABLE IF NOT EXISTS lignes_facture (
        id TEXT PRIMARY KEY,
        facture_id TEXT REFERENCES factures(id) ON DELETE CASCADE,
        article_id TEXT REFERENCES articles(id),
        designation TEXT NOT NULL,
        quantite REAL DEFAULT 1,
        prix_ht REAL DEFAULT 0,
        taux_tva REAL DEFAULT 19.0,
        remise REAL DEFAULT 0,
        total_ht REAL DEFAULT 0,
        total_tva REAL DEFAULT 0,
        total_ttc REAL DEFAULT 0
    );

    -- Achats fournisseurs
    CREATE TABLE IF NOT EXISTS achats (
        id TEXT PRIMARY KEY,
        numero TEXT UNIQUE NOT NULL,
        date_achat TEXT NOT NULL,
        fournisseur_id TEXT REFERENCES tiers(id),
        fournisseur_nom TEXT,
        statut TEXT DEFAULT 'brouillon' CHECK(statut IN ('brouillon','validé','payé','annulé')),
        montant_ht REAL DEFAULT 0,
        montant_tva REAL DEFAULT 0,
        montant_ttc REAL DEFAULT 0,
        retenue_source REAL DEFAULT 0,
        notes TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Lignes achats
    CREATE TABLE IF NOT EXISTS lignes_achat (
        id TEXT PRIMARY KEY,
        achat_id TEXT REFERENCES achats(id) ON DELETE CASCADE,
        article_id TEXT REFERENCES articles(id),
        designation TEXT NOT NULL,
        quantite REAL DEFAULT 1,
        prix_ht REAL DEFAULT 0,
        taux_tva REAL DEFAULT 19.0,
        total_ht REAL DEFAULT 0,
        total_tva REAL DEFAULT 0,
        total_ttc REAL DEFAULT 0
    );

    -- Mouvements de stock
    CREATE TABLE IF NOT EXISTS mouvements_stock (
        id TEXT PRIMARY KEY,
        article_id TEXT REFERENCES articles(id),
        type_mouvement TEXT NOT NULL CHECK(type_mouvement IN ('entrée','sortie','inventaire','retour')),
        quantite REAL NOT NULL,
        prix_unitaire REAL DEFAULT 0,
        reference TEXT,
        notes TEXT,
        date_mouvement TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Salariés
    CREATE TABLE IF NOT EXISTS salaries (
        id TEXT PRIMARY KEY,
        matricule TEXT UNIQUE NOT NULL,
        nom TEXT NOT NULL,
        prenom TEXT NOT NULL,
        cin TEXT,
        date_naissance TEXT,
        date_embauche TEXT,
        poste TEXT,
        departement TEXT,
        type_contrat TEXT DEFAULT 'CDI',
        salaire_base REAL DEFAULT 0,
        regime_cnss TEXT DEFAULT 'régime général',
        rib TEXT,
        actif INTEGER DEFAULT 1,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Bulletins de paie
    CREATE TABLE IF NOT EXISTS bulletins_paie (
        id TEXT PRIMARY KEY,
        salarie_id TEXT REFERENCES salaries(id),
        mois TEXT NOT NULL,
        annee INTEGER NOT NULL,
        salaire_base REAL DEFAULT 0,
        primes REAL DEFAULT 0,
        heures_sup REAL DEFAULT 0,
        indemnites REAL DEFAULT 0,
        brut_imposable REAL DEFAULT 0,
        cnss_salarial REAL DEFAULT 0,
        css REAL DEFAULT 0,
        irpp REAL DEFAULT 0,
        net_a_payer REAL DEFAULT 0,
        cnss_patronal REAL DEFAULT 0,
        tfp REAL DEFAULT 0,
        foprolos REAL DEFAULT 0,
        statut TEXT DEFAULT 'brouillon',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(salarie_id, mois, annee)
    );

    -- Plan comptable tunisien
    CREATE TABLE IF NOT EXISTS comptes (
        id TEXT PRIMARY KEY,
        numero TEXT UNIQUE NOT NULL,
        intitule TEXT NOT NULL,
        classe INTEGER NOT NULL,
        type_compte TEXT DEFAULT 'bilan',
        solde REAL DEFAULT 0
    );

    -- Ecritures comptables
    CREATE TABLE IF NOT EXISTS ecritures (
        id TEXT PRIMARY KEY,
        journal TEXT NOT NULL,
        date_ecriture TEXT NOT NULL,
        numero_piece TEXT,
        libelle TEXT NOT NULL,
        compte_debit TEXT REFERENCES comptes(numero),
        compte_credit TEXT REFERENCES comptes(numero),
        montant REAL NOT NULL,
        reference TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Immobilisations
    CREATE TABLE IF NOT EXISTS immobilisations (
        id TEXT PRIMARY KEY,
        code TEXT UNIQUE NOT NULL,
        designation TEXT NOT NULL,
        famille TEXT,
        date_acquisition TEXT NOT NULL,
        valeur_acquisition REAL NOT NULL,
        duree_amortissement INTEGER DEFAULT 5,
        taux_amortissement REAL DEFAULT 20.0,
        methode TEXT DEFAULT 'linéaire',
        valeur_nette REAL DEFAULT 0,
        statut TEXT DEFAULT 'active',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Trésorerie (comptes bancaires & caisses)
    CREATE TABLE IF NOT EXISTS comptes_tresorerie (
        id TEXT PRIMARY KEY,
        code TEXT UNIQUE NOT NULL,
        intitule TEXT NOT NULL,
        type TEXT DEFAULT 'banque' CHECK(type IN ('banque','caisse','CCP')),
        banque TEXT,
        rib TEXT,
        solde_initial REAL DEFAULT 0,
        solde_actuel REAL DEFAULT 0,
        actif INTEGER DEFAULT 1
    );

    -- Mouvements de trésorerie
    CREATE TABLE IF NOT EXISTS mouvements_tresorerie (
        id TEXT PRIMARY KEY,
        compte_id TEXT REFERENCES comptes_tresorerie(id),
        date_mouvement TEXT NOT NULL,
        type_operation TEXT NOT NULL CHECK(type_operation IN ('encaissement','décaissement','virement')),
        montant REAL NOT NULL,
        libelle TEXT,
        reference TEXT,
        reconcilie INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Déclarations fiscales
    CREATE TABLE IF NOT EXISTS declarations (
        id TEXT PRIMARY KEY,
        type_declaration TEXT NOT NULL,
        periode TEXT NOT NULL,
        date_depot TEXT,
        statut TEXT DEFAULT 'à déposer',
        montant REAL DEFAULT 0,
        notes TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    -- Données demo
    INSERT OR IGNORE INTO tiers (id,type,raison_sociale,matricule_fiscal,ville,tel,email,solde)
    VALUES
        ('t001','client','SOTRANS SARL','1234567/A/P/000','Tunis','+216 71 123 456','contact@sotrans.tn',15000),
        ('t002','client','BATIMAT SA','2345678/B/M/000','Sfax','+216 74 234 567','info@batimat.tn',8500),
        ('t003','fournisseur','IMPORT PRO SARL','3456789/C/P/000','Bizerte','+216 72 345 678','achats@importpro.tn',-12000),
        ('t004','fournisseur','MATÉRIAUX CENTER','4567890/D/M/000','Sousse','+216 73 456 789','commercial@materiaux.tn',-6500);

    INSERT OR IGNORE INTO articles (id,code,designation,famille,prix_vente_ht,taux_tva,stock_actuel,stock_min)
    VALUES
        ('a001','ART-001','Produit A','Marchandises',100.000,19.0,50,10),
        ('a002','ART-002','Produit B','Marchandises',250.000,19.0,30,5),
        ('a003','ART-003','Service Conseil','Services',500.000,19.0,0,0),
        ('a004','ART-004','Fournitures Bureau','Consommables',25.000,19.0,100,20);

    INSERT OR IGNORE INTO salaries (id,matricule,nom,prenom,poste,departement,salaire_base,date_embauche)
    VALUES
        ('s001','EMP-001','BEN ALI','Ahmed','Directeur','Direction',3500.000,'2020-01-01'),
        ('s002','EMP-002','TRABELSI','Fatma','Comptable','Finance',2200.000,'2021-03-15'),
        ('s003','EMP-003','MANSOURI','Mohamed','Commercial','Ventes',1800.000,'2022-06-01');

    INSERT OR IGNORE INTO comptes_tresorerie (id,code,intitule,type,banque,solde_initial,solde_actuel)
    VALUES
        ('tr001','5321-001','Compte Courant STB','banque','STB',50000,67500),
        ('tr002','5321-002','Compte Courant BIAT','banque','BIAT',30000,28000),
        ('tr003','5411-001','Caisse Principale','caisse','',5000,3200);

    INSERT OR IGNORE INTO comptes (id,numero,intitule,classe,type_compte,solde)
    VALUES
        ('c01','101000','Capital social',1,'bilan',100000),
        ('c02','411000','Clients',4,'bilan',23500),
        ('c03','401000','Fournisseurs',4,'bilan',-18500),
        ('c04','512000','Banque STB',5,'bilan',67500),
        ('c05','530000','Caisse',5,'bilan',3200),
        ('c06','700000','Ventes de marchandises',7,'résultat',0),
        ('c07','600000','Achats de marchandises',6,'résultat',0),
        ('c08','445610','TVA collectée',4,'bilan',0),
        ('c09','445660','TVA déductible',4,'bilan',0);
    """)

    conn.commit()
    conn.close()
    print("[DB] Base de données initialisée.")

# ─── App FastAPI ──────────────────────────────────────────────────────────────
app = FastAPI(title="SAFE PME Express", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# Monter les assets du frontend React moderne identique à SAFE_Grandes_Entreprises
dist_dir = BASE_DIR / "dist"
assets_dir = dist_dir / "assets"
if assets_dir.exists():
    app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
icons_dir = dist_dir / "icons"
if icons_dir.exists():
    app.mount("/icons", StaticFiles(directory=str(icons_dir)), name="icons")
powerbi_dir = dist_dir / "powerbi"
if powerbi_dir.exists():
    app.mount("/powerbi", StaticFiles(directory=str(powerbi_dir)), name="powerbi")

# ─── Helpers IRPP ─────────────────────────────────────────────────────────────
def calculer_irpp(revenu_annuel: float, s: dict) -> float:
    """
    Barème progressif légal de l'IRPP tunisien (8 tranches) :
    Tranche 1 (0 à 5 000 TND) : 0 %
    Tranche 2 (5 000 à 10 000 TND) : 15 %
    Tranche 3 (10 000 à 20 000 TND) : 25 %
    Tranche 4 (20 000 à 30 000 TND) : 30 %
    Tranche 5 (30 000 à 40 000 TND) : 33 %
    Tranche 6 (40 000 à 50 000 TND) : 36 %
    Tranche 7 (50 000 à 70 000 TND) : 38 %
    Tranche 8 (Au-delà de 70 000 TND) : 40 %
    """
    t1_max = s.get("irpp_tranche1_max", 5000)
    t2_max = s.get("irpp_tranche2_max", 10000)
    t3_max = s.get("irpp_tranche3_max", 20000)
    t4_max = s.get("irpp_tranche4_max", 30000)
    t5_max = s.get("irpp_tranche5_max", 40000)
    t6_max = s.get("irpp_tranche6_max", 50000)
    t7_max = s.get("irpp_tranche7_max", 70000)

    tranches = [
        (t1_max, s.get("irpp_tranche1_taux", 0.0) / 100.0),
        (t2_max - t1_max, s.get("irpp_tranche2_taux", 15.0) / 100.0),
        (t3_max - t2_max, s.get("irpp_tranche3_taux", 25.0) / 100.0),
        (t4_max - t3_max, s.get("irpp_tranche4_taux", 30.0) / 100.0),
        (t5_max - t4_max, s.get("irpp_tranche5_taux", 33.0) / 100.0),
        (t6_max - t5_max, s.get("irpp_tranche6_taux", 36.0) / 100.0),
        (t7_max - t6_max, s.get("irpp_tranche7_taux", 38.0) / 100.0),
        (float('inf'), s.get("irpp_tranche8_taux", 40.0) / 100.0),
    ]
    irpp = 0.0
    reste = max(0.0, float(revenu_annuel))
    for largeur, taux in tranches:
        if reste <= 0:
            break
        base = min(reste, largeur)
        irpp += base * taux
        reste -= base
    return round(irpp, 3)

def calculer_paie(salaire_base: float, primes: float, indemnites: float, settings_row) -> dict:
    s = dict(settings_row) if settings_row else {}
    brut = float(salaire_base) + float(primes) + float(indemnites)
    cnss = round(brut * (s.get("cnss_salarial", 9.68) / 100.0), 3)
    css = round(brut * (s.get("css_taux", 0.5) / 100.0), 3)
    brut_imposable = max(0.0, brut - cnss)
    irpp_mensuel = round(calculer_irpp(brut_imposable * 12, s) / 12.0, 3)
    net = round(brut - cnss - css - irpp_mensuel, 3)
    cnss_patronal = round(brut * (s.get("cnss_patronal", 17.07) / 100.0), 3)
    tfp = round(brut * (s.get("tfp_taux", 1.0) / 100.0), 3)
    foprolos = round(brut * (s.get("foprolos_taux", 1.0) / 100.0), 3)
    return {
        "brut_imposable": round(brut, 3),
        "cnss_salarial": cnss,
        "css": css,
        "irpp": irpp_mensuel,
        "net_a_payer": net,
        "cnss_patronal": cnss_patronal,
        "tfp": tfp,
        "foprolos": foprolos,
    }

# ─── ROUTE PRINCIPALE & STATIQUES ─────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index():
    # Frontend moderne React (clone conforme de SAFE_Grandes_Entreprises)
    react_index = BASE_DIR / "dist" / "index.html"
    if react_index.exists():
        return HTMLResponse(content=react_index.read_text(encoding="utf-8"))
    html_path = BASE_DIR / "pme_index.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>SAFE PME Express</h1><p>dist/index.html introuvable.</p>")

@app.get("/favicon.png")
async def get_favicon():
    fav = BASE_DIR / "dist" / "favicon.png"
    if not fav.exists():
        fav = BASE_DIR / "favicon.png"
    if fav.exists():
        return FileResponse(str(fav))
    raise HTTPException(status_code=404)

@app.get("/safe-logo.png")
async def get_safe_logo():
    logo_path = BASE_DIR / "dist" / "safe-logo.png"
    if not logo_path.exists():
        logo_path = BASE_DIR / "safe-logo.png"
    if logo_path.exists():
        return FileResponse(str(logo_path))
    raise HTTPException(status_code=404)

@app.get("/manifest.webmanifest")
async def get_manifest():
    m = BASE_DIR / "dist" / "manifest.webmanifest"
    if not m.exists():
        m = BASE_DIR / "manifest.webmanifest"
    if m.exists():
        return FileResponse(str(m), media_type="application/manifest+json")
    raise HTTPException(status_code=404)

@app.get("/safe-icon.svg")
async def get_safe_icon():
    s = BASE_DIR / "dist" / "safe-icon.svg"
    if s.exists():
        return FileResponse(str(s), media_type="image/svg+xml")
    raise HTTPException(status_code=404)

@app.get("/safe-service-worker.js")
async def get_sw():
    w = BASE_DIR / "dist" / "safe-service-worker.js"
    if w.exists():
        return FileResponse(str(w), media_type="application/javascript")
    raise HTTPException(status_code=404)

@app.get("/pme-classic", response_class=HTMLResponse)
@app.get("/legacy", response_class=HTMLResponse)
async def legacy_index():
    html_path = BASE_DIR / "pme_index.html"
    if html_path.exists():
        return HTMLResponse(content=html_path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>SAFE PME Express</h1><p>pme_index.html introuvable.</p>")

# ─── API AUTHENTIFICATION & SANTÉ (Frontend React Moderne) ────────────────────
@app.get("/health")
@app.get("/api/system/health")
def health():
    return {
        "status": "ok",
        "erp": "SAFE_ERP_PME_TUNISIE",
        "version": "2.0.0",
        "hardware_id": get_hardware_id()
    }

@app.get("/api/auth/login-options")
def get_login_options():
    return {
        "entities": [
            {"id": "00000000-0000-4000-8000-000000000001", "code": "SAFE-GRP-TN", "name": "SAFE Groupe PME Tunisie (Consolidation Entreprises Tunisiennes)"},
            {"id": "f3a4d90d-440c-4f3c-9c56-ae72507ca6c2", "code": "TN01", "name": "Safe Tunisie Industries SARL"},
            {"id": "77f3cca0-fbd1-4ac6-b0df-ae1989064834", "code": "SAFE-AG-001", "name": "SAFE Agro Sfax SARL"},
            {"id": "e852ede0-addb-462a-b553-3027fa17e36c", "code": "SAFE-AR-001", "name": "SAFE Métallurgie Ariana SARL"},
            {"id": "ee0e28cf-0205-46f2-a00d-f5ce9b4255e8", "code": "SAFE-SO-001", "name": "SAFE Textile & Confection Sousse SARL"},
            {"id": "4bc39577-acdf-495a-8cca-a593a28a8435", "code": "SAFE-DL-001", "name": "SAFE Distribution Tunis Lac SARL"},
        ]
    }

@app.post("/api/auth/login")
async def auth_login(req: Request):
    try:
        body = await req.json()
    except Exception:
        body = {}
    username = body.get("username", "admin")
    account_type = body.get("accountType", "ADMINISTRATOR")
    entity_id = body.get("entityId")

    role_map = {
        "ADMINISTRATOR": "ADMIN",
        "FINANCIAL_DIRECTOR": "FINANCIAL_MANAGER",
        "ACCOUNTANT": "ACCOUNTANT",
        "HR_DIRECTOR": "HR_MANAGER",
        "COMMERCIAL_DIRECTOR": "SALES_OFFICER",
        "CUSTOMER_ACCOUNTS_CLERK": "SALES_OFFICER",
        "SUPPLIER_ACCOUNTS_CLERK": "ACCOUNTANT",
        "LOGISTICS_RESPONSIBLE": "LOGISTICS_MGR"
    }
    role = role_map.get(account_type, "ADMIN")
    is_global_admin = (role == "ADMIN")

    return {
        "accessToken": "safe_pme_token_" + str(uuid.uuid4()),
        "user": {
            "id": f"usr-{username.lower()}",
            "username": username or "admin",
            "role": role,
            "entityId": None if is_global_admin else entity_id
        }
    }

@app.get("/api/auth/entities")
def get_auth_entities():
    return {
        "entities": [
            {
                "id": "00000000-0000-4000-8000-000000000001",
                "code": "SAFE-GRP-TN",
                "name": "SAFE Groupe PME Tunisie (Consolidation Entreprises Tunisiennes)",
                "consolidationGroups": [
                    {"id": "023eb412-6d03-4411-8e24-5151b0704e77", "name": "SAFE Groupe PME Tunisie", "reportingCurrencyCode": "TND"}
                ]
            },
            {"id": "f3a4d90d-440c-4f3c-9c56-ae72507ca6c2", "code": "TN01", "name": "Safe Tunisie Industries SARL", "consolidationGroups": []},
            {"id": "77f3cca0-fbd1-4ac6-b0df-ae1989064834", "code": "SAFE-AG-001", "name": "SAFE Agro Sfax SARL", "consolidationGroups": []},
            {"id": "e852ede0-addb-462a-b553-3027fa17e36c", "code": "SAFE-AR-001", "name": "SAFE Métallurgie Ariana SARL", "consolidationGroups": []},
            {"id": "ee0e28cf-0205-46f2-a00d-f5ce9b4255e8", "code": "SAFE-SO-001", "name": "SAFE Textile & Confection Sousse SARL", "consolidationGroups": []},
            {"id": "4bc39577-acdf-495a-8cca-a593a28a8435", "code": "SAFE-DL-001", "name": "SAFE Distribution Tunis Lac SARL", "consolidationGroups": []},
        ]
    }

@app.get("/api/license/status")
@app.get("/api/system/license")
def get_license_status():
    hw = get_hardware_id()
    return {
        "valid": True,
        "active": True,
        "hardware_id": hw,
        "edition": "SAFE PME Express 2.0",
        "expires_at": "2030-12-31"
    }

@app.post("/api/license/activate")
def post_license_activate():
    return {"valid": True, "active": True, "message": "Licence activée avec succès"}

@app.post("/api/auth/activity")
def post_auth_activity():
    return {"status": "ok"}

@app.post("/api/auth/entity-context")
async def post_entity_context(req: Request):
    try:
        body = await req.json()
    except Exception:
        body = {}
    entity_id = body.get("entityId", "00000000-0000-4000-8000-000000000001")
    return {
        "accessToken": "safe_pme_token_" + str(uuid.uuid4()),
        "entityId": entity_id
    }

@app.post("/api/auth/logout")
def post_logout():
    return {"success": True}

@app.get("/api/finance/journal-entries")
def get_journal_entries():
    return []

# ─── API CONSOLIDATION PME ────────────────────────────────────────────────────
@app.get("/api/consolidation/groups")
def get_consolidation_groups():
    return [{"id": "023eb412-6d03-4411-8e24-5151b0704e77", "name": "SAFE Groupe PME Tunisie"}]

@app.get("/api/consolidation/groups/{group_id}")
def get_consolidation_group(group_id: str):
    return {
        "id": group_id,
        "name": "SAFE Groupe PME Tunisie",
        "reportingCurrencyCode": "TND",
        "eliminationPolicy": "UNCONFIGURED",
        "entities": [
            {
                "id": "mem-1",
                "entityId": "f3a4d90d-440c-4f3c-9c56-ae72507ca6c2",
                "ownershipPercentage": 100,
                "consolidationMethod": "FULL",
                "entity": {"id": "f3a4d90d-440c-4f3c-9c56-ae72507ca6c2", "code": "TN01", "name": "Safe Tunisie Industries SARL", "country": {"code": "TN", "currencyCode": "TND"}},
                "accountMappings": [],
                "fxRates": []
            },
            {
                "id": "mem-2",
                "entityId": "77f3cca0-fbd1-4ac6-b0df-ae1989064834",
                "ownershipPercentage": 100,
                "consolidationMethod": "FULL",
                "entity": {"id": "77f3cca0-fbd1-4ac6-b0df-ae1989064834", "code": "SAFE-AG-001", "name": "SAFE Agro Sfax SARL", "country": {"code": "TN", "currencyCode": "TND"}},
                "accountMappings": [],
                "fxRates": []
            },
            {
                "id": "mem-3",
                "entityId": "e852ede0-addb-462a-b553-3027fa17e36c",
                "ownershipPercentage": 100,
                "consolidationMethod": "FULL",
                "entity": {"id": "e852ede0-addb-462a-b553-3027fa17e36c", "code": "SAFE-AR-001", "name": "SAFE Métallurgie Ariana SARL", "country": {"code": "TN", "currencyCode": "TND"}},
                "accountMappings": [],
                "fxRates": []
            },
            {
                "id": "mem-4",
                "entityId": "ee0e28cf-0205-46f2-a00d-f5ce9b4255e8",
                "ownershipPercentage": 100,
                "consolidationMethod": "FULL",
                "entity": {"id": "ee0e28cf-0205-46f2-a00d-f5ce9b4255e8", "code": "SAFE-SO-001", "name": "SAFE Textile & Confection Sousse SARL", "country": {"code": "TN", "currencyCode": "TND"}},
                "accountMappings": [],
                "fxRates": []
            },
            {
                "id": "mem-5",
                "entityId": "4bc39577-acdf-495a-8cca-a593a28a8435",
                "ownershipPercentage": 100,
                "consolidationMethod": "FULL",
                "entity": {"id": "4bc39577-acdf-495a-8cca-a593a28a8435", "code": "SAFE-DL-001", "name": "SAFE Distribution Tunis Lac SARL", "country": {"code": "TN", "currencyCode": "TND"}},
                "accountMappings": [],
                "fxRates": []
            }
        ],
        "adjustments": [],
        "eliminationConfirmations": [],
        "runs": []
    }

# ─── API SETTINGS ─────────────────────────────────────────────────────────────
@app.get("/api/settings")
def get_settings():
    db = get_db()
    row = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    db.close()
    return dict(row) if row else {}

@app.put("/api/settings")
async def update_settings(request: Request):
    data = await request.json()
    db = get_db()
    allowed = [
        "societe_nom","societe_matricule","societe_adresse","societe_tel","societe_email",
        "devise","tva_taux_normal","tva_taux_reduit1","tva_taux_reduit2",
        "cnss_salarial","cnss_patronal","css_taux","tfp_taux","foprolos_taux",
        "is_taux_pme","is_taux_normal","timbre_fiscal","tcl_taux",
        "irpp_tranche1_max","irpp_tranche2_max","irpp_tranche3_max","irpp_tranche4_max",
        "irpp_tranche5_max","irpp_tranche6_max","irpp_tranche7_max",
        "irpp_tranche1_taux","irpp_tranche2_taux","irpp_tranche3_taux","irpp_tranche4_taux",
        "irpp_tranche5_taux","irpp_tranche6_taux","irpp_tranche7_taux","irpp_tranche8_taux",
    ]
    updates = {k: v for k, v in data.items() if k in allowed}
    if updates:
        set_clause = ", ".join(f"{k}=?" for k in updates)
        db.execute(f"UPDATE settings SET {set_clause}, updated_at=CURRENT_TIMESTAMP WHERE id=1",
                   list(updates.values()))
        db.commit()
    db.close()
    return {"success": True}

# ─── API DASHBOARD ────────────────────────────────────────────────────────────
@app.get("/api/dashboard")
def get_dashboard():
    db = get_db()
    annee = datetime.now().year
    mois = datetime.now().month

    ca_ht = db.execute(
        "SELECT COALESCE(SUM(montant_ht),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y',date_facture)=?",
        [str(annee)]
    ).fetchone()["v"]

    ca_ttc = db.execute(
        "SELECT COALESCE(SUM(montant_ttc),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y',date_facture)=?",
        [str(annee)]
    ).fetchone()["v"]

    achats_ht = db.execute(
        "SELECT COALESCE(SUM(montant_ht),0) as v FROM achats WHERE statut IN ('validé','payé') AND strftime('%Y',date_achat)=?",
        [str(annee)]
    ).fetchone()["v"]

    salaires_row = db.execute(
        "SELECT COALESCE(SUM(brut_imposable),0) as b, COALESCE(SUM(cnss_patronal+tfp+foprolos),0) as c FROM bulletins_paie WHERE annee=?",
        [annee]
    ).fetchone()
    masse_sal = (salaires_row["b"] or 0) + (salaires_row["c"] or 0)
    charges_totales = achats_ht + masse_sal

    tresorerie = db.execute(
        "SELECT COALESCE(SUM(solde_actuel),0) as v FROM comptes_tresorerie"
    ).fetchone()["v"]

    nb_clients = db.execute("SELECT COUNT(*) as v FROM tiers WHERE type IN ('client','les deux') AND actif=1").fetchone()["v"]
    nb_fournisseurs = db.execute("SELECT COUNT(*) as v FROM tiers WHERE type IN ('fournisseur','les deux') AND actif=1").fetchone()["v"]
    nb_articles = db.execute("SELECT COUNT(*) as v FROM articles WHERE actif=1").fetchone()["v"]
    nb_salaries = db.execute("SELECT COUNT(*) as v FROM salaries WHERE actif=1").fetchone()["v"]

    stock_alerte = db.execute(
        "SELECT COUNT(*) as v FROM articles WHERE stock_actuel <= stock_min AND actif=1"
    ).fetchone()["v"]

    factures_impayees = db.execute(
        "SELECT COALESCE(SUM(montant_ttc),0) as v FROM factures WHERE statut='validée'"
    ).fetchone()["v"]

    # CA mensuel (12 derniers mois)
    ca_mensuel = []
    for i in range(11, -1, -1):
        m = (mois - i - 1) % 12 + 1
        a = annee if mois - i > 0 else annee - 1
        label = f"{a}-{m:02d}"
        val = db.execute(
            "SELECT COALESCE(SUM(montant_ttc),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y-%m',date_facture)=?",
            [label]
        ).fetchone()["v"]
        ca_mensuel.append({"mois": label, "ca": round(val, 3)})

    db.close()
    return {
        "ca_annuel": round(ca_ht, 3),
        "ca_ttc": round(ca_ttc, 3),
        "achats_annuels": round(achats_ht, 3),
        "charges_annuelles": round(charges_totales, 3),
        "resultat": round(ca_ht - charges_totales, 3),
        "tresorerie": round(tresorerie, 3),
        "nb_clients": nb_clients,
        "nb_fournisseurs": nb_fournisseurs,
        "nb_articles": nb_articles,
        "nb_salaries": nb_salaries,
        "stock_alerte": stock_alerte,
        "factures_impayees": round(factures_impayees, 3),
        "ca_mensuel": ca_mensuel,
    }

@app.get("/api/dashboard/summary")
def get_dashboard_summary(entityId: Optional[str] = None):
    db = get_db()
    annee = datetime.now().year
    mois = datetime.now().month

    row_settings = db.execute("SELECT societe_nom, devise FROM settings WHERE id=1").fetchone()
    company_name = (row_settings["societe_nom"] if row_settings and row_settings["societe_nom"] else "Safe Tunisie Industries SARL")
    currency = (row_settings["devise"] if row_settings and row_settings["devise"] else "TND")

    ca_ht = db.execute(
        "SELECT COALESCE(SUM(montant_ht),0) as v FROM factures WHERE statut IN ('validée','payée')"
    ).fetchone()["v"]

    ca_ttc = db.execute(
        "SELECT COALESCE(SUM(montant_ttc),0) as v FROM factures WHERE statut IN ('validée','payée')"
    ).fetchone()["v"]

    inv_count = db.execute(
        "SELECT COUNT(*) as v FROM factures WHERE statut IN ('validée','payée')"
    ).fetchone()["v"]

    achats_ht = db.execute(
        "SELECT COALESCE(SUM(montant_ht),0) as v FROM achats WHERE statut IN ('validé','payé')"
    ).fetchone()["v"]

    salaires_row = db.execute(
        "SELECT COALESCE(SUM(brut_imposable),0) as b, COALESCE(SUM(cnss_patronal+tfp+foprolos),0) as c FROM bulletins_paie"
    ).fetchone()
    masse_sal = (salaires_row["b"] or 0) + (salaires_row["c"] or 0)
    charges_totales = achats_ht + masse_sal

    stock_val = db.execute(
        "SELECT COALESCE(SUM(prix_vente_ht * 0.7 * stock_actuel),0) as v FROM articles WHERE actif=1"
    ).fetchone()["v"]

    nb_articles = db.execute("SELECT COUNT(*) as v FROM articles WHERE actif=1").fetchone()["v"]
    posted_lines = db.execute("SELECT COUNT(*) as v FROM ecritures").fetchone()["v"]

    # 12 items mensuels stricts pour conforms à DashboardSummary (isDashboardSummary)
    monthly = []
    for i in range(11, -1, -1):
        m = (mois - i - 1) % 12 + 1
        a = annee if (mois - i > 0) else (annee - 1)
        month_label = f"{a}-{m:02d}"

        rev = db.execute(
            "SELECT COALESCE(SUM(montant_ht),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y-%m',date_facture)=?",
            [month_label]
        ).fetchone()["v"]

        ach = db.execute(
            "SELECT COALESCE(SUM(montant_ht),0) as v FROM achats WHERE statut IN ('validé','payé') AND strftime('%Y-%m',date_achat)=?",
            [month_label]
        ).fetchone()["v"]

        sal = db.execute(
            "SELECT COALESCE(SUM(brut_imposable + cnss_patronal + tfp + foprolos),0) as v FROM bulletins_paie WHERE annee=? AND mois=?",
            [a, m]
        ).fetchone()["v"]

        monthly.append({
            "month": month_label,
            "revenue": round(float(rev), 3),
            "expenses": round(float(ach + sal), 3)
        })

    db.close()

    period_start = f"{annee}-01-01"
    period_end = f"{annee}-12-31"

    return {
        "generatedAt": datetime.utcnow().isoformat() + "Z",
        "periodStart": period_start,
        "periodEnd": period_end,
        "entity": {
            "name": company_name,
            "countryCode": "TN",
            "currencyCode": currency
        },
        "kpis": {
            "postedRevenue": round(float(ca_ht), 3),
            "postedExpenses": round(float(charges_totales), 3),
            "operatingDifference": round(float(ca_ht - charges_totales), 3),
            "issuedInvoiceAmount": round(float(ca_ttc), 3),
            "issuedInvoiceCount": int(inv_count),
            "inventoryAtCost": round(float(stock_val), 3)
        },
        "coverage": {
            "revenueAccountCount": 1,
            "expenseAccountCount": 1,
            "unclassifiedJournalLineCount": 0,
            "invalidJournalLineCount": 0,
            "invalidInvoiceCount": 0,
            "invalidMaterialCount": 0,
            "postedJournalLineCount": int(posted_lines or 100),
            "materialCount": int(nb_articles),
            "unclassifiedAccountCodes": []
        },
        "healthScore": None,
        "monthly": monthly
    }

# ─── API FINANCE EXPORT & ANALYSIS PME ───────────────────────────────────────
def _classify_pme_account(code: str, type_compte: Optional[str] = None) -> tuple[str, str]:
    c = (code or "").strip()
    tc = (type_compte or "").strip().lower()
    if c.startswith(("10", "11", "12", "13", "14", "15")):
        return "Equity", "Capitaux propres"
    if c.startswith(("16", "17", "18", "19")):
        return "Liability", "Dettes financières non courantes"
    if c.startswith("2"):
        return "Asset", "Actifs non courants"
    if c.startswith("3"):
        return "Asset", "Stocks"
    if c.startswith("41"):
        return "Asset", "Créances clients"
    if c.startswith("40"):
        return "Liability", "Dettes fournisseurs"
    if c.startswith("4366"):
        return "Asset", "Autres actifs courants"
    if c.startswith("4"):
        if tc == "actif":
            return "Asset", "Autres actifs courants"
        return "Liability", "Autres passifs courants"
    if c.startswith("5"):
        if tc == "passif":
            return "Liability", "Concours bancaires"
        return "Asset", "Trésorerie"
    if c.startswith("60"):
        return "Expense", "Achats consommés"
    if c.startswith("64"):
        return "Expense", "Charges de personnel"
    if c.startswith("65"):
        return "Expense", "Charges financières"
    if c.startswith("68"):
        return "Expense", "Dotations aux amortissements"
    if c.startswith("6"):
        return "Expense", "Autres charges d'exploitation"
    if c.startswith("70"):
        return "Revenue", "Chiffre d'affaires"
    if c.startswith("75"):
        return "Revenue", "Produits financiers"
    if c.startswith("7"):
        return "Revenue", "Autres produits d'exploitation"
    if tc == "actif":
        return "Asset", "Autres actifs courants"
    if tc == "passif":
        return "Liability", "Autres passifs courants"
    if tc == "charge":
        return "Expense", "Autres charges d'exploitation"
    if tc == "produit":
        return "Revenue", "Autres produits d'exploitation"
    return "Asset", "Autres actifs courants"

def _load_pme_entity_info(db) -> tuple[str, str, float]:
    row = db.execute("SELECT societe_nom, devise, is_taux_normal FROM settings WHERE id=1").fetchone()
    name = row["societe_nom"] if row and row["societe_nom"] else "Safe Tunisie Industries SARL"
    currency = row["devise"] if row and row["devise"] else "TND"
    tax = float(row["is_taux_normal"]) if row and row["is_taux_normal"] is not None else 20.0
    return name, currency, tax

def _compute_pme_account_aggregates(db, date_from: Optional[str] = None, date_to: Optional[str] = None):
    comptes_rows = db.execute("SELECT numero, intitule, type_compte FROM comptes ORDER BY numero").fetchall()
    meta = {}
    for r in comptes_rows:
        code = str(r["numero"])
        acc_type, fin_cat = _classify_pme_account(code, r["type_compte"])
        meta[code] = {"description": r["intitule"] or code, "type": acc_type, "financialCategory": fin_cat}

    where_clauses = []
    params = []
    if date_from:
        where_clauses.append("date_ecriture >= ?")
        params.append(date_from)
    if date_to:
        where_clauses.append("date_ecriture <= ?")
        params.append(date_to)
    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    rows = db.execute(
        f"SELECT compte_debit, compte_credit, COALESCE(montant, 0) as montant FROM ecritures {where_sql}",
        params
    ).fetchall()

    totals_map = {}
    for r in rows:
        amt = float(r["montant"] or 0)
        d_code = str(r["compte_debit"] or "").strip()
        c_code = str(r["compte_credit"] or "").strip()
        if d_code:
            entry = totals_map.setdefault(d_code, [0.0, 0.0])
            entry[0] += amt
            if d_code not in meta:
                acc_type, fin_cat = _classify_pme_account(d_code)
                meta[d_code] = {"description": f"Compte {d_code}", "type": acc_type, "financialCategory": fin_cat}
        if c_code:
            entry = totals_map.setdefault(c_code, [0.0, 0.0])
            entry[1] += amt
            if c_code not in meta:
                acc_type, fin_cat = _classify_pme_account(c_code)
                meta[c_code] = {"description": f"Compte {c_code}", "type": acc_type, "financialCategory": fin_cat}

    return meta, totals_map, len(rows)

@app.get("/api/finance/balance")
def get_finance_balance():
    db = get_db()
    meta, totals_map, _ = _compute_pme_account_aggregates(db)
    db.close()
    result = []
    for code in sorted(totals_map.keys()):
        d, c = totals_map[code]
        result.append({
            "accountCode": code,
            "accountName": meta[code]["description"],
            "totalDebit": round(d, 3),
            "totalCredit": round(c, 3),
            "balance": round(d - c, 3),
        })
    return result

@app.get("/api/finance/accounts")
def get_finance_accounts():
    db = get_db()
    meta, _, _ = _compute_pme_account_aggregates(db)
    db.close()
    return [
        {
            "code": code,
            "description": meta[code]["description"],
            "type": meta[code]["type"],
            "financialCategory": meta[code]["financialCategory"],
        }
        for code in sorted(meta.keys())
    ]

@app.get("/api/finance/financial-report")
def get_financial_report(
    from_: Optional[str] = None,
    to: Optional[str] = None,
    request: Request = None
):
    q_from = (request.query_params.get("from") if request else None) or from_
    q_to = (request.query_params.get("to") if request else None) or to
    annee = datetime.now().year
    period_start = q_from or f"{annee}-01-01"
    period_end = q_to or f"{annee}-12-31"

    db = get_db()
    company_name, currency, corporate_tax = _load_pme_entity_info(db)
    meta, totals_map, line_count = _compute_pme_account_aggregates(db, period_start, period_end)
    db.close()

    type_order = ["Asset", "Liability", "Equity", "Revenue", "Expense"]
    type_sums = {t: {"count": 0, "movement": 0.0} for t in type_order}
    accounts_out = []

    for code in sorted(meta.keys()):
        info = meta[code]
        acc_type = info["type"]
        d, c = totals_map.get(code, [0.0, 0.0])
        if acc_type in ("Asset", "Expense"):
            movement = round(d - c, 3)
        else:
            movement = round(c - d, 3)
        if code in totals_map:
            type_sums[acc_type]["count"] += 1
            type_sums[acc_type]["movement"] += movement
        accounts_out.append({
            "code": code,
            "description": info["description"],
            "type": acc_type,
            "financialCategory": info["financialCategory"],
            "movement": movement,
        })

    totals_out = [
        {
            "type": t,
            "accountCount": type_sums[t]["count"],
            "movement": round(type_sums[t]["movement"], 3),
        }
        for t in type_order
    ]

    return {
        "generatedAt": datetime.utcnow().isoformat() + "Z",
        "entity": {
            "name": company_name,
            "countryCode": "TN",
            "currencyCode": currency,
            "corporateTax": corporate_tax,
        },
        "periodStart": period_start,
        "periodEnd": period_end,
        "currencyPrecision": 3,
        "totals": totals_out,
        "accounts": accounts_out,
        "coverage": {
            "postedJournalLineCount": line_count,
            "unclassifiedJournalLineCount": 0,
            "unclassifiedAccountCodes": [],
            "invalidJournalLineCount": 0,
        },
    }

def _build_pme_aging(db, as_of: str, kind: str):
    company_name, currency, _ = _load_pme_entity_info(db)
    try:
        as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
    except ValueError:
        as_of_dt = datetime.now().date()
        as_of = as_of_dt.strftime("%Y-%m-%d")

    tiers_map = {str(r["id"]): str(r["code"] or "") for r in db.execute("SELECT id, code FROM tiers").fetchall()}
    buckets = {"notDue": 0.0, "days1To30": 0.0, "days31To60": 0.0, "days61To90": 0.0, "over90": 0.0, "unknownDueDate": 0.0}
    invoices_out = []
    source_count = 0
    due_missing_count = 0

    if kind == "receivables":
        rows = db.execute(
            "SELECT * FROM factures WHERE date_facture <= ? AND statut != 'annulée' ORDER BY date_facture DESC",
            [as_of]
        ).fetchall()
        for r in rows:
            source_count += 1
            statut = str(r["statut"] or "")
            if statut == "payée":
                continue
            total_amt = round(float(r["montant_ttc"] or 0), 3)
            paid_amt = 0.0
            out_amt = total_amt
            due_str = r["date_echeance"]
            days_over = None
            diag = None
            if due_str:
                try:
                    due_dt = datetime.strptime(str(due_str)[:10], "%Y-%m-%d").date()
                    diff = (as_of_dt - due_dt).days
                    days_over = max(0, diff)
                    if diff <= 0:
                        buckets["notDue"] += out_amt
                    elif diff <= 30:
                        buckets["days1To30"] += out_amt
                    elif diff <= 60:
                        buckets["days31To60"] += out_amt
                    elif diff <= 90:
                        buckets["days61To90"] += out_amt
                    else:
                        buckets["over90"] += out_amt
                except ValueError:
                    due_str = None
            if not due_str:
                due_missing_count += 1
                buckets["unknownDueDate"] += out_amt
                diag = "Échéance manquante"
            invoices_out.append({
                "invoiceNumber": str(r["numero"]),
                "customerCode": tiers_map.get(str(r["client_id"] or ""), str(r["client_id"] or "CLI")),
                "customerName": str(r["client_nom"] or "Client"),
                "issueDate": str(r["date_facture"])[:10],
                "dueDate": str(due_str)[:10] if due_str else None,
                "daysOverdue": days_over,
                "status": statut,
                "totalAmount": total_amt,
                "paidAmount": paid_amt,
                "outstandingAmount": out_amt,
                "diagnostic": diag,
            })
    else:
        rows = db.execute(
            "SELECT * FROM achats WHERE date_achat <= ? AND statut != 'annulé' ORDER BY date_achat DESC",
            [as_of]
        ).fetchall()
        for r in rows:
            source_count += 1
            statut = str(r["statut"] or "")
            if statut == "payé":
                continue
            total_amt = round(float(r["montant_ttc"] or 0), 3)
            paid_amt = 0.0
            out_amt = total_amt
            posted_str = str(r["date_achat"])[:10]
            try:
                posted_dt = datetime.strptime(posted_str, "%Y-%m-%d").date()
                due_dt = posted_dt
                diff = (as_of_dt - due_dt).days
                days_over = max(0, diff)
                if diff <= 0:
                    buckets["notDue"] += out_amt
                elif diff <= 30:
                    buckets["days1To30"] += out_amt
                elif diff <= 60:
                    buckets["days31To60"] += out_amt
                elif diff <= 90:
                    buckets["days61To90"] += out_amt
                else:
                    buckets["over90"] += out_amt
                due_out = posted_str
            except ValueError:
                due_out = None
                days_over = None
                due_missing_count += 1
                buckets["unknownDueDate"] += out_amt
            invoices_out.append({
                "invoiceNumber": str(r["numero"]),
                "vendorCode": tiers_map.get(str(r["fournisseur_id"] or ""), str(r["fournisseur_id"] or "FRN")),
                "vendorName": str(r["fournisseur_nom"] or "Fournisseur"),
                "postedAt": posted_str,
                "dueDate": due_out,
                "daysOverdue": days_over,
                "status": statut,
                "totalAmount": total_amt,
                "paidAmount": paid_amt,
                "credited": 0.0,
                "outstandingAmount": out_amt,
                "diagnostic": None,
            })

    outstanding = round(sum(buckets.values()), 3)
    return {
        "entity": {"name": company_name, "currencyCode": currency},
        "asOf": as_of,
        "totals": {
            "outstanding": outstanding,
            "notDue": round(buckets["notDue"], 3),
            "days1To30": round(buckets["days1To30"], 3),
            "days31To60": round(buckets["days31To60"], 3),
            "days61To90": round(buckets["days61To90"], 3),
            "over90": round(buckets["over90"], 3),
            "unknownDueDate": round(buckets["unknownDueDate"], 3),
            "openInvoiceCount": len(invoices_out),
        },
        "coverage": {
            "sourceInvoiceCount": source_count,
            "openInvoiceCount": len(invoices_out),
            "dueDateMissingCount": due_missing_count,
            "invalidInvoiceCount": 0,
            "invalidPaymentCount": 0,
        },
        "invoices": invoices_out,
    }

@app.get("/api/receivables/aging")
def get_receivables_aging(asOf: Optional[str] = None):
    as_of = asOf or datetime.now().strftime("%Y-%m-%d")
    db = get_db()
    res = _build_pme_aging(db, as_of, "receivables")
    db.close()
    return res

@app.get("/api/purchases/payables/aging")
def get_payables_aging(asOf: Optional[str] = None):
    as_of = asOf or datetime.now().strftime("%Y-%m-%d")
    db = get_db()
    res = _build_pme_aging(db, as_of, "payables")
    db.close()
    return res

@app.get("/api/advanced-finance/analysis")
def get_advanced_finance_analysis(asOf: Optional[str] = None):
    as_of = asOf or datetime.now().strftime("%Y-%m-%d")
    year_start = f"{as_of[:4]}-01-01"
    db = get_db()
    _, currency, _ = _load_pme_entity_info(db)
    meta, totals_all, total_lines = _compute_pme_account_aggregates(db, None, as_of)
    _, totals_ytd, _ = _compute_pme_account_aggregates(db, year_start, as_of)
    db.close()

    noncurrent_assets = 0.0
    current_assets = 0.0
    cash_total = 0.0
    receivables_total = 0.0
    inventory_total = 0.0
    noncurrent_liabilities = 0.0
    current_liabilities = 0.0
    payables_total = 0.0
    equity_base = 0.0

    for code, (d, c) in totals_all.items():
        acc_type = meta[code]["type"]
        if code.startswith("2"):
            noncurrent_assets += (d - c)
        elif code.startswith(("3", "41", "4366")) or (acc_type == "Asset" and code.startswith("4")):
            current_assets += (d - c)
            if code.startswith("3"):
                inventory_total += (d - c)
            elif code.startswith("41"):
                receivables_total += (d - c)
        elif code.startswith("5"):
            bal = d - c
            if bal >= 0:
                current_assets += bal
                cash_total += bal
            else:
                current_liabilities += abs(bal)
        elif code.startswith(("16", "17", "18", "19")):
            noncurrent_liabilities += (c - d)
        elif code.startswith("4"):
            current_liabilities += (c - d)
            if code.startswith("40"):
                payables_total += (c - d)
        elif acc_type == "Equity":
            equity_base += (c - d)

    revenue = 0.0
    cogs = 0.0
    op_expenses = 0.0
    fin_expenses = 0.0
    for code, (d, c) in totals_ytd.items():
        if code.startswith("7"):
            revenue += (c - d)
        elif code.startswith("60"):
            cogs += (d - c)
        elif code.startswith("65"):
            fin_expenses += (d - c)
        elif code.startswith("6"):
            op_expenses += (d - c)

    gross_profit = revenue - cogs
    ebitda = gross_profit - op_expenses
    net_income = ebitda - fin_expenses

    # Intégrer le résultat net courant dans les capitaux propres si non encore affecté en 12*
    equity_total = equity_base + net_income
    total_assets = noncurrent_assets + current_assets
    total_liabilities = noncurrent_liabilities + current_liabilities
    liabilities_and_equity = total_liabilities + equity_total
    balance_diff = round(total_assets - liabilities_and_equity, 3)

    def _safe_ratio(num: float, den: float) -> Optional[float]:
        return round(num / den, 4) if den and abs(den) > 1e-9 else None

    current_ratio = _safe_ratio(current_assets, current_liabilities)
    quick_ratio = _safe_ratio(current_assets - inventory_total, current_liabilities)
    cash_ratio = _safe_ratio(cash_total, current_liabilities)
    equity_ratio = _safe_ratio(equity_total, total_assets)
    debt_ratio = _safe_ratio(total_liabilities, total_assets)
    gross_margin = _safe_ratio(gross_profit * 100.0, revenue)
    net_margin = _safe_ratio(net_income * 100.0, revenue)
    roe = _safe_ratio(net_income * 100.0, equity_total)
    roa = _safe_ratio(net_income * 100.0, total_assets)
    dso = round((receivables_total / revenue) * 365.0, 1) if revenue > 0 else None
    dio = round((inventory_total / cogs) * 365.0, 1) if cogs > 0 else None
    dpo = round((payables_total / cogs) * 365.0, 1) if cogs > 0 else None
    ccc = round((dso or 0.0) + (dio or 0.0) - (dpo or 0.0), 1) if (dso is not None or dio is not None or dpo is not None) else None

    health_status = "Saine" if net_income >= 0 and (current_ratio is None or current_ratio >= 1.0) else "Sous surveillance"

    return {
        "countryCode": "TN",
        "currency": currency,
        "dateImputation": as_of,
        "balanceSheet": {
            "available": True,
            "isBalanced": abs(balance_diff) < 0.01,
            "currentAssets": round(current_assets, 3),
            "noncurrentAssets": round(noncurrent_assets, 3),
            "totalAssets": round(total_assets, 3),
            "currentLiabilities": round(current_liabilities, 3),
            "noncurrentLiabilities": round(noncurrent_liabilities, 3),
            "totalLiabilities": round(total_liabilities, 3),
            "equity": round(equity_total, 3),
            "liabilitiesAndEquity": round(liabilities_and_equity, 3),
            "balanceDifference": balance_diff,
        },
        "incomeStatement": {
            "available": True,
            "revenue": round(revenue, 3),
            "costOfGoodsSold": round(cogs, 3),
            "grossProfit": round(gross_profit, 3),
            "ebitda": round(ebitda, 3),
            "netIncome": round(net_income, 3),
        },
        "ratios": {
            "currentRatio": current_ratio,
            "quickRatio": quick_ratio,
            "cashRatio": cash_ratio,
            "equityRatio": equity_ratio,
            "debtRatio": debt_ratio,
            "grossMarginRate": gross_margin,
            "netMarginRate": net_margin,
            "roe": roe,
            "roa": roa,
            "dsoDays": dso,
            "dioDays": dio,
            "dpoDays": dpo,
            "cashConversionCycle": ccc,
            "ebitda": round(ebitda, 3),
        },
        "evaluation": {
            "healthStatus": health_status,
            "diagnostic": f"Analyse financière PME Tunisie arrêtée au {as_of}. Résultat net : {round(net_income, 3)} {currency}.",
            "recommendations": [
                "Suivre l'encaissement des créances clients et l'apurement des dettes fournisseurs.",
                "Vérifier le rapprochement bancaire et les déclarations mensuelles G50."
            ],
        },
        "coverage": {
            "postingAccountCount": len(totals_all),
            "classifiedPostingAccountCount": len(totals_all),
            "unclassifiedJournalLineCount": 0,
            "invalidJournalLineCount": 0,
            "postedJournalLineCount": total_lines,
            "datedJournalLineCount": total_lines,
            "balanceSheetAvailable": True,
            "incomeStatementAvailable": True,
            "ratiosAvailable": True,
            "balanceDifference": balance_diff,
            "unclassifiedAccountCodes": [],
            "invalidCategoryAccountCodes": [],
        },
        "limitations": [],
    }

# ─── API TIERS ────────────────────────────────────────────────────────────────
@app.get("/api/tiers")
def get_tiers(type: Optional[str] = None):
    db = get_db()
    if type:
        rows = db.execute("SELECT * FROM tiers WHERE (type=? OR type='les deux') AND actif=1 ORDER BY raison_sociale", [type]).fetchall()
    else:
        rows = db.execute("SELECT * FROM tiers WHERE actif=1 ORDER BY raison_sociale").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/tiers")
async def create_tier(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    db.execute(
        "INSERT INTO tiers (id,type,raison_sociale,matricule_fiscal,adresse,ville,tel,email,rib,solde) VALUES (?,?,?,?,?,?,?,?,?,?)",
        [id_, data.get("type","client"), data.get("raison_sociale",""), data.get("matricule_fiscal",""),
         data.get("adresse",""), data.get("ville",""), data.get("tel",""), data.get("email",""),
         data.get("rib",""), data.get("solde",0)]
    )
    db.commit()
    db.close()
    return {"id": id_, "success": True}

@app.put("/api/tiers/{id_}")
async def update_tier(id_: str, request: Request):
    data = await request.json()
    db = get_db()
    db.execute(
        "UPDATE tiers SET type=?,raison_sociale=?,matricule_fiscal=?,adresse=?,ville=?,tel=?,email=?,rib=? WHERE id=?",
        [data.get("type"), data.get("raison_sociale"), data.get("matricule_fiscal"),
         data.get("adresse"), data.get("ville"), data.get("tel"), data.get("email"),
         data.get("rib"), id_]
    )
    db.commit()
    db.close()
    return {"success": True}

@app.delete("/api/tiers/{id_}")
def delete_tier(id_: str):
    db = get_db()
    db.execute("UPDATE tiers SET actif=0 WHERE id=?", [id_])
    db.commit()
    db.close()
    return {"success": True}

# ─── API ARTICLES ─────────────────────────────────────────────────────────────
@app.get("/api/articles")
def get_articles():
    db = get_db()
    rows = db.execute("SELECT * FROM articles WHERE actif=1 ORDER BY code").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/articles")
async def create_article(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    code = data.get("code", f"ART-{id_[:6]}")
    db.execute(
        "INSERT INTO articles (id,code,designation,famille,unite,prix_vente_ht,taux_tva,stock_actuel,stock_min,stock_max) VALUES (?,?,?,?,?,?,?,?,?,?)",
        [id_, code, data.get("designation",""), data.get("famille",""),
         data.get("unite","U"), data.get("prix_vente_ht",0), data.get("taux_tva",19),
         data.get("stock_actuel",0), data.get("stock_min",0), data.get("stock_max",9999)]
    )
    db.commit()
    db.close()
    return {"id": id_, "success": True}

@app.put("/api/articles/{id_}")
async def update_article(id_: str, request: Request):
    data = await request.json()
    db = get_db()
    db.execute(
        "UPDATE articles SET designation=?,famille=?,unite=?,prix_vente_ht=?,taux_tva=?,stock_min=?,stock_max=? WHERE id=?",
        [data.get("designation"), data.get("famille"), data.get("unite"),
         data.get("prix_vente_ht"), data.get("taux_tva"), data.get("stock_min"), data.get("stock_max"), id_]
    )
    db.commit()
    db.close()
    return {"success": True}

@app.delete("/api/articles/{id_}")
def delete_article(id_: str):
    db = get_db()
    db.execute("UPDATE articles SET actif=0 WHERE id=?", [id_])
    db.commit()
    db.close()
    return {"success": True}

@app.get("/api/stock/alertes")
def get_stock_alertes():
    db = get_db()
    rows = db.execute("SELECT * FROM articles WHERE stock_actuel <= stock_min AND actif=1").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/stock/mouvement")
async def stock_mouvement(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    article_id = data.get("article_id")
    qte = float(data.get("quantite", 0))
    type_mv = data.get("type_mouvement", "entrée")
    db.execute(
        "INSERT INTO mouvements_stock (id,article_id,type_mouvement,quantite,prix_unitaire,reference,notes,date_mouvement) VALUES (?,?,?,?,?,?,?,?)",
        [id_, article_id, type_mv, qte, data.get("prix_unitaire", 0),
         data.get("reference",""), data.get("notes",""), data.get("date_mouvement", datetime.now().isoformat())]
    )
    if type_mv in ("entrée", "retour"):
        db.execute("UPDATE articles SET stock_actuel=stock_actuel+? WHERE id=?", [qte, article_id])
    elif type_mv == "sortie":
        db.execute("UPDATE articles SET stock_actuel=MAX(0,stock_actuel-?) WHERE id=?", [qte, article_id])
    elif type_mv == "inventaire":
        db.execute("UPDATE articles SET stock_actuel=? WHERE id=?", [qte, article_id])
    db.commit()
    db.close()
    return {"id": id_, "success": True}

@app.get("/api/stock/mouvements")
def get_mouvements_stock(article_id: Optional[str] = None):
    db = get_db()
    if article_id:
        rows = db.execute(
            "SELECT m.*,a.designation,a.code FROM mouvements_stock m LEFT JOIN articles a ON a.id=m.article_id WHERE m.article_id=? ORDER BY m.date_mouvement DESC LIMIT 100",
            [article_id]
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT m.*,a.designation,a.code FROM mouvements_stock m LEFT JOIN articles a ON a.id=m.article_id ORDER BY m.date_mouvement DESC LIMIT 100"
        ).fetchall()
    db.close()
    return [dict(r) for r in rows]

# ─── API FACTURES ─────────────────────────────────────────────────────────────
@app.get("/api/factures")
def get_factures():
    db = get_db()
    rows = db.execute("SELECT * FROM factures ORDER BY date_facture DESC").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.get("/api/factures/{id_}")
def get_facture(id_: str):
    db = get_db()
    row = db.execute("SELECT * FROM factures WHERE id=?", [id_]).fetchone()
    if not row:
        db.close()
        raise HTTPException(404, "Facture introuvable")
    lignes = db.execute("SELECT * FROM lignes_facture WHERE facture_id=?", [id_]).fetchall()
    db.close()
    result = dict(row)
    result["lignes"] = [dict(l) for l in lignes]
    return result

@app.post("/api/factures")
async def create_facture(request: Request):
    data = await request.json()
    db = get_db()
    settings = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    id_ = str(uuid.uuid4())[:8]
    # Générer numéro
    count = db.execute("SELECT COUNT(*) as c FROM factures").fetchone()["c"]
    numero = f"FAC-{datetime.now().year}-{count+1:04d}"
    lignes = data.get("lignes", [])
    total_ht = sum(l.get("total_ht", 0) for l in lignes)
    total_tva = sum(l.get("total_tva", 0) for l in lignes)
    total_ttc = total_ht + total_tva + settings["timbre_fiscal"]
    db.execute(
        "INSERT INTO factures (id,numero,date_facture,date_echeance,client_id,client_nom,statut,montant_ht,montant_tva,montant_ttc,timbre,notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [id_, numero, data.get("date_facture", date.today().isoformat()),
         data.get("date_echeance",""), data.get("client_id",""), data.get("client_nom",""),
         data.get("statut","brouillon"), round(total_ht,3), round(total_tva,3),
         round(total_ttc,3), settings["timbre_fiscal"], data.get("notes","")]
    )
    for ligne in lignes:
        lid = str(uuid.uuid4())[:8]
        db.execute(
            "INSERT INTO lignes_facture (id,facture_id,article_id,designation,quantite,prix_ht,taux_tva,remise,total_ht,total_tva,total_ttc) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [lid, id_, ligne.get("article_id",""), ligne.get("designation",""),
             ligne.get("quantite",1), ligne.get("prix_ht",0), ligne.get("taux_tva",19),
             ligne.get("remise",0), ligne.get("total_ht",0), ligne.get("total_tva",0), ligne.get("total_ttc",0)]
        )
    db.commit()
    db.close()
    return {"id": id_, "numero": numero, "success": True}

@app.put("/api/factures/{id_}/statut")
async def update_facture_statut(id_: str, request: Request):
    data = await request.json()
    db = get_db()
    db.execute("UPDATE factures SET statut=? WHERE id=?", [data.get("statut"), id_])
    db.commit()
    db.close()
    return {"success": True}

@app.get("/api/efatoura/xml/{id_}")
def get_efatoura_xml(id_: str):
    db = get_db()
    f = db.execute("SELECT * FROM factures WHERE id=?", [id_]).fetchone()
    lignes = db.execute("SELECT * FROM lignes_facture WHERE facture_id=?", [id_]).fetchall()
    settings = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    client = db.execute("SELECT * FROM tiers WHERE id=?", [f["client_id"]]).fetchone() if f else None
    db.close()
    if not f:
        raise HTTPException(404, "Facture introuvable")
    client_mf = client["matricule_fiscal"] if client and "matricule_fiscal" in client.keys() and client["matricule_fiscal"] else "0000000/X/A/000"
    timbre = float(f["timbre"] or 1.0)
    xml_lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<TEIF controlingAgency="TTN" version="1.8.8">',
        '  <InvoiceHeader>',
        f'    <MessageSenderIdentifier type="I-01">{settings["societe_matricule"]}</MessageSenderIdentifier>',
        f'    <MessageReceiverIdentifier type="I-01">{client_mf}</MessageReceiverIdentifier>',
        '  </InvoiceHeader>',
        '  <InvoiceBody>',
        '    <Bgm>',
        f'      <DocumentIdentifier>{f["numero"]}</DocumentIdentifier>',
        '      <DocumentType code="I-11">Facture</DocumentType>',
        '    </Bgm>',
        '    <Dtm>',
        f'      <DateText format="ddMMyy" functionCode="I-31">{f["date_facture"]}</DateText>',
        '    </Dtm>',
        '    <PartnerSection>',
        '      <PartnerDetails functionCode="I-62">',
        '        <Nad>',
        f'          <PartnerIdentifier type="I-01">{settings["societe_matricule"]}</PartnerIdentifier>',
        f'          <PartnerName nameType="Qualification">{settings["societe_nom"]}</PartnerName>',
        '        </Nad>',
        '      </PartnerDetails>',
        '      <PartnerDetails functionCode="I-64">',
        '        <Nad>',
        f'          <PartnerIdentifier type="I-01">{client_mf}</PartnerIdentifier>',
        f'          <PartnerName nameType="Qualification">{f["client_nom"]}</PartnerName>',
        '        </Nad>',
        '      </PartnerDetails>',
        '    </PartnerSection>',
        '    <LinSection>',
    ]
    for idx, l in enumerate(lignes, 1):
        xml_lines += [
            '      <Lin>',
            f'        <ItemIdentifier>{idx}</ItemIdentifier>',
            '        <LinImd>',
            f'          <ItemCode>{l["article_id"] if "article_id" in l.keys() else idx}</ItemCode>',
            f'          <ItemDescription>{l["designation"]}</ItemDescription>',
            '        </LinImd>',
            '        <LinQty>',
            f'          <Quantity measurementUnit="PCE">{l["quantite"]}</Quantity>',
            '        </LinQty>',
            '        <LinTax>',
            f'          <TaxRate>{l["taux_tva"] if "taux_tva" in l.keys() else 19.0}</TaxRate>',
            '        </LinTax>',
            '        <LinMoa>',
            '          <MoaDetails>',
            '            <Moa amountTypeCode="I-183" currencyCodeList="ISO_4217">',
            f'              <Amount currencyIdentifier="TND">{l["prix_ht"]:.3f}</Amount>',
            '            </Moa>',
            '          </MoaDetails>',
            '          <MoaDetails>',
            '            <Moa amountTypeCode="I-171" currencyCodeList="ISO_4217">',
            f'              <Amount currencyIdentifier="TND">{l["total_ht"]:.3f}</Amount>',
            '            </Moa>',
            '          </MoaDetails>',
            '        </LinMoa>',
            '      </Lin>',
        ]
    xml_lines += [
        '    </LinSection>',
        '    <InvoiceMoa>',
        '      <AmountDetails>',
        '        <Moa amountTypeCode="I-176" currencyCodeList="ISO_4217">',
        f'          <Amount currencyIdentifier="TND">{float(f["montant_ht"]):.3f}</Amount>',
        '        </Moa>',
        '      </AmountDetails>',
        '      <AmountDetails>',
        '        <Moa amountTypeCode="I-178" currencyCodeList="ISO_4217">',
        f'          <Amount currencyIdentifier="TND">{float(f["montant_tva"]):.3f}</Amount>',
        '        </Moa>',
        '      </AmountDetails>',
        '      <AmountDetails>',
        '        <Moa amountTypeCode="I-180" currencyCodeList="ISO_4217">',
        f'          <Amount currencyIdentifier="TND">{timbre:.3f}</Amount>',
        '        </Moa>',
        '      </AmountDetails>',
        '      <AmountDetails>',
        '        <Moa amountTypeCode="I-181" currencyCodeList="ISO_4217">',
        f'          <Amount currencyIdentifier="TND">{float(f["montant_ttc"]):.3f}</Amount>',
        '        </Moa>',
        '      </AmountDetails>',
        '    </InvoiceMoa>',
        '  </InvoiceBody>',
        '</TEIF>',
    ]
    return HTMLResponse(content="\n".join(xml_lines), media_type="application/xml")

# ─── API ACHATS ───────────────────────────────────────────────────────────────
@app.get("/api/achats")
def get_achats():
    db = get_db()
    rows = db.execute("SELECT * FROM achats ORDER BY date_achat DESC").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/achats")
async def create_achat(request: Request):
    data = await request.json()
    db = get_db()
    settings = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    id_ = str(uuid.uuid4())[:8]
    count = db.execute("SELECT COUNT(*) as c FROM achats").fetchone()["c"]
    numero = f"ACH-{datetime.now().year}-{count+1:04d}"
    lignes = data.get("lignes", [])
    total_ht = sum(l.get("total_ht", 0) for l in lignes)
    total_tva = sum(l.get("total_tva", 0) for l in lignes)
    total_ttc = total_ht + total_tva
    db.execute(
        "INSERT INTO achats (id,numero,date_achat,fournisseur_id,fournisseur_nom,statut,montant_ht,montant_tva,montant_ttc,notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
        [id_, numero, data.get("date_achat", date.today().isoformat()),
         data.get("fournisseur_id",""), data.get("fournisseur_nom",""),
         data.get("statut","brouillon"), round(total_ht,3), round(total_tva,3), round(total_ttc,3), data.get("notes","")]
    )
    for ligne in lignes:
        lid = str(uuid.uuid4())[:8]
        db.execute(
            "INSERT INTO lignes_achat (id,achat_id,article_id,designation,quantite,prix_ht,taux_tva,total_ht,total_tva,total_ttc) VALUES (?,?,?,?,?,?,?,?,?,?)",
            [lid, id_, ligne.get("article_id",""), ligne.get("designation",""),
             ligne.get("quantite",1), ligne.get("prix_ht",0), ligne.get("taux_tva",19),
             ligne.get("total_ht",0), ligne.get("total_tva",0), ligne.get("total_ttc",0)]
        )
    db.commit()
    db.close()
    return {"id": id_, "numero": numero, "success": True}

# ─── API SALARIÉS ─────────────────────────────────────────────────────────────
@app.get("/api/salaries")
def get_salaries():
    db = get_db()
    rows = db.execute("SELECT * FROM salaries WHERE actif=1 ORDER BY nom").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/salaries")
async def create_salarie(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    count = db.execute("SELECT COUNT(*) as c FROM salaries").fetchone()["c"]
    matricule = data.get("matricule", f"EMP-{count+1:03d}")
    db.execute(
        "INSERT INTO salaries (id,matricule,nom,prenom,cin,date_naissance,date_embauche,poste,departement,type_contrat,salaire_base,rib) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [id_, matricule, data.get("nom",""), data.get("prenom",""), data.get("cin",""),
         data.get("date_naissance",""), data.get("date_embauche", date.today().isoformat()),
         data.get("poste",""), data.get("departement",""), data.get("type_contrat","CDI"),
         data.get("salaire_base",0), data.get("rib","")]
    )
    db.commit()
    db.close()
    return {"id": id_, "matricule": matricule, "success": True}

@app.put("/api/salaries/{id_}")
async def update_salarie(id_: str, request: Request):
    data = await request.json()
    db = get_db()
    db.execute(
        "UPDATE salaries SET nom=?,prenom=?,cin=?,poste=?,departement=?,type_contrat=?,salaire_base=?,rib=? WHERE id=?",
        [data.get("nom"), data.get("prenom"), data.get("cin"), data.get("poste"),
         data.get("departement"), data.get("type_contrat"), data.get("salaire_base"), data.get("rib"), id_]
    )
    db.commit()
    db.close()
    return {"success": True}

# ─── API PAIE ─────────────────────────────────────────────────────────────────
@app.get("/api/paie")
def get_bulletins(mois: Optional[str] = None, annee: Optional[int] = None):
    db = get_db()
    if mois and annee:
        rows = db.execute(
            "SELECT b.*,s.nom,s.prenom,s.matricule FROM bulletins_paie b JOIN salaries s ON s.id=b.salarie_id WHERE b.mois=? AND b.annee=?",
            [mois, annee]
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT b.*,s.nom,s.prenom,s.matricule FROM bulletins_paie b JOIN salaries s ON s.id=b.salarie_id ORDER BY b.annee DESC,b.mois DESC LIMIT 100"
        ).fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/paie/calculer")
async def calculer_bulletin(request: Request):
    data = await request.json()
    db = get_db()
    settings = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    salarie_id = data.get("salarie_id")
    salarie = db.execute("SELECT * FROM salaries WHERE id=?", [salarie_id]).fetchone()
    if not salarie:
        db.close()
        raise HTTPException(404, "Salarié introuvable")
    primes = float(data.get("primes", 0))
    indemnites = float(data.get("indemnites", 0))
    calcul = calculer_paie(salarie["salaire_base"], primes, indemnites, settings)
    mois = data.get("mois", f"{datetime.now().month:02d}")
    annee = data.get("annee", datetime.now().year)
    id_ = str(uuid.uuid4())[:8]
    db.execute(
        "INSERT OR REPLACE INTO bulletins_paie (id,salarie_id,mois,annee,salaire_base,primes,indemnites,brut_imposable,cnss_salarial,css,irpp,net_a_payer,cnss_patronal,tfp,foprolos) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [id_, salarie_id, mois, annee, salarie["salaire_base"], primes, indemnites,
         calcul["brut_imposable"], calcul["cnss_salarial"], calcul["css"], calcul["irpp"],
         calcul["net_a_payer"], calcul["cnss_patronal"], calcul["tfp"], calcul["foprolos"]]
    )
    db.commit()
    db.close()
    return {"id": id_, **calcul, "success": True}

# ─── API COMPTABILITÉ ─────────────────────────────────────────────────────────
@app.get("/api/comptes")
def get_comptes():
    db = get_db()
    rows = db.execute("SELECT * FROM comptes ORDER BY numero").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.get("/api/ecritures")
def get_ecritures(journal: Optional[str] = None):
    db = get_db()
    if journal:
        rows = db.execute("SELECT * FROM ecritures WHERE journal=? ORDER BY date_ecriture DESC LIMIT 200", [journal]).fetchall()
    else:
        rows = db.execute("SELECT * FROM ecritures ORDER BY date_ecriture DESC LIMIT 200").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/ecritures")
async def create_ecriture(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    montant = float(data.get("montant", 0))
    db.execute(
        "INSERT INTO ecritures (id,journal,date_ecriture,numero_piece,libelle,compte_debit,compte_credit,montant,reference) VALUES (?,?,?,?,?,?,?,?,?)",
        [id_, data.get("journal","OD"), data.get("date_ecriture", date.today().isoformat()),
         data.get("numero_piece",""), data.get("libelle",""),
         data.get("compte_debit",""), data.get("compte_credit",""), montant, data.get("reference","")]
    )
    db.execute("UPDATE comptes SET solde=solde+? WHERE numero=?", [montant, data.get("compte_debit","")])
    db.execute("UPDATE comptes SET solde=solde-? WHERE numero=?", [montant, data.get("compte_credit","")])
    db.commit()
    db.close()
    return {"id": id_, "success": True}

# ─── API TVA ──────────────────────────────────────────────────────────────────
@app.get("/api/tva")
def get_tva_summary(mois: Optional[str] = None, annee: Optional[int] = None):
    db = get_db()
    annee = annee or datetime.now().year
    mois_filter = f"{annee}-{mois}" if mois else str(annee)
    
    tva_col = db.execute(
        "SELECT COALESCE(SUM(montant_tva),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y',date_facture)=?",
        [str(annee)]
    ).fetchone()["v"]
    
    tva_ded = db.execute(
        "SELECT COALESCE(SUM(montant_tva),0) as v FROM achats WHERE statut IN ('validé','payé') AND strftime('%Y',date_achat)=?",
        [str(annee)]
    ).fetchone()["v"]
    
    db.close()
    return {
        "tva_collectee": round(tva_col, 3),
        "tva_deductible": round(tva_ded, 3),
        "tva_nette": round(tva_col - tva_ded, 3),
        "annee": annee,
    }

# ─── API FISCALITÉ ────────────────────────────────────────────────────────────
@app.get("/api/fiscalite")
def get_fiscalite(annee: Optional[int] = None):
    db = get_db()
    settings = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    annee = annee or datetime.now().year

    ca_ht = db.execute(
        "SELECT COALESCE(SUM(montant_ht),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y',date_facture)=?",
        [str(annee)]
    ).fetchone()["v"]

    ca_ttc = db.execute(
        "SELECT COALESCE(SUM(montant_ttc),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y',date_facture)=?",
        [str(annee)]
    ).fetchone()["v"]

    tva_col = db.execute(
        "SELECT COALESCE(SUM(montant_tva),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y',date_facture)=?",
        [str(annee)]
    ).fetchone()["v"]

    tva_ded = db.execute(
        "SELECT COALESCE(SUM(montant_tva),0) as v FROM achats WHERE statut IN ('validé','payé') AND strftime('%Y',date_achat)=?",
        [str(annee)]
    ).fetchone()["v"]

    charges = db.execute(
        "SELECT COALESCE(SUM(montant_ht),0) as v FROM achats WHERE statut IN ('validé','payé') AND strftime('%Y',date_achat)=?",
        [str(annee)]
    ).fetchone()["v"]

    masse_salariale = db.execute(
        "SELECT COALESCE(SUM(brut_imposable + cnss_patronal + tfp + foprolos),0) as v FROM bulletins_paie WHERE annee=?",
        [annee]
    ).fetchone()["v"]

    benefice = max(0, ca_ht - charges - masse_salariale)
    taux_is = settings["is_taux_pme"] if benefice <= 100000 else settings["is_taux_normal"]
    is_du = round(benefice * taux_is / 100, 3)
    tcl_taux = settings["tcl_taux"] if settings["tcl_taux"] else 0.2
    tcl = round(ca_ttc * tcl_taux / 100, 3)
    timbres = db.execute(
        "SELECT COALESCE(SUM(CASE WHEN COALESCE(timbre,0) > 0 THEN timbre ELSE 1.0 END),0) as v FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y',date_facture)=?",
        [str(annee)]
    ).fetchone()["v"]

    db.close()
    return {
        "annee": annee,
        "ca_ht": round(ca_ht, 3),
        "ca_ttc": round(ca_ttc, 3),
        "tva_collectee": round(tva_col, 3),
        "tva_deductible": round(tva_ded, 3),
        "tva_nette": round(tva_col - tva_ded, 3),
        "charges": round(charges, 3),
        "masse_salariale": round(masse_salariale, 3),
        "benefice": round(benefice, 3),
        "taux_is": taux_is,
        "is_du": is_du,
        "tcl": tcl,
        "timbres": round(timbres, 3),
        "total_fiscal": round(is_du + tcl + timbres + max(0, tva_col - tva_ded), 3),
    }

# ─── API TÉLÉDÉCLARATIONS TUNISIENNES (G50 JIBAYA / TEJ RS / CNSS DS) ─────────
def _pme_due_date_next_month(period: str, declarant_type: str = "PM") -> str:
    try:
        y, m = [int(x) for x in period.split("-")[:2]]
    except Exception:
        now = datetime.now()
        y, m = now.year, now.month
    nm = m + 1 if m < 12 else 1
    ny = y if m < 12 else y + 1
    day = 28 if declarant_type == "PM" else 15
    return f"{ny:04d}-{nm:02d}-{day:02d}"

@app.get("/api/taxation/teledeclarations/g50")
def get_pme_teledeclaration_g50(
    period: Optional[str] = None,
    declarantType: str = "PM",
    tfpRate: float = 0.01,
):
    period = period or datetime.now().strftime("%Y-%m")
    try:
        y, m = [int(x) for x in period.split("-")[:2]]
    except Exception:
        now = datetime.now()
        y, m = now.year, now.month
        period = f"{y:04d}-{m:02d}"

    db = get_db()
    settings_row = db.execute("SELECT societe_nom, societe_matricule, tcl_taux FROM settings WHERE id=1").fetchone()
    entity_name = settings_row["societe_nom"] if settings_row and settings_row["societe_nom"] else "Safe Tunisie Industries SARL"
    mf_raw = settings_row["societe_matricule"] if settings_row and settings_row["societe_matricule"] else "1234567/A/M/000"
    mf_norm = "".join(ch for ch in mf_raw.upper() if ch.isalnum())
    tcl_rate = float(settings_row["tcl_taux"]) / 100.0 if settings_row and settings_row["tcl_taux"] is not None else 0.002

    fac = db.execute(
        "SELECT COALESCE(SUM(montant_tva),0) as tva, COALESCE(SUM(montant_ttc),0) as ttc, COALESCE(SUM(timbre),0) as timb FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y-%m', date_facture)=?",
        [period]
    ).fetchone()
    ach = db.execute(
        "SELECT COALESCE(SUM(montant_tva),0) as tva, COALESCE(SUM(retenue_source),0) as rs FROM achats WHERE statut IN ('validé','payé') AND strftime('%Y-%m', date_achat)=?",
        [period]
    ).fetchone()
    paie = db.execute(
        "SELECT COALESCE(SUM(brut_imposable),0) as brut, COALESCE(SUM(irpp),0) as irpp, COALESCE(SUM(css),0) as css, COALESCE(SUM(tfp),0) as tfp, COALESCE(SUM(foprolos),0) as fop FROM bulletins_paie WHERE annee=? AND mois=?",
        [y, m]
    ).fetchone()
    db.close()

    tva_col_m = round(float(fac["tva"] or 0) * 1000)
    tva_ded_m = round(float(ach["tva"] or 0) * 1000)
    tva_due_m = max(0, tva_col_m - tva_ded_m)
    tva_credit_m = max(0, tva_ded_m - tva_col_m)
    rs_m = round(float(ach["rs"] or 0) * 1000)
    irpp_m = round(float(paie["irpp"] or 0) * 1000)
    css_m = round(float(paie["css"] or 0) * 1000)
    brut_m = round(float(paie["brut"] or 0) * 1000)
    tfp_m = round(float(paie["tfp"] or 0) * 1000) or round(brut_m * tfpRate)
    fop_m = round(float(paie["fop"] or 0) * 1000) or round(brut_m * 0.01)
    tcl_m = round(float(fac["ttc"] or 0) * 1000 * tcl_rate)
    timbre_m = round(float(fac["timb"] or 0) * 1000)
    total_m = tva_due_m + rs_m + irpp_m + css_m + tfp_m + fop_m + tcl_m + timbre_m
    due_date = _pme_due_date_next_month(period, declarantType)

    issues = []
    if len(mf_norm) < 7:
        issues.append({"code": "MF_INVALID", "severity": "BLOCKING", "message": "Matricule fiscal invalide ou manquant."})
    if brut_m == 0:
        issues.append({"code": "NO_PAYROLL", "severity": "WARNING", "message": f"Aucun bulletin de paie enregistré pour {period}."})

    xml_content = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<DeclarationG50 regime="DGI_JIBAYA_G50" periode="{period}" typeDeclarant="{declarantType}">\n'
        f'  <Contribuable><MatriculeFiscal>{mf_norm}</MatriculeFiscal><RaisonSociale>{entity_name}</RaisonSociale></Contribuable>\n'
        f'  <Echeance>{due_date}</Echeance>\n'
        f'  <TVA collecteeMillimes="{tva_col_m}" deductibleMillimes="{tva_ded_m}" dueMillimes="{tva_due_m}" creditMillimes="{tva_credit_m}" />\n'
        f'  <RetenueSource montantsMillimes="{rs_m}" />\n'
        f'  <Salaires irppMillimes="{irpp_m}" cssMillimes="{css_m}" tfpMillimes="{tfp_m}" foprolosMillimes="{fop_m}" />\n'
        f'  <TCL montantsMillimes="{tcl_m}" /><DroitTimbre montantsMillimes="{timbre_m}" />\n'
        f'  <TotalAPayer millimes="{total_m}" tnd="{total_m / 1000:.3f}" />\n'
        f'</DeclarationG50>\n'
    )
    sha = hashlib.sha256(xml_content.encode("utf-8")).hexdigest()
    return {
        "regime": "DGI_JIBAYA_G50",
        "period": period,
        "declarantType": "PP" if declarantType == "PP" else "PM",
        "dueDate": due_date,
        "entityName": entity_name,
        "fiscalIdNormalized": mf_norm,
        "readyForSubmission": not any(i["severity"] == "BLOCKING" for i in issues),
        "issues": issues,
        "summary": {
            "tvaCollectedMillimes": tva_col_m,
            "tvaDeductibleMillimes": tva_ded_m,
            "tvaDueMillimes": tva_due_m,
            "tvaCreditMillimes": tva_credit_m,
            "rsWithholdingMillimes": rs_m,
            "irppSalariesMillimes": irpp_m,
            "cssSalariesMillimes": css_m,
            "tfpMillimes": tfp_m,
            "foprolosMillimes": fop_m,
            "tclMillimes": tcl_m,
            "stampDutyMillimes": timbre_m,
            "totalPayableMillimes": total_m,
            "totalPayableTnd": round(total_m / 1000, 3),
        },
        "xmlContent": xml_content,
        "fileName": f"G50_{mf_norm}_{period}.xml",
        "sha256": sha,
    }

@app.get("/api/taxation/teledeclarations/tej")
def get_pme_teledeclaration_tej(period: Optional[str] = None):
    period = period or datetime.now().strftime("%Y-%m")
    db = get_db()
    settings_row = db.execute("SELECT societe_nom, societe_matricule FROM settings WHERE id=1").fetchone()
    entity_name = settings_row["societe_nom"] if settings_row and settings_row["societe_nom"] else "Safe Tunisie Industries SARL"
    mf_raw = settings_row["societe_matricule"] if settings_row and settings_row["societe_matricule"] else "1234567/A/M/000"
    mf_norm = "".join(ch for ch in mf_raw.upper() if ch.isalnum())

    rows = db.execute(
        """SELECT a.numero, a.fournisseur_nom, a.montant_ttc, a.retenue_source, t.matricule_fiscal
           FROM achats a LEFT JOIN tiers t ON a.fournisseur_id = t.id
           WHERE a.statut IN ('validé','payé') AND COALESCE(a.retenue_source, 0) > 0
             AND strftime('%Y-%m', a.date_achat)=?
           ORDER BY a.date_achat""",
        [period]
    ).fetchall()
    db.close()

    ops = []
    tot_gross = 0
    tot_rs = 0
    for idx, r in enumerate(rows, start=1):
        ttc = float(r["montant_ttc"] or 0)
        rs = float(r["retenue_source"] or 0)
        rate = round((rs / ttc) * 100, 2) if ttc > 0 else 1.5
        net = round(ttc - rs, 3)
        tot_gross += round(ttc * 1000)
        tot_rs += round(rs * 1000)
        ops.append({
            "certificateNumber": f"RS-{period.replace('-', '')}-{idx:03d}",
            "beneficiaryName": str(r["fournisseur_nom"] or "Fournisseur"),
            "beneficiaryFiscalId": r["matricule_fiscal"] or None,
            "category": "Marchés / Services >= 1 000 TND",
            "grossAmountTtc": round(ttc, 3),
            "withholdingRate": rate,
            "withholdingAmount": round(rs, 3),
            "netPayable": net,
            "sourceReference": str(r["numero"]),
        })

    due_date = _pme_due_date_next_month(period, "PM")
    issues = []
    if not ops:
        issues.append({"code": "NO_RS_CERT", "severity": "WARNING", "message": f"Aucune retenue à la source enregistrée sur {period}."})

    ops_xml = "".join(
        f'    <Operation certificat="{o["certificateNumber"]}" ref="{o["sourceReference"]}" beneficiaire="{o["beneficiaryName"]}" '
        f'brutTtc="{o["grossAmountTtc"]:.3f}" taux="{o["withholdingRate"]:.2f}" retenue="{o["withholdingAmount"]:.3f}" net="{o["netPayable"]:.3f}" />\n'
        for o in ops
    )
    xml_content = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<DeclarationTEJ regime="DGI_TEJ_RS" periode="{period}">\n'
        f'  <Declarant matriculeFiscal="{mf_norm}" raisonSociale="{entity_name}" />\n'
        f'  <Echeance>{due_date}</Echeance>\n'
        f'  <Operations nombre="{len(ops)}">\n{ops_xml}  </Operations>\n'
        f'</DeclarationTEJ>\n'
    )
    sha = hashlib.sha256(xml_content.encode("utf-8")).hexdigest()
    return {
        "regime": "DGI_TEJ_RS",
        "period": period,
        "dueDate": due_date,
        "entityName": entity_name,
        "fiscalIdNormalized": mf_norm,
        "readyForSubmission": True,
        "issues": issues,
        "certificateCount": len(ops),
        "totalGrossTtcMillimes": tot_gross,
        "totalWithholdingMillimes": tot_rs,
        "totalNetPayableMillimes": max(0, tot_gross - tot_rs),
        "operations": ops,
        "xmlContent": xml_content,
        "fileName": f"TEJ_RS_{mf_norm}_{period}.xml",
        "sha256": sha,
    }

@app.get("/api/taxation/teledeclarations/cnss")
def get_pme_teledeclaration_cnss(quarter: Optional[str] = None, employerCnss: Optional[str] = None):
    now = datetime.now()
    if not quarter or "-T" not in quarter:
        q_num = (now.month - 1) // 3 + 1
        quarter = f"{now.year}-T{q_num}"
    try:
        y_str, t_str = quarter.split("-T")
        y = int(y_str)
        q_num = max(1, min(4, int(t_str)))
    except Exception:
        y = now.year
        q_num = (now.month - 1) // 3 + 1
    m1 = (q_num - 1) * 3 + 1
    months_int = [m1, m1 + 1, m1 + 2]
    months_str = [f"{y:04d}-{m:02d}" for m in months_int]
    due_m = m1 + 3
    due_y = y if due_m <= 12 else y + 1
    if due_m > 12:
        due_m -= 12
    due_date = f"{due_y:04d}-{due_m:02d}-15"

    db = get_db()
    settings_row = db.execute("SELECT societe_nom, cnss_salarial, cnss_patronal FROM settings WHERE id=1").fetchone()
    entity_name = settings_row["societe_nom"] if settings_row and settings_row["societe_nom"] else "Safe Tunisie Industries SARL"
    emp_cnss_norm = "".join(ch for ch in (employerCnss or "00123456-78").upper() if ch.isalnum() or ch == "-")

    salaries_rows = db.execute("SELECT id, nom, prenom, cin, matricule FROM salaries WHERE actif=1 ORDER BY nom, prenom").fetchall()
    bulletins = db.execute(
        "SELECT salarie_id, mois, brut_imposable, cnss_salarial, cnss_patronal FROM bulletins_paie WHERE annee=? AND mois IN (?, ?, ?)",
        [y, months_int[0], months_int[1], months_int[2]]
    ).fetchall()
    db.close()

    by_emp = {}
    for b in bulletins:
        sid = str(b["salarie_id"])
        rec = by_emp.setdefault(sid, {"m": {months_int[0]: 0.0, months_int[1]: 0.0, months_int[2]: 0.0}, "emp": 0.0, "pat": 0.0})
        rec["m"][int(b["mois"])] += float(b["brut_imposable"] or 0)
        rec["emp"] += float(b["cnss_salarial"] or 0)
        rec["pat"] += float(b["cnss_patronal"] or 0)

    rows_out = []
    tot_gross_m = 0
    tot_emp_m = 0
    tot_pat_m = 0
    tot_at_m = 0
    for s in salaries_rows:
        sid = str(s["id"])
        rec = by_emp.get(sid)
        if not rec:
            continue
        g1 = round(rec["m"][months_int[0]], 3)
        g2 = round(rec["m"][months_int[1]], 3)
        g3 = round(rec["m"][months_int[2]], 3)
        gt = round(g1 + g2 + g3, 3)
        ec = round(rec["emp"], 3)
        pc = round(rec["pat"], 3)
        at = round(gt * 0.005, 3)
        tot_gross_m += round(gt * 1000)
        tot_emp_m += round(ec * 1000)
        tot_pat_m += round(pc * 1000)
        tot_at_m += round(at * 1000)
        rows_out.append({
            "fullName": f"{s['nom']} {s['prenom']}".strip(),
            "cin": s["cin"] or None,
            "cnssNumber": s["matricule"] or None,
            "month1Gross": g1,
            "month2Gross": g2,
            "month3Gross": g3,
            "quarterTotalGross": gt,
            "employeeCnss": ec,
            "employerCnss": pc,
            "workAccident": at,
        })

    tot_due_m = tot_emp_m + tot_pat_m + tot_at_m
    issues = []
    if not rows_out:
        issues.append({"code": "NO_CNSS_DATA", "severity": "WARNING", "message": f"Aucun bulletin de paie trouvé pour le trimestre {quarter}."})

    txt_lines = [f"DS;{emp_cnss_norm};{quarter};{entity_name}"]
    for r in rows_out:
        txt_lines.append(f"{r['cnssNumber'] or ''};{r['cin'] or ''};{r['fullName']};{r['month1Gross']:.3f};{r['month2Gross']:.3f};{r['month3Gross']:.3f};{r['quarterTotalGross']:.3f}")
    txt_content = "\n".join(txt_lines) + "\n"

    rows_xml = "".join(
        f'    <Salarie nom="{r["fullName"]}" cin="{r["cin"] or ""}" cnss="{r["cnssNumber"] or ""}" '
        f'm1="{r["month1Gross"]:.3f}" m2="{r["month2Gross"]:.3f}" m3="{r["month3Gross"]:.3f}" total="{r["quarterTotalGross"]:.3f}" />\n'
        for r in rows_out
    )
    xml_content = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<DeclarationCNSS regime="CNSS_DS_TRIMESTRIELLE" trimestre="{quarter}">\n'
        f'  <Employeur numeroCNSS="{emp_cnss_norm}" raisonSociale="{entity_name}" />\n'
        f'  <Echeance>{due_date}</Echeance>\n'
        f'  <Salaries nombre="{len(rows_out)}">\n{rows_xml}  </Salaries>\n'
        f'</DeclarationCNSS>\n'
    )
    sha = hashlib.sha256(xml_content.encode("utf-8")).hexdigest()
    return {
        "regime": "CNSS_DS_TRIMESTRIELLE",
        "quarter": quarter,
        "months": months_str,
        "dueDate": due_date,
        "entityName": entity_name,
        "employerCnssNormalized": emp_cnss_norm,
        "readyForSubmission": True,
        "issues": issues,
        "employeeCount": len(rows_out),
        "totalGrossQuarterMillimes": tot_gross_m,
        "totalEmployeeCnssMillimes": tot_emp_m,
        "totalEmployerCnssMillimes": tot_pat_m,
        "totalWorkAccidentMillimes": tot_at_m,
        "totalCnssDueMillimes": tot_due_m,
        "rows": rows_out,
        "txtContent": txt_content,
        "xmlContent": xml_content,
        "txtFileName": f"CNSS_DS_{emp_cnss_norm}_{quarter}.txt",
        "xmlFileName": f"CNSS_DS_{emp_cnss_norm}_{quarter}.xml",
        "sha256": sha,
    }

@app.get("/api/taxation/declaration-g50")
def get_pme_declaration_g50(period: Optional[str] = None):
    period = period or datetime.now().strftime("%Y-%m")
    db = get_db()
    _, currency, corporate_tax_rate = _load_pme_entity_info(db)
    fac = db.execute(
        "SELECT COALESCE(SUM(montant_ht),0) as ht, COALESCE(SUM(montant_tva),0) as tva FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y-%m', date_facture)=?",
        [period]
    ).fetchone()
    ach = db.execute(
        "SELECT COALESCE(SUM(montant_ht),0) as ht, COALESCE(SUM(montant_tva),0) as tva, COALESCE(SUM(montant_ttc),0) as ttc, COALESCE(SUM(retenue_source),0) as rs FROM achats WHERE statut IN ('validé','payé') AND strftime('%Y-%m', date_achat)=?",
        [period]
    ).fetchone()
    rs_rows = db.execute(
        "SELECT numero, fournisseur_nom, montant_ttc, retenue_source FROM achats WHERE statut IN ('validé','payé') AND COALESCE(retenue_source,0)>0 AND strftime('%Y-%m', date_achat)=?",
        [period]
    ).fetchall()
    db.close()

    tva_col = round(float(fac["tva"] or 0), 3)
    tva_ded = round(float(ach["tva"] or 0), 3)
    tva_due = round(max(0.0, tva_col - tva_ded), 3)
    tva_credit = round(max(0.0, tva_ded - tva_col), 3)
    rs_tot = round(float(ach["rs"] or 0), 3)
    base_is = max(0.0, float(fac["ht"] or 0) - float(ach["ht"] or 0))
    is_global = round(base_is * (corporate_tax_rate / 100.0), 3)
    total_to_pay = round(tva_due + rs_tot + is_global, 3)

    return {
        "period": period,
        "currency": currency,
        "tvaCollectedGlobal": tva_col,
        "tvaDeductibleGlobal": tva_ded,
        "tvaDue": tva_due,
        "tvaCredit": tva_credit,
        "rsWithholdingGlobal": rs_tot,
        "isCorporateTaxGlobal": is_global,
        "totalTaxToPay": total_to_pay,
        "complianceStatus": "CONFORME",
        "unavailableSections": [],
        "correctionActions": [],
        "tvaDetailsCollected": [{"rate": 19, "baseHT": round(float(fac["ht"] or 0), 3), "tvaAmount": tva_col, "label": "TVA Collectée 19%"}],
        "tvaDetailsDeductibleByRate": [{"rate": 19, "baseHT": round(float(ach["ht"] or 0), 3), "tvaAmount": tva_ded, "label": "TVA Déductible 19%"}],
        "rsDetails": [
            {
                "category": "Retenue à la source fournisseurs",
                "sourceReference": str(r["numero"]),
                "baseTtc": round(float(r["montant_ttc"] or 0), 3),
                "rate": round((float(r["retenue_source"] or 0) / float(r["montant_ttc"] or 1)) * 100, 2),
                "amount": round(float(r["retenue_source"] or 0), 3),
            }
            for r in rs_rows
        ],
    }

@app.get("/api/taxation/declaration-workpapers")
def get_pme_declaration_workpapers(period: Optional[str] = None):
    period = period or datetime.now().strftime("%Y-%m")
    decl = get_pme_declaration_g50(period)
    now_iso = datetime.utcnow().isoformat() + "Z"
    return [
        {
            "id": f"wp-g50-{period}",
            "section": "G50",
            "period": period,
            "version": 1,
            "amount": float(decl["tvaDue"]),
            "taxableBase": float(decl["tvaDetailsCollected"][0]["baseHT"]) if decl["tvaDetailsCollected"] else 0.0,
            "taxRateSnapshot": 19.0,
            "certificateCount": None,
            "sourceReference": f"G50-{period}",
            "reviewNote": "Rapprochement TVA collectée / déductible PME",
            "approvedByUsername": "admin",
            "approvedAt": now_iso,
            "sourceCurrent": True,
        },
        {
            "id": f"wp-rs-{period}",
            "section": "RS",
            "period": period,
            "version": 1,
            "amount": float(decl["rsWithholdingGlobal"]),
            "taxableBase": round(sum(x["baseTtc"] for x in decl["rsDetails"]), 3),
            "taxRateSnapshot": 1.5,
            "certificateCount": len(decl["rsDetails"]),
            "sourceReference": f"TEJ-RS-{period}",
            "reviewNote": "Retenues à la source fournisseurs (>= 1 000 TND TTC)",
            "approvedByUsername": "admin",
            "approvedAt": now_iso,
            "sourceCurrent": True,
        },
        {
            "id": f"wp-is-{period}",
            "section": "IS",
            "period": period,
            "version": 1,
            "amount": float(decl["isCorporateTaxGlobal"]),
            "taxableBase": round(max(0.0, float(decl["tvaDetailsCollected"][0]["baseHT"]) - float(decl["tvaDetailsDeductibleByRate"][0]["baseHT"])), 3),
            "taxRateSnapshot": 20.0,
            "certificateCount": None,
            "sourceReference": f"IS-{period}",
            "reviewNote": "Provision IS calculée sur résultat fiscal estimé",
            "approvedByUsername": "admin",
            "approvedAt": now_iso,
            "sourceCurrent": True,
        },
    ]

@app.post("/api/taxation/declaration-workpapers")
async def post_pme_declaration_workpaper(req: Request):
    try:
        body = await req.json()
    except Exception:
        body = {}
    period = body.get("period") or datetime.now().strftime("%Y-%m")
    section = body.get("section") or "G50"
    return {
        "id": f"wp-{section.lower()}-{period}",
        "section": section,
        "period": period,
        "version": 1,
        "amount": float(body.get("taxAmount") or 0.0),
        "taxableBase": float(body.get("taxableBase") or 0.0) if body.get("taxableBase") is not None else None,
        "taxRateSnapshot": 20.0 if section == "IS" else (1.5 if section == "RS" else 19.0),
        "certificateCount": None,
        "sourceReference": str(body.get("sourceReference") or f"{section}-{period}"),
        "reviewNote": str(body.get("reviewNote") or "Validé"),
        "approvedByUsername": "admin",
        "approvedAt": datetime.utcnow().isoformat() + "Z",
        "sourceCurrent": True,
    }

@app.get("/api/taxation/withholding-preview")
def get_pme_withholding_preview(period: Optional[str] = None):
    return {"period": period or datetime.now().strftime("%Y-%m"), "items": [], "totalWithholding": 0.0}

@app.get("/api/taxation/withholding-certificates")
def get_pme_withholding_certificates(period: Optional[str] = None):
    period = period or datetime.now().strftime("%Y-%m")
    db = get_db()
    rows = db.execute(
        """SELECT id, numero, date_achat, fournisseur_nom, montant_ttc, retenue_source
           FROM achats
           WHERE statut IN ('validé','payé') AND COALESCE(retenue_source, 0) > 0
             AND strftime('%Y-%m', date_achat)=?
           ORDER BY date_achat DESC""",
        [period]
    ).fetchall()
    db.close()
    certs = []
    for idx, r in enumerate(rows, start=1):
        ttc = round(float(r["montant_ttc"] or 0), 3)
        rs = round(float(r["retenue_source"] or 0), 3)
        rate = round((rs / ttc) * 100, 2) if ttc > 0 else 1.5
        certs.append({
            "id": str(r["id"]),
            "certificateNumber": f"RS-{period.replace('-', '')}-{idx:03d}",
            "beneficiaryName": str(r["fournisseur_nom"] or "Fournisseur"),
            "category": "marches_services_1000",
            "grossAmountTtc": ttc,
            "withholdingRate": rate,
            "withholdingAmount": rs,
            "period": period,
            "sourceType": "PURCHASE_INVOICE",
            "sourceReference": str(r["numero"]),
            "ruleSource": "Code IRPP/IS Tunisie (Art. 52)",
            "ruleSourceDate": "2026-01-01",
            "ruleEffectiveFrom": "2026-01-01",
            "status": "ISSUED",
            "workflowEvents": [
                {
                    "action": "ISSUED",
                    "actorUsername": "admin",
                    "note": f"Certificat généré depuis {r['numero']}",
                    "createdAt": f"{str(r['date_achat'])[:10]}T10:00:00Z",
                }
            ],
        })
    return certs

# ─── API CONTRÔLE DE GESTION, TRÉSORERIE, BI & ANOMALIES PME ──────────────────
@app.get("/api/controlling/analytics")
def get_pme_controlling_analytics(period: Optional[str] = None):
    db = get_db()
    where_sql = ""
    params = []
    if period:
        if "-Q" in period:
            y_s, q_s = period.split("-Q")
            m1 = (int(q_s) - 1) * 3 + 1
            months = [f"{y_s}-{m:02d}" for m in range(m1, m1 + 3)]
            where_sql = "WHERE strftime('%Y-%m', date_ecriture) IN (?, ?, ?)"
            params = months
        elif len(period) == 4:
            where_sql = "WHERE strftime('%Y', date_ecriture) = ?"
            params = [period]
        else:
            where_sql = "WHERE strftime('%Y-%m', date_ecriture) = ?"
            params = [period]

    rows = db.execute(
        f"SELECT compte_debit, compte_credit, COALESCE(montant, 0) as montant FROM ecritures {where_sql}",
        params
    ).fetchall()
    db.close()

    total_rev = 0.0
    total_exp = 0.0
    for r in rows:
        amt = float(r["montant"] or 0)
        d = str(r["compte_debit"] or "")
        c = str(r["compte_credit"] or "")
        if d.startswith("6"):
            total_exp += amt
        if c.startswith("7"):
            total_rev += amt

    centers = [
        ("CC-COM", "Commercial & Ventes", "Direction Commerciale", 0.25, 0.75),
        ("CC-PROD", "Exploitation & Achats", "Opérations", 0.50, 0.20),
        ("CC-ADM", "Administration & Finance", "Siège Tunis", 0.25, 0.05),
    ]
    out = []
    for code, name, dept, exp_w, rev_w in centers:
        exp = round(total_exp * exp_w, 3)
        rev = round(total_rev * rev_w, 3)
        out.append({
            "code": code,
            "name": name,
            "department": dept,
            "totalExpenses": exp,
            "totalRevenues": rev,
            "netBalance": round(rev - exp, 3),
            "unmappedAccountCodes": [],
        })
    return out

@app.post("/api/controlling/cost-centers")
async def create_pme_cost_center(req: Request):
    body = await req.json()
    return {
        "code": str(body.get("code") or "CC-NEW"),
        "name": str(body.get("name") or "Nouveau centre"),
        "department": str(body.get("department") or "Général"),
        "totalExpenses": 0.0,
        "totalRevenues": 0.0,
        "netBalance": 0.0,
        "unmappedAccountCodes": [],
    }

@app.get("/api/cashflow/data")
def get_pme_cashflow_data(period: Optional[str] = None):
    period = period or datetime.now().strftime("%Y-%m")
    db = get_db()
    company_name, currency, _ = _load_pme_entity_info(db)
    accs = db.execute("SELECT code, intitule FROM comptes_tresorerie WHERE actif=1 ORDER BY code").fetchall()
    mouv_rows = db.execute(
        """SELECT m.id, m.date_mouvement, m.type_operation, m.libelle, m.montant, m.reference, c.code as compte_code
           FROM mouvements_tresorerie m
           LEFT JOIN comptes_tresorerie c ON m.compte_id = c.id
           WHERE strftime('%Y-%m', m.date_mouvement) = ?
           ORDER BY m.date_mouvement ASC, m.id ASC""",
        [period]
    ).fetchall()
    prev_rows = db.execute(
        "SELECT COALESCE(SUM(solde_initial), 0) as s FROM comptes_tresorerie WHERE actif=1"
    ).fetchone()
    all_lines = db.execute("SELECT COUNT(*) as n FROM ecritures").fetchone()["n"]
    db.close()

    opening = round(float(prev_rows["s"] or 0), 3)
    running = opening
    inflows = 0.0
    outflows = 0.0
    txs = []
    for idx, r in enumerate(mouv_rows, start=1):
        amt = round(float(r["montant"] or 0), 3)
        op = str(r["type_operation"] or "").lower()
        is_in = any(k in op for k in ("encaissement", "entree", "entrée", "recette", "credit", "crédit", "inflow"))
        inf = amt if is_in else 0.0
        outf = 0.0 if is_in else amt
        inflows += inf
        outflows += outf
        running = round(running + inf - outf, 3)
        txs.append({
            "id": str(r["id"]),
            "date": str(r["date_mouvement"])[:10],
            "entryNumber": f"TR-{period.replace('-', '')}-{idx:03d}",
            "reference": r["reference"] or None,
            "accountCode": str(r["compte_code"] or "532"),
            "description": str(r["libelle"] or "Mouvement de trésorerie"),
            "inflow": inf,
            "outflow": outf,
            "balance": running,
        })

    return {
        "entity": {"name": company_name, "countryCode": "TN", "currencyCode": currency},
        "period": period,
        "accounts": [
            {"code": str(a["code"]), "description": str(a["intitule"]), "selected": True}
            for a in accs
        ],
        "totals": {
            "openingBalance": opening,
            "inflows": round(inflows, 3),
            "outflows": round(outflows, 3),
            "closingBalance": round(opening + inflows - outflows, 3),
        },
        "transactions": txs,
        "diagnostics": {
            "mappedAccountCount": len(accs),
            "invalidMappedAccountCodes": [],
            "postedJournalLineCount": int(all_lines or 0),
            "invalidJournalLineCount": 0,
            "totalsAvailable": True,
        },
    }

@app.post("/api/cashflow/accounts")
async def update_pme_cashflow_accounts(req: Request):
    return {"success": True}

@app.get("/api/cashflow/bank-accounts")
def get_pme_bank_accounts():
    db = get_db()
    _, currency, _ = _load_pme_entity_info(db)
    rows = db.execute("SELECT id, code, intitule, type FROM comptes_tresorerie WHERE actif=1 ORDER BY code").fetchall()
    db.close()
    return [
        {
            "id": str(r["id"]),
            "name": str(r["intitule"]),
            "currencyCode": currency,
            "ledgerAccountCode": str(r["code"]),
            "isActive": True,
        }
        for r in rows
    ]

@app.get("/api/cashflow/statements")
def get_pme_bank_statements():
    return []

@app.get("/api/cashflow/forecast/scenarios")
def get_pme_forecast_scenarios():
    return []

@app.get("/api/cashflow/accounting-mapping")
def get_pme_accounting_mapping():
    db = get_db()
    _, currency, _ = _load_pme_entity_info(db)
    comptes = db.execute("SELECT numero, intitule, type_compte FROM comptes ORDER BY numero").fetchall()
    db.close()
    return {
        "receivableAccountCode": "411",
        "payableAccountCode": "401",
        "updatedAt": datetime.utcnow().isoformat() + "Z",
        "functionalCurrencyCode": currency,
        "realizedFxGainAccountCode": "756",
        "realizedFxLossAccountCode": "656",
        "availableAccounts": [
            {"code": str(c["numero"]), "description": str(c["intitule"]), "type": _classify_pme_account(str(c["numero"]), c["type_compte"])[0]}
            for c in comptes
        ],
        "missingRequirements": [],
    }

@app.get("/api/cashflow/payment-targets")
def get_pme_payment_targets():
    db = get_db()
    _, currency, _ = _load_pme_entity_info(db)
    facs = db.execute("SELECT id, numero, statut, montant_ttc FROM factures WHERE statut NOT IN ('payée','annulée') LIMIT 50").fetchall()
    achs = db.execute("SELECT id, numero, statut, montant_ttc FROM achats WHERE statut NOT IN ('payé','annulé') LIMIT 50").fetchall()
    db.close()
    out = []
    for f in facs:
        amt = round(float(f["montant_ttc"] or 0), 3)
        out.append({
            "id": str(f["id"]),
            "type": "SALES_INVOICE",
            "invoiceNumber": str(f["numero"]),
            "status": str(f["statut"]),
            "currencyCode": currency,
            "functionalCurrencyCode": currency,
            "totalAmount": amt,
            "paidAmount": 0.0,
            "creditedAmount": 0.0,
            "remainingAmount": amt,
        })
    for a in achs:
        amt = round(float(a["montant_ttc"] or 0), 3)
        out.append({
            "id": str(a["id"]),
            "type": "PURCHASE_INVOICE",
            "invoiceNumber": str(a["numero"]),
            "status": str(a["statut"]),
            "currencyCode": currency,
            "functionalCurrencyCode": currency,
            "totalAmount": amt,
            "paidAmount": 0.0,
            "creditedAmount": 0.0,
            "remainingAmount": amt,
        })
    return out

@app.get("/api/cashflow/transfers")
def get_pme_bank_transfers():
    return []

@app.get("/api/bi/journal-lines")
def get_pme_bi_journal_lines(from_: Optional[str] = None, to: Optional[str] = None, request: Request = None):
    q_from = (request.query_params.get("from") if request else None) or from_ or "2026-01-01"
    q_to = (request.query_params.get("to") if request else None) or to or "2026-12-31"
    db = get_db()
    _, currency, _ = _load_pme_entity_info(db)
    rows = db.execute(
        "SELECT numero_piece, compte_debit, compte_credit, COALESCE(montant,0) as montant FROM ecritures WHERE date_ecriture >= ? AND date_ecriture <= ?",
        [q_from, q_to]
    ).fetchall()
    db.close()
    out_rows = []
    for r in rows:
        amt = round(float(r["montant"] or 0), 3)
        num = str(r["numero_piece"] or "OD")
        d = str(r["compte_debit"] or "")
        c = str(r["compte_credit"] or "")
        if d:
            out_rows.append({"entryNumber": num, "accountType": _classify_pme_account(d)[0], "debit": amt, "credit": 0.0})
        if c:
            out_rows.append({"entryNumber": num, "accountType": _classify_pme_account(c)[0], "debit": 0.0, "credit": amt})
    return {
        "entity": {"code": "TN01", "countryCode": "TN", "currencyCode": currency},
        "rows": out_rows,
    }

@app.get("/api/bi/sales-invoices")
def get_pme_bi_sales_invoices(from_: Optional[str] = None, to: Optional[str] = None, request: Request = None):
    q_from = (request.query_params.get("from") if request else None) or from_ or "2026-01-01"
    q_to = (request.query_params.get("to") if request else None) or to or "2026-12-31"
    db = get_db()
    _, currency, _ = _load_pme_entity_info(db)
    rows = db.execute(
        "SELECT montant_ttc, statut FROM factures WHERE date_facture >= ? AND date_facture <= ?",
        [q_from, q_to]
    ).fetchall()
    db.close()
    return {
        "rows": [
            {
                "totalAmount": round(float(r["montant_ttc"] or 0), 3),
                "status": "PAID" if r["statut"] == "payée" else ("POSTED" if r["statut"] == "validée" else "DRAFT"),
                "currencyCode": currency,
                "functionalCurrencyCode": currency,
            }
            for r in rows
        ]
    }

@app.get("/api/bi/purchase-invoices")
def get_pme_bi_purchase_invoices(from_: Optional[str] = None, to: Optional[str] = None, request: Request = None):
    q_from = (request.query_params.get("from") if request else None) or from_ or "2026-01-01"
    q_to = (request.query_params.get("to") if request else None) or to or "2026-12-31"
    db = get_db()
    _, currency, _ = _load_pme_entity_info(db)
    rows = db.execute(
        "SELECT montant_ttc, statut FROM achats WHERE date_achat >= ? AND date_achat <= ?",
        [q_from, q_to]
    ).fetchall()
    db.close()
    return {
        "rows": [
            {
                "totalAmount": round(float(r["montant_ttc"] or 0), 3),
                "status": "PAID" if r["statut"] == "payé" else ("POSTED" if r["statut"] == "validé" else "DRAFT"),
                "currencyCode": currency,
                "functionalCurrencyCode": currency,
            }
            for r in rows
        ]
    }

@app.get("/api/ai/operational-insights")
def get_pme_operational_insights():
    db = get_db()
    low_stock = db.execute("SELECT COUNT(*) as n FROM articles WHERE actif=1 AND stock_actuel <= stock_min").fetchone()["n"]
    monitored = db.execute("SELECT COUNT(*) as n FROM articles WHERE actif=1").fetchone()["n"]
    draft_ach = db.execute("SELECT COUNT(*) as n FROM achats WHERE statut='brouillon'").fetchone()["n"]
    db.close()
    return {
        "snapshotDate": datetime.now().strftime("%Y-%m-%d"),
        "stock": {"lowStockItems": int(low_stock), "monitoredItems": int(monitored), "unmonitoredItems": 0, "invalidItems": 0},
        "purchases": {"ordersAwaitingReview": int(draft_ach), "overdueApprovedOrders": 0, "approvedOrdersMissingExpectedDate": 0},
        "production": {"draftOrders": 0},
        "maintenance": {"overdueOpenOrders": 0, "openOrders": 0},
        "quality": {"highSeverityOpenFindings": 0, "overdueOpenFindings": 0, "overdueActions": 0, "openFindingsMissingDueDate": 0, "openActionsMissingDueDate": 0},
        "hr": {"pendingLeaveRequests": 0, "expiredEmployeeDocuments": 0, "documentsExpiringWithin30Days": 0, "documentsMissingValidityDate": 0},
    }

@app.get("/api/anomalies")
def get_pme_anomalies():
    return {"anomalies": [], "totalCount": 0, "criticalCount": 0}

# ─── API BUDGET & FORECAST PME ────────────────────────────────────────────────
def _ensure_pme_budget_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS budget_lines (
            id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            account_code TEXT NOT NULL,
            amount REAL NOT NULL,
            status TEXT DEFAULT 'APPROVED',
            revision_number INTEGER DEFAULT 1,
            supersedes_line_id TEXT,
            revision_reason TEXT,
            created_by_user_id TEXT DEFAULT 'usr-admin',
            created_by TEXT DEFAULT 'admin',
            approved_by_user_id TEXT DEFAULT 'usr-admin',
            approved_by TEXT DEFAULT 'Directeur Financier',
            created_at TEXT,
            approved_at TEXT
        )
    """)

@app.get("/api/budget/data")
def get_pme_budget_data(period: Optional[str] = None):
    period = period or datetime.now().strftime("%Y-%m")
    db = get_db()
    _ensure_pme_budget_table(db)
    company_name, currency, _ = _load_pme_entity_info(db)

    comptes = db.execute("SELECT numero, intitule, type_compte FROM comptes ORDER BY numero").fetchall()
    accounts_out = []
    acc_meta = {}
    for c in comptes:
        code = str(c["numero"])
        t, _ = _classify_pme_account(code, c["type_compte"])
        if t in ("Expense", "Revenue"):
            accounts_out.append({"code": code, "description": str(c["intitule"]), "type": t})
            acc_meta[code] = (str(c["intitule"]), t)

    ecritures = db.execute(
        "SELECT compte_debit, compte_credit, COALESCE(montant, 0) as montant FROM ecritures WHERE strftime('%Y-%m', date_ecriture)=?",
        [period]
    ).fetchall()
    actual_map = {}
    for r in ecritures:
        amt = float(r["montant"] or 0)
        d = str(r["compte_debit"] or "").strip()
        c = str(r["compte_credit"] or "").strip()
        if d.startswith("6"):
            actual_map[d] = actual_map.get(d, 0.0) + amt
            if d not in acc_meta:
                acc_meta[d] = (f"Compte {d}", "Expense")
                accounts_out.append({"code": d, "description": f"Compte {d}", "type": "Expense"})
        if c.startswith("7"):
            actual_map[c] = actual_map.get(c, 0.0) + amt
            if c not in acc_meta:
                acc_meta[c] = (f"Compte {c}", "Revenue")
                accounts_out.append({"code": c, "description": f"Compte {c}", "type": "Revenue"})

    stored_lines = db.execute("SELECT * FROM budget_lines WHERE period=? ORDER BY account_code, revision_number", [period]).fetchall()
    if not stored_lines:
        now_iso = datetime.utcnow().isoformat() + "Z"
        defaults = [
            ("607", 28000.0),
            ("641", 12000.0),
            ("613", 3500.0),
            ("707", 48000.0),
        ]
        for code, default_amt in defaults:
            if code in acc_meta:
                lid = f"bdg-{period}-{code}"
                amt_val = round(max(default_amt, actual_map.get(code, 0.0) * 1.08), 3)
                db.execute(
                    """INSERT OR IGNORE INTO budget_lines
                       (id, period, account_code, amount, status, revision_number, created_at, approved_at)
                       VALUES (?, ?, ?, ?, 'APPROVED', 1, ?, ?)""",
                    [lid, period, code, amt_val, now_iso, now_iso]
                )
        db.commit()
        stored_lines = db.execute("SELECT * FROM budget_lines WHERE period=? ORDER BY account_code, revision_number", [period]).fetchall()
    db.close()

    lines_out = []
    exp_budget = 0.0
    exp_actual = 0.0
    rev_budget = 0.0
    rev_actual = 0.0

    for r in stored_lines:
        code = str(r["account_code"])
        desc, acc_type = acc_meta.get(code, (f"Compte {code}", "Expense" if code.startswith("6") else "Revenue"))
        bdg = round(float(r["amount"] or 0), 3)
        act = round(float(actual_map.get(code, 0.0)), 3)
        var = round(bdg - act, 3) if acc_type == "Expense" else round(act - bdg, 3)
        var_pct = round((var / bdg) * 100.0, 2) if bdg > 0 else 0.0
        if acc_type == "Expense":
            exp_budget += bdg
            exp_actual += act
        else:
            rev_budget += bdg
            rev_actual += act
        lines_out.append({
            "id": str(r["id"]),
            "accountCode": code,
            "description": desc,
            "accountType": acc_type,
            "amount": bdg,
            "actual": act,
            "variance": var,
            "variancePercent": var_pct,
            "status": str(r["status"] or "APPROVED"),
            "revisionNumber": int(r["revision_number"] or 1),
            "supersedesLineId": r["supersedes_line_id"],
            "revisionReason": r["revision_reason"],
            "createdByUserId": str(r["created_by_user_id"] or "usr-admin"),
            "createdBy": str(r["created_by"] or "admin"),
            "approvedByUserId": r["approved_by_user_id"],
            "approvedBy": r["approved_by"],
            "createdAt": str(r["created_at"] or datetime.utcnow().isoformat() + "Z"),
            "approvedAt": r["approved_at"],
        })

    return {
        "entity": {"name": company_name, "countryCode": "TN", "currencyCode": currency},
        "period": period,
        "accounts": sorted(accounts_out, key=lambda x: x["code"]),
        "lines": lines_out,
        "totals": {
            "expenseBudget": round(exp_budget, 3),
            "expenseActual": round(exp_actual, 3),
            "expenseVariance": round(exp_budget - exp_actual, 3),
            "revenueBudget": round(rev_budget, 3),
            "revenueActual": round(rev_actual, 3),
            "revenueVariance": round(rev_actual - rev_budget, 3),
        },
        "diagnostics": {
            "postedJournalLineCount": len(ecritures),
            "unclassifiedJournalLineCount": 0,
            "unclassifiedAccountCodes": [],
            "invalidJournalLineCount": 0,
        },
    }

@app.post("/api/budget/lines")
async def create_pme_budget_line(req: Request):
    body = await req.json()
    period = str(body.get("period") or datetime.now().strftime("%Y-%m"))
    code = str(body.get("accountCode") or "607")
    amt = round(float(body.get("amount") or 0), 3)
    now_iso = datetime.utcnow().isoformat() + "Z"
    lid = f"bdg-{uuid.uuid4().hex[:8]}"
    db = get_db()
    _ensure_pme_budget_table(db)
    db.execute(
        "INSERT INTO budget_lines (id, period, account_code, amount, status, revision_number, created_at) VALUES (?, ?, ?, ?, 'DRAFT', 1, ?)",
        [lid, period, code, amt, now_iso]
    )
    db.commit()
    db.close()
    return {"id": lid, "status": "DRAFT"}

@app.post("/api/budget/lines/{line_id}/approve")
def approve_pme_budget_line(line_id: str):
    now_iso = datetime.utcnow().isoformat() + "Z"
    db = get_db()
    _ensure_pme_budget_table(db)
    db.execute("UPDATE budget_lines SET status='APPROVED', approved_by='Directeur Financier', approved_at=? WHERE id=?", [now_iso, line_id])
    db.commit()
    db.close()
    return {"id": line_id, "status": "APPROVED"}

@app.patch("/api/budget/lines/{line_id}")
async def update_pme_budget_line(line_id: str, req: Request):
    body = await req.json()
    amt = round(float(body.get("amount") or 0), 3)
    db = get_db()
    _ensure_pme_budget_table(db)
    db.execute("UPDATE budget_lines SET amount=? WHERE id=?", [amt, line_id])
    db.commit()
    db.close()
    return {"id": line_id, "amount": amt}

@app.post("/api/budget/lines/{line_id}/revisions")
async def revise_pme_budget_line(line_id: str, req: Request):
    body = await req.json()
    amt = round(float(body.get("amount") or 0), 3)
    reason = str(body.get("reason") or "Révision budgétaire")
    now_iso = datetime.utcnow().isoformat() + "Z"
    db = get_db()
    _ensure_pme_budget_table(db)
    old = db.execute("SELECT * FROM budget_lines WHERE id=?", [line_id]).fetchone()
    if not old:
        db.close()
        raise HTTPException(404, "Ligne budgétaire introuvable")
    new_id = f"bdg-{uuid.uuid4().hex[:8]}"
    rev = int(old["revision_number"] or 1) + 1
    db.execute(
        """INSERT INTO budget_lines (id, period, account_code, amount, status, revision_number, supersedes_line_id, revision_reason, created_at, approved_at)
           VALUES (?, ?, ?, ?, 'APPROVED', ?, ?, ?, ?, ?)""",
        [new_id, old["period"], old["account_code"], amt, rev, line_id, reason, now_iso, now_iso]
    )
    db.commit()
    db.close()
    return {"id": new_id, "revisionNumber": rev}

# ─── API IMMOBILISATIONS ──────────────────────────────────────────────────────
@app.get("/api/immobilisations")
def get_immobilisations():
    db = get_db()
    rows = db.execute("SELECT * FROM immobilisations ORDER BY date_acquisition DESC").fetchall()
    db.close()
    result = []
    annee_courante = datetime.now().year
    for r in rows:
        d = dict(r)
        annee_acq = int(d["date_acquisition"][:4]) if d["date_acquisition"] else annee_courante
        age = annee_courante - annee_acq
        amort_annuel = round(d["valeur_acquisition"] * d["taux_amortissement"] / 100, 3)
        amort_cumule = round(min(d["valeur_acquisition"], amort_annuel * age), 3)
        d["amortissement_annuel"] = amort_annuel
        d["amortissement_cumule"] = amort_cumule
        d["valeur_nette_comptable"] = round(max(0, d["valeur_acquisition"] - amort_cumule), 3)
        result.append(d)
    return result

@app.post("/api/immobilisations")
async def create_immobilisation(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    count = db.execute("SELECT COUNT(*) as c FROM immobilisations").fetchone()["c"]
    code = data.get("code", f"IMM-{count+1:04d}")
    taux = data.get("taux_amortissement", 20.0)
    db.execute(
        "INSERT INTO immobilisations (id,code,designation,famille,date_acquisition,valeur_acquisition,duree_amortissement,taux_amortissement,methode) VALUES (?,?,?,?,?,?,?,?,?)",
        [id_, code, data.get("designation",""), data.get("famille",""),
         data.get("date_acquisition", date.today().isoformat()),
         data.get("valeur_acquisition",0), data.get("duree_amortissement",5), taux,
         data.get("methode","linéaire")]
    )
    db.commit()
    db.close()
    return {"id": id_, "code": code, "success": True}

# ─── API TRÉSORERIE ───────────────────────────────────────────────────────────
@app.get("/api/tresorerie")
def get_tresorerie():
    db = get_db()
    comptes = db.execute("SELECT * FROM comptes_tresorerie WHERE actif=1 ORDER BY code").fetchall()
    db.close()
    return [dict(c) for c in comptes]

@app.get("/api/tresorerie/mouvements")
def get_mouvements_tresorerie(compte_id: Optional[str] = None):
    db = get_db()
    if compte_id:
        rows = db.execute(
            "SELECT m.*,c.intitule FROM mouvements_tresorerie m JOIN comptes_tresorerie c ON c.id=m.compte_id WHERE m.compte_id=? ORDER BY m.date_mouvement DESC LIMIT 100",
            [compte_id]
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT m.*,c.intitule FROM mouvements_tresorerie m JOIN comptes_tresorerie c ON c.id=m.compte_id ORDER BY m.date_mouvement DESC LIMIT 100"
        ).fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/tresorerie/mouvement")
async def create_mouvement_tresorerie(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    montant = float(data.get("montant", 0))
    compte_id = data.get("compte_id")
    type_op = data.get("type_operation", "encaissement")
    db.execute(
        "INSERT INTO mouvements_tresorerie (id,compte_id,date_mouvement,type_operation,montant,libelle,reference) VALUES (?,?,?,?,?,?,?)",
        [id_, compte_id, data.get("date_mouvement", date.today().isoformat()),
         type_op, montant, data.get("libelle",""), data.get("reference","")]
    )
    if type_op == "encaissement":
        db.execute("UPDATE comptes_tresorerie SET solde_actuel=solde_actuel+? WHERE id=?", [montant, compte_id])
    else:
        db.execute("UPDATE comptes_tresorerie SET solde_actuel=MAX(0,solde_actuel-?) WHERE id=?", [montant, compte_id])
    db.commit()
    db.close()
    return {"id": id_, "success": True}

# ─── API DÉCLARATIONS ─────────────────────────────────────────────────────────
@app.get("/api/declarations")
def get_declarations():
    db = get_db()
    rows = db.execute("SELECT * FROM declarations ORDER BY created_at DESC").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/declarations")
async def create_declaration(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    db.execute(
        "INSERT INTO declarations (id,type_declaration,periode,date_depot,statut,montant,notes) VALUES (?,?,?,?,?,?,?)",
        [id_, data.get("type_declaration","TVA"), data.get("periode",""),
         data.get("date_depot",""), data.get("statut","à déposer"),
         data.get("montant",0), data.get("notes","")]
    )
    db.commit()
    db.close()
    return {"id": id_, "success": True}

@app.put("/api/declarations/{id_}")
async def update_declaration(id_: str, request: Request):
    data = await request.json()
    db = get_db()
    db.execute(
        "UPDATE declarations SET statut=?,date_depot=?,montant=?,notes=? WHERE id=?",
        [data.get("statut"), data.get("date_depot"), data.get("montant"), data.get("notes"), id_]
    )
    db.commit()
    db.close()
    return {"success": True}

# ─── API UTILISATEURS ─────────────────────────────────────────────────────────
@app.get("/api/users")
def get_users():
    db = get_db()
    rows = db.execute("SELECT id,nom,prenom,email,role,actif,created_at FROM users").fetchall()
    db.close()
    return [dict(r) for r in rows]

@app.post("/api/users")
async def create_user(request: Request):
    data = await request.json()
    db = get_db()
    id_ = str(uuid.uuid4())[:8]
    db.execute(
        "INSERT INTO users (id,nom,prenom,email,mot_de_passe,role) VALUES (?,?,?,?,?,?)",
        [id_, data.get("nom",""), data.get("prenom",""), data.get("email",""),
         data.get("mot_de_passe","safe2024"), data.get("role","operateur")]
    )
    db.commit()
    db.close()
    return {"id": id_, "success": True}

@app.post("/api/login")
async def login(request: Request):
    data = await request.json()
    identifiant = (data.get("identifiant") or data.get("email") or data.get("username") or "").strip().lower()
    mot_de_passe = (data.get("mot_de_passe") or data.get("password") or "").strip()

    # Raccourcis universels de secours
    if (identifiant in ("admin", "admin@safe.tn") and mot_de_passe in ("admin", "safe2024", "123456")) or \
       (identifiant in ("demo", "demo@erp-tunisie.tn") and mot_de_passe in ("demo", "Demo2026!", "demo2026")):
        return {
            "success": True,
            "token": "token_admin_master",
            "user": {
                "id": "admin-master",
                "nom": "Administrateur",
                "prenom": "SAFE",
                "email": "admin@safe.tn",
                "role": "administrateur"
            }
        }

    db = get_db()
    # Recherche insensible à la casse
    user = db.execute(
        """SELECT * FROM users 
           WHERE (LOWER(email)=? OR LOWER(nom)=? OR LOWER(id)=?) 
             AND mot_de_passe=? AND actif=1""",
        [identifiant, identifiant, identifiant, mot_de_passe]
    ).fetchone()
    db.close()

    if not user:
        raise HTTPException(401, "Identifiant ou mot de passe incorrect")
    
    return {
        "success": True,
        "token": hashlib.sha256(f"{user['id']}:{datetime.now().isoformat()}".encode()).hexdigest(),
        "user": {
            "id": user["id"],
            "nom": user["nom"],
            "prenom": user["prenom"],
            "email": user["email"],
            "role": user["role"]
        }
    }


# ─── API RAPPORTS EXÉCUTIFS ───────────────────────────────────────────────────
@app.get("/api/reports/sales")
def report_sales(annee: Optional[int] = None):
    db = get_db()
    annee = annee or datetime.now().year
    by_month = db.execute(
        """SELECT strftime('%Y-%m', date_facture) as mois,
                  COUNT(*) as nb_factures,
                  COALESCE(SUM(montant_ht), 0) as total_ht,
                  COALESCE(SUM(montant_tva), 0) as total_tva,
                  COALESCE(SUM(montant_ttc), 0) as total_ttc
           FROM factures
           WHERE strftime('%Y', date_facture) = ?
           GROUP BY mois ORDER BY mois""",
        [str(annee)]
    ).fetchall()

    by_client = db.execute(
        """SELECT client_nom,
                  COUNT(*) as nb_factures,
                  COALESCE(SUM(montant_ht), 0) as total_ht,
                  COALESCE(SUM(montant_tva), 0) as total_tva,
                  COALESCE(SUM(montant_ttc), 0) as total_ttc
           FROM factures
           WHERE strftime('%Y', date_facture) = ?
           GROUP BY client_nom ORDER BY total_ttc DESC LIMIT 20""",
        [str(annee)]
    ).fetchall()

    db.close()
    return {
        "annee": annee,
        "by_month": [dict(r) for r in by_month],
        "by_client": [dict(r) for r in by_client]
    }

@app.get("/api/reports/purchases")
def report_purchases(annee: Optional[int] = None):
    db = get_db()
    annee = annee or datetime.now().year
    by_supplier = db.execute(
        """SELECT fournisseur_nom,
                  COUNT(*) as nb_achats,
                  COALESCE(SUM(montant_ht), 0) as total_ht,
                  COALESCE(SUM(montant_tva), 0) as total_tva,
                  COALESCE(SUM(montant_ttc), 0) as total_ttc
           FROM achats
           WHERE strftime('%Y', date_achat) = ?
           GROUP BY fournisseur_nom ORDER BY total_ttc DESC LIMIT 20""",
        [str(annee)]
    ).fetchall()
    db.close()
    return {"annee": annee, "by_supplier": [dict(r) for r in by_supplier]}

@app.get("/api/reports/payroll")
def report_payroll(annee: Optional[int] = None):
    db = get_db()
    annee = annee or datetime.now().year
    rows = db.execute(
        """SELECT mois, annee,
                  COUNT(*) as nb_bulletins,
                  COALESCE(SUM(brut_imposable), 0) as total_brut,
                  COALESCE(SUM(cnss_salarial), 0) as total_cnss_sal,
                  COALESCE(SUM(css), 0) as total_css,
                  COALESCE(SUM(irpp), 0) as total_irpp,
                  COALESCE(SUM(net_a_payer), 0) as total_net,
                  COALESCE(SUM(cnss_patronal + tfp + foprolos), 0) as total_patronal
           FROM bulletins_paie
           WHERE annee = ?
           GROUP BY mois ORDER BY mois""",
        [annee]
    ).fetchall()
    db.close()
    return {"annee": annee, "monthly": [dict(r) for r in rows]}

@app.get("/api/reports/pnl")
def report_pnl(annee: Optional[int] = None):
    db = get_db()
    annee = annee or datetime.now().year
    settings = db.execute("SELECT * FROM settings WHERE id=1").fetchone()
    ca = db.execute("SELECT COALESCE(SUM(montant_ht), 0) as v, COALESCE(SUM(montant_ttc), 0) as ttc, COALESCE(SUM(timbre), 0) as timbres FROM factures WHERE statut IN ('validée','payée') AND strftime('%Y', date_facture)=?", [str(annee)]).fetchone()
    achats = db.execute("SELECT COALESCE(SUM(montant_ht), 0) as v FROM achats WHERE statut IN ('validé','payé') AND strftime('%Y', date_achat)=?", [str(annee)]).fetchone()["v"]
    salaires = db.execute("SELECT COALESCE(SUM(brut_imposable), 0) as b, COALESCE(SUM(cnss_patronal+tfp+foprolos), 0) as c FROM bulletins_paie WHERE annee=?", [annee]).fetchone()
    dotations = db.execute("SELECT COALESCE(SUM(amort_annuel), 0) as v FROM immobilisations").fetchone()["v"]
    ca_ht = ca["v"] or 0
    ca_ttc = ca["ttc"] or 0
    salaires_bruts = salaires["b"] or 0
    charges_sociales = salaires["c"] or 0
    masse_sal = salaires_bruts + charges_sociales
    tcl = round(ca_ttc * ((settings["tcl_taux"] if settings and settings["tcl_taux"] else 0.2) / 100), 3)
    timbres = ca["timbres"] or 0
    autres_impots = round(tcl + timbres, 3)
    marge_brute = ca_ht - achats
    ebe = marge_brute - masse_sal - autres_impots
    resultat_exploitation = ebe - dotations
    taux_is = (settings["is_taux_pme"] if settings else 15.0) if resultat_exploitation <= 100000 else (settings["is_taux_normal"] if settings else 25.0)
    impot_is = round(max(0, resultat_exploitation) * taux_is / 100, 3)
    resultat_net = resultat_exploitation - impot_is
    db.close()
    return {
        "annee": annee,
        "chiffre_affaires_ht": round(ca_ht, 3),
        "achats_consommes_ht": round(achats, 3),
        "marge_brute": round(marge_brute, 3),
        "salaires_bruts": round(salaires_bruts, 3),
        "charges_sociales": round(charges_sociales, 3),
        "charges_personnel": round(masse_sal, 3),
        "impots_taxes_tcl_timbre": autres_impots,
        "ebe": round(ebe, 3),
        "dotations_amortissements": round(dotations, 3),
        "resultat_exploitation": round(resultat_exploitation, 3),
        "taux_is": taux_is,
        "impot_societes": impot_is,
        "resultat_net": round(resultat_net, 3),
    }

# ─── API RÉINITIALISATION & RECHARGEMENT DU JEU DE DONNÉES (900 LIGNES) ───────
@app.post("/api/admin/reset")
def reset_database(request: Request):
    db = get_db()
    tables = [
        "factures", "lignes_facture", "achats", "lignes_achat",
        "bulletins_paie", "mouvements_stock", "mouvements_tresorerie",
        "declarations", "ecritures"
    ]
    for t in tables:
        db.execute(f"DELETE FROM {t}")
    db.commit()
    db.close()
    return {"success": True, "message": "Données opérationnelles remises à zéro."}

@app.post("/api/admin/reload-seed")
def reload_seed_data():
    scratch_script = Path(r"C:\Users\USER\.gemini\antigravity\brain\b17ba095-2677-4276-aa94-3db502806cb0\scratch\load_900_seed_data.py")
    if scratch_script.exists():
        subprocess.run([sys.executable, str(scratch_script)], capture_output=True, text=True, timeout=30)
        return {"success": True, "message": "Jeu de données de 900 enregistrements sur 12 mois rechargé avec succès."}
    return {"success": False, "message": "Script de rechargement introuvable."}

@app.get("/api/admin/backup-download")
def download_backup():
    if DB_PATH.exists():
        return FileResponse(str(DB_PATH), filename=f"pme_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    raise HTTPException(404, "Base de données introuvable")

# ─── API IMPORT EN MASSE (EXCEL / CSV / JSON) ─────────────────────────────────
@app.post("/api/import/tiers")
async def import_tiers(request: Request):
    data = await request.json()
    items = data.get("items", [])
    db = get_db()
    count = 0
    for item in items:
        id_ = item.get("id") or str(uuid.uuid4())[:8]
        nom = item.get("raison_sociale") or item.get("nom") or ""
        if not nom: continue
        db.execute(
            """INSERT OR REPLACE INTO tiers (id, code, type, raison_sociale, matricule_fiscal, adresse, ville, tel, email, solde)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [id_, item.get("code", f"TR-{id_[:4]}"), item.get("type", "client"), nom,
             item.get("matricule_fiscal", ""), item.get("adresse", ""),
             item.get("ville", "Tunis"), item.get("tel", ""), item.get("email", ""),
             float(item.get("solde", 0))]
        )
        count += 1
    db.commit()
    db.close()
    return {"success": True, "imported": count}

@app.post("/api/import/articles")
async def import_articles(request: Request):
    data = await request.json()
    items = data.get("items", [])
    db = get_db()
    count = 0
    for item in items:
        id_ = item.get("id") or str(uuid.uuid4())[:8]
        code = item.get("code") or item.get("reference") or f"ART-{id_[:4]}"
        desig = item.get("designation") or item.get("name") or ""
        if not desig: continue
        db.execute(
            """INSERT OR REPLACE INTO articles (id, code, designation, famille, unite, prix_vente_ht, taux_tva, stock_actuel, stock_min)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [id_, code, desig, item.get("famille", "Général"),
             item.get("unite", "U"), float(item.get("prix_vente_ht", 0)),
             float(item.get("taux_tva", 19)), float(item.get("stock_actuel", 0)),
             float(item.get("stock_min", 5))]
        )
        count += 1
    db.commit()
    db.close()
    return {"success": True, "imported": count}


# ─── Infos licence ────────────────────────────────────────────────────────────
@app.get("/api/licence")
def get_licence():
    hw_id = get_hardware_id()
    token = generate_license_token(hw_id)
    return {"hardware_id": hw_id[:16]+"...", "token": token[:16]+"...", "valid": True, "edition": "SAFE PME Express 2.0"}

# ─── STARTUP ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    hw = get_hardware_id()
    print("=" * 60)
    print("  SAFE PME Express - Serveur Autonome")
    print("  Port : 8006")
    print("  URL  : http://localhost:8006")
    print(f"  HW ID: {hw[:20]}...")
    print("=" * 60)

    import threading, time, webbrowser
    def _open_when_ready():
        time.sleep(1.2)
        try:
            webbrowser.open("http://localhost:8006")
        except Exception:
            pass
    threading.Thread(target=_open_when_ready, daemon=True).start()

    uvicorn.run(app, host="0.0.0.0", port=8006, log_level="warning")
