"""DREHSPIESS-RADAR: Preise von den eigenen Websites der Läden lesen.

Wird von netz_radar.py aufgerufen (Schritt 5). Etwa 90 Läden haben in doener-daten.js eine eigene
Website (Feld website_url). Für jeden davon schaut das Radar höchstens alle 30 Tage nach:

1. Startseite holen (nur wenn robots.txt es erlaubt) und dort Links zur Speisekarte suchen
   ("Speisekarte", "Menü", "Karte", "Preise" oder eine PDF).
2. Speisekarte als Text lesen. Ist sie ein PDF, wandelt die kostenlose Cloudflare-Umwandlung
   (toMarkdown) sie in Text. Ist sie nur ein Bild, liest ein Bild-Modell der Cloudflare-KI den Text ab.
3. Die KI sucht darin den Preis für einen normalen Döner im Brot (und Dürüm, Teller, Box).

Ergebnis: netz/speisekarten.json (was wann geprüft wurde) und ein Abschnitt "speisekarten" in
netz-daten.js. Auf der Karte erscheint das als "Von der Laden-Website, ungeprüft" mit Datum.
Ist die Website ein Bestellshop (Warenkorb, Lieferkosten), steht dazu "Bestellpreis", weil Preise an
der Theke oft niedriger sind.

Bewusst NICHT: Google Maps, Lieferando, Wolt, Instagram, Facebook und ähnliche Plattformen.
Deren Regeln verbieten automatisches Auslesen. Gelesen werden nur die Websites der Läden selbst.
"""
import json
import os
import re
import time
import urllib.parse
import urllib.request
import urllib.robotparser
import uuid
from base64 import b64encode
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path

ORDNER = Path(__file__).resolve().parent
ARCHIV = ORDNER / "netz" / "speisekarten.json"
NAME = "Drehspiess-Radar"
KOPF = {"User-Agent": f"{NAME}/1.0 (privates Lernprojekt; liest einmal im Monat die Speisekarte; "
                      "+https://vsteinert.github.io/Drehspiess-Radar/)"}

PRUEF_TAGE = 30              # jede Website höchstens einmal in 30 Tagen
FEHLER_TAGE = 7              # Seite kaputt, gesperrt oder weg: in einer Woche nochmal
KURZ_FEHLER_TAGE = 1         # Seite war nur zu langsam oder kurz nicht auffindbar: schon am nächsten Tag nochmal
KURZ_FEHLER = re.compile(r"timed out|timeout|temporary failure|connection reset|remote end closed|HTTP Error 5\d\d", re.I)
LAEDEN_PRO_LAUF = 12         # hält die KI-Anfragen klein (das Gratis-Kontingent teilen sich alle Teile des Radars)
SEITEN_PRO_LADEN = 4         # Startseite + höchstens 3 Speisekarten-Seiten/PDFs
BILDER_PRO_LADEN = 3
TEXT_ZEICHEN = 9000          # so viel Speisekarten-Text bekommt die KI höchstens
PREIS_MIN, PREIS_MAX = 3.0, 20.0
TYPEN = ("Döner", "Dürüm", "Döner-Teller", "Dönerbox")

# Plattformen, deren Regeln automatisches Auslesen verbieten oder die keine eigene Seite des Ladens sind
GESPERRT = re.compile(r"(^|\.)(google|goo|instagram|facebook|fb|tiktok|lieferando|wolt|ubereats|deliveroo|pizza|yelp|"
                      r"tripadvisor|speisekarte|foodora|takeaway|just-eat|wbm|linktr|x|twitter)\.[a-z.]+$")

TEXT_MODELL = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
BILD_MODELLE = ["@cf/mistralai/mistral-small-3.1-24b-instruct", "@cf/google/gemma-3-12b-it"]

DOENER = re.compile(r"d[öo]e?ner|kebab|kebap|d[üu]r[üu]m|yufka", re.I)
PREIS = re.compile(r"\d{1,2}[,.]\d{2}\s*(?:€|eur)?|€\s*\d{1,2}[,.]\d{2}|\d{1,2}\s*€", re.I)
KARTEN_LINK = re.compile(r"speise|men[uü]|karte|preis|essen|food|bestell|angebot|d[öo]e?ner", re.I)
# Bestellshop statt Speisekarte: Preise können dort höher sein als an der Theke
BESTELLSHOP = re.compile(r"warenkorb|mindestbestell|liefergeb|lieferkosten|online bestellen|jetzt bestellen|zur kasse", re.I)
BILD_HINWEIS = re.compile(r"speise|men[uü]|karte|preis|price|tafel|board", re.I)


def jetzt():
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- Holen (höflich: robots.txt, Pausen, kleine Grenzen)

_robots = {}


def erlaubt(url):
    teile = urllib.parse.urlsplit(url)
    basis = f"{teile.scheme}://{teile.netloc}"
    if basis not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            anfrage = urllib.request.Request(basis + "/robots.txt", headers=KOPF)
            with urllib.request.urlopen(anfrage, timeout=15) as a:
                rp.parse(a.read(200_000).decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            rp.parse([] if e.code >= 400 else ["User-agent: *", "Disallow: /"])
        except Exception:
            rp.parse([])   # keine robots.txt erreichbar: wie "alles erlaubt"
        _robots[basis] = rp
    return _robots[basis].can_fetch(NAME, url)


def holen(url, grenze=8_000_000):
    """(Inhalt als Bytes, Inhaltstyp, Adresse nach Weiterleitung) oder Fehler."""
    if not erlaubt(url):
        raise PermissionError("robots.txt verbietet das")
    time.sleep(1.5)
    anfrage = urllib.request.Request(url, headers=dict(KOPF, Accept="text/html,application/pdf,image/*;q=0.8,*/*;q=0.5"))
    with urllib.request.urlopen(anfrage, timeout=30) as a:
        return a.read(grenze), (a.headers.get("Content-Type") or "").split(";")[0].strip().lower(), a.geturl()


def gesperrt(url):
    host = urllib.parse.urlsplit(url).netloc.lower().split(":")[0]
    return not host or bool(GESPERRT.search(host))


def adresse_richten(url):
    url = (url or "").strip()
    if url and not re.match(r"https?://", url, re.I):
        url = "https://" + url
    # Baukasten-Vorlagen verlinken oft direkt auf /contact o. ä.: lieber bei der Startseite anfangen
    t = urllib.parse.urlsplit(url)
    return f"{t.scheme}://{t.netloc}/" if t.netloc else ""


# ---------------------------------------------------------------- Seite zerlegen

def html_text(h):
    h = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d|section)>", "\n", h)
    t = unescape(re.sub(r"<[^>]+>", " ", h))
    t = re.sub(r"[ \t\r\f\v]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


def links(h, basis):
    """Links zur Speisekarte (Seiten und PDFs) und Bilder, die nach Speisekarte aussehen."""
    seiten, bilder = [], []
    host = urllib.parse.urlsplit(basis).netloc.lower().removeprefix("www.")
    for m in re.finditer(r"(?is)<a\b([^>]*)>(.*?)</a>", h):
        href = re.search(r"""href\s*=\s*["']([^"'#]+)""", m.group(1))
        if not href:
            continue
        ziel = urllib.parse.urljoin(basis, unescape(href.group(1).strip()))
        z_host = urllib.parse.urlsplit(ziel).netloc.lower().removeprefix("www.")
        text = html_text(m.group(2)) + " " + ziel
        if not ziel.startswith("http"):
            continue
        ist_pdf = ziel.lower().split("?")[0].endswith(".pdf")
        # PDFs dürfen auf einem Datei-Speicher liegen (z. B. Baukasten-CDN), Seiten nur auf der eigenen Website
        if (z_host == host or ist_pdf) and not gesperrt(ziel) and (ist_pdf or KARTEN_LINK.search(text)):
            seiten.append((0 if ist_pdf or re.search(r"speise|men[uü]", text, re.I) else 1, ziel))
    for m in re.finditer(r"(?is)<img\b([^>]*)>", h):
        attr = m.group(1)
        src = re.search(r"""(?:data-src|src)\s*=\s*["']([^"']+)""", attr)
        if not src or src.group(1).startswith("data:"):
            continue
        ziel = urllib.parse.urljoin(basis, unescape(src.group(1).strip()))
        if BILD_HINWEIS.search(attr + " " + ziel) and not ziel.lower().endswith(".svg"):
            bilder.append(ziel)
    gesehen, sortiert = set(), []
    for _, z in sorted(seiten):
        if z not in gesehen and z.rstrip("/") != basis.rstrip("/"):
            gesehen.add(z)
            sortiert.append(z)
    return sortiert, list(dict.fromkeys(bilder))


# ---------------------------------------------------------------- Cloudflare-KI

def _zugang():
    return os.environ.get("CF_ACCOUNT_ID", "").strip(), os.environ.get("CF_API_TOKEN", "").strip()


def _ki(modell, nachrichten, max_tokens=700):
    konto, token = _zugang()
    body = json.dumps({"messages": nachrichten, "max_tokens": max_tokens, "temperature": 0}).encode()
    anfrage = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{konto}/ai/run/{modell}", data=body,
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(anfrage, timeout=120) as a:
        ergebnis = json.loads(a.read()).get("result") or {}
    roh = ergebnis.get("response")
    if roh is None and ergebnis.get("choices"):
        roh = ergebnis["choices"][0]["message"]["content"]
    return roh if isinstance(roh, (dict, list)) else str(roh or "")


def pdf_als_text(daten, name="karte.pdf"):
    """Kostenlose Cloudflare-Umwandlung PDF -> Text (toMarkdown)."""
    konto, token = _zugang()
    grenze = "----drehspiess" + uuid.uuid4().hex
    body = (f"--{grenze}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/pdf\r\n\r\n").encode() + daten + f"\r\n--{grenze}--\r\n".encode()
    anfrage = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{konto}/ai/tomarkdown", data=body,
                                     headers={"Authorization": "Bearer " + token,
                                              "Content-Type": "multipart/form-data; boundary=" + grenze})
    with urllib.request.urlopen(anfrage, timeout=120) as a:
        ergebnis = json.loads(a.read()).get("result") or []
    return "\n".join(r.get("data") or "" for r in ergebnis if r.get("format") == "markdown")


BILD_AUFTRAG = ("Das Bild ist vielleicht eine Speisekarte eines Dönerladens. Schreib nur die Zeilen ab, in denen "
                "Döner, Dürüm, Yufka, Teller oder Box mit einem Preis stehen, genau so wie sie dastehen (Name und Preis). "
                "Wenn das keine Speisekarte ist oder keine Preise zu sehen sind, antworte nur: KEINE")


def bild_als_text(daten, typ):
    url = f"data:{typ or 'image/jpeg'};base64," + b64encode(daten).decode()
    fehler = ""
    for modell in BILD_MODELLE:
        try:
            antwort = _ki(modell, [{"role": "user", "content": [{"type": "text", "text": BILD_AUFTRAG},
                                                                  {"type": "image_url", "image_url": {"url": url}}]}], 500)
            return "" if "KEINE" in str(antwort)[:20].upper() else str(antwort)
        except Exception as e:
            fehler = f"{modell.rsplit('/', 1)[-1]}: {str(e)[:100]}"
    raise RuntimeError(fehler)


PREIS_AUFTRAG = """Du bekommst Text von der Website eines Dönerladens in Berlin (Speisekarte). Suche die Preise für:
- "Döner": der normale Döner im Brot / Dönertasche (Fleisch, Standardgröße). NICHT: Big/XXL/Mega, Menü mit Getränk, Box, Teller, Dürüm, vegetarisch, Kinder.
- "Dürüm": normaler Dürüm / Yufka-Wrap.
- "Döner-Teller": normaler Dönerteller.
- "Dönerbox": normale Dönerbox.
Gibt es Hähnchen und Kalb/Rind, nimm die Variante, die als normaler Döner gilt (meist Kalb oder ohne Zusatz).
Antworte NUR mit JSON: {"preise": [{"typ": "Döner", "preis_eur": 7.5, "zeile": "die Zeile, wie sie im Text steht"}], "liefer_oder_aktion": false}
Regeln: Nur Preise, die wirklich im Text stehen, nichts raten. Fehlt etwas, lass es weg. Ist der Text keine Speisekarte, gib "preise": [] zurück.
"liefer_oder_aktion": true, wenn die Preise ausdrücklich nur für Lieferung oder ein zeitlich begrenztes Angebot gelten."""


def preise_lesen(text):
    roh = _ki(TEXT_MODELL, [{"role": "system", "content": PREIS_AUFTRAG},
                             {"role": "user", "content": text[:TEXT_ZEICHEN]}])
    if isinstance(roh, str):
        roh = json.loads(roh[roh.index("{"): roh.rindex("}") + 1])
    if roh.get("liefer_oder_aktion"):
        return []
    preise, typen = [], set()
    for p in roh.get("preise") or []:
        try:
            wert = float(str(p.get("preis_eur")).replace(",", "."))
        except (TypeError, ValueError, AttributeError):
            continue
        typ, zeile = p.get("typ"), str(p.get("zeile") or "")[:120]
        # Gegenprobe: der Preis muss im gelesenen Text wirklich vorkommen (gegen erfundene Zahlen)
        steht_da = any(f in text for f in {f"{wert:.2f}".replace(".", ","), f"{wert:.2f}", f"{wert:g}".replace(".", ",") + " €",
                                           f"{wert:g}€", f"{wert:g} €", f"{wert:.1f}".replace(".", ",") + "0"})
        if typ in TYPEN and typ not in typen and PREIS_MIN <= wert <= PREIS_MAX and steht_da:
            typen.add(typ)
            preise.append({"typ": typ, "preis_eur": round(wert, 2), "zeile": zeile})
    return preise


# ---------------------------------------------------------------- Ein Laden

def laden_pruefen(l, protokoll):
    start = adresse_richten(l.get("website_url"))
    if not start or gesperrt(start):
        return {"ergebnis": "uebersprungen", "grund": "keine eigene Website (Plattform)"}
    daten, typ, start = holen(start)
    if "html" not in typ:
        return {"ergebnis": "kein_html"}
    h = daten.decode("utf-8", "replace")
    seiten, bilder = links(h, start)
    texte, quelle_url, gelesen = [], start, [start]
    t = html_text(h)
    if DOENER.search(t) and PREIS.search(t):
        texte.append(t)
    for url in seiten[: SEITEN_PRO_LADEN - 1]:
        try:
            d, typ2, url = holen(url)
        except Exception as e:
            protokoll.append(f"  {l['id']}: {url[:60]} nicht lesbar ({str(e)[:60]})")
            continue
        gelesen.append(url)
        if "pdf" in typ2:
            t2 = pdf_als_text(d)
        elif "html" in typ2:
            h2 = d.decode("utf-8", "replace")
            t2 = html_text(h2)
            bilder += links(h2, url)[1]
        elif typ2.startswith("image/"):
            bilder.insert(0, url)
            continue
        else:
            continue
        if DOENER.search(t2) and PREIS.search(t2):
            texte.insert(0, t2)
            quelle_url = url
    art = "text"
    if not texte:
        # keine Preise als Text: Speisekarten-Bilder ansehen
        art = "bild"
        for url in list(dict.fromkeys(bilder))[:BILDER_PRO_LADEN]:
            try:
                d, typ2, url = holen(url, grenze=6_000_000)
                if not typ2.startswith("image/") or len(d) < 15_000:   # Symbole und Logos überspringen
                    continue
                t2 = bild_als_text(d, typ2)
            except Exception as e:
                protokoll.append(f"  {l['id']}: Bild nicht lesbar ({str(e)[:80]})")
                continue
            if t2 and PREIS.search(t2):
                texte.append(t2)
                quelle_url = url
                break
    if not texte:
        return {"ergebnis": "keine_preise", "gelesen": gelesen[:4]}
    preise = preise_lesen("\n\n".join(texte))   # bei Bildern läuft die Gegenprobe gegen die Abschrift
    return {"ergebnis": "preise" if preise else "keine_preise", "preise": preise, "url": quelle_url, "art": art,
            "bestellshop": bool(BESTELLSHOP.search(h + " ".join(texte))), "gelesen": gelesen[:4]}


# ---------------------------------------------------------------- Ablauf

def speisekarten(laeden, protokoll):
    """Prüft ein paar fällige Websites und gibt die Preise aller Läden zurück (für netz-daten.js)."""
    try:
        archiv = json.loads(ARCHIV.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        archiv = {}
    heute = jetzt().date()
    mit_website = [l for l in laeden if (l.get("website_url") or "").strip()]
    if all(_zugang()):
        def faellig(l):
            a = archiv.get(l["id"])
            if not a or a.get("website") != l.get("website_url"):
                return True
            if a.get("ergebnis") == "fehler":
                tage = KURZ_FEHLER_TAGE if KURZ_FEHLER.search(a.get("grund", "")) else FEHLER_TAGE
            else:
                tage = PRUEF_TAGE
            return (heute - datetime.fromisoformat(a["geprueft_am"]).date()).days >= tage
        offen = sorted([l for l in mit_website if faellig(l)], key=lambda l: (archiv.get(l["id"], {}).get("geprueft_am", ""), l["id"]))
        for l in offen[:LAEDEN_PRO_LAUF]:
            try:
                e = laden_pruefen(l, protokoll)
            except Exception as ex:
                e = {"ergebnis": "fehler", "grund": str(ex)[:120]}
            e.update(geprueft_am=heute.isoformat(), website=l.get("website_url"))
            alt = archiv.get(l["id"], {})
            # Preise bleiben mit ihrem Datum stehen, wenn die Seite diesmal nur nicht erreichbar war
            if e["ergebnis"] == "fehler" and alt.get("preise"):
                e.update(preise=alt["preise"], url=alt.get("url"), stand=alt.get("stand"), bestellshop=alt.get("bestellshop", False),
                         gefunden_am=alt.get("gefunden_am") or alt.get("stand"))
            elif e.get("preise"):
                e["stand"] = heute.isoformat()
                # "neu gefunden" nur, wenn es vorher keine oder andere Preise gab (sonst wäre jeder Monats-Check wieder "neu")
                gleich = sorted((p["typ"], p["preis_eur"]) for p in e["preise"]) == sorted((p["typ"], p["preis_eur"]) for p in alt.get("preise", []))
                e["gefunden_am"] = (alt.get("gefunden_am") or alt.get("stand")) if gleich and alt.get("stand") else heute.isoformat()
            archiv[l["id"]] = e
            protokoll.append(f"Speisekarte {l['id']}: {e['ergebnis']}"
                             + (" " + ", ".join(f"{p['typ']} {p['preis_eur']:.2f} €" for p in e.get("preise", [])) if e.get("preise") else "")
                             + (f" ({e['grund']})" if e.get("grund") else ""))
        protokoll.append(f"Speisekarten: {len(mit_website)} Läden mit Website, {len(offen)} fällig, "
                         f"{min(len(offen), LAEDEN_PRO_LAUF)} geprüft")
    ids = {l["id"] for l in mit_website}
    archiv = {k: v for k, v in archiv.items() if k in ids}
    ARCHIV.parent.mkdir(exist_ok=True)
    ARCHIV.write_text(json.dumps(archiv, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    return [{"laden_id": k, "typ": p["typ"], "preis_eur": p["preis_eur"], "stand": v["stand"],
             "erfasst": v.get("gefunden_am") or v["stand"], "link": v.get("url", ""),
             **({"bestellshop": True} if v.get("bestellshop") else {})}
            for k, v in sorted(archiv.items()) if v.get("stand") for p in v.get("preise", [])]
