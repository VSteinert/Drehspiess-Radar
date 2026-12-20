#!/usr/bin/env python3
"""DREHSPIESS-RADAR Netz-Radar: hält die Karte zwischen den Schnappschüssen aktuell.

Läuft jede Stunde bei GitHub (.github/workflows/netz-radar.yml) und schreibt netz-daten.js,
die radar.html zusätzlich zu doener-daten.js lädt. doener-daten.js selbst wird NIE verändert:
alles, was das Netz-Radar findet, steht getrennt da und ist auf der Karte als ungeprüft markiert.

1. Neueröffnungen: Dönerläden, die neu in OpenStreetMap auftauchen (alle 6 Stunden).
   Beim allerersten Lauf merkt sich das Radar nur, was es schon gibt ("Ausgangsstand"),
   gemeldet wird erst, was danach dazukommt.
2. Döner-Beiträge aus Berlin: Bluesky-Suche, Bluesky-Strom vom Berlin-Radar-Server,
   Mastodon-Schlagwörter und mydealz. Behalten wird nur, was Döner UND Berlin (oder einen Ortsteil) nennt.
3. Preise aus den Texten: feste Regeln ("Döner 7,50 €"). Sind die Zugangsdaten für die
   kostenlose Cloudflare-KI eingetragen (CF_ACCOUNT_ID, CF_API_TOKEN), liest die KI Preis, Laden und
   Straße genauer heraus. Fällt sie aus, gelten die Regeln allein.
   Eröffnungsangebote ("Döner für 1 €") zählen nie als normaler Preis, sondern als Aktion.
4. Von Besuchern gemeldete Preise: holt sie vom Cloudflare-Worker (cloudflare/worker.js), wenn
   in einstellungen.js eine MELDE_ADRESSE steht, und legt eine Kopie in netz/meldungen.json ab.
5. Preise von den eigenen Websites der Läden (Speisekarte als Text, PDF oder Bild), siehe speisekarten.py.
   Ein paar Läden pro Lauf, jede Website höchstens alle 30 Tage. Braucht die Cloudflare-KI.

Nur Python-Standardbibliothek.
"""
import json
import os
import re
import statistics
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

from speisekarten import speisekarten

ORDNER = Path(__file__).resolve().parent
ZUSTAND = ORDNER / "netz" / "zustand.json"
MELDUNGEN_ARCHIV = ORDNER / "netz" / "meldungen.json"
AUSGABE = ORDNER / "netz-daten.js"
KOPF = {"User-Agent": "Drehspiess-Radar/1.0 (privates Lernprojekt; +https://vsteinert.github.io/Drehspiess-Radar/)"}

OSM_ABSTAND_STUNDEN = 6        # OpenStreetMap nicht öfter fragen
OSM_HOECHSTENS_ALT_STUNDEN = 24  # Antworten eines OSM-Servers, dessen Daten älter sind, werden verworfen
NEU_TAGE = 120                 # so lange bleibt ein neu entdeckter Laden in der Liste
TEXT_TAGE = 30                 # so lange wird der Text eines Beitrags aufgehoben (zum Auswerten), danach nur noch das Ergebnis
BEITRAG_TAGE = 365             # so lange bleiben Beiträge (Preise älter als 12 Monate zeigt die Karte ohnehin nicht als aktuell)
PREIS_MIN, PREIS_MAX = 3.0, 20.0
KI_MODELLE = ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3.1-8b-instruct"]
KI_HOECHSTENS_PRO_LAUF = 40

DOENER = re.compile(r"d[öo]e?ner|d[üu]r[üu]m|kebab|kebap|drehspie[ßs]|yufka", re.I)
ORTE = ["Berlin", "Wedding", "Moabit", "Friedrichshain", "Kreuzberg", "Xberg", "Pankow", "Prenzlauer Berg",
        "Prenzlberg", "Weißensee", "Charlottenburg", "Wilmersdorf", "Spandau", "Steglitz", "Zehlendorf", "Tempelhof",
        "Schöneberg", "Neukölln", "Treptow", "Köpenick", "Marzahn", "Hellersdorf", "Lichtenberg", "Reinickendorf",
        "Tegel", "Friedenau", "Lichterfelde", "Mariendorf", "Marienfelde", "Britz", "Rudow", "Adlershof",
        "Hohenschönhausen", "Gesundbrunnen", "Alexanderplatz", "Kudamm", "Ku'damm", "Kottbusser Tor", "Kotti",
        "Hermannplatz", "Warschauer Straße", "Mehringdamm", "Sonnenallee", "Karl-Marx-Straße", "Hermannstraße",
        "Oranienstraße", "Schönhauser Allee", "Turmstraße", "Müllerstraße", "Boxhagener", "Simon-Dach",
        "Kantstraße", "Wilmersdorfer Straße", "Schloßstraße", "Gropiusstadt", "Lichtenrade", "Wittenau",
        "Friedrichsfelde", "Karlshorst", "Schöneweide", "Ostkreuz", "Südkreuz", "Görlitzer Park", "Görli"]
BERLIN = re.compile(r"(?<!\w)(" + "|".join(re.escape(o) for o in ORTE) + r")\w*", re.I)

# Wörter in Ladennamen, die nichts über den Laden sagen ("Ali Baba Döner Imbiss" -> "ali baba")
ALLERWELTSWORT = set("""
doener doner kebab kebap kebap duerum durum dueruem imbiss imbis grill grillhaus bistro haus house berlin
city express snack snacks bar restaurant cafe café the und and food foods king star point center centre corner
pizza pizzeria burger chicken gemuese gemuse falafel istanbul ankara antep adana bey usta ustasi salonu sofrasi
original original1 der die das am an im zum zur bei by & 24 1 2 3 shop station lounge treff ecke eck mangal
best beste bester neu new
arena bahnhof berliner berlins birken britzer burgerhaus crispy curry doenerhaus doeneria doenerkebabhaus doenerpoint
doenerraum dream dreamz eiskristall eleganz enjoy ernst extra factory familien fantasia final friedenauer friends
gemuesekebap golds greifs grillo grimm gropius gruenau happy haupt havel hellersdorfer hermsdorf hungry international
jasmin kaiser kastanie kebaphaus kings kitchen kladow koefte koefterei koenig kristall kross kultur lahmacun legende
lichtenrader liebe liliput mahlsdorfer majesty mambo marzahn mauer maxim megagrill meile metro metropol moabiter
mueggelheim mueller oriental orient orginal palast palme pankow paradies paris pommstore prenzl prime residenz
rosenthaler samariter schawarma schloss seven smack steak street streetfood sultan super superhahn tasty tierpark
toleranz traum urban wasserstadt wedding weide wilma world zehlendorf irene melissa mandy martins anton halem deniz
""".split())

# Ortsteil im Text -> Bezirk (hilft, wenn es mehrere Läden gleichen Namens gibt)
ORTSTEIL_BEZIRK = {
    "Mitte": ["mitte", "wedding", "moabit", "gesundbrunnen", "tiergarten", "alexanderplatz", "hansaviertel"],
    "Friedrichshain-Kreuzberg": ["friedrichshain", "kreuzberg", "xberg", "kotti", "kottbusser", "mehringdamm", "warschauer", "boxhagener"],
    "Pankow": ["pankow", "prenzlauer berg", "prenzlberg", "weissensee", "heinersdorf", "karow", "buch", "niederschoenhausen"],
    "Charlottenburg-Wilmersdorf": ["charlottenburg", "wilmersdorf", "halensee", "westend", "kudamm", "ku damm", "schmargendorf", "grunewald"],
    "Spandau": ["spandau", "siemensstadt", "staaken", "haselhorst", "kladow", "gatow"],
    "Steglitz-Zehlendorf": ["steglitz", "zehlendorf", "lichterfelde", "lankwitz", "dahlem", "wannsee", "nikolassee"],
    "Tempelhof-Schöneberg": ["tempelhof", "schoeneberg", "friedenau", "mariendorf", "marienfelde", "lichtenrade"],
    "Neukölln": ["neukoelln", "britz", "rudow", "buckow", "gropiusstadt", "sonnenallee", "hermannplatz", "hermannstr"],
    "Treptow-Köpenick": ["treptow", "koepenick", "adlershof", "schoeneweide", "johannisthal", "altglienicke", "friedrichshagen"],
    "Marzahn-Hellersdorf": ["marzahn", "hellersdorf", "biesdorf", "kaulsdorf", "mahlsdorf"],
    "Lichtenberg": ["lichtenberg", "hohenschoenhausen", "friedrichsfelde", "karlshorst", "rummelsburg"],
    "Reinickendorf": ["reinickendorf", "tegel", "wittenau", "hermsdorf", "frohnau", "maerkisches viertel"],
}

# Preis: "7,50 €", "7.50€", "7 Euro", "€7,50", "7,-"
_ZAHL = r"(\d{1,2}(?:[,.]\d{1,2})?)"
PREIS = re.compile(_ZAHL + r"\s*(?:€|euro\b|eur\b|ocken\b|öcken\b|tacken\b|,-)|€\s*" + _ZAHL, re.I)
AKTION = re.compile(r"eröffnung|eroeffnung|neueröffn|eröffnet|aktion|angebot|gratis|umsonst|kostenlos|"
                    r"cent\b|1\s*€|1\s*euro|rabatt|prozent|%|halber preis|halbe[nr]? preis", re.I)
EROEFFNUNG = re.compile(r"eröffnung|eroeffnung|neueröffn|neu eröffnet|neu aufgemacht|hat aufgemacht|eröffnet", re.I)
PRODUKTE = [("Dürüm", re.compile(r"d[üu]r[üu]m|yufka|wrap", re.I)),
            ("Döner-Teller", re.compile(r"teller", re.I)),
            ("Dönerbox", re.compile(r"box", re.I)),
            ("Lahmacun", re.compile(r"lahmacun", re.I)),
            ("Döner", re.compile(r"d[öo]e?ner|kebab|kebap", re.I))]


def jetzt():
    return datetime.now(timezone.utc)


def log(*teile):
    print(*teile, flush=True)


def holen(url, daten=None, kopf=None, zeit=40, roh=False):
    k = dict(KOPF)
    k.update(kopf or {})
    body = None
    if daten is not None:
        if isinstance(daten, (dict, list)):
            body = json.dumps(daten).encode()
            k["Content-Type"] = "application/json"
        else:
            body = daten.encode()
            k["Content-Type"] = "application/x-www-form-urlencoded"
    anfrage = urllib.request.Request(url, data=body, headers=k)
    with urllib.request.urlopen(anfrage, timeout=zeit) as a:
        inhalt = a.read()
    return inhalt.decode("utf-8", "replace") if roh else json.loads(inhalt)


def norm(text):
    """kleingeschrieben, ohne Akzente und Satzzeichen: "Mustafa's Gemüse Kebap" -> "mustafas gemuese kebap"."""
    t = (text or "").lower().replace("ß", "ss").replace("ı", "i")
    t = t.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    t = unicodedata.normalize("NFD", t)
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"['’`´]", "", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def abstand_m(a_lat, a_lng, b_lat, b_lng):
    r = 6371000
    d_lat, d_lng = radians(b_lat - a_lat), radians(b_lng - a_lng)
    x = sin(d_lat / 2) ** 2 + cos(radians(a_lat)) * cos(radians(b_lat)) * sin(d_lng / 2) ** 2
    return 2 * r * asin(sqrt(x))


def js_laden(pfad, name):
    """Liest window.NAME = {...}; aus einer .js-Datei."""
    text = pfad.read_text(encoding="utf-8")
    start = text.index("window." + name)
    start = text.index("{", start)
    ende = text.rindex("}") + 1
    return json.loads(text[start:ende])


def einstellung(name):
    try:
        m = re.search(r"window\." + name + r"\s*=\s*['\"]([^'\"]*)['\"]", (ORDNER / "einstellungen.js").read_text(encoding="utf-8"))
        return m.group(1).strip() if m else ""
    except OSError:
        return ""


# ---------------------------------------------------------------- 1. Neueröffnungen aus OpenStreetMap

OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
OSM_ABFRAGE = """[out:json][timeout:120];
area["name"="Berlin"]["admin_level"="4"]["boundary"="administrative"]->.b;
(
  nwr(area.b)["amenity"~"^(fast_food|restaurant)$"]["cuisine"~"kebab|doner|döner",i];
  nwr(area.b)["amenity"~"^(fast_food|restaurant)$"]["name"~"d[öo]e?ner|kebab|kebap|d[üu]r[üu]m",i];
);
out center meta;"""


def osm_holen():
    for adresse in OVERPASS:
        try:
            d = holen(adresse, daten="data=" + urllib.parse.quote(OSM_ABFRAGE), zeit=180)
        except Exception as e:
            log("OpenStreetMap", adresse, "Fehler:", str(e)[:200])
            continue
        # Ersatz-Server hinken manchmal tage- oder wochenlang hinterher. Mit veralteten Daten tauchen dort
        # längst geänderte Läden wieder auf und würden fälschlich als "neu entdeckt" gemeldet (so am 17.12.2026).
        stand = ((d.get("osm3s") or {}).get("timestamp_osm_base") or "").replace("Z", "+00:00")
        try:
            alter = jetzt() - datetime.fromisoformat(stand)
        except ValueError:
            alter = None
        if alter is None or alter > timedelta(hours=OSM_HOECHSTENS_ALT_STUNDEN):
            log("OpenStreetMap", adresse, "Daten zu alt oder ohne Datum:", stand or "?", "- nicht verwendet")
            continue
        return d.get("elements", [])
    return None


def osm_adresse(tags):
    strasse = " ".join(x for x in (tags.get("addr:street"), tags.get("addr:housenumber")) if x)
    ort = " ".join(x for x in (tags.get("addr:postcode"), tags.get("addr:city") or ("Berlin" if strasse else "")) if x)
    return ", ".join(x for x in (strasse, ort) if x)


def neueroeffnungen(zustand, laeden, protokoll):
    # Ein wirklich neuer Laden muss in OSM nach dem Ausgangsstand eingetragen oder geändert worden sein.
    # Ältere Einträge (z. B. von einem veralteten Ersatz-Server) zählen zum Ausgangsstand, nicht als neu.
    ausgangsdatum = zustand.get("osm_ausgangsstand_datum", "")
    if ausgangsdatum and zustand.get("neu_entdeckt"):
        alt = [n for n in zustand["neu_entdeckt"] if (n.get("osm_stand") or "") < ausgangsdatum]
        if alt:
            zustand["osm_ausgangsstand"] = sorted(set(zustand.get("osm_ausgangsstand", [])) | {n["osm_id"] for n in alt})
            zustand["neu_entdeckt"] = [n for n in zustand["neu_entdeckt"] if n not in alt]
            protokoll.append(f"OpenStreetMap: {len(alt)} fälschlich als neu gemeldete Läden entfernt (in OSM älter als der Ausgangsstand)")
    letzte = zustand.get("osm_letzte_abfrage", "")
    if letzte and jetzt() - datetime.fromisoformat(letzte) < timedelta(hours=OSM_ABSTAND_STUNDEN):
        protokoll.append("OpenStreetMap: diesmal nicht gefragt (alle 6 Stunden)")
        return
    elemente = osm_holen()
    if elemente is None or len(elemente) < 300:   # weniger als 300 heißt: Abfrage kaputt, lieber nichts ändern
        protokoll.append(f"OpenStreetMap: keine brauchbare Antwort ({0 if elemente is None else len(elemente)} Treffer)")
        return
    zustand["osm_letzte_abfrage"] = jetzt().isoformat(timespec="seconds")
    heute = jetzt().date().isoformat()
    bekannte_ids = {l.get("osm_id") for l in laeden if l.get("osm_id")}
    erster_lauf = "osm_ausgangsstand" not in zustand
    ausgang = set(zustand.get("osm_ausgangsstand", []))
    neu = {n["osm_id"]: n for n in zustand.get("neu_entdeckt", [])}
    jetzt_da = set()
    for el in elemente:
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        osm_id = f"{el['type']}/{el['id']}"
        jetzt_da.add(osm_id)
        if osm_id in bekannte_ids:
            continue
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lng = el.get("lon") or (el.get("center") or {}).get("lon")
        if lat is None or lng is None:
            continue
        # Steht derselbe Laden schon (ohne OSM-Nummer) auf der Karte? Dann ist er nicht neu.
        nn = norm(name)
        doppelt = any(abstand_m(lat, lng, l["lat"], l["lng"]) < 60 and
                      (norm(l["name"]) in nn or nn in norm(l["name"]) or abstand_m(lat, lng, l["lat"], l["lng"]) < 15)
                      for l in laeden if l.get("lat") is not None)
        if doppelt:
            continue
        if erster_lauf:
            ausgang.add(osm_id)
            continue
        if osm_id in ausgang:
            continue
        if (el.get("timestamp") or "")[:10] < zustand.get("osm_ausgangsstand_datum", ""):
            ausgang.add(osm_id)   # stand schon vor dem Ausgangsstand so in OSM, ist also nicht neu
            continue
        naechster = min((l for l in laeden if l.get("lat") is not None),
                        key=lambda l: abstand_m(lat, lng, l["lat"], l["lng"]))
        eintrag = neu.get(osm_id) or {"osm_id": osm_id, "gefunden_am": heute}
        eintrag.update({
            "name": name[:80], "lat": round(lat, 7), "lng": round(lng, 7), "adresse": osm_adresse(tags),
            "bezirk": naechster.get("bezirk", ""), "oeffnungszeiten": tags.get("opening_hours", "")[:120],
            "osm_stand": (el.get("timestamp") or "")[:10], "neu_in_osm": el.get("version") == 1,
        })
        if tags.get("opening_date"):
            eintrag["eroeffnet_laut_osm"] = tags["opening_date"][:10]
        neu[osm_id] = eintrag
    grenze = (jetzt() - timedelta(days=NEU_TAGE)).date().isoformat()
    # verschwindet ein Eintrag wieder aus OSM (gelöscht, umbenannt), fliegt er auch hier raus
    zustand["neu_entdeckt"] = sorted((n for n in neu.values() if n["osm_id"] in jetzt_da and n["gefunden_am"] >= grenze),
                                     key=lambda n: n["gefunden_am"], reverse=True)
    zustand["osm_ausgangsstand"] = sorted(ausgang)
    if erster_lauf:
        zustand["osm_ausgangsstand_datum"] = heute
        protokoll.append(f"OpenStreetMap: Ausgangsstand gemerkt ({len(elemente)} Treffer, {len(ausgang)} davon "
                         f"nicht auf der Karte). Gemeldet wird ab jetzt nur, was neu dazukommt.")
    else:
        protokoll.append(f"OpenStreetMap: {len(elemente)} Treffer, {len(zustand['neu_entdeckt'])} neu entdeckte Läden")


# ---------------------------------------------------------------- 2. Döner-Beiträge aus dem Netz

BLUESKY_SUCHEN = ["döner berlin", "döner kreuzberg", "döner neukölln", "döner friedrichshain", "döner wedding",
                  "döner moabit", "döner charlottenburg", "döner schöneberg", "döner prenzlauer berg",
                  "dürüm berlin", "kebab berlin", "dönerladen berlin", "döner preis berlin", "dönerpreis"]
MASTODON = [("berlin.social", "döner"), ("berlin.social", "doener"), ("berlin.social", "kebab"),
            ("berlin.social", "dürüm"), ("mastodon.social", "döner"), ("mastodon.social", "doener")]


def text_aus_html(h):
    h = re.sub(r"<br\s*/?>|</p>", " ", h or "")
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", h))).strip()


def passt_thema(text):
    return bool(DOENER.search(text)) and bool(BERLIN.search(text))


def bluesky(protokoll):
    funde, fehler = [], 0
    for q in BLUESKY_SUCHEN:
        url = "https://api.bsky.app/xrpc/app.bsky.feed.searchposts?" + urllib.parse.urlencode(
            {"q": q, "limit": 50, "sort": "latest"})
        try:
            d = holen(url)
        except Exception as e:
            fehler += 1
            if fehler == 1:
                protokoll.append("Bluesky-Suche: " + str(e)[:120])
            continue
        for p in d.get("posts", []):
            rec = p.get("record") or {}
            text = rec.get("text") or ""
            uri = p.get("uri", "")
            m = re.match(r"at://([^/]+)/app\.bsky\.feed\.post/(\w+)", uri)
            if not m or not passt_thema(text):
                continue
            handle = (p.get("author") or {}).get("handle") or m.group(1)
            funde.append({"id": "bsky:" + m.group(2), "quelle": "bluesky", "text": text,
                          "datum": (rec.get("createdAt") or "")[:10],
                          "link": f"https://bsky.app/profile/{handle}/post/{m.group(2)}"})
        time.sleep(0.5)
    protokoll.append(f"Bluesky-Suche: {len(funde)} passende Beiträge" + (f", {fehler} Suchen fehlgeschlagen" if fehler else ""))
    return funde


def bluesky_strom(protokoll):
    """Der Server des Berlin-Radars liest den kompletten Bluesky-Strom und behält alles mit Berlin-Bezug."""
    try:
        d = holen("https://raw.githubusercontent.com/VSteinert/Berlin-Radar/strom/strom.json")
    except Exception as e:
        protokoll.append("Bluesky-Strom (Berlin-Radar): " + str(e)[:120])
        return []
    funde = []
    for b in d.get("beitraege", []):
        if not DOENER.search(b.get("text", "")) or not b.get("did") or not b.get("rkey"):
            continue
        datum = datetime.fromtimestamp(b.get("t", 0), timezone.utc).date().isoformat()
        funde.append({"id": "bsky:" + b["rkey"], "quelle": "bluesky", "text": b["text"], "datum": datum,
                      "link": f"https://bsky.app/profile/{b.get('name') or b['did']}/post/{b['rkey']}"})
    protokoll.append(f"Bluesky-Strom (Berlin-Radar): {len(funde)} Döner-Beiträge in den letzten Stunden")
    return funde


def mastodon(protokoll):
    funde, fehler = [], []
    for server, tag in MASTODON:
        url = f"https://{server}/api/v1/timelines/tag/{urllib.parse.quote(tag)}?limit=40"
        try:
            for s in holen(url):
                text = text_aus_html(s.get("content"))
                if not passt_thema(text):
                    continue
                funde.append({"id": "masto:" + (s.get("uri") or s.get("url") or s["id"]), "quelle": "mastodon",
                              "text": text, "datum": (s.get("created_at") or "")[:10], "link": s.get("url") or s.get("uri")})
        except Exception as e:
            fehler.append(f"{server} #{tag}: {str(e)[:60]}")
    protokoll.append(f"Mastodon: {len(funde)} passende Beiträge" + (" (" + "; ".join(fehler) + ")" if fehler else ""))
    return funde


def mydealz(protokoll):
    try:
        xml = holen("https://www.mydealz.de/rss/alles", roh=True)
    except Exception as e:
        protokoll.append("mydealz: " + str(e)[:120])
        return []
    funde = []
    for item in re.findall(r"<item>(.*?)</item>", xml, re.S):
        def feld(n):
            m = re.search(rf"<{n}>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{n}>", item, re.S)
            return unescape(m.group(1)).strip() if m else ""
        titel, text = feld("title"), text_aus_html(feld("description"))
        voll = titel + " " + text
        if not passt_thema(voll):
            continue
        try:
            datum = parsedate_to_datetime(feld("pubDate")).date().isoformat()
        except (TypeError, ValueError):
            datum = jetzt().date().isoformat()
        link = feld("link")
        funde.append({"id": "mydealz:" + link, "quelle": "mydealz", "text": voll[:800], "datum": datum, "link": link})
    protokoll.append(f"mydealz: {len(funde)} Döner-Angebote aus Berlin")
    return funde


NACHRICHTEN_SUCHEN = [
    "Döner Berlin Eröffnung",
    "Dönerladen Berlin neu",
    "Döner Berlin Aktion OR Angebot OR Cent OR gratis",
]
NACHRICHTEN_TAGE = 14            # nur Artikel der letzten zwei Wochen


def rss_eintraege(xml):
    """Liest Titel, Beschreibung, Datum und Link aus einem RSS-Feed."""
    for item in re.findall(r"<item>(.*?)</item>", xml, re.S):
        def feld(n):
            m = re.search(rf"<{n}>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{n}>", item, re.S)
            return unescape(m.group(1)).strip() if m else ""
        try:
            datum = parsedate_to_datetime(feld("pubDate")).date().isoformat()
        except (TypeError, ValueError):
            datum = jetzt().date().isoformat()
        yield feld("title"), text_aus_html(feld("description")), datum, feld("link")


def nachrichten(protokoll):
    """Google News (Ersatz: Bing News) nach Döner-Eröffnungen und -Aktionen in Berlin durchsuchen.
    Behalten werden nur Überschrift und Kurztext, wie bei den anderen Quellen höchstens 30 Tage."""
    funde, gesehen, fehler = [], set(), []
    grenze = (jetzt() - timedelta(days=NACHRICHTEN_TAGE)).date().isoformat()
    for suche in NACHRICHTEN_SUCHEN:
        q = urllib.parse.quote(suche)
        for name, url in (("Google News", f"https://news.google.com/rss/search?q={q}+when:{NACHRICHTEN_TAGE}d&hl=de&gl=DE&ceid=DE:de"),
                          ("Bing News", f"https://www.bing.com/news/search?q={q}&format=rss&setlang=de-DE&cc=DE")):
            try:
                xml = holen(url, roh=True)
            except Exception as e:
                fehler.append(f"{name}: {str(e)[:80]}")
                continue
            for titel, text, datum, link in rss_eintraege(xml):
                voll = (titel + " " + (text if text not in titel else "")).strip()
                schluessel = norm(titel)[:120]
                if datum < grenze or schluessel in gesehen or not passt_thema(voll):
                    continue
                gesehen.add(schluessel)
                funde.append({"id": "nachrichten:" + schluessel, "quelle": "nachrichten", "text": voll[:800],
                              "datum": datum, "link": link})
            break   # Google hat geantwortet, Bing nur als Ersatz
    protokoll.append(f"Nachrichten: {len(funde)} Artikel zu Döner in Berlin"
                     + (" (" + "; ".join(fehler) + ")" if fehler else ""))
    return funde


# ---------------------------------------------------------------- 3. Preise herauslesen und Läden zuordnen

def regeln(text):
    """Feste Regeln: Preise mit dem nächstgelegenen Produktwort davor. Gibt (preise, art) zurück."""
    preise = []
    for m in PREIS.finditer(text):
        try:
            wert = float((m.group(1) or m.group(2)).replace(",", "."))
        except (TypeError, ValueError):
            continue
        davor = text[max(0, m.start() - 45):m.start()]
        typ = None
        bester = -1
        for name, muster in PRODUKTE:
            for t in muster.finditer(davor):
                if t.start() > bester:
                    bester, typ = t.start(), name
        if typ is None and len(DOENER.findall(text)) and len(PREIS.findall(text)) == 1:
            typ = "Döner"
        if typ and typ != "Lahmacun":
            preise.append({"typ": typ, "preis_eur": round(wert, 2)})
    if EROEFFNUNG.search(text):
        art = "eroeffnung"
    elif AKTION.search(text) or any(p["preis_eur"] < PREIS_MIN for p in preise):
        art = "aktion"
    else:
        art = "preis" if preise else "erwaehnung"
    if art != "preis":   # Eröffnungs- und Aktionspreise sind nie normale Preise
        preise = []
    preise = [p for p in preise if PREIS_MIN <= p["preis_eur"] <= PREIS_MAX]
    return preise, art


KI_AUFTRAG = """Du liest kurze Beiträge über Dönerläden in Berlin. Antworte NUR mit einer JSON-Liste, ein Objekt je Beitrag, in derselben Reihenfolge:
[{"nr": 1, "laden": "Name des Ladens oder leer", "strasse": "Straße oder Platz oder leer", "art": "preis|aktion|eroeffnung|erwaehnung", "preise": [{"typ": "Döner|Dürüm|Döner-Teller|Dönerbox", "preis_eur": 7.5}], "satz": "eine kurze deutsche Zeile, was der Beitrag sagt"}]
Regeln:
- "preise" nur, wenn der Beitrag einen normalen Preis bei einem bestimmten Laden nennt. Keine Preise raten.
- Eröffnungsangebote, Rabatte, 1-Euro- oder 1-Cent-Aktionen sind art "aktion" bzw. "eroeffnung" und kommen NICHT in "preise".
- Allgemeine Klagen über Dönerpreise ohne Laden: art "erwaehnung", "preise" leer.
- "laden" nur, wenn ein Name genannt wird. Nichts erfinden."""


def ki_fragen(texte, protokoll):
    konto, token = os.environ.get("CF_ACCOUNT_ID", "").strip(), os.environ.get("CF_API_TOKEN", "").strip()
    if not konto or not token:
        return None
    frage = "\n".join(f"{i + 1}. {re.sub(r'\s+', ' ', t)[:600]}" for i, t in enumerate(texte))
    for modell in KI_MODELLE:
        try:
            antwort = holen(f"https://api.cloudflare.com/client/v4/accounts/{konto}/ai/run/{modell}",
                            kopf={"Authorization": "Bearer " + token}, zeit=90,
                            daten={"messages": [{"role": "system", "content": KI_AUFTRAG},
                                                {"role": "user", "content": frage}],
                                   "max_tokens": 1200, "temperature": 0})
            ergebnis = antwort.get("result") or {}
            roh = ergebnis.get("response")
            if roh is None and ergebnis.get("choices"):
                roh = ergebnis["choices"][0]["message"]["content"]
            if isinstance(roh, (list, dict)):
                liste = roh
            else:
                roh = str(roh)
                liste = json.loads(roh[roh.index("["): roh.rindex("]") + 1])
            if isinstance(liste, dict):
                liste = [liste]
            urteile = {int(u.get("nr", i + 1)): u for i, u in enumerate(liste) if isinstance(u, dict)}
            if len(urteile) < len(texte):
                raise ValueError(f"nur {len(urteile)} von {len(texte)} Antworten")
            return [urteile[i + 1] for i in range(len(texte))]
        except Exception as e:
            protokoll.append(f"KI {modell.rsplit('/', 1)[-1]}: {str(e)[:160]}")
    return None


def ki_bereinigen(u):
    art = u.get("art") if u.get("art") in ("preis", "aktion", "eroeffnung", "erwaehnung") else "erwaehnung"
    preise = []
    for p in u.get("preise") or []:
        try:
            wert = float(str(p.get("preis_eur")).replace(",", "."))
        except (TypeError, ValueError, AttributeError):
            continue
        typ = p.get("typ") if p.get("typ") in ("Döner", "Dürüm", "Döner-Teller", "Dönerbox") else "Döner"
        if PREIS_MIN <= wert <= PREIS_MAX and art == "preis":
            preise.append({"typ": typ, "preis_eur": round(wert, 2)})
    return {"art": art, "preise": preise, "laden": str(u.get("laden") or "")[:80],
            "strasse": str(u.get("strasse") or "")[:80], "satz": str(u.get("satz") or "")[:160]}


class Zuordnung:
    """Findet den Laden zu einem Beitrag. Lieber keinen Laden als den falschen."""

    def __init__(self, laeden):
        self.nach_kern = {}
        for l in laeden:
            kern = " ".join(w for w in norm(l["name"]).split() if w not in ALLERWELTSWORT)
            if len(kern.replace(" ", "")) < 5:   # "Can", "Ali", "Star": zu allgemein, um sie in einem Text zu erkennen
                continue
            self.nach_kern.setdefault(kern, []).append(l)

    @staticmethod
    def strasse(l):
        s = norm((l.get("adresse") or "").split(",")[0])
        s = re.sub(r"\s\d+\s?[a-z]?$", "", s)
        return s.replace("strasse", "str").strip()

    def finden(self, text, ki_laden="", ki_strasse=""):
        t = " " + norm(text + " " + ki_laden + " " + ki_strasse).replace("strasse", "str") + " "
        kandidaten = [ls for kern, ls in self.nach_kern.items() if f" {kern} " in t]
        laeden = [l for ls in kandidaten for l in ls]
        if not laeden:
            return None
        if len(laeden) == 1:
            return laeden[0]
        # mehrere Läden gleichen Namens: nur nehmen, wenn genau einer auch mit seiner Straße genannt wird
        mit_strasse = [l for l in laeden if self.strasse(l) and f" {self.strasse(l)}" in t]
        if len(mit_strasse) == 1:
            return mit_strasse[0]
        # sonst: genau einer liegt in dem Bezirk, dessen Ortsteil genannt wird
        bezirke = {b for b, orte in ORTSTEIL_BEZIRK.items() if any(f" {o}" in t for o in orte)}
        im_bezirk = [l for l in laeden if l.get("bezirk") in bezirke]
        return im_bezirk[0] if len(bezirke) == 1 and len(im_bezirk) == 1 else None


def beitraege_auswerten(zustand, laeden, funde, protokoll):
    bekannt = zustand.setdefault("beitraege", {})
    neue = 0
    alt_grenze = (jetzt() - timedelta(days=BEITRAG_TAGE)).date().isoformat()
    for f in funde:
        # zu alte Beiträge gar nicht erst aufnehmen, sonst kämen sie bei jeder Suche wieder (und kosteten KI-Anfragen)
        if f["id"] in bekannt or not f.get("datum") or f["datum"] < alt_grenze:
            continue
        preise, art = regeln(f["text"])
        bekannt[f["id"]] = {"quelle": f["quelle"], "datum": f["datum"], "link": f["link"], "art": art,
                            "preise": preise, "text": f["text"][:600],
                            "erfasst": jetzt().date().isoformat()}   # wann das Radar ihn zuerst gesehen hat
        neue += 1
    # KI: jeder Beitrag wird höchstens einmal gefragt
    offen = [(k, b) for k, b in bekannt.items() if "ki" not in b and b.get("text")][:KI_HOECHSTENS_PRO_LAUF]
    gefragt = 0
    for i in range(0, len(offen), 8):
        teil = offen[i:i + 8]
        urteile = ki_fragen([b["text"] for _, b in teil], protokoll)
        if urteile is None:
            break
        for (k, b), u in zip(teil, urteile):
            b["ki"] = ki_bereinigen(u)
            gefragt += 1
    hat_zugang = bool(os.environ.get("CF_API_TOKEN"))
    protokoll.append(f"Beiträge: {neue} neu, {len(bekannt)} gemerkt; KI: {gefragt} neu gelesen"
                     + ("" if hat_zugang else " (keine Zugangsdaten, es gelten nur die festen Regeln)"))
    # Zuordnen (bei jedem Lauf neu, damit Verbesserungen an den Regeln auch für alte Beiträge gelten)
    z = Zuordnung(laeden)
    grenze = (jetzt() - timedelta(days=BEITRAG_TAGE)).date().isoformat()
    for k in [k for k, b in bekannt.items() if b["datum"] < grenze]:
        del bekannt[k]
    erwaehnungen = []
    text_grenze = (jetzt() - timedelta(days=TEXT_TAGE)).date().isoformat()
    ids = {l["id"] for l in laeden}
    for k, b in sorted(bekannt.items(), key=lambda kb: kb[1]["datum"], reverse=True):
        ki = b.get("ki")
        art, preise = (ki["art"], ki["preise"]) if ki else (b["art"], b["preise"])
        if "text" in b:
            laden = z.finden(b["text"], (ki or {}).get("laden", ""), (ki or {}).get("strasse", ""))
            laden_id = laden["id"] if laden else None
            if b["datum"] < text_grenze:   # Text nur 30 Tage aufheben, danach bleibt nur das Ergebnis
                b["laden_id"] = laden_id
                del b["text"]
        else:
            laden_id = b.get("laden_id") if b.get("laden_id") in ids else None
        e = {"quelle": b["quelle"], "datum": b["datum"], "link": b["link"], "art": art, "preise": preise,
             "laden_id": laden_id, "ki": bool(ki)}
        if b.get("erfasst"):   # fehlt bei allem aus dem allerersten Lauf (Ausgangsstand)
            e["erfasst"] = b["erfasst"]
        if ki and ki.get("satz") and art in ("aktion", "eroeffnung"):
            e["satz"] = ki["satz"]
        erwaehnungen.append(e)
    return erwaehnungen


# ---------------------------------------------------------------- 4. Von Besuchern gemeldete Preise

def meldungen(laeden, protokoll):
    try:
        archiv = json.loads(MELDUNGEN_ARCHIV.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        archiv = []
    adresse = einstellung("MELDE_ADRESSE")
    if adresse:
        try:
            frisch = holen(adresse.rstrip("/") + "/meldungen").get("meldungen", [])
            ids = {m["id"] for m in archiv}
            archiv += [m for m in frisch if m.get("id") not in ids]
            protokoll.append(f"Meldungen: {len(frisch)} beim Worker, {len(archiv)} im Archiv")
        except Exception as e:
            protokoll.append("Meldungen: Worker nicht erreichbar: " + str(e)[:120])
    ladenids = {l["id"] for l in laeden}
    archiv = [m for m in archiv if m.get("laden_id") in ladenids][-5000:]
    if archiv or MELDUNGEN_ARCHIV.exists():
        MELDUNGEN_ARCHIV.write_text(json.dumps(archiv, ensure_ascii=False, indent=0), encoding="utf-8")
    return archiv


def meldungen_zusammenfassen(archiv):
    """Je Laden und Produkt: Mittelwert (Median) der Meldungen der letzten 12 Monate, damit ein Ausreißer nicht zählt."""
    grenze = (jetzt() - timedelta(days=365)).date().isoformat()
    gruppen = {}
    for m in archiv:
        if (m.get("datum") or "") >= grenze:
            gruppen.setdefault((m["laden_id"], m["typ"]), []).append(m)
    return [{"laden_id": l, "typ": t, "preis_eur": round(statistics.median(x["preis_eur"] for x in ms), 2),
             "anzahl": len(ms), "stand": max(x["datum"] for x in ms)} for (l, t), ms in gruppen.items()]


# ---------------------------------------------------------------- Ablauf

def main():
    protokoll = []
    try:
        zustand = json.loads(ZUSTAND.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        zustand = {}
    laeden = [l for l in js_laden(ORDNER / "doener-daten.js", "DOENER_DATEN")["laeden"] if l.get("lat") is not None]

    neueroeffnungen(zustand, laeden, protokoll)
    funde = []
    for quelle in (bluesky, bluesky_strom, mastodon, mydealz, nachrichten):
        try:
            funde += quelle(protokoll)
        except Exception as e:  # eine kaputte Quelle darf den Rest nicht aufhalten
            protokoll.append(f"{quelle.__name__}: Fehler {str(e)[:120]}")
    erwaehnungen = beitraege_auswerten(zustand, laeden, funde, protokoll)
    archiv = meldungen(laeden, protokoll)
    try:
        website_preise = speisekarten(laeden, protokoll)
    except Exception as e:
        protokoll.append(f"speisekarten: Fehler {str(e)[:120]}")
        website_preise = (js_laden(AUSGABE, "NETZ_DATEN").get("speisekarten", []) if AUSGABE.exists() else [])

    ausgabe = {
        "neu_entdeckt": zustand.get("neu_entdeckt", []),
        "osm_ausgangsstand_datum": zustand.get("osm_ausgangsstand_datum", ""),
        "erwaehnungen": [e for e in erwaehnungen if e["laden_id"]],
        "ohne_laden": sum(1 for e in erwaehnungen if not e["laden_id"]),
        "meldungen": meldungen_zusammenfassen(archiv),
        "speisekarten": website_preise,
        "ki_aktiv": bool(os.environ.get("CF_API_TOKEN")),
    }
    # Nur speichern, wenn sich inhaltlich etwas geändert hat (oder einmal am Tag), sonst gäbe es stündlich eine Änderung
    alt = {}
    try:
        alt = js_laden(AUSGABE, "NETZ_DATEN")
    except (OSError, ValueError):
        pass
    alt_stand = alt.pop("stand", "")
    geaendert = alt != ausgabe or not alt_stand or jetzt() - datetime.fromisoformat(alt_stand) > timedelta(hours=24)
    if geaendert:
        ausgabe = {"stand": jetzt().isoformat(timespec="seconds"), **ausgabe}
        AUSGABE.write_text(
            "// NETZ-RADAR: automatisch erzeugt von netz_radar.py (nicht von Hand ändern).\n"
            "// Alles hier ist ungeprüft und steht auf der Karte getrennt von doener-daten.js.\n"
            "window.NETZ_DATEN = " + json.dumps(ausgabe, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    ZUSTAND.parent.mkdir(exist_ok=True)
    ZUSTAND.write_text(json.dumps(zustand, ensure_ascii=False, indent=0), encoding="utf-8")
    protokoll.append(f"netz-daten.js {'neu geschrieben' if geaendert else 'unverändert'}: "
                     f"{len(ausgabe['neu_entdeckt'])} neu entdeckt, {len(ausgabe['erwaehnungen'])} Erwähnungen mit Laden, "
                     f"{ausgabe['ohne_laden']} ohne Laden, {len(ausgabe['meldungen'])} gemeldete Preise, "
                     f"{len(ausgabe['speisekarten'])} Preise von Laden-Websites")
    for z in protokoll:
        log(z)


if __name__ == "__main__":
    sys.exit(main())
