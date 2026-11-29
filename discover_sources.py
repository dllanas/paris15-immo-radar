"""
discover_sources.py — France-Wide Public Real Estate Source Discovery for Paris 15e (75015)

Generates and updates `sources.json` using 3 complementary France-wide levers
(zero geographic restriction on agency headquarters — only the apartment itself
is filtered against the Paris 15e red polygon in `scraper.py`):

  1. 55+ Curated National Portals, Notaires, Mandataire Networks, Prestige & Paris 15e Agencies
     (pre-filtered on 75015 / Paris 15e where supported).
  2. France-wide Web Search (`discover_france_wide_75015_pages`) to uncover public pages
     anywhere in France listing apartments for sale in 75015.
  3. OpenStreetMap France-wide (`area["ISO3166-1"="FR"]`, `office=estate_agent`) +
     French Government SIRENE / Recherche Entreprises API (`activite_principale=68.31Z`)
     with automatic `/vente` or `/achat` catalog URL resolution (`resolve_sales_catalog_url`).
"""

import json
import os
import random
import re
import time
from datetime import datetime, timezone
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

# ==============================================================================
# 1. HTTP SESSION & DOMAIN EXCLUSIONS (100% LOGIN-FREE PUBLIC SOURCES ONLY)
# ==============================================================================
SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.7",
    "Accept-Encoding": "gzip, deflate",
    "DNT": "1",
})

# Login-walled, heavy anti-bot, or non-listing aggregator/social domains to skip
EXCLUDED_DOMAINS = {
    "jinka.fr", "leboncoin.fr", "bienici.com", "gensdeconfiance.com",
    "seloger.com", "selogerneuf.com", "bellesdemeures.com",
    "facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com",
    "youtube.com", "tiktok.com", "pinterest.com", "wikipedia.org",
    "google.com", "google.fr", "bing.com", "duckduckgo.com",
    "pagesjaunes.fr", "societe.com", "pappers.fr", "verif.com",
    "meilleursagents.com", "trustpilot.com", "avis-verifies.com",
    "service-public.fr", "gouv.fr", "impots.gouv.fr", "insee.fr",
    "leparisien.fr", "lemonde.fr", "lefigaro.fr", "bfmtv.com", "capital.fr",
}

CATALOG_KEYWORDS = (
    "/vente", "/ventes", "/achat", "/acheter", "/a-vendre",
    "/annonces", "/biens", "/nos-biens", "/immobilier/vente",
    "/proprietes", "/catalogue", "/recherche",
)

BAD_PATH_KEYWORDS = (
    "location", "louer", "a-louer", "estimer", "estimation", "vendus",
    "biens-vendus", "contact", "mentions-legales", "politique", "cgu",
    "recrutement", "blog", "actualites", "syndic", "gestion", "parking",
    "login", "connexion", "mon-compte", ".pdf", ".jpg", ".png",
)

# ==============================================================================
# 2. LEVER 1: 55+ CURATED NATIONAL PORTALS, NOTAIRES, MANDATAIRES & AGENCIES
# ==============================================================================
CURATED_SOURCES = [
    # --- Notaires (National) ---
    {
        "id": "notaires-fr",
        "name": "Immobilier.notaires.fr",
        "url": "https://www.immobilier.notaires.fr/fr/annonces-immobilieres-liste?typeTransaction=VENTE&typeBien=APP&localite=PARIS+15+75015&surfaceMin=60",
        "category": "notaires",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Portail officiel des Notaires de France (75015 ≥60m²)",
    },
    {
        "id": "immonot",
        "name": "Immonot (Notaires)",
        "url": "https://www.immonot.com/immobilier/vente-appartement-paris-15e-arrondissement-75015.html",
        "category": "notaires",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Annonces immobilières notariales France entière (75015)",
    },

    # --- Portails Nationaux Publics (Pré-filtrés 75015) ---
    {
        "id": "figaro",
        "name": "Figaro Immobilier",
        "url": "https://immobilier.lefigaro.fr/annonces/immobilier-vente-appartement-paris+15eme+75015.html?surfaceMin=60&option=ascenseur",
        "category": "portal",
        "scope": "national",
        "priority": "core",
        "parser": "figaro",
        "note": "Portail national pré-filtré Paris 15e ≥60m² + ascenseur",
    },
    {
        "id": "pap",
        "name": "PAP (De Particulier à Particulier)",
        "url": "https://www.pap.fr/annonce/vente-appartements-paris-15e-g37782-a-partir-de-60-m2",
        "category": "portal",
        "scope": "national",
        "priority": "core",
        "parser": "pap",
        "note": "Ventes entre particuliers sans frais d'agence (75015 ≥60m²)",
    },
    {
        "id": "paruvendu",
        "name": "ParuVendu Immobilier",
        "url": "https://www.paruvendu.fr/immobilier/vente/appartement/paris-15eme-75015/",
        "category": "portal",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Portail national public — appartements Paris 15e",
    },
    {
        "id": "superimmo",
        "name": "Superimmo",
        "url": "https://www.superimmo.com/achat/ile-de-france/paris/paris-15eme-arrondissement/appartement",
        "category": "portal",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Portail national public — Paris 15e",
    },
    {
        "id": "avendrealouer",
        "name": "A Vendre A Louer",
        "url": "https://www.avendrealouer.fr/recherche.html?pageIndex=1&sortPropertyName=ReleaseDate&sortDirection=Descending&searchTypeID=1&typeGroupCategoryID=1&localityIds=3-750115&typeGroupIds=2&minimumSurface=60",
        "category": "portal",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Portail national pré-filtré Paris 15e ≥60m²",
    },
    {
        "id": "greenacres",
        "name": "Green-Acres France",
        "url": "https://www.green-acres.fr/properties/paris-15eme-75015/appartement",
        "category": "portal",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Portail public France & international — Paris 15e",
    },
    {
        "id": "logicimmo",
        "name": "Logic-Immo",
        "url": "https://www.logic-immo.com/vente-immobilier-paris-15eme-75015,100_1/options/groupprptypesids=1/minarea=60",
        "category": "portal",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Portail national — Paris 15e ≥60m²",
    },

    # --- Néo-Agences & Frais Fixes (France entière) ---
    {
        "id": "hosman",
        "name": "Hosman",
        "url": "https://www.hosman.co/annonces",
        "category": "neo-agency",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Néo-agence à frais fixes — ventes publiques",
    },
    {
        "id": "liberkeys",
        "name": "Liberkeys",
        "url": "https://liberkeys.com/acheter/paris-75015",
        "category": "neo-agency",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Agence digitale nationale — Paris 15e",
    },
    {
        "id": "imop",
        "name": "Imop",
        "url": "https://www.imop.fr/acheter/paris-15",
        "category": "neo-agency",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Agence à commission fixe — Paris 15e",
    },
    {
        "id": "homki",
        "name": "Homki",
        "url": "https://www.homki-immobilier.com/achat/paris-15e-arrondissement-75015",
        "category": "neo-agency",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Agence nationale frais fixes — Paris 15e",
    },
    {
        "id": "casavo",
        "name": "Casavo",
        "url": "https://casavo.com/fr/acheter-maison/paris/",
        "category": "neo-agency",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Plateforme d'achat immobilier — Paris",
    },

    # --- Maisons de Prestige & Réseaux Parisiens / Nationaux ---
    {
        "id": "junot",
        "name": "Junot Immobilier",
        "url": "https://www.junot.fr/fr/ventes/appartement/paris-15eme",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Immobilier résidentiel & prestige — Paris 15e",
    },
    {
        "id": "moriss",
        "name": "Moriss Immobilier",
        "url": "https://www.morissimmobilier.com/fr/ventes/paris-15eme",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau résidentiel parisien — Paris 15e",
    },
    {
        "id": "espaces-atypiques",
        "name": "Espaces Atypiques",
        "url": "https://www.espaces-atypiques.com/ventes/?location=75015&type=appartement",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national biens de caractère — 75015",
    },
    {
        "id": "daniel-feau",
        "name": "Daniel Féau",
        "url": "https://www.danielfeau.com/fr/ventes/paris-15eme",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Prestige Paris — 15e arrondissement",
    },
    {
        "id": "barnes",
        "name": "Barnes Paris",
        "url": "https://www.barnes-paris.com/achat-immobilier-luxe/paris-15eme/",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Barnes International — Paris 15e",
    },
    {
        "id": "varenne",
        "name": "Agence Varenne",
        "url": "https://www.agencevarenne.fr/fr/ventes/",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Immobilier Rive Gauche & Paris",
    },
    {
        "id": "kretz",
        "name": "Kretz Real Estate",
        "url": "https://www.kretzrealestate.com/fr/biens-a-vendre/",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau familial France & Paris",
    },
    {
        "id": "engel-volkers",
        "name": "Engel & Völkers Paris",
        "url": "https://www.engelvoelkers.com/fr-fr/paris/",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau international — Paris",
    },
    {
        "id": "sothebys",
        "name": "Sotheby's Realty France",
        "url": "https://www.proprietesparisiennes-sothebysrealty.com/fr/ventes/paris-15eme/",
        "category": "prestige",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Propriétés Parisiennes Sotheby's — 15e",
    },
    {
        "id": "breteuilhomes",
        "name": "Breteuil Homes",
        "url": "https://breteuilhomes.com/achat/paris?surface=60&subAreas=15eme",
        "category": "prestige",
        "scope": "local",
        "priority": "core",
        "parser": "breteuil",
        "note": "Agences Cambronne & Émile Zola — pré-filtré ≥60m²",
    },

    # --- Réseaux Nationaux & Mandataires France Entière (Pré-filtrés 75015) ---
    {
        "id": "laforet15",
        "name": "Laforêt Paris 15e",
        "url": "https://www.laforet.com/acheter/rechercher?filter[types][]=apartment&filter[cities][]=75115&filter[surface_min]=60",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "laforet",
        "note": "Réseau national — attributs structurés surface + ascenseur",
    },
    {
        "id": "orpi15",
        "name": "Orpi Paris 15e",
        "url": "https://www.orpi.com/recherche/buy?realEstateTypes[]=appartement&locations[0][value]=paris-15&surface[min]=60",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "orpi",
        "note": "Coopérative nationale — coordonnées GPS + 75015 ≥60m²",
    },
    {
        "id": "citya",
        "name": "Citya Immobilier",
        "url": "https://www.citya.com/annonces/vente/appartement/paris-15e-arrondissement-75015",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "citya",
        "note": "Syndic & ventes national — coordonnées GPS exactes",
    },
    {
        "id": "c21-france",
        "name": "Century 21 France (75015)",
        "url": "https://www.century21.fr/annonces/f/achat-appartement/v-paris+15eme/s-60-/",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national Century 21 — Paris 15e ≥60m²",
    },
    {
        "id": "stephane-plaza",
        "name": "Stéphane Plaza Immobilier",
        "url": "https://www.stephaneplazaimmobilier.com/immobilier-acheter?target=buy&type=1&location=75015&surface_min=60",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national — Paris 15e ≥60m²",
    },
    {
        "id": "guy-hoquet",
        "name": "Guy Hoquet",
        "url": "https://www.guy-hoquet.com/achat-vente/appartement/paris-15eme-75015",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national — appartements Paris 15e",
    },
    {
        "id": "era-immo",
        "name": "ERA Immobilier",
        "url": "https://www.eraimmobilier.com/acheter/appartement/paris-15eme-75015",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national ERA — Paris 15e",
    },
    {
        "id": "nestenn",
        "name": "Nestenn Immobilier",
        "url": "https://nestenn.com/achat-appartement-paris-15-75015",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national Nestenn — Paris 15e",
    },
    {
        "id": "arthurimmo",
        "name": "Arthurimmo.com",
        "url": "https://www.arthurimmo.com/recherche,basic.htm?idtt=2&idtypebien=1&ci=750115&surfacemin=60",
        "category": "network",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national experts immobiliers — 75015 ≥60m²",
    },
    {
        "id": "proprietes-privees",
        "name": "Propriétés Privées",
        "url": "https://www.proprietes-privees.com/achat/appartement/paris-15eme-75015",
        "category": "mandataire",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national de mandataires — Paris 15e",
    },
    {
        "id": "iad-france",
        "name": "IAD France",
        "url": "https://www.iadfrance.fr/annonces/paris-15eme-75015/vente/appartement",
        "category": "mandataire",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "1er réseau de mandataires France entière — 75015",
    },
    {
        "id": "safti",
        "name": "Safti Immobilier",
        "url": "https://www.safti.fr/recherche?transaction=achat&propertyType=appartement&location=Paris+15e+Arrondissement+(75015)&surfaceMin=60",
        "category": "mandataire",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national mandataires Safti — 75015 ≥60m²",
    },
    {
        "id": "capifrance",
        "name": "Capifrance",
        "url": "https://www.capifrance.fr/fr/achat/appartement/paris-15eme-75015",
        "category": "mandataire",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national mandataires Capifrance — 75015",
    },
    {
        "id": "bsk-immobilier",
        "name": "BSK Immobilier",
        "url": "https://bskimmobilier.com/achat-appartement-paris-15eme-75015",
        "category": "mandataire",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national mandataires BSK — 75015",
    },
    {
        "id": "optimhome",
        "name": "Optimhome",
        "url": "https://www.optimhome.com/fr/acheter/appartement/paris-15eme-75015",
        "category": "mandataire",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national mandataires Optimhome — 75015",
    },
    {
        "id": "efficity",
        "name": "Efficity",
        "url": "https://www.efficity.com/achat-immobilier/appartement/paris-15e-arrondissement-75015/",
        "category": "mandataire",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national consultants Efficity — 75015",
    },
    {
        "id": "sextant",
        "name": "Sextant France",
        "url": "https://www.sextantfrance.fr/achat-appartement-paris-15eme-75015",
        "category": "mandataire",
        "scope": "national",
        "priority": "core",
        "parser": "auto",
        "note": "Réseau national Sextant — Paris 15e",
    },

    # --- Agences Locales & Indépendantes Historiques (Paris 15e) ---
    {
        "id": "agenceimmoparis15",
        "name": "Agence Immobilière Paris 15",
        "url": "https://www.agenceimmobiliereparis15.fr/biens-a-vendre-paris-15.html",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "agenceimmoparis15",
        "note": "Agence locale 75015 — catalogue disponible",
    },
    {
        "id": "city15",
        "name": "City 15 Immobilier",
        "url": "https://www.city-15-immobilier.fr/vente/paris-75015/appartement/0/0",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "city15",
        "note": "Agence Paris 15 Convention / Lourmel",
    },
    {
        "id": "bonvallet",
        "name": "Cabinet Bonvallet",
        "url": "https://cabinet-bonvallet.com/fr/ventes",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "bonvallet",
        "note": "Cabinet familial indépendant — Paris 15e",
    },
    {
        "id": "fredelion-convention",
        "name": "Fredélion Paris 15 Convention",
        "url": "https://paris-15-convention.fredelion.com/fr/immobilier/vente",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "fredelion",
        "note": "Agence Fredélion Convention (sud polygone)",
    },
    {
        "id": "fredelion-paris",
        "name": "Fredélion Paris",
        "url": "https://www.fredelion.com/fr/immobilier/vente",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "fredelion",
        "note": "Catalogue global Fredélion (Saint-Charles, Sèvres-Lecourbe)",
    },
    {
        "id": "immobiliereparis15",
        "name": "Immobilière Paris 15",
        "url": "https://www.immobiliereparis15.fr/vente/1",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "immobiliereparis15",
        "note": "Agence de quartier Commerce / Cambronne",
    },
    {
        "id": "levine",
        "name": "Lévine Immobilier",
        "url": "https://levine-immobilier.fr/acheter/",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "levine",
        "note": "Groupe d'agences indépendantes Paris",
    },
    {
        "id": "c21-paris",
        "name": "Century 21 Paris 15e",
        "url": "https://century21-paris.fr/acheter/",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "c21_paris",
        "note": "Charles Michels & Farré La Motte-Picquet",
    },
    {
        "id": "agenceimmotec",
        "name": "Agence Immotec",
        "url": "https://agence-immotec.com/acheter/",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "immotec",
        "note": "Agence FNAIM Paris 15e",
    },
    {
        "id": "smayorkas",
        "name": "S. Mayorkas Immobilier",
        "url": "https://www.s-mayorkas.com/a-vendre/1",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "smayorkas",
        "note": "Étude S. Mayorkas Paris 15e",
    },
    {
        "id": "agenceblomet",
        "name": "Agence Blomet",
        "url": "https://www.agenceblomet.fr/annonces/transaction/Vente.html",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "poliris_camus",
        "note": "Cœur du polygone — Rue Blomet",
    },
    {
        "id": "marnie",
        "name": "Groupe Marnie Immobilier",
        "url": "https://www.marnieimmobilier.com/annonces/transaction/Vente.html",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "poliris_camus",
        "note": "Présent dans le 15e depuis 1993",
    },
    {
        "id": "richou",
        "name": "Conseil Richou Immobilier",
        "url": "https://www.conseil-richou-immobilier.fr/annonces/transaction/Vente.html",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "poliris_camus",
        "note": "Conseil résidentiel Paris 15e",
    },
    {
        "id": "lagencedu15",
        "name": "L'Agence du 15",
        "url": "https://www.lagencedu15.fr/",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "auto",
        "note": "Agence indépendante 75015",
    },
    {
        "id": "labonneagence",
        "name": "La Bonne Agence",
        "url": "https://la-bonne-agence.com/",
        "category": "local",
        "scope": "local",
        "priority": "core",
        "parser": "auto",
        "note": "Agence locale 75015",
    },
]


# ==============================================================================
# 3. DOMAIN HELPERS & AUTOMATIC `/vente` / `/achat` CATALOG URL RESOLVER
# ==============================================================================
def normalize_domain(url: str) -> str:
    try:
        host = urlparse(url).hostname or ""
        return host.lower().removeprefix("www.")
    except Exception:
        return ""


def is_allowed_domain(url: str) -> bool:
    dom = normalize_domain(url)
    if not dom or "." not in dom:
        return False
    for blocked in EXCLUDED_DOMAINS:
        if dom == blocked or dom.endswith("." + blocked):
            return False
    return True


def make_source_id(url: str) -> str:
    dom = normalize_domain(url)
    slug = re.sub(r"[^a-z0-9]+", "-", dom).strip("-")
    return slug[:48] or "agency"


def resolve_sales_catalog_url(raw_url: str, timeout: int = 8):
    """
    Given any agency homepage or listing URL, fetches it politely and resolves
    the best public `/vente` or `/achat` sales catalog URL (returning None if unreachable).
    """
    if not raw_url.startswith(("http://", "https://")):
        raw_url = "https://" + raw_url.lstrip("/")

    try:
        resp = SESSION.get(raw_url, timeout=timeout, allow_redirects=True)
        if resp.status_code != 200:
            return None, None
        final_url = resp.url
        if not is_allowed_domain(final_url):
            return None, None

        # Ensure UTF-8 decoding when header omits charset
        if "charset" not in (resp.headers.get("Content-Type") or "").lower():
            resp.encoding = "utf-8"

        soup = BeautifulSoup(resp.text, "html.parser")
        title_tag = soup.find("title")
        site_name = ""
        if title_tag:
            site_name = " ".join(title_tag.get_text(" ", strip=True).split())[:65]
            site_name = re.split(r"\s*[\|\-–—:]\s*", site_name)[0].strip()

        # If URL already looks like a sales catalog or 75015 search page, keep it
        low_final = final_url.lower()
        if any(k in low_final for k in CATALOG_KEYWORDS) and not any(b in low_final for b in BAD_PATH_KEYWORDS):
            return final_url, site_name

        # Otherwise scan navigation/page links for a sales catalog URL on the same domain
        base_dom = normalize_domain(final_url)
        best_url = None
        best_score = -1

        for a in soup.find_all("a", href=True):
            href = urljoin(final_url, a["href"].strip())
            if normalize_domain(href) != base_dom:
                continue
            low_href = href.lower()
            if any(b in low_href for b in BAD_PATH_KEYWORDS):
                continue

            anchor_txt = " ".join(a.get_text(" ", strip=True).split()).lower()
            score = 0
            if any(k in low_href for k in ("/vente", "/ventes", "/achat", "/acheter", "/a-vendre", "/immobilier/vente")):
                score += 5
            elif any(k in low_href for k in ("/annonces", "/biens", "/nos-biens", "/proprietes")):
                score += 3
            if any(w in anchor_txt for w in ("acheter", "vente", "à vendre", "a vendre", "nos biens")):
                score += 3
            if "75015" in low_href or "paris-15" in low_href:
                score += 4
            if score > best_score and score >= 5:
                best_score = score
                best_url = href

        return (best_url or final_url), site_name
    except Exception:
        return None, None


# ==============================================================================
# 4. LEVER 2: FRANCE-WIDE WEB SEARCH FOR 75015 APARTMENT PAGES
# ==============================================================================
def discover_france_wide_75015_pages(existing_domains: set, max_new: int = 25):
    """
    Searches public France-wide web results for pages offering Paris 15e (75015)
    apartments for sale, regardless of where the agency is headquartered.
    """
    queries = [
        '"75015" "appartement" "vente" "ascenseur" "m²"',
        '"Paris 15ème" "appartement à vendre" "ascenseur"',
        '"75015" "appartement à vendre" "étage" "ascenseur" site:.fr',
        '"75015" "vente appartement" "pièces" "m²" -seloger -leboncoin -bienici',
    ]

    candidate_urls = []
    seen_domains = set(existing_domains)

    for q in queries:
        try:
            time.sleep(random.uniform(1.5, 3.0))
            resp = SESSION.post(
                "https://html.duckduckgo.com/html/",
                data={"q": q, "kl": "fr-fr"},
                timeout=12,
            )
            if resp.status_code != 200:
                print(f"  [Web search HTTP {resp.status_code}] {q}")
                continue
            soup = BeautifulSoup(resp.text, "html.parser")
            for a in soup.select("a.result__a[href], a.result__url[href]"):
                href = a["href"]
                # Unwrap DuckDuckGo redirect links (/l/?uddg=...)
                if "uddg=" in href:
                    qs = parse_qs(urlparse(href).query)
                    if "uddg" in qs:
                        href = unquote(qs["uddg"][0])
                if not href.startswith(("http://", "https://")):
                    continue
                if not is_allowed_domain(href):
                    continue
                dom = normalize_domain(href)
                if dom in seen_domains:
                    continue
                seen_domains.add(dom)
                candidate_urls.append(href)
        except Exception as e:
            print(f"  [Web search warn] {e}")

    discovered = []
    for raw_url in candidate_urls[: max_new * 2]:
        if len(discovered) >= max_new:
            break
        catalog_url, site_name = resolve_sales_catalog_url(raw_url)
        if not catalog_url:
            continue
        dom = normalize_domain(catalog_url)
        discovered.append({
            "id": f"web-{make_source_id(catalog_url)}",
            "name": site_name or dom,
            "url": catalog_url,
            "category": "discovered_web",
            "scope": "france_wide",
            "priority": "discovered",
            "parser": "auto",
            "note": "Découvert via recherche web France entière (75015)",
            "discovered_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        })
        print(f"  [Web +1] {site_name or dom} -> {catalog_url}")

    return discovered


# ==============================================================================
# 5. LEVER 3A: OPENSTREETMAP FRANCE-WIDE REAL ESTATE AGENCIES
# ==============================================================================
def discover_osm_france_agencies(existing_domains: set, max_new: int = 20):
    """
    Queries OpenStreetMap Overpass for real estate agencies across France
    (`area["ISO3166-1"="FR"]`, `office=estate_agent` with `website`) and resolves
    their `/vente` or `/achat` catalog URLs.
    """
    # Query Paris + major French metropolitan departments via Overpass with strict timeout
    # using ISO3166-1=FR area filter capped at 250 nodes/ways to stay respectful & fast.
    overpass_query = """
    [out:json][timeout:25];
    area["ISO3166-1"="FR"]->.fr;
    (
      node["office"="estate_agent"]["website"](area.fr);
      way["office"="estate_agent"]["website"](area.fr);
    );
    out tags center 250;
    """
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
    ]

    elements = []
    for ep in endpoints:
        try:
            resp = SESSION.post(ep, data={"data": overpass_query}, timeout=30)
            if resp.status_code == 200:
                elements = resp.json().get("elements", [])
                if elements:
                    break
        except Exception as e:
            print(f"  [OSM warn] {ep}: {e}")

    if not elements:
        print("  [OSM] No elements returned (endpoint busy/rate-limited) — skipping gracefully.")
        return []

    random.shuffle(elements)
    discovered = []
    seen_domains = set(existing_domains)

    for el in elements:
        if len(discovered) >= max_new:
            break
        tags = el.get("tags") or {}
        website = tags.get("website") or tags.get("contact:website") or ""
        if not website:
            continue
        if not website.startswith(("http://", "https://")):
            website = "https://" + website.lstrip("/")
        if not is_allowed_domain(website):
            continue
        dom = normalize_domain(website)
        if dom in seen_domains:
            continue
        seen_domains.add(dom)

        catalog_url, resolved_name = resolve_sales_catalog_url(website, timeout=7)
        if not catalog_url:
            continue
        # Require an actual sales catalog link (not just an empty brochure page)
        if not any(k in catalog_url.lower() for k in CATALOG_KEYWORDS):
            continue

        agency_name = tags.get("name") or resolved_name or dom
        city = tags.get("addr:city") or "France"
        discovered.append({
            "id": f"osm-{make_source_id(catalog_url)}",
            "name": f"{agency_name} ({city})" if city != "France" and city.lower() not in agency_name.lower() else agency_name,
            "url": catalog_url,
            "category": "discovered_osm",
            "scope": "france_wide",
            "priority": "discovered",
            "parser": "auto",
            "note": f"Agence OSM France ({city}) — catalogue /vente résolu",
            "discovered_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        })
        print(f"  [OSM +1] {agency_name} ({city}) -> {catalog_url}")

    return discovered


# ==============================================================================
# 6. LEVER 3B: FRENCH GOV SIRENE / RECHERCHE ENTREPRISES API (NAF 68.31Z)
# ==============================================================================
def discover_sirene_agencies(existing_domains: set, max_new: int = 15):
    """
    Queries France's official public Recherche Entreprises / SIRENE API
    (`activite_principale=68.31Z`, Agences immobilières) across France and probes
    candidate `.fr` domains for live `/vente` or `/achat` sales catalogs.
    """
    discovered = []
    seen_domains = set(existing_domains)

    # Mix Paris 75015 + national active NAF 68.31Z real estate agencies
    queries = [
        {"activite_principale": "68.31Z", "code_postal": "75015", "etat_administratif": "A", "per_page": 25, "page": 1},
        {"activite_principale": "68.31Z", "q": "immobilier paris", "etat_administratif": "A", "per_page": 25, "page": random.randint(1, 5)},
    ]

    candidate_slugs = []
    for params in queries:
        try:
            resp = SESSION.get(
                "https://recherche-entreprises.api.gouv.fr/search",
                params=params,
                timeout=12,
            )
            if resp.status_code != 200:
                continue
            results = resp.json().get("results", [])
            for ent in results:
                raw_name = (ent.get("nom_complet") or ent.get("nom_raison_sociale") or "").strip()
                if not raw_name or len(raw_name) < 4:
                    continue
                # Normalize legal suffixes to build plausible `.fr` domain guesses
                clean_name = re.sub(
                    r"\b(sas|sarl|eurl|sa|sci|snc|selarl|societe|agence\s+immobiliere)\b",
                    "",
                    raw_name,
                    flags=re.IGNORECASE,
                )
                slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-")
                slug_compact = slug.replace("-", "")
                if 5 <= len(slug_compact) <= 28:
                    city = (ent.get("siege") or {}).get("libelle_commune") or "France"
                    candidate_slugs.append((raw_name.title(), city.title(), f"https://www.{slug}.fr/"))
                    if slug != slug_compact:
                        candidate_slugs.append((raw_name.title(), city.title(), f"https://www.{slug_compact}.fr/"))
        except Exception as e:
            print(f"  [SIRENE warn] {e}")

    random.shuffle(candidate_slugs)
    probes = 0
    for agency_name, city, guess_url in candidate_slugs:
        if len(discovered) >= max_new or probes >= 35:
            break
        dom = normalize_domain(guess_url)
        if dom in seen_domains or not is_allowed_domain(guess_url):
            continue
        seen_domains.add(dom)
        probes += 1

        catalog_url, resolved_name = resolve_sales_catalog_url(guess_url, timeout=5)
        if not catalog_url:
            continue
        if not any(k in catalog_url.lower() for k in CATALOG_KEYWORDS):
            continue

        discovered.append({
            "id": f"sirene-{make_source_id(catalog_url)}",
            "name": resolved_name or agency_name[:50],
            "url": catalog_url,
            "category": "discovered_sirene",
            "scope": "france_wide",
            "priority": "discovered",
            "parser": "auto",
            "note": f"Agence SIRENE 68.31Z ({city}) — catalogue /vente résolu",
            "discovered_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        })
        print(f"  [SIRENE +1] {resolved_name or agency_name} -> {catalog_url}")

    return discovered


# ==============================================================================
# 7. ORCHESTRATOR — MERGE & SAVE `sources.json`
# ==============================================================================
def main():
    existing_sources = []
    if os.path.exists("sources.json"):
        try:
            with open("sources.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                existing_sources = data.get("sources", []) if isinstance(data, dict) else []
        except Exception as e:
            print(f"[Warn] Could not read existing sources.json: {e}")

    merged_by_domain = {}

    # 1. Start with curated national portals, notaires, mandataires, prestige & local agencies
    for src in CURATED_SOURCES:
        dom = normalize_domain(src["url"])
        # Allow multiple distinct sub-agency URLs for the same root domain (e.g. Fredélion)
        key = f"{dom}|{urlparse(src['url']).path.rstrip('/')}"
        merged_by_domain[key] = dict(src)

    # 2. Preserve previously discovered France-wide sources (capped so file stays clean)
    prev_discovered = [s for s in existing_sources if s.get("priority") == "discovered"]
    for src in prev_discovered[:120]:
        dom = normalize_domain(src.get("url", ""))
        if not dom or not is_allowed_domain(src.get("url", "")):
            continue
        key = f"{dom}|{urlparse(src['url']).path.rstrip('/')}"
        if key not in merged_by_domain:
            merged_by_domain[key] = src

    existing_domains = {normalize_domain(s["url"]) for s in merged_by_domain.values()}
    print(f"Loaded {len(merged_by_domain)} baseline sources ({len(existing_domains)} domains).")

    # 3. Run live France-wide discovery levers
    print("\n[Lever 2] Running France-wide web search for 75015 listings...")
    web_new = discover_france_wide_75015_pages(existing_domains, max_new=20)
    for src in web_new:
        dom = normalize_domain(src["url"])
        existing_domains.add(dom)
        merged_by_domain[f"{dom}|{urlparse(src['url']).path.rstrip('/')}"] = src

    print("\n[Lever 3A] Running OpenStreetMap France-wide agency discovery...")
    osm_new = discover_osm_france_agencies(existing_domains, max_new=15)
    for src in osm_new:
        dom = normalize_domain(src["url"])
        existing_domains.add(dom)
        merged_by_domain[f"{dom}|{urlparse(src['url']).path.rstrip('/')}"] = src

    print("\n[Lever 3B] Running SIRENE (NAF 68.31Z) agency discovery...")
    sirene_new = discover_sirene_agencies(existing_domains, max_new=10)
    for src in sirene_new:
        dom = normalize_domain(src["url"])
        existing_domains.add(dom)
        merged_by_domain[f"{dom}|{urlparse(src['url']).path.rstrip('/')}"] = src

    all_sources = list(merged_by_domain.values())
    core_count = sum(1 for s in all_sources if s.get("priority") == "core")
    disc_count = sum(1 for s in all_sources if s.get("priority") == "discovered")

    payload = {
        "last_discovered": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "scope": "France entière (100% public, sans authentification — seul l'appartement est filtré sur Paris 15e)",
        "counts": {
            "total": len(all_sources),
            "core": core_count,
            "discovered": disc_count,
            "new_this_run": len(web_new) + len(osm_new) + len(sirene_new),
        },
        "sources": all_sources,
    }

    with open("sources.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"\nDiscovery complete: {len(all_sources)} total sources "
        f"({core_count} curated national/local + {disc_count} France-wide discovered)."
    )


if __name__ == "__main__":
    main()
