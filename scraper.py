import hashlib
import html
import json
import math
import os
import random
import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from shapely.geometry import Point, Polygon

# ==============================================================================
# 1. EXACT PARIS 15e TARGET POLYGON & MÉTRO STATIONS
# ==============================================================================
# Shapely uses (lng, lat); Leaflet in index.html uses [lat, lng].
TARGET_POLYGON = Polygon([
    (2.2981, 48.8489),  # La Motte-Picquet - Grenelle
    (2.3031, 48.8474),  # Cambronne
    (2.3092, 48.8456),  # Sèvres-Lecourbe
    (2.3126, 48.8431),  # Pasteur
    (2.3081, 48.8414),  # Volontaires
    (2.3014, 48.8396),  # Vaugirard
    (2.2963, 48.8375),  # Convention
    (2.2879, 48.8410),  # Boucicaut
    (2.2918, 48.8433),  # Félix Faure
    (2.2940, 48.8450),  # Commerce
])

# Slightly buffered polygon (~60m) for border streets/stations when checking
# whether a geocoded street on the perimeter edge belongs to the search zone.
TARGET_POLYGON_BORDER = TARGET_POLYGON.buffer(0.00055)

METRO_STATIONS = [
    ("La Motte-Picquet - Grenelle (M6, M8, M10)", 48.8489, 2.2981),
    ("Cambronne (M6)", 48.8474, 2.3031),
    ("Sèvres-Lecourbe (M6)", 48.8456, 2.3092),
    ("Pasteur (M6, M12)", 48.8431, 2.3126),
    ("Volontaires (M12)", 48.8414, 2.3081),
    ("Vaugirard (M12)", 48.8396, 2.3014),
    ("Convention (M12)", 48.8375, 2.2963),
    ("Boucicaut (M8)", 48.8410, 2.2879),
    ("Félix Faure (M8)", 48.8433, 2.2918),
    ("Commerce (M8)", 48.8450, 2.2940),
    ("Avenue Émile Zola (M10)", 48.8469, 2.2952),
]

# Quartiers / métros inside or bordering our target polygon (used as approximate
# pins for "needs_verification" listings that omit an exact street name).
INNER_QUARTIERS = {
    "cambronne": ("Quartier Cambronne", 48.8460, 2.3020),
    "commerce": ("Quartier Commerce", 48.8448, 2.2952),
    "rue du commerce": ("Rue du Commerce", 48.8452, 2.2945),
    "vaugirard": ("Quartier Vaugirard", 48.8408, 2.3012),
    "convention": ("Quartier Convention", 48.8392, 2.2968),
    "volontaires": ("Quartier Volontaires", 48.8422, 2.3065),
    "pasteur": ("Quartier Pasteur", 48.8434, 2.3100),
    "sèvres-lecourbe": ("Quartier Sèvres-Lecourbe", 48.8452, 2.3075),
    "sevres-lecourbe": ("Quartier Sèvres-Lecourbe", 48.8452, 2.3075),
    "sèvres lecourbe": ("Quartier Sèvres-Lecourbe", 48.8452, 2.3075),
    "sevres lecourbe": ("Quartier Sèvres-Lecourbe", 48.8452, 2.3075),
    "motte-picquet": ("Quartier La Motte-Picquet", 48.8478, 2.2986),
    "motte picquet": ("Quartier La Motte-Picquet", 48.8478, 2.2986),
    "garibaldi": ("Quartier Garibaldi", 48.8468, 2.3042),
    "félix faure": ("Quartier Félix Faure", 48.8430, 2.2932),
    "felix faure": ("Quartier Félix Faure", 48.8430, 2.2932),
    "boucicaut": ("Quartier Boucicaut", 48.8412, 2.2905),
    "émile zola": ("Quartier Émile Zola", 48.8465, 2.2960),
    "emile zola": ("Quartier Émile Zola", 48.8465, 2.2960),
    "saint-lambert": ("Quartier Saint-Lambert", 48.8404, 2.2950),
    "saint lambert": ("Quartier Saint-Lambert", 48.8404, 2.2950),
    "lecourbe": ("Quartier Lecourbe", 48.8430, 2.3018),
    "blomet": ("Quartier Blomet", 48.8418, 2.3032),
    "mademoiselle": ("Quartier Mademoiselle", 48.8442, 2.2974),
    "croix-nivert": ("Quartier Croix-Nivert", 48.8435, 2.2952),
    "croix nivert": ("Quartier Croix-Nivert", 48.8435, 2.2952),
    "miollis": ("Quartier Miollis", 48.8462, 2.3055),
    "saint-charles": ("Quartier Saint-Charles", 48.8438, 2.2915),
    "saint charles": ("Quartier Saint-Charles", 48.8438, 2.2915),
}

# Paris 15e neighborhoods clearly OUTSIDE our target polygon.
OUTER_QUARTIERS = [
    "beaugrenelle", "front de seine", "front-de-seine", "balard", "javel",
    "porte de versailles", "georges brassens", "georges-brassens", "brancion",
    "alleray", "falguière", "falguiere", "montparnasse", "bir-hakeim",
    "bir hakeim", "dupleix", "suffren", "champ de mars", "champ-de-mars",
    "porte de sèvres", "porte de sevres", "suzanne lenglen", "citroën",
    "citroen", "lourmel", "charles michels", "charles-michels", "plaisance",
    "pernety", "issy", "vanves", "malakoff", "boulogne",
]

# Expanded dictionary of streets inside or bordering our target polygon
KNOWN_STREETS = [
    "Rue Lecourbe", "Rue Blomet", "Rue Mademoiselle", "Rue Cambronne",
    "Rue de la Croix-Nivert", "Rue Miollis", "Rue François Bonvin",
    "Rue de l'Amiral Roussin", "Rue du Théâtre", "Rue Lakanal",
    "Rue Fondary", "Rue de l'Abbé Groult", "Rue Saint-Lambert",
    "Rue Pétel", "Rue Gerbert", "Rue Bargue", "Rue Mathurin Régnier",
    "Rue César Franck", "Rue Bouchut", "Avenue Émile Zola", "Rue du Commerce",
    "Rue de Vaugirard", "Rue de la Convention", "Avenue Félix Faure",
    "Boulevard Garibaldi", "Boulevard Pasteur", "Rue de Lourmel",
    "Rue Saint-Charles", "Rue Frémicourt", "Rue Tiphaine", "Rue Violet",
    "Rue des Entrepreneurs", "Rue de l'Église", "Rue Letellier",
    "Rue du Laos", "Rue Bellart", "Rue Valentin Haüy", "Rue Alexandre Cabanel",
    "Rue Copreau", "Rue Borromée", "Rue Péclet", "Rue Eugène Gibez",
    "Rue Ferdinand Fabre", "Rue Maublanc", "Rue de l'Amiral Courbet",
    "Rue Jeanne Hachette", "Rue des Volontaires", "Rue Dutot",
    "Rue Ernest Renan", "Rue Ernest-Renan", "Rue Rosa Bonheur",
    "Rue du Général Beuret", "Place du Général Beuret", "Place Cambronne",
    "Place du Commerce", "Square du Commerce", "Rue Gramme", "Rue Fallempin",
    "Rue de la Rosière", "Rue Beaugrenelle", "Rue de Javel",
    "Rue Alain Chartier", "Rue Olivier de Serres", "Rue Dombasle",
    "Rue de l'Abbé Roger Derry", "Rue Vigée Lebrun", "Rue Georges Pitard",
    "Rue Jean Sicard", "Rue Yvart", "Rue Bausset", "Rue Paul Barruel",
    "Rue Plumet", "Rue du Docteur Roux", "Rue Falguière", "Rue Procession",
    "Villa Croix-Nivert", "Villa Poirier", "Villa Mademoiselle",
    "Villa Saint-Charles", "Square Adanson", "Rue de la Fédération",
    "Boulevard de Grenelle", "Rue des Favorites", "Rue du Hameau",
    "Rue de la Cavalerie", "Rue du Docteur Finlay", "Rue Émeriau",
    "Rue Rouelle", "Rue Sextius Michel", "Rue Humblot", "Rue Nélaton",
]

# ==============================================================================
# 2. HTTP SESSION & RUNTIME CONFIGURATION
# ==============================================================================
# IMPORTANT: Do NOT include "br" (Brotli) in Accept-Encoding because `requests`
# cannot decode Brotli without optional native libraries; gzip/deflate always work.
SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate",
    "DNT": "1",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
})

MAX_DETAIL_FETCHES_PER_SOURCE = 12
MAX_TOTAL_DETAIL_FETCHES = 85
STALE_SCANS_BEFORE_PRUNE = 3

GEOCODE_CACHE = {}


# ==============================================================================
# 3. UTILITY, GEOCODING & STRICT/TWO-TIER GATEKEEPER FUNCTIONS
# ==============================================================================
def make_listing_id(url: str) -> str:
    """Deterministic SHA-256 listing ID so repeated runs never duplicate entries."""
    canonical = url.split("#")[0].split("?utm_")[0].rstrip("/").lower()
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return f"auto-{digest}"


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def nearest_metro_label(lat: float, lng: float) -> str:
    if lat is None or lng is None:
        return "Paris 15e"
    best_name, best_dist = None, float("inf")
    for name, mlat, mlng in METRO_STATIONS:
        d = haversine_m(lat, lng, mlat, mlng)
        if d < best_dist:
            best_dist = d
            best_name = name
    walk_min = max(1, round(best_dist / 78.0))
    return f"{best_name} · ~{walk_min} min"


def geocode_paris15(street_or_hint: str):
    """Geocodes a Paris 15e street via France's free api-adresse.data.gouv.fr."""
    key = street_or_hint.strip().lower()
    if key in GEOCODE_CACHE:
        return GEOCODE_CACHE[key]

    query = f"{street_or_hint}, 75015 Paris"
    try:
        resp = SESSION.get(
            "https://api-adresse.data.gouv.fr/search/",
            params={"q": query, "postcode": "75015", "limit": 1},
            timeout=8,
        )
        if resp.status_code == 200:
            features = resp.json().get("features", [])
            if features:
                props = features[0].get("properties", {})
                score = props.get("score", 0)
                if score >= 0.45:
                    lng, lat = features[0]["geometry"]["coordinates"]
                    label = props.get("name", street_or_hint)
                    res = (round(lat, 6), round(lng, 6), label)
                    GEOCODE_CACHE[key] = res
                    return res
    except Exception as e:
        print(f"  [Geocode warning] {street_or_hint}: {e}")

    GEOCODE_CACHE[key] = (None, None, street_or_hint)
    return None, None, street_or_hint


NON_PARIS_CITIES_RE = re.compile(
    r"\b(bagnolet|[eé]pinay[\s-]sur[\s-]seine|les\s+lilas|limite\s+lilas|la\s+courneuve|"
    r"saint[\s-]ouen|montreuil|pantin|clichy|courbevoie|puteaux|nanterre|vincennes|"
    r"nogent|cr[eé]teil|neuilly|levallois|boulogne[\s-]billancourt|issy[\s-]les[\s-]moulineaux|"
    r"vanves|malakoff|montrouge|meudon|s[eè]vres|clamart|antony|massy|linas|brou|essonne|"
    r"lyon|marseille|bordeaux|nice|toulouse|lille|nantes|strasbourg|montpellier|rennes|"
    r"7500[1-9]|7501[0-46-9]|75020|92\d{3}|93\d{3}|94\d{3}|"
    r"paris\s*(?:[1-9]|1[0-46-9]|20)[eè]m?e?)\b",
    re.IGNORECASE,
)


def is_in_paris15(text: str, url: str = "", lat=None, lng=None, title: str = "") -> bool:
    """Confirms the listing is in Paris 15e (75015) and not another arrondissement/city."""
    # Immediately reject if the listing title or URL explicitly names another city/arrondissement
    head_blob = f"{url} {title}".lower()
    if NON_PARIS_CITIES_RE.search(head_blob) and not re.search(r"\b(75015|paris[\s\-_]?15[eè]?m?e?)\b", head_blob):
        return False

    if lat is not None and lng is not None:
        if 48.828 <= lat <= 48.856 and 2.268 <= lng <= 2.323:
            return True
        return False

    blob = f"{url} {title} {text}".lower()

    # Explicitly reject if Paris 15e isn't mentioned anywhere
    p15_positive = bool(re.search(
        r"\b(75015|paris\s*15[eè]?m?e?|paris\s*xv[eè]?|paris-15|paris_15|paris15)\b",
        blob,
    ))
    if p15_positive:
        return True

    if NON_PARIS_CITIES_RE.search(blob):
        return False

    return any(q in blob for q in INNER_QUARTIERS)


def is_sold_or_non_apartment(text: str, url: str = "", title: str = "") -> bool:
    """Rejects sold/under-offer listings, parking spots, shops, houses, or rentals."""
    head = f"{url} {title}".lower()
    if re.search(r"\b(maison|pavillon|h[oô]tel\s+particulier|terrain|immeuble\s+de\s+rapport)\b", head):
        return True
    blob = f"{url} {title} {text}".lower()
    if re.search(r"\b(vendu|sous\s+offre|sous\s+compromis|lou[eé]|location|murs\s+de\s+boutique|fonds\s+de\s+commerce|local\s+commercial|parking|box|garage|viager|vendu\s+occup[eé])\b", blob):
        return True
    if "/location/" in blob or "/a-louer/" in blob or "/biens-vendus/" in blob:
        return True
    return False


def clean_text(raw: str) -> str:
    if not raw:
        return ""
    txt = html.unescape(raw)
    txt = txt.replace("\u00a0", " ").replace("\u202f", " ")
    txt = re.sub(r"\(nouvel onglet\)", "", txt, flags=re.IGNORECASE)
    txt = re.sub(r"\b0\s*/\s*0\b", "", txt)
    return " ".join(txt.split())


def extract_surface(text: str) -> float:
    """Extracts apartment surface in m² (supports decimals like 62,5 m²)."""
    matches = re.findall(r"(\d{2,3}(?:[.,]\d{1,2})?)\s*(?:m²|m2|m\s*2)(?![a-zA-Z0-9])", text, re.IGNORECASE)
    surfaces = []
    for m in matches:
        try:
            val = float(m.replace(",", "."))
            if 10.0 <= val <= 400.0:
                surfaces.append(val)
        except ValueError:
            continue
    if not surfaces:
        return 0.0
    # Prefer the first plausible total apartment surface (>= 20 m²) over tiny room mentions
    for s in surfaces:
        if s >= 20.0:
            return round(s, 1)
    return round(surfaces[0], 1)


def extract_price(text: str) -> int:
    """Extracts EUR price, properly supporting both 6-digit and 7-digit+ prices."""
    # Match e.g. "1 250 000 €", "1.350.000 €", "695 000 €", "760000€"
    patterns = [
        r"(?<!\d)(\d{1,2}[\s.,]\d{3}[\s.,]\d{3})\s*(?:€|eur\b|euros?\b)",
        r"(?<!\d)(\d{3}[\s.,]?\d{3})\s*(?:€|eur\b|euros?\b)",
        r"(?<!\d)(\d{6,7})\s*(?:€|eur\b|euros?\b)",
    ]
    for pat in patterns:
        for m in re.finditer(pat, text, re.IGNORECASE):
            digits = re.sub(r"[^\d]", "", m.group(1))
            if digits:
                val = int(digits)
                # Filter out price-per-m² (e.g. 9 800 €) and unrealistic noise
                if 180000 <= val <= 9000000:
                    return val
    return 0


FRENCH_ORDINALS = {
    "premier": 1, "1er": 1, "1ère": 1, "1ere": 1,
    "deuxième": 2, "deuxieme": 2, "second": 2, "2e": 2, "2ème": 2, "2eme": 2,
    "troisième": 3, "troisieme": 3, "3e": 3, "3ème": 3, "3eme": 3,
    "quatrième": 4, "quatrieme": 4, "4e": 4, "4ème": 4, "4eme": 4,
    "cinquième": 5, "cinquieme": 5, "5e": 5, "5ème": 5, "5eme": 5,
    "sixième": 6, "sixieme": 6, "6e": 6, "6ème": 6, "6eme": 6,
    "septième": 7, "septieme": 7, "7e": 7, "7ème": 7, "7eme": 7,
    "huitième": 8, "huitieme": 8, "8e": 8, "8ème": 8, "8eme": 8,
    "neuvième": 9, "neuvieme": 9, "9e": 9, "9ème": 9, "9eme": 9,
    "dixième": 10, "dixieme": 10, "10e": 10, "10ème": 10, "10eme": 10,
}


def extract_floor(text: str):
    """
    Returns:
      0   -> explicitly ground floor (RDC / Rez-de-chaussée / Rez-de-jardin / Souplex)
      >=1 -> explicitly stated upper floor
      None -> not mentioned in text (never fakes floor=1!)
    """
    lower = text.lower()
    if re.search(r"\b(?:rdc|rez[\s-]de[\s-]chauss[eé]e|rez[\s-]de[\s-]jardin|souplex|0[eè]m?e?\s*[eé]tage|[eé]tage\s*[:\-]?\s*0\b)\b", lower):
        return 0

    # Numeric patterns: "3e étage", "4ème étage", "6ème et avant-dernier étage", "au 5° étage"
    m = re.search(r"\b(\d{1,2})\s*(?:er|ère|ere|e|ème|eme|°|º)\s*(?:et\s+(?:avant[\s-])?dernier\s+)?[eé]tage", lower)
    if m:
        return int(m.group(1))

    # Shorthand "4ème / 7" or "5e / 8" (City 15, etc.)
    m = re.search(r"\b(\d{1,2})\s*(?:er|ère|ere|e|ème|eme)\s*/\s*\d{1,2}\b", lower)
    if m:
        return int(m.group(1))

    m = re.search(r"\b[eé]tage\s*[:\-]?\s*(\d{1,2})\b", lower)
    if m:
        return int(m.group(1))

    # French word ordinals: "deuxième étage", "troisième étage", etc.
    for word, num in FRENCH_ORDINALS.items():
        if re.search(rf"\b{re.escape(word)}\s*(?:et\s+(?:avant[\s-])?dernier\s+)?[eé]tage\b", lower):
            return num

    if re.search(r"\b(?:dernier\s+[eé]tage|[eé]tage\s+[eé]lev[eé]|penthouse)\b", lower):
        return 5

    return None


def extract_elevator(text: str):
    """
    Returns:
      False -> explicitly without elevator
      True  -> explicitly with elevator
      None  -> not mentioned
    """
    lower = text.lower()
    if re.search(r"\b(?:sans\s+ascenseur|pas\s+d['’]ascenseur|aucun\s+ascenseur|ascenseur\s*[:\-]?\s*non)\b", lower):
        return False
    if re.search(r"\b(?:avec\s+ascenseur|ascenseur\s*[:\-]?\s*oui|disposant\s+d['’]un\s+ascenseur|immeuble\s+avec\s+ascenseur|\bascenseur\b)\b", lower):
        return True
    return None


def extract_rooms(text: str):
    m = re.search(r"\b(\d)\s*pi[eè]ces?\b", text, re.IGNORECASE)
    if m:
        return int(m.group(1))
    m = re.search(r"\b[TF]([1-6])\b", text)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(\d)\s*chambres?\b", text, re.IGNORECASE)
    if m:
        return int(m.group(1)) + 1
    return 3


def extract_dpe(text: str) -> str:
    m = re.search(r"\b(?:dpe|classe\s+[eé]nergie|diagnostic\s+[eé]nerg[eé]tique)\s*[:\-]?\s*([A-G])\b", text, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    return "NC"


def extract_street(text: str):
    """Extracts an exact Paris 15e street name from known list or French street regex."""
    lower = text.lower()
    for st in KNOWN_STREETS:
        if st.lower() in lower:
            return st

    # Generic French street pattern (allows lowercase street prefix like "boulevard de Grenelle")
    m = re.search(
        r"\b((?:[Rr]ue|[Aa]venue|[Bb]oulevard|[Pp]lace|[Ii]mpasse|[Vv]illa|[Pp]assage|[Ss]quare|[Aa]ll[eé]e|[Cc]it[eé])\s+"
        r"(?:de\s+la\s+|de\s+l['’]|des\s+|du\s+|d['’]|de\s+)?"
        r"[A-ZÉÈÊËÀÂÄÎÏÔÖÙÛÜÇ][a-zA-ZÉÈÊËÀÂÄÎÏÔÖÙÛÜÇéèêëàâäîïôöùûüç'\-]{2,28}"
        r"(?:\s+[A-ZÉÈÊËÀÂÄÎÏÔÖÙÛÜÇ][a-zA-ZÉÈÊËÀÂÄÎÏÔÖÙÛÜÇéèêëàâäîïôöùûüç'\-]{1,22})?)\b",
        text,
    )
    if m:
        candidate = m.group(1).strip()
        # Reject generic non-street phrases like "Rue calme", "Place de parking", "Rue piétonne"
        bad_suffixes = (
            "calme", "piétonne", "pietonne", "commerçante", "commercante",
            "résidentielle", "residentielle", "parking", "très", "tres",
            "principale", "secondaire", "privée", "privee", "arborée", "arboree",
            "vivante", "animée", "animee", "proche", "paris", "du métro",
        )
        if not any(candidate.lower().endswith(b) for b in bad_suffixes):
            return candidate
    return None


def extract_quartier_location(text: str):
    """
    Matches inner vs. outer Paris 15e neighborhood hints.
    Returns:
      ("inner", label, lat, lng)
      ("outer", matched_name, None, None)
      (None, None, None, None)
    """
    lower = text.lower()
    for key, (label, lat, lng) in INNER_QUARTIERS.items():
        if key in lower:
            return "inner", label, lat, lng
    for out_q in OUTER_QUARTIERS:
        if out_q in lower:
            return "outer", out_q, None, None
    return None, None, None, None


def evaluate_and_build_listing(
    source_name: str,
    url: str,
    title: str,
    raw_text: str,
    overrides: dict = None,
):
    """
    Applies the two-tier Paris 15e Immo Radar gatekeeper:
      - Hard Reject (returns None):
          * Not Paris 15e or sold/rental/non-apartment
          * surface < 60 m² (or unknown surface)
          * floor == 0 (RDC / Souplex)
          * elevator is False ("sans ascenseur")
          * Exact coordinates or geocoded street falls OUTSIDE TARGET_POLYGON
          * No exact street AND matched an OUTER quartier (Javel, Balard, Beaugrenelle, etc.)
      - Verified ("verified"):
          * surface >= 60, floor >= 1, elevator is True, AND exact street/coords strictly inside polygon
      - Needs Verification ("needs_verification"):
          * Paris 15e apartment >= 60 m², not explicitly disqualified, missing 1+ of:
            exact street inside polygon, explicit floor >= 1, explicit elevator == True.
    """
    overrides = overrides or {}
    full_text = clean_text(f"{title} {raw_text}")

    if is_sold_or_non_apartment(full_text, url, title=title):
        return None

    lat = overrides.get("lat")
    lng = overrides.get("lng")

    if not is_in_paris15(full_text, url, lat=lat, lng=lng, title=title):
        return None

    surface = overrides.get("surface") or extract_surface(full_text)
    if not surface or surface < 60.0:
        return None

    price = overrides.get("price") or extract_price(full_text)

    floor = overrides.get("floor") if "floor" in overrides and overrides["floor"] is not None else extract_floor(full_text)
    if floor == 0:
        return None  # Hard reject: RDC / Souplex

    elevator = overrides.get("elevator") if "elevator" in overrides and overrides["elevator"] is not None else extract_elevator(full_text)
    if elevator is False:
        return None  # Hard reject: Sans ascenseur

    rooms = overrides.get("rooms") or extract_rooms(full_text)
    dpe = overrides.get("dpe") or extract_dpe(full_text)

    # --- Location resolution & polygon verification ---
    street = overrides.get("street") or extract_street(full_text)
    location_precision = "exact"
    inside_polygon_verified = False

    if lat is not None and lng is not None:
        pt = Point(lng, lat)
        if not TARGET_POLYGON_BORDER.contains(pt):
            return None  # Hard reject: exact coords outside polygon
        inside_polygon_verified = TARGET_POLYGON.contains(pt) or TARGET_POLYGON_BORDER.contains(pt)
        if not street:
            q_kind, q_label, _, _ = extract_quartier_location(full_text)
            street = q_label if q_kind == "inner" else "Paris 15e (Zone Cible)"
    elif street:
        g_lat, g_lng, clean_st = geocode_paris15(street)
        if g_lat is not None and g_lng is not None:
            pt = Point(g_lng, g_lat)
            if not TARGET_POLYGON_BORDER.contains(pt):
                return None  # Hard reject: geocoded street is outside polygon
            lat, lng = g_lat, g_lng
            street = clean_st
            inside_polygon_verified = True
        else:
            street = None  # Could not geocode; fall back to quartier

    if lat is None or lng is None:
        q_kind, q_label, q_lat, q_lng = extract_quartier_location(full_text)
        if q_kind == "outer":
            return None  # Hard reject: explicitly outside target polygon
        elif q_kind == "inner":
            lat, lng = q_lat, q_lng
            street = q_label
            location_precision = "quartier"
        else:
            # Generic Paris 15e listing with no street/quartier mentioned yet:
            # pin softly at polygon center and flag for verification
            lat, lng = 48.8430, 2.3005
            street = "Paris 15e (Secteur à préciser)"
            location_precision = "arrondissement"

    # --- Determine Verification Tier ---
    missing_checks = []
    if not inside_polygon_verified or location_precision != "exact":
        missing_checks.append("Rue exacte")
    if floor is None:
        missing_checks.append("Étage")
    if elevator is not True:
        missing_checks.append("Ascenseur")

    status = "verified" if len(missing_checks) == 0 else "needs_verification"
    now_ts = int(time.time())
    now_str = datetime.now(timezone.utc).strftime("%d/%m %H:%M UTC")

    clean_title = clean_text(title)[:115] or f"Appartement {int(round(surface))} m² · Paris 15e"
    snippet = clean_text(raw_text)[:220]

    notes_parts = []
    if status == "verified":
        notes_parts.append(f"Vérifié automatiquement ({surface:g} m², {floor}e étage, ascenseur, dans le polygone).")
    else:
        notes_parts.append(f"À vérifier : {', '.join(missing_checks)}.")
    if snippet and snippet.lower() != clean_title.lower():
        notes_parts.append(snippet)

    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return {
        "id": make_listing_id(url),
        "status": status,
        "missingChecks": missing_checks,
        "locationPrecision": location_precision,
        "isBenchmark": False,
        "isAutoScraped": True,
        "source": source_name,
        "title": clean_title,
        "street": street,
        "metro": nearest_metro_label(lat, lng),
        "price": price,
        "initialPrice": price if price > 0 else None,
        "previousPrice": None,
        "priceDrop": 0,
        "priceDropPct": 0.0,
        "lastPriceDropDate": None,
        "priceHistory": [{"price": price, "date": today_iso}] if price > 0 else [],
        "surface": round(surface, 1),
        "rooms": rooms,
        "roomsLabel": f"{rooms} pièces",
        "floor": floor,
        "totalFloors": overrides.get("totalFloors") or (max(floor + 1, 6) if isinstance(floor, int) else None),
        "elevator": elevator,
        "dpe": dpe,
        "lat": round(lat, 6),
        "lng": round(lng, 6),
        "addedDate": f"Auto-scan {now_str}",
        "timestamp": now_ts,
        "lastSeen": now_ts,
        "missedScans": 0,
        "url": url,
        "notes": " ".join(notes_parts)[:320],
    }


# ==============================================================================
# 4. DETAIL-PAGE FETCHER & GENERIC STRUCTURED EXTRACTOR
# ==============================================================================
def fetch_html(url: str, etag_cache: dict = None, referer: str = "https://www.google.fr/"):
    """Polite HTTP GET with ETag caching and UTF-8 charset safeguard (prevents mojibake)."""
    headers = {"Referer": referer}
    if etag_cache is not None and url in etag_cache:
        headers["If-None-Match"] = etag_cache[url]

    resp = SESSION.get(url, headers=headers, timeout=15)
    if resp.status_code == 200:
        if etag_cache is not None and "ETag" in resp.headers:
            etag_cache[url] = resp.headers["ETag"]
        ct = (resp.headers.get("Content-Type") or "").lower()
        if "charset" not in ct:
            # Many French agency servers omit charset in headers while serving UTF-8 HTML
            head_bytes = resp.content[:2048].lower()
            if b"utf-8" in head_bytes or b"utf8" in head_bytes:
                resp.encoding = "utf-8"
            else:
                resp.encoding = resp.apparent_encoding or "utf-8"
    return resp


def extract_geo_from_html(soup: BeautifulSoup, raw_html: str):
    """Tries JSON-LD, data-latitude/longitude, and Nuxt/JS embedded coordinates."""
    # 1. Explicit HTML data attributes (Citya, etc.)
    el = soup.find(attrs={"data-latitude": True, "data-longitude": True})
    if el:
        try:
            lat = float(el["data-latitude"])
            lng = float(el["data-longitude"])
            if 48.80 <= lat <= 48.90 and 2.20 <= lng <= 2.40:
                return lat, lng
        except ValueError:
            pass

    # 2. JSON-LD geo block
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "")
            items = data if isinstance(data, list) else [data]
            for obj in items:
                if not isinstance(obj, dict):
                    continue
                geo = obj.get("geo") or (obj.get("mainEntity") or {}).get("geo")
                if isinstance(geo, dict) and "latitude" in geo and "longitude" in geo:
                    lat, lng = float(geo["latitude"]), float(geo["longitude"])
                    if 48.80 <= lat <= 48.90 and 2.20 <= lng <= 2.40:
                        return lat, lng
        except Exception:
            continue

    # 3. Embedded JS/JSON lat/lng around Paris 15e
    m = re.search(
        r'"latitude"\s*:\s*(48\.8[2345]\d+)\s*,\s*"longitude"\s*:\s*(2\.2[789]\d+|2\.3[012]\d+)',
        raw_html,
    )
    if m:
        return float(m.group(1)), float(m.group(2))

    m2 = re.search(
        r'"lat"\s*:\s*(48\.8[2345]\d+)\s*,\s*"(?:lng|lon)"\s*:\s*(2\.2[789]\d+|2\.3[012]\d+)',
        raw_html,
    )
    if m2:
        return float(m2.group(1)), float(m2.group(2))

    return None, None


def enrich_from_detail_page(url: str, base_overrides: dict, referer: str):
    """Fetches a listing's detail page to extract full text, floor, elevator, street, geo, DPE."""
    time.sleep(random.uniform(1.0, 2.2))
    resp = fetch_html(url, etag_cache=None, referer=referer)
    if resp.status_code != 200:
        return "", base_overrides

    raw_html = resp.text
    soup = BeautifulSoup(raw_html, "html.parser")

    overrides = dict(base_overrides)

    # Extract coordinates if present
    lat, lng = extract_geo_from_html(soup, raw_html)
    if lat and lng:
        overrides["lat"] = lat
        overrides["lng"] = lng

    # Extract JSON-LD structured fields (description, price, floorSize, address)
    jsonld_texts = []
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "")
            items = data if isinstance(data, list) else [data]
            for obj in items:
                if not isinstance(obj, dict):
                    continue
                if obj.get("description"):
                    jsonld_texts.append(str(obj["description"]))
                if obj.get("name"):
                    jsonld_texts.append(str(obj["name"]))
                offers = obj.get("offers") or obj.get("mainEntity")
                if isinstance(offers, dict) and offers.get("price") and not overrides.get("price"):
                    try:
                        p = int(float(offers["price"]))
                        if 180000 <= p <= 9000000:
                            overrides["price"] = p
                    except ValueError:
                        pass
                addr = obj.get("address")
                if isinstance(addr, dict) and addr.get("streetAddress") and not overrides.get("street"):
                    overrides["street"] = str(addr["streetAddress"])
        except Exception:
            continue

    # Check Figaro Nuxt embedded street/ascenseur cues if applicable
    if "lefigaro.fr" in url:
        st_m = re.search(r'"((?:Rue|Avenue|Boulevard|Place|Villa|Square|Impasse)\s+[^"]{3,45})"', raw_html)
        if st_m and not overrides.get("street"):
            overrides["street"] = st_m.group(1)
        if '"ascenseur"' in raw_html.lower() and overrides.get("elevator") is None:
            overrides["elevator"] = True

    # Strip nav/footer/scripts for clean main body text
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    body_text = clean_text(" ".join(jsonld_texts) + " " + main.get_text(" ", strip=True))

    return body_text, overrides


# ==============================================================================
# 5. PER-AGENCY / PER-CMS CANDIDATE EXTRACTORS
# ==============================================================================
# Each extractor returns a list of candidate dicts:
#   {"url": str, "title": str, "card_text": str, "overrides": dict}
# Candidates are then pre-filtered (>=60m² / Paris 15e when detectable on card)
# and enriched via detail page only if they aren't already cached!

def parse_figaro(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    # Figaro embeds ItemList + SingleFamilyResidence JSON-LD on search pages
    by_url = {}
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "")
        except Exception:
            continue
        objs = data if isinstance(data, list) else [data]
        for obj in objs:
            if not isinstance(obj, dict):
                continue
            t = obj.get("@type")
            if t == "ItemList":
                for el in obj.get("itemListElement", []):
                    u = el.get("url")
                    if u:
                        by_url.setdefault(u, {}).update({
                            "title": el.get("name", ""),
                            "desc": el.get("description", ""),
                        })
            elif t in ("SingleFamilyResidence", "Apartment", "Residence"):
                u = obj.get("url")
                if u:
                    surf = None
                    fs = obj.get("floorSize")
                    if isinstance(fs, dict) and fs.get("value"):
                        try:
                            surf = float(fs["value"])
                        except ValueError:
                            pass
                    by_url.setdefault(u, {}).update({
                        "title": obj.get("name", "") or by_url.get(u, {}).get("title", ""),
                        "surface": surf,
                    })

    for u, info in by_url.items():
        if u in seen:
            continue
        seen.add(u)
        surf = info.get("surface") or extract_surface(f"{info.get('title','')} {info.get('desc','')}")
        if surf and surf < 60:
            continue
        overrides = {}
        if surf:
            overrides["surface"] = surf
        candidates.append({
            "url": u,
            "title": info.get("title", "Appartement Paris 15e"),
            "card_text": f"{info.get('title', '')} {info.get('desc', '')} Paris 15e 75015",
            "overrides": overrides,
        })
    return candidates


def parse_pap(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for a in soup.select("a.item-title[href*='/annonces/']"):
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        seen.add(href)
        card = a.find_parent(class_=re.compile(r"search-list-item|item-body")) or a.parent
        text = clean_text(card.get_text(" ", strip=True))
        dpe = None
        dpe_el = card.find(class_=re.compile(r"item-thumb-dpe-([a-g])", re.I))
        if dpe_el:
            for cls in dpe_el.get("class", []):
                m = re.match(r"item-thumb-dpe-([a-g])$", cls, re.I)
                if m:
                    dpe = m.group(1).upper()
        overrides = {}
        if dpe:
            overrides["dpe"] = dpe
        candidates.append({
            "url": href,
            "title": clean_text(a.get_text(" ", strip=True)),
            "card_text": f"{text} Paris 15e 75015",
            "overrides": overrides,
        })
    return candidates


def parse_laforet(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for art in soup.find_all("article"):
        gtm = art.find(attrs={"data-gtm-item-id-param": True})
        link = art.find("a", href=re.compile(r"/acheter/paris-15/|/agence-immobiliere/"))
        if not link or not link.get("href"):
            continue
        href = urljoin(page_url, link["href"])
        if href in seen:
            continue
        seen.add(href)

        overrides = {}
        if gtm:
            zipcode = gtm.get("data-gtm-item-zipcode-param", "")
            if zipcode and zipcode != "75015":
                continue
            try:
                surf = float(gtm.get("data-gtm-item-size-param", 0))
                if surf < 60:
                    continue
                overrides["surface"] = surf
            except ValueError:
                pass
            try:
                price = int(float(gtm.get("data-gtm-item-price-param", 0)))
                if price >= 180000:
                    overrides["price"] = price
            except ValueError:
                pass
            try:
                rooms = int(gtm.get("data-gtm-item-rooms-nb-param", 0))
                if rooms > 0:
                    overrides["rooms"] = rooms
            except ValueError:
                pass
            asc = gtm.get("data-gtm-item-ascenseur-param")
            if asc == "false":
                continue  # Hard reject immediately before even fetching detail page!
            elif asc == "true":
                overrides["elevator"] = True

        text = clean_text(art.get_text(" ", strip=True))
        title = (gtm.get("data-gtm-item-name-param") if gtm else None) or text[:90]
        candidates.append({
            "url": href,
            "title": title,
            "card_text": f"{text} 75015 Paris 15e",
            "overrides": overrides,
        })
    return candidates


def parse_citya(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for card in soup.select(".property-card"):
        a = card.find("a", href=True)
        if not a:
            continue
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        seen.add(href)

        title = card.get("data-itemname") or clean_text(a.get_text(" ", strip=True))
        text = clean_text(card.get_text(" ", strip=True))
        surf = extract_surface(f"{title} {text}")
        if surf and surf < 60:
            continue

        overrides = {}
        if card.get("data-price"):
            try:
                overrides["price"] = int(float(card["data-price"]))
            except ValueError:
                pass
        if surf:
            overrides["surface"] = surf

        candidates.append({
            "url": href,
            "title": title,
            "card_text": f"{title} {text} Paris 15e 75015",
            "overrides": overrides,
        })
    return candidates


def parse_poliris_camus(soup: BeautifulSoup, page_url: str):
    """Shared parser for Agence Blomet, Groupe Marnie Immobilier, Conseil Richou."""
    candidates = []
    seen = set()
    for a in soup.select("a[href*='fiches/']"):
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        seen.add(href)
        card = a.find_parent(["li", "article", "div"], class_=re.compile(r"product|item|annonce|bien", re.I)) or a.parent.parent
        text = clean_text(card.get_text(" ", strip=True))
        name_el = card.find(class_="products-name")
        title = clean_text(name_el.get_text(" ", strip=True)) if name_el else text[:90]
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        if not is_in_paris15(f"{title} {text}", href):
            continue
        candidates.append({
            "url": href,
            "title": title,
            "card_text": text,
            "overrides": {},
        })
    return candidates


def parse_agenceimmoparis15(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for art in soup.select("article.fiche-bien"):
        if art.get("data-quartier") and art.get("data-quartier") != "paris-15e":
            continue
        if art.get("data-statut") and art.get("data-statut") != "disponible":
            continue
        try:
            surf = float(art.get("data-surface", 0))
            if surf and surf < 60:
                continue
        except ValueError:
            surf = 0
        a = art.find("a", href=True)
        if not a:
            continue
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        seen.add(href)
        h3 = art.find("h3")
        title = clean_text(h3.get_text(" ", strip=True)) if h3 else clean_text(art.get_text(" ", strip=True))[:90]
        text = clean_text(art.get_text(" ", strip=True))
        overrides = {}
        if surf >= 60:
            overrides["surface"] = surf
        if art.get("data-pieces"):
            try:
                overrides["rooms"] = int(art["data-pieces"])
            except ValueError:
                pass
        candidates.append({
            "url": href,
            "title": title,
            "card_text": f"{text} Paris 15e 75015",
            "overrides": overrides,
        })
    return candidates


def parse_city15(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for a in soup.select("a.product-name[href*='vente-appartement']"):
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        seen.add(href)
        card = a.find_parent(["li", "article", "div"], class_=re.compile(r"product|item|bien|row", re.I)) or a.parent.parent.parent
        text = clean_text(card.get_text(" ", strip=True))
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        candidates.append({
            "url": href,
            "title": clean_text(a.get_text(" ", strip=True)),
            "card_text": f"{text} Paris 15e 75015",
            "overrides": {},
        })
    return candidates


def parse_bonvallet(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for li in soup.select("li.property"):
        a = li.find("a", href=True)
        if not a:
            continue
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        seen.add(href)
        text = clean_text(li.get_text(" ", strip=True))
        if not is_in_paris15(text, href):
            continue
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        sub = li.find(class_="subtitle") or li.find(class_="title")
        title = clean_text(sub.get_text(" ", strip=True)) if sub else text[:90]
        candidates.append({
            "url": href,
            "title": title,
            "card_text": text,
            "overrides": {},
        })
    return candidates


def parse_fredelion(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "")
        except Exception:
            continue
        objs = data if isinstance(data, list) else [data]
        item_lists = []
        for obj in objs:
            if not isinstance(obj, dict):
                continue
            if obj.get("@type") == "ItemList":
                item_lists.append(obj)
            elif obj.get("@type") == "CollectionPage" and isinstance(obj.get("mainEntity"), dict):
                me = obj["mainEntity"]
                if me.get("@type") == "ItemList":
                    item_lists.append(me)

        for il in item_lists:
            for el in il.get("itemListElement", []):
                item = el.get("item") if isinstance(el.get("item"), dict) else el
                if not isinstance(item, dict):
                    continue
                u = item.get("url")
                if not u or u in seen or "/appartement/" not in u:
                    continue
                name = clean_text(str(item.get("name") or ""))
                if not is_in_paris15(name, u, title=name):
                    continue
                if is_sold_or_non_apartment(name, u, title=name):
                    continue
                seen.add(u)
                overrides = {}
                offers = item.get("offers")
                if isinstance(offers, dict) and offers.get("price"):
                    try:
                        overrides["price"] = int(float(offers["price"]))
                    except ValueError:
                        pass
                candidates.append({
                    "url": u,
                    "title": name,
                    "card_text": f"{name} Paris 15e 75015",
                    "overrides": overrides,
                })
    return candidates


def parse_paruvendu(soup: BeautifulSoup, page_url: str):
    """Parser for ParuVendu Paris 15e apartment sales catalog."""
    candidates = []
    seen = set()
    for a in soup.select("a[href*='/immobilier/vente/']"):
        href = urljoin(page_url, a["href"])
        if href in seen or href.rstrip("/") == page_url.rstrip("/"):
            continue
        # Match actual ad URLs (e.g. /immobilier/vente/appartement/1297828057A1KIVHAP000 or /paris-15/)
        if not re.search(r"/\d{6,}[A-Z0-9]+|paris-15|75015", href, re.I):
            continue
        card = a.find_parent(["article", "li", "div"], class_=re.compile(r"blocAnnonce|annonce|card|item|flex", re.I)) or a.parent
        text = clean_text(card.get_text(" ", strip=True))
        if len(text) < 25 or ("m²" not in text.lower() and "m2" not in text.lower()):
            continue
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        title = a.get("title") or clean_text(a.get_text(" ", strip=True)) or text[:95]
        if is_sold_or_non_apartment(text, href, title=title):
            continue
        seen.add(href)
        candidates.append({
            "url": href,
            "title": clean_text(title)[:110],
            "card_text": f"{title} {text} Paris 15e 75015",
            "overrides": {},
        })
    return candidates[:25]


def parse_moriss(soup: BeautifulSoup, page_url: str):
    """Parser for Moriss Immobilier (Paris 15e catalog & Agence Commerce page)."""
    candidates = []
    seen = set()
    page_is_p15 = ("75015" in page_url) or ("commerce" in page_url.lower())

    cards = soup.select(".products-line")
    if cards:
        for card in cards:
            status_el = card.select_one(".products-line-image-status")
            if status_el:
                st_txt = clean_text(status_el.get_text(" ", strip=True)).lower()
                if st_txt and "disponible" not in st_txt and "nouveaut" not in st_txt and "exclusiv" not in st_txt:
                    continue
            title_link = card.select_one("h3.products-bloc-title a[href]") or card.select_one("a[href*='/biens/']")
            if not title_link:
                continue
            href = urljoin(page_url, title_link["href"])
            if href in seen:
                continue
            title = clean_text(title_link.get_text(" ", strip=True))
            text = clean_text(card.get_text(" ", strip=True))
            if is_sold_or_non_apartment(text, href, title=title):
                continue
            if not page_is_p15 and not is_in_paris15(text, href, title=title):
                continue
            surf = extract_surface(f"{title} {text}")
            if surf and surf < 60:
                continue
            seen.add(href)
            candidates.append({
                "url": href,
                "title": title or "Appartement Paris 15e · Moriss",
                "card_text": f"{title} {text} {'Paris 15e 75015' if page_is_p15 else ''}".strip(),
                "overrides": {},
            })
        return candidates

    # Fallback for Moriss agency page links (`/biens/...`)
    for a in soup.select("a[href*='/biens/']"):
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        card = a.find_parent(["article", "div", "li"]) or a.parent
        text = clean_text(card.get_text(" ", strip=True))
        title = clean_text(a.get_text(" ", strip=True)) or href.rstrip("/").split("/")[-1].replace("-", " ").title()
        if is_sold_or_non_apartment(text, href, title=title):
            continue
        surf = extract_surface(f"{title} {text}")
        if surf and surf < 60:
            continue
        seen.add(href)
        candidates.append({
            "url": href,
            "title": title[:110],
            "card_text": f"{title} {text} {'Paris 15e 75015' if page_is_p15 else ''}".strip(),
            "overrides": {},
        })
    return candidates[:25]


def parse_hosman(soup: BeautifulSoup, page_url: str):
    """
    Parser for Hosman (https://www.hosman.co/annonces).
    Queries Hosman's public JSON API (/api/v1/properties) pre-filtered on >=60m²,
    floor != 0, elevator = true, and active sales, then filters strictly on zip_code == 75015.
    Provides exact structured overrides (GPS, street, floor, totalFloors, elevator, DPE, price)
    so matching Paris 15e polygon listings are verified immediately with 0 detail-page fetches.
    """
    candidates = []
    seen = set()
    api_url = "https://www.hosman.co/api/v1/properties"
    base_params = [
        ("q[house_area_or_apartment_area_gteq]", "60"),
        ("q[floor_not_eq]", "0"),
        ("q[elevator_eq]", "true"),
        ("q[sale_state_eq_any][]", "awaiting_offer"),
        ("q[sale_state_eq_any][]", "awaiting_sale_agreement"),
        ("per_page", "50"),
    ]
    headers = {
        "Accept": "application/json",
        "Referer": "https://www.hosman.co/annonces",
    }

    fetched = 0
    total = None
    for page in range(1, 11):
        try:
            resp = SESSION.get(
                api_url,
                params=base_params + [("page", str(page))],
                headers=headers,
                timeout=15,
            )
            if resp.status_code != 200:
                break
            payload = resp.json()
        except Exception as e:
            print(f"  [Hosman API warn] page {page}: {e}")
            break

        results = payload.get("results") or []
        if total is None:
            try:
                total = int(payload.get("total") or 0)
            except (TypeError, ValueError):
                total = 0
        if not results:
            break
        fetched += len(results)

        for item in results:
            if not isinstance(item, dict):
                continue
            if str(item.get("zip_code") or "").strip() != "75015":
                continue
            kind = str(item.get("kind") or "").lower()
            if kind and kind not in ("apartment", "duplex", "triplex", "loft"):
                continue

            sale = item.get("sale") or {}
            if sale.get("advert_label_sold"):
                continue

            try:
                surf = float(item.get("area") or item.get("carrez_area") or 0)
            except (TypeError, ValueError):
                surf = 0.0
            if surf < 60.0:
                continue

            floor_val = item.get("floor")
            try:
                floor_int = int(floor_val) if floor_val is not None else None
            except (TypeError, ValueError):
                floor_int = None
            if floor_int == 0:
                continue

            u = str(item.get("url") or "").strip()
            if not u and item.get("path"):
                u = urljoin("https://www.hosman.co", str(item["path"]))
            if not u or u in seen:
                continue
            seen.add(u)

            overrides = {"surface": surf}
            if floor_int is not None:
                overrides["floor"] = floor_int
            if item.get("total_floor") is not None:
                try:
                    tf = int(item["total_floor"])
                    if tf > 0:
                        overrides["totalFloors"] = tf
                except (TypeError, ValueError):
                    pass
            if item.get("elevator") is not None:
                overrides["elevator"] = bool(item["elevator"])
            if item.get("room_number"):
                try:
                    overrides["rooms"] = int(item["room_number"])
                except (TypeError, ValueError):
                    pass
            if sale.get("price"):
                try:
                    p = int(float(sale["price"]))
                    if 180000 <= p <= 9000000:
                        overrides["price"] = p
                except (TypeError, ValueError):
                    pass
            dpe = str(item.get("dpe_energy_letter") or "").strip().upper()
            if dpe in ("A", "B", "C", "D", "E", "F", "G"):
                overrides["dpe"] = dpe

            street = clean_text(str(item.get("street_name") or ""))
            if street:
                overrides["street"] = street

            try:
                lat = float(item["lat"]) if item.get("lat") is not None else None
                lng = float(item["lng"]) if item.get("lng") is not None else None
                if lat is not None and lng is not None and 48.80 <= lat <= 48.90 and 2.20 <= lng <= 2.40:
                    overrides["lat"] = lat
                    overrides["lng"] = lng
            except (TypeError, ValueError):
                pass

            rooms_lbl = f"{overrides.get('rooms', '')} pièces".strip() if overrides.get("rooms") else ""
            title = clean_text(str(item.get("advert_title") or "")) or f"Appartement {rooms_lbl} {surf:g} m² · Paris 15e"
            quarter = clean_text(str(item.get("quarter_name") or ""))
            extra_bits = []
            if street:
                extra_bits.append(street)
            if quarter:
                extra_bits.append(f"Quartier {quarter}")
            if floor_int is not None:
                tf_txt = f"/{overrides['totalFloors']}" if overrides.get("totalFloors") else ""
                extra_bits.append(f"{floor_int}e étage{tf_txt}")
            if overrides.get("elevator"):
                extra_bits.append("ascenseur")
            if dpe:
                extra_bits.append(f"DPE {dpe}")
            if item.get("exposure"):
                extra_bits.append(f"Expo {item['exposure']}")
            if item.get("quarterly_charges"):
                extra_bits.append(f"Charges {item['quarterly_charges']} €/trim")
            extra_bits.append("Paris 15e 75015")

            candidates.append({
                "url": u,
                "title": title[:115],
                "card_text": " · ".join(extra_bits),
                "overrides": overrides,
            })

        if total and fetched >= total:
            break
        time.sleep(0.35)

    return candidates


def parse_immobiliereparis15(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for a in soup.select("a[href*='/vente/1-paris/15-paris-15eme-arrondissement/appartement/']"):
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        seen.add(href)
        card = a.find_parent(["article", "li", "div"]) or a.parent
        text = clean_text(card.get_text(" ", strip=True))
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        title = a.get("title") or clean_text(a.get_text(" ", strip=True)) or href.split("/")[-2].replace("-", " ").title()
        candidates.append({
            "url": href,
            "title": clean_text(title.replace("Voir le bien ", "")),
            "card_text": f"{title} {text} Paris 15e 75015",
            "overrides": {},
        })
    return candidates


def parse_levine(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for card in soup.select(".iwp__item"):
        a = card.find("a", href=True)
        if not a:
            continue
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        seen.add(href)
        text = clean_text(card.get_text(" ", strip=True))
        if not is_in_paris15(text, href):
            continue
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        h3 = card.find(["h2", "h3", "h4"])
        title = clean_text(h3.get_text(" ", strip=True)) if h3 else text[:90]
        candidates.append({
            "url": href,
            "title": title,
            "card_text": text,
            "overrides": {},
        })
    return candidates


def parse_c21_paris(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(sc.string or "")
        except Exception:
            continue
        graph = data.get("@graph", [data]) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        for obj in graph:
            if not isinstance(obj, dict) or obj.get("@type") != "ItemList":
                continue
            for el in obj.get("itemListElement", []):
                u = el.get("url")
                name = el.get("name", "")
                if not u or u in seen:
                    continue
                if not is_in_paris15(name, u):
                    continue
                surf = extract_surface(name)
                if surf and surf < 60:
                    continue
                seen.add(u)
                candidates.append({
                    "url": u,
                    "title": name,
                    "card_text": name,
                    "overrides": {"surface": surf} if surf >= 60 else {},
                })
    return candidates


def parse_immotec(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for a in soup.select("a[href*='/acheter-un-bien']"):
        href = urljoin(page_url, a["href"])
        if href in seen or href.rstrip("/") == page_url.rstrip("/"):
            continue
        if not is_in_paris15(href, href):
            continue
        seen.add(href)
        surf = extract_surface(href.replace("-", " "))
        if surf and surf < 60:
            continue
        slug_title = urlparse(href).path.strip("/").split("/")[-1].replace("-", " ").title()
        candidates.append({
            "url": href,
            "title": slug_title,
            "card_text": f"{slug_title} Paris 15e 75015",
            "overrides": {},
        })
    return candidates


def parse_smayorkas(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for art in soup.select("article.panelBien"):
        text = clean_text(art.get_text(" ", strip=True))
        if not is_in_paris15(text, ""):
            continue
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        onclick_el = art.find(attrs={"onclick": re.compile(r"location\.href\s*=", re.I)})
        href = page_url
        if onclick_el:
            m = re.search(r"location\.href\s*=\s*['\"]([^'\"]+)['\"]", onclick_el["onclick"])
            if m:
                href = urljoin(page_url, m.group(1))
        if href in seen:
            continue
        seen.add(href)
        h2 = art.find(["h2", "h3"])
        title = clean_text(h2.get_text(" ", strip=True)) if h2 else text[:90]
        candidates.append({
            "url": href,
            "title": title,
            "card_text": text,
            "overrides": {},
        })
    return candidates


def parse_breteuil(soup: BeautifulSoup, page_url: str):
    candidates = []
    seen = set()
    for a in soup.select("a[href*='/proprietes/']"):
        href = urljoin(page_url, a["href"])
        if href in seen:
            continue
        text = clean_text(a.get_text(" ", strip=True))
        if not text:
            continue
        if not is_in_paris15(text, href):
            continue
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        seen.add(href)
        h3 = a.find(["h2", "h3"])
        title = clean_text(h3.get_text(" ", strip=True)) if h3 else text[:90]
        candidates.append({
            "url": href,
            "title": title,
            "card_text": f"{text} Paris 15e 75015",
            "overrides": {},
        })
    return candidates


def parse_orpi(soup: BeautifulSoup, page_url: str):
    candidates = []
    el = soup.find(attrs={"data-result": True})
    if not el:
        return candidates
    try:
        data = json.loads(html.unescape(el["data-result"]))
        for item in data.get("items", []):
            surf = float(item.get("surface") or 0)
            if surf < 60:
                continue
            slug = item.get("slug") or item.get("id")
            if not slug:
                continue
            u = f"https://www.orpi.com/annonce-vente-{slug}/"
            overrides = {"surface": surf}
            if item.get("price"):
                overrides["price"] = int(item["price"])
            if item.get("nbRooms"):
                overrides["rooms"] = int(item["nbRooms"])
            lat = item.get("latitude") or (item.get("location") or {}).get("lat")
            lng = item.get("longitude") or (item.get("location") or {}).get("lng")
            if lat and lng:
                overrides["lat"] = float(lat)
                overrides["lng"] = float(lng)
            candidates.append({
                "url": u,
                "title": item.get("title") or f"Appartement {int(surf)} m² · Paris 15e",
                "card_text": f"{item.get('longAd') or item.get('shortAd') or ''} Paris 15e 75015",
                "overrides": overrides,
            })
    except Exception:
        pass
    return candidates


def parse_universal_jsonld_and_html(soup: BeautifulSoup, page_url: str):
    """
    Universal parser for national portals, notaires, mandataires, prestige sites,
    and France-wide discovered agencies (`sources.json`).
    1) Extracts structured JSON-LD (`Apartment`, `SingleFamilyResidence`, `RealEstateListing`,
       `Residence`, `Product`, `ItemList`).
    2) Falls back to scanning semantic HTML listing cards (also detecting Poliris/Apimo links).
    """
    candidates = []
    seen = set()

    # Check if this discovered agency runs Poliris/Apimo (`fiches/` links)
    if soup.select("a[href*='fiches/']"):
        poliris = parse_poliris_camus(soup, page_url)
        if poliris:
            return poliris

    # 1. Structured JSON-LD extraction
    def _walk_jsonld(node):
        if isinstance(node, list):
            for x in node:
                _walk_jsonld(x)
        elif isinstance(node, dict):
            if "@graph" in node:
                _walk_jsonld(node["@graph"])
            if "mainEntity" in node and isinstance(node["mainEntity"], (dict, list)):
                _walk_jsonld(node["mainEntity"])
            t = node.get("@type")
            types = [t] if isinstance(t, str) else (t if isinstance(t, list) else [])

            if "ItemList" in types:
                for el in node.get("itemListElement", []):
                    item = el.get("item") if isinstance(el, dict) and isinstance(el.get("item"), dict) else el
                    if isinstance(item, dict):
                        _walk_jsonld(item)

            if any(k in types for k in ("Apartment", "SingleFamilyResidence", "RealEstateListing", "Residence", "Product", "ListItem")):
                u = node.get("url")
                if not u:
                    return
                href = urljoin(page_url, str(u))
                if href in seen or href.rstrip("/") == page_url.rstrip("/"):
                    return
                name = clean_text(str(node.get("name") or ""))
                desc = clean_text(str(node.get("description") or ""))
                addr = node.get("address")
                addr_str = ""
                if isinstance(addr, dict):
                    addr_str = " ".join(str(addr.get(k) or "") for k in ("streetAddress", "addressLocality", "postalCode"))
                combined = f"{name} {desc} {addr_str}"
                if not is_in_paris15(combined, href, title=name):
                    return
                if is_sold_or_non_apartment(combined, href, title=name):
                    return

                overrides = {}
                fs = node.get("floorSize")
                if isinstance(fs, dict) and fs.get("value"):
                    try:
                        overrides["surface"] = float(fs["value"])
                    except ValueError:
                        pass
                surf = overrides.get("surface") or extract_surface(combined)
                if surf and surf < 60:
                    return

                offers = node.get("offers") or node.get("mainEntity")
                if isinstance(offers, dict) and offers.get("price"):
                    try:
                        p = int(float(offers["price"]))
                        if 180000 <= p <= 9000000:
                            overrides["price"] = p
                    except ValueError:
                        pass

                geo = node.get("geo")
                if isinstance(geo, dict) and "latitude" in geo and "longitude" in geo:
                    try:
                        overrides["lat"] = float(geo["latitude"])
                        overrides["lng"] = float(geo["longitude"])
                    except ValueError:
                        pass

                if isinstance(addr, dict) and addr.get("streetAddress"):
                    overrides["street"] = clean_text(str(addr["streetAddress"]))

                seen.add(href)
                candidates.append({
                    "url": href,
                    "title": name or f"Appartement Paris 15e",
                    "card_text": combined,
                    "overrides": overrides,
                })

    for sc in soup.find_all("script", type="application/ld+json"):
        try:
            _walk_jsonld(json.loads(sc.string or ""))
        except Exception:
            continue

    if candidates:
        return candidates[:25]

    # 2. Semantic HTML card fallback
    cards = soup.find_all(
        ["article", "div", "li"],
        class_=re.compile(r"(annonce|bien|property|item|listing|card|product|estate|ad-)", re.I),
    )
    for card in cards[:45]:
        text = clean_text(card.get_text(" ", strip=True))
        if len(text) < 35 or len(text) > 1500:
            continue
        if "m²" not in text.lower() and "m2" not in text.lower():
            continue
        a = card.find("a", href=True)
        href = urljoin(page_url, a["href"]) if a else page_url
        if href in seen:
            continue
        h = card.find(["h2", "h3", "h4"])
        title = clean_text(h.get_text(" ", strip=True)) if h else text[:90]
        if is_sold_or_non_apartment(text, href, title=title):
            continue
        if not is_in_paris15(text, href, title=title):
            continue
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        seen.add(href)
        candidates.append({
            "url": href,
            "title": title,
            "card_text": text,
            "overrides": {},
        })
    if candidates:
        return candidates[:25]

    # 3. Link-first fallback for Tailwind / utility-class sites (Safti, IAD, Barnes, Propriétés Privées, Efficity, Vaneau)
    page_is_p15 = bool(re.search(r"75015|paris[\-_+]15|paris-15eme", page_url, re.I))
    for a in soup.find_all("a", href=True):
        href = urljoin(page_url, a["href"].strip())
        if href in seen or href.rstrip("/") == page_url.rstrip("/"):
            continue
        if urlparse(href).hostname != urlparse(page_url).hostname:
            continue
        low_href = href.lower()
        if not any(k in low_href for k in ("/annonce", "/vente", "/achat", "/bien", "/propriete", "/appartement", "/detail")):
            continue
        if any(b in low_href for b in ("/location", "/louer", "/vendus", "/estimer", "/contact", "?page=", "/page/")):
            continue
        # Walk up 1–2 parent levels to capture the card text
        container = a.find_parent(["article", "li"]) or a.parent
        text = clean_text(container.get_text(" ", strip=True))
        if len(text) < 25 or len(text) > 1200:
            continue
        if "m²" not in text.lower() and "m2" not in text.lower():
            continue
        if is_sold_or_non_apartment(text, href):
            continue
        if not page_is_p15 and not is_in_paris15(text, href):
            continue
        surf = extract_surface(text)
        if surf and surf < 60:
            continue
        h = container.find(["h2", "h3", "h4"])
        title = clean_text(h.get_text(" ", strip=True)) if h else (a.get("title") or text[:90])
        seen.add(href)
        candidates.append({
            "url": href,
            "title": clean_text(title)[:110],
            "card_text": f"{text} {'Paris 15e 75015' if page_is_p15 else ''}".strip(),
            "overrides": {},
        })
        if len(candidates) >= 25:
            break
    return candidates[:25]


# ==============================================================================
# 6. PARSER REGISTRY & DYNAMIC `sources.json` LOADER (FRANCE-WIDE)
# ==============================================================================
PARSER_MAP = {
    "figaro": parse_figaro,
    "pap": parse_pap,
    "paruvendu": parse_paruvendu,
    "moriss": parse_moriss,
    "hosman": parse_hosman,
    "laforet": parse_laforet,
    "citya": parse_citya,
    "agenceimmoparis15": parse_agenceimmoparis15,
    "city15": parse_city15,
    "bonvallet": parse_bonvallet,
    "fredelion": parse_fredelion,
    "immobiliereparis15": parse_immobiliereparis15,
    "levine": parse_levine,
    "c21_paris": parse_c21_paris,
    "immotec": parse_immotec,
    "smayorkas": parse_smayorkas,
    "poliris_camus": parse_poliris_camus,
    "breteuil": parse_breteuil,
    "orpi": parse_orpi,
    "auto": parse_universal_jsonld_and_html,
}

# Built-in fallback list if `sources.json` is absent
FALLBACK_SOURCES = [
    {"name": "Figaro Immobilier", "url": "https://immobilier.lefigaro.fr/annonces/immobilier-vente-appartement-paris+15eme+75015.html?surfaceMin=60&option=ascenseur", "parser": "figaro", "priority": "core"},
    {"name": "PAP", "url": "https://www.pap.fr/annonce/vente-appartements-paris-15e-g37782-a-partir-de-60-m2", "parser": "pap", "priority": "core"},
    {"name": "Laforêt Paris 15e", "url": "https://www.laforet.com/acheter/rechercher?filter[types][]=apartment&filter[cities][]=75115&filter[surface_min]=60", "parser": "laforet", "priority": "core"},
    {"name": "Citya Immobilier", "url": "https://www.citya.com/annonces/vente/appartement/paris-15e-arrondissement-75015", "parser": "citya", "priority": "core"},
    {"name": "Orpi Paris 15e", "url": "https://www.orpi.com/recherche/buy?realEstateTypes[]=appartement&locations[0][value]=paris-15&surface[min]=60", "parser": "orpi", "priority": "core"},
    {"name": "Agence Immobilière Paris 15", "url": "https://www.agenceimmobiliereparis15.fr/biens-a-vendre-paris-15.html", "parser": "agenceimmoparis15", "priority": "core"},
    {"name": "City 15 Immobilier", "url": "https://www.city-15-immobilier.fr/vente/paris-75015/appartement/0/0", "parser": "city15", "priority": "core"},
    {"name": "Cabinet Bonvallet", "url": "https://cabinet-bonvallet.com/fr/ventes", "parser": "bonvallet", "priority": "core"},
    {"name": "Fredélion Paris 15 Convention", "url": "https://paris-15-convention.fredelion.com/fr/immobilier/vente", "parser": "fredelion", "priority": "core"},
    {"name": "Immobilière Paris 15", "url": "https://www.immobiliereparis15.fr/vente/1", "parser": "immobiliereparis15", "priority": "core"},
    {"name": "Lévine Immobilier", "url": "https://levine-immobilier.fr/acheter/", "parser": "levine", "priority": "core"},
    {"name": "Century 21 Paris 15e", "url": "https://century21-paris.fr/acheter/", "parser": "c21_paris", "priority": "core"},
    {"name": "Agence Immotec", "url": "https://agence-immotec.com/acheter/", "parser": "immotec", "priority": "core"},
    {"name": "S. Mayorkas Immobilier", "url": "https://www.s-mayorkas.com/a-vendre/1", "parser": "smayorkas", "priority": "core"},
    {"name": "Agence Blomet", "url": "https://www.agenceblomet.fr/annonces/transaction/Vente.html", "parser": "poliris_camus", "priority": "core"},
    {"name": "Groupe Marnie Immobilier", "url": "https://www.marnieimmobilier.com/annonces/transaction/Vente.html", "parser": "poliris_camus", "priority": "core"},
    {"name": "Conseil Richou Immobilier", "url": "https://www.conseil-richou-immobilier.fr/annonces/transaction/Vente.html", "parser": "poliris_camus", "priority": "core"},
    {"name": "Breteuil Homes", "url": "https://breteuilhomes.com/achat/paris?surface=60&subAreas=15eme", "parser": "breteuil", "priority": "core"},
    {"name": "Hosman", "url": "https://www.hosman.co/annonces", "parser": "hosman", "priority": "core"},
]

MAX_DISCOVERED_SOURCES_PER_RUN = 25


def load_targets_for_run(prev_stats: dict):
    """
    Loads public sources dynamically from `sources.json` (falling back to FALLBACK_SOURCES).
    Scans all `core` national/local sources every 30-min run, plus a round-robin batch
    of up to MAX_DISCOVERED_SOURCES_PER_RUN France-wide discovered sources (least recently
    scanned first) so every site in France gets scanned without timing out GitHub Actions.
    """
    raw_sources = []
    if os.path.exists("sources.json"):
        try:
            with open("sources.json", "r", encoding="utf-8") as f:
                data = json.load(f)
                raw_sources = data.get("sources", []) if isinstance(data, dict) else data
        except Exception as e:
            print(f"[Warn] Could not read sources.json ({e}) — using built-in fallback.")

    if not raw_sources:
        raw_sources = FALLBACK_SOURCES

    core_list = []
    discovered_list = []
    for s in raw_sources:
        if not isinstance(s, dict) or not s.get("url"):
            continue
        name = s.get("name") or urlparse(s["url"]).hostname or "Agence"
        parser_key = s.get("parser", "auto")
        parser_fn = PARSER_MAP.get(parser_key, parse_universal_jsonld_and_html)
        entry = (name, s["url"], parser_fn, s.get("priority", "core"))
        if s.get("priority") == "discovered":
            discovered_list.append(entry)
        else:
            core_list.append(entry)

    # Sort discovered sources least-recently-scanned first so rotation is fair
    discovered_list.sort(key=lambda e: (prev_stats.get(e[0]) or {}).get("checked_ts", 0))
    batch_discovered = discovered_list[:MAX_DISCOVERED_SOURCES_PER_RUN]

    selected = core_list + batch_discovered
    random.shuffle(selected)
    print(
        f"Loaded {len(raw_sources)} total sources from sources.json -> scanning "
        f"{len(core_list)} core + {len(batch_discovered)}/{len(discovered_list)} France-wide discovered."
    )
    return selected, len(raw_sources)


# ==============================================================================
# 6B. CROSS-AGENCY DEDUPLICATION & SMART MERGE ENGINE
# ==============================================================================
def _norm_street_key(st: str) -> str:
    s = (st or "").lower().strip()
    if any(k in s for k in ("secteur", "quartier", "zone cible", "paris 15")):
        return ""
    return re.sub(r"[^a-z0-9]+", "", s)


def are_same_apartment(a: dict, b: dict) -> bool:
    """
    Determines whether two listings from the same or different agencies represent
    the same physical apartment in Paris 15e (cross-agency deduplication).
    """
    sa, sb = float(a.get("surface") or 0), float(b.get("surface") or 0)
    if sa < 60 or sb < 60 or abs(sa - sb) > 1.5:
        return False

    # Floor compatibility: never merge two listings with different explicit floors
    fa, fb = a.get("floor"), b.get("floor")
    if isinstance(fa, int) and isinstance(fb, int) and fa != fb:
        return False

    # Rooms compatibility
    ra, rb = int(a.get("rooms") or 3), int(b.get("rooms") or 3)
    if ra != rb:
        pa_tmp, pb_tmp = int(a.get("price") or 0), int(b.get("price") or 0)
        if not (abs(sa - sb) <= 0.6 and pa_tmp > 0 and pb_tmp > 0 and abs(pa_tmp - pb_tmp) / max(pa_tmp, pb_tmp) <= 0.03):
            return False

    pa, pb = int(a.get("price") or 0), int(b.get("price") or 0)
    price_diff_pct = (abs(pa - pb) / max(pa, pb)) if (pa > 0 and pb > 0) else None

    # If both prices are known and differ by more than 7%, likely distinct properties
    if price_diff_pct is not None and price_diff_pct > 0.07:
        return False

    ska, skb = _norm_street_key(a.get("street", "")), _norm_street_key(b.get("street", ""))
    same_street = bool(ska and skb and ska == skb)

    exact_a = a.get("locationPrecision") == "exact" and a.get("lat") and a.get("lng")
    exact_b = b.get("locationPrecision") == "exact" and b.get("lat") and b.get("lng")
    if exact_a and exact_b:
        dist = haversine_m(a["lat"], a["lng"], b["lat"], b["lng"])
        if dist > 260 and not same_street:
            return False
        return True

    if same_street:
        return True

    # Without exact street, require very tight surface (±0.8m²) + tight price (±3.5%)
    if price_diff_pct is not None and abs(sa - sb) <= 0.8 and price_diff_pct <= 0.035:
        return True

    return False


def deduplicate_listings(listings: list) -> list:
    """
    Groups cross-agency duplicates into a single enriched listing, keeping the best
    metadata (exact street, floor, elevator, DPE, lowest price) and listing all
    other agencies/prices under `alsoOn`.
    """
    clusters = []
    for item in listings:
        placed = False
        for cluster in clusters:
            if any(are_same_apartment(item, existing) for existing in cluster):
                cluster.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])

    merged_out = []
    for cluster in clusters:
        if len(cluster) == 1:
            single = dict(cluster[0])
            single.setdefault("alsoOn", [])
            single.setdefault("mergedIds", [single["id"]])
            merged_out.append(single)
            continue

        def _rank(x):
            return (
                0 if x.get("status") == "verified" else 1,
                0 if x.get("locationPrecision") == "exact" else 1,
                x.get("price") if (x.get("price") or 0) > 0 else 99999999,
                x.get("timestamp") or 0,
            )

        cluster.sort(key=_rank)
        primary = dict(cluster[0])

        for other in cluster[1:]:
            if primary.get("locationPrecision") != "exact" and other.get("locationPrecision") == "exact":
                primary["street"] = other["street"]
                primary["lat"] = other["lat"]
                primary["lng"] = other["lng"]
                primary["metro"] = other.get("metro") or primary.get("metro")
                primary["locationPrecision"] = "exact"
            if primary.get("floor") is None and isinstance(other.get("floor"), int):
                primary["floor"] = other["floor"]
                primary["totalFloors"] = other.get("totalFloors") or primary.get("totalFloors")
            if primary.get("elevator") is None and other.get("elevator") is True:
                primary["elevator"] = True
            if (not primary.get("dpe") or primary.get("dpe") == "NC") and other.get("dpe") and other.get("dpe") != "NC":
                primary["dpe"] = other["dpe"]
            if (other.get("priceDrop") or 0) > (primary.get("priceDrop") or 0):
                primary["priceDrop"] = other["priceDrop"]
                primary["priceDropPct"] = other.get("priceDropPct", 0.0)
                primary["initialPrice"] = other.get("initialPrice")
                primary["lastPriceDropDate"] = other.get("lastPriceDropDate")

        missing = []
        if primary.get("locationPrecision") != "exact":
            missing.append("Rue exacte")
        if primary.get("floor") is None:
            missing.append("Étage")
        if primary.get("elevator") is not True:
            missing.append("Ascenseur")
        primary["missingChecks"] = missing
        primary["status"] = "verified" if len(missing) == 0 else "needs_verification"

        offers_by_url = {}
        merged_ids = set()
        for member in cluster:
            merged_ids.add(member["id"])
            for mid in member.get("mergedIds") or []:
                merged_ids.add(mid)
            u = member.get("url") or ""
            if u:
                offers_by_url[u] = {
                    "source": member.get("source") or "Agence",
                    "url": u,
                    "price": member.get("price") or 0,
                    "id": member["id"],
                }
            for ao in member.get("alsoOn") or []:
                if ao.get("url") and ao["url"] not in offers_by_url:
                    offers_by_url[ao["url"]] = ao

        pos_offers = [o for o in offers_by_url.values() if (o.get("price") or 0) > 0]
        if pos_offers:
            cheapest = min(pos_offers, key=lambda o: o["price"])
            if cheapest["price"] < (primary.get("price") or 99999999):
                primary["price"] = cheapest["price"]
                primary["source"] = cheapest["source"]
                primary["url"] = cheapest["url"]

        other_offers = [o for u, o in offers_by_url.items() if u != primary.get("url")]
        other_offers.sort(key=lambda o: o.get("price") or 99999999)
        primary["alsoOn"] = other_offers
        primary["mergedIds"] = sorted(merged_ids)
        merged_out.append(primary)

    return merged_out


# ==============================================================================
# 7. MAIN SCANNER ORCHESTRATOR
# ==============================================================================
def run_scan():
    existing_data = {
        "last_updated": None,
        "etag_cache": {},
        "inspected_urls": {},
        "source_stats": {},
        "listings": [],
    }
    if os.path.exists("listings.json"):
        try:
            with open("listings.json", "r", encoding="utf-8") as f:
                loaded = json.load(f)
                if isinstance(loaded, dict):
                    existing_data.update(loaded)
        except Exception as e:
            print(f"[Warn] Could not load existing listings.json: {e}")

    etag_cache = existing_data.get("etag_cache", {})
    prev_source_stats = existing_data.get("source_stats", {})
    inspected_urls = existing_data.get("inspected_urls", {})
    now_ts = int(time.time())
    inspected_urls = {
        u: ts for u, ts in inspected_urls.items()
        if isinstance(ts, int) and (now_ts - ts) < 7 * 86400
    }

    # Re-validate existing saved listings to purge any legacy non-Paris or house false positives
    existing_by_id = {}
    for item in existing_data.get("listings", []):
        if not isinstance(item, dict) or not item.get("id"):
            continue
        title = item.get("title", "")
        url = item.get("url", "")
        if is_sold_or_non_apartment(item.get("notes", ""), url, title=title):
            continue
        if not is_in_paris15(item.get("notes", ""), url, title=title):
            continue
        # If an existing item had mojibake ("Ã©" or "â€“"), drop it so this scan re-parses it cleanly!
        if "Ã©" in (title + item.get("notes", "")) or "â€“" in title:
            continue
        existing_by_id[item["id"]] = item

    source_stats = dict(prev_source_stats)
    seen_ids_by_source = {}
    successful_sources = set()
    total_detail_fetches = 0

    targets, total_registered_sources = load_targets_for_run(prev_source_stats)
    active_source_names = {t[0] for t in targets}
    # Keep source_stats clean (drop legacy/removed sources like duplicate PAP or deleted 404 URLs)
    source_stats = {k: v for k, v in prev_source_stats.items() if k in active_source_names}

    for source_name, page_url, parser_fn, priority in targets:
        stat = {
            "url": page_url,
            "priority": priority,
            "http": None,
            "candidates": 0,
            "verified": 0,
            "needs_verification": 0,
            "detail_fetches": 0,
            "checked_at": datetime.now(timezone.utc).strftime("%H:%M UTC"),
            "checked_ts": now_ts,
        }
        try:
            time.sleep(random.uniform(1.0, 2.6))
            # Dynamic API-backed SPAs (like Hosman) must bypass HTML ETag caching so fresh API listings are always fetched
            use_etag = None if parser_fn is parse_hosman else etag_cache
            resp = fetch_html(page_url, etag_cache=use_etag)
            stat["http"] = resp.status_code

            if resp.status_code == 304:
                print(f"[304 Unchanged] {source_name}")
                source_stats[source_name] = stat
                continue

            if resp.status_code != 200:
                print(f"[HTTP {resp.status_code}] {source_name} — skipped")
                source_stats[source_name] = stat
                continue

            successful_sources.add(source_name)
            seen_ids_by_source[source_name] = set()

            soup = BeautifulSoup(resp.text, "html.parser")
            candidates = parser_fn(soup, page_url)
            stat["candidates"] = len(candidates)

            source_detail_fetches = 0
            for cand in candidates:
                c_url = cand["url"]
                cid = make_listing_id(c_url)
                seen_ids_by_source[source_name].add(cid)

                # If already saved in listings.json, refresh lastSeen & check for PRICE DROPS!
                if cid in existing_by_id:
                    item = existing_by_id[cid]
                    item["lastSeen"] = now_ts
                    item["missedScans"] = 0

                    # Detect price updates directly from card overrides or card text
                    cand_ov = cand.get("overrides") or {}
                    fresh_price = cand_ov.get("price") or extract_price(f"{cand['title']} {cand['card_text']}")
                    old_price = item.get("price") or 0
                    today_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d")

                    # Backfill priceHistory for legacy entries
                    if not item.get("priceHistory") and old_price > 0:
                        item["priceHistory"] = [{"price": old_price, "date": today_iso}]
                    if not item.get("initialPrice") and old_price > 0:
                        item["initialPrice"] = old_price

                    if fresh_price and fresh_price >= 180000 and old_price > 0 and fresh_price != old_price:
                        # Guard against noisy card parsing (>40% sudden jump is likely a different number)
                        ratio = fresh_price / old_price
                        if 0.60 <= ratio <= 1.35:
                            history = item.setdefault("priceHistory", [])
                            if not history or history[-1].get("price") != fresh_price:
                                history.append({"price": fresh_price, "date": today_iso})
                            if fresh_price < old_price:
                                base_initial = item.get("initialPrice") or old_price
                                total_drop = max(0, base_initial - fresh_price)
                                item["previousPrice"] = old_price
                                item["priceDrop"] = total_drop
                                item["priceDropPct"] = round((total_drop / base_initial) * 100.0, 1)
                                item["lastPriceDropDate"] = today_iso
                                print(f"  [PRICE DROP!] {source_name}: {item.get('title','')[:45]} {old_price}€ -> {fresh_price}€ (-{old_price - fresh_price}€)")
                            item["price"] = fresh_price

                    # If this saved listing is still "needs_verification" and never had its detail page fetched yet
                    # (e.g. Laforêt / City 15 items deferred by an earlier run's budget), enrich it now!
                    if (
                        item.get("status") == "needs_verification"
                        and not item.get("detailEnriched")
                        and c_url != page_url
                        and source_detail_fetches < MAX_DETAIL_FETCHES_PER_SOURCE
                        and total_detail_fetches < MAX_TOTAL_DETAIL_FETCHES
                    ):
                        try:
                            detail_text, ov_enriched = enrich_from_detail_page(c_url, dict(cand_ov), referer=page_url)
                            source_detail_fetches += 1
                            total_detail_fetches += 1
                            stat["detail_fetches"] += 1
                            upgraded = evaluate_and_build_listing(
                                source_name=source_name,
                                url=c_url,
                                title=cand["title"],
                                raw_text=f"{cand['card_text']} {detail_text}",
                                overrides=ov_enriched,
                            )
                            if upgraded:
                                # Preserve price tracking history & original timestamp
                                upgraded["initialPrice"] = item.get("initialPrice") or upgraded.get("initialPrice")
                                upgraded["priceHistory"] = item.get("priceHistory") or upgraded.get("priceHistory")
                                upgraded["priceDrop"] = item.get("priceDrop", 0)
                                upgraded["priceDropPct"] = item.get("priceDropPct", 0.0)
                                upgraded["lastPriceDropDate"] = item.get("lastPriceDropDate")
                                upgraded["timestamp"] = item.get("timestamp") or upgraded["timestamp"]
                                upgraded["detailEnriched"] = True
                                existing_by_id[cid] = upgraded
                                item = upgraded
                            else:
                                # Detail page revealed RDC, sans ascenseur, or outside polygon -> remove it!
                                del existing_by_id[cid]
                                inspected_urls[c_url] = now_ts
                                continue
                        except Exception as de:
                            print(f"  [Re-enrich warn] {source_name} {c_url}: {de}")

                    if item.get("status") == "verified":
                        stat["verified"] += 1
                    else:
                        stat["needs_verification"] += 1
                    continue

                # If recently inspected & rejected, skip re-fetching its detail page
                if c_url in inspected_urls:
                    continue

                card_text = cand["card_text"]
                overrides = dict(cand.get("overrides") or {})

                pre_eval = evaluate_and_build_listing(
                    source_name=source_name,
                    url=c_url,
                    title=cand["title"],
                    raw_text=card_text,
                    overrides=overrides,
                )

                if pre_eval and pre_eval["status"] == "verified":
                    existing_by_id[pre_eval["id"]] = pre_eval
                    stat["verified"] += 1
                    continue

                can_fetch_detail = (
                    c_url != page_url
                    and source_detail_fetches < MAX_DETAIL_FETCHES_PER_SOURCE
                    and total_detail_fetches < MAX_TOTAL_DETAIL_FETCHES
                )

                detail_text = ""
                fetched_detail = False
                if can_fetch_detail:
                    try:
                        detail_text, overrides = enrich_from_detail_page(c_url, overrides, referer=page_url)
                        source_detail_fetches += 1
                        total_detail_fetches += 1
                        stat["detail_fetches"] += 1
                        fetched_detail = True
                    except Exception as de:
                        print(f"  [Detail warn] {source_name} {c_url}: {de}")

                combined_text = f"{card_text} {detail_text}"
                listing = evaluate_and_build_listing(
                    source_name=source_name,
                    url=c_url,
                    title=cand["title"],
                    raw_text=combined_text,
                    overrides=overrides,
                )

                if listing:
                    listing["detailEnriched"] = fetched_detail
                    existing_by_id[listing["id"]] = listing
                    if listing["status"] == "verified":
                        stat["verified"] += 1
                    else:
                        stat["needs_verification"] += 1
                elif fetched_detail or c_url == page_url:
                    inspected_urls[c_url] = now_ts

            print(
                f"[OK 200] {source_name}: {stat['candidates']} candidates, "
                f"{stat['verified']} verified, {stat['needs_verification']} to-verify "
                f"({stat['detail_fetches']} detail fetches)"
            )
        except Exception as e:
            stat["http"] = f"ERR: {type(e).__name__}"
            print(f"[Error] {source_name}: {e}")

        source_stats[source_name] = stat

    # Prune stale listings whose source returned HTTP 200 without them for N consecutive scans
    kept_listings = []
    for lid, item in existing_by_id.items():
        src = item.get("source")
        if src in successful_sources and lid not in seen_ids_by_source.get(src, set()):
            item["missedScans"] = item.get("missedScans", 0) + 1
            if item["missedScans"] >= STALE_SCANS_BEFORE_PRUNE:
                continue
        if "status" not in item:
            item["status"] = "verified"
        kept_listings.append(item)

    # Deduplicate same apartment across multiple agencies/portals & enrich merged records
    before_dedup = len(kept_listings)
    kept_listings = deduplicate_listings(kept_listings)
    if len(kept_listings) < before_dedup:
        print(f"Deduplication merged {before_dedup - len(kept_listings)} cross-agency duplicate(s).")

    kept_listings.sort(
        key=lambda x: (0 if x.get("status") == "verified" else 1, -(x.get("timestamp") or 0))
    )

    verified_count = sum(1 for x in kept_listings if x.get("status") == "verified")
    verify_count = sum(1 for x in kept_listings if x.get("status") == "needs_verification")
    price_drops_count = sum(1 for x in kept_listings if (x.get("priceDrop") or 0) > 0)

    output = {
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "scan_interval": "Every 30 minutes",
        "sources_registered": total_registered_sources,
        "counts": {
            "verified": verified_count,
            "needs_verification": verify_count,
            "price_drops": price_drops_count,
            "total": len(kept_listings),
        },
        "etag_cache": etag_cache,
        "inspected_urls": inspected_urls,
        "source_stats": source_stats,
        "criteria": {
            "min_surface_m2": 60,
            "min_floor": 1,
            "elevator_required": True,
            "polygon": "Paris 15e Custom Red Perimeter",
        },
        "listings": kept_listings,
    }

    with open("listings.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(
        f"\nScan complete: {verified_count} verified + {verify_count} needs_verification "
        f"= {len(kept_listings)} saved listings (across {total_registered_sources} registered France-wide sources)."
    )


if __name__ == "__main__":
    run_scan()
