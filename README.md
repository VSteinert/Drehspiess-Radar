# Drehspiess-Radar
Die Dönerpreiskarte für Berlin

Online: https://vsteinert.github.io/Drehspiess-Radar/

- `index.html` – Startseite
- `radar.html` – die Karte (Läden: Schnappschuss vom 27.11.2026, dazu die Funde des Netz-Radars)
- `karte.html` – alte Adresse der Karte, leitet zur Startseite weiter (QR-Code im Lebenslauf, nicht löschen)
- `whitepaper.html` – Idee, Vorgehen und Grenzen
- `kontakt.html` – Kontakt & Datenschutz
- `netz_radar.py` + `.github/workflows/netz-radar.yml` – Netz-Radar, läuft jede Stunde bei GitHub: neue Läden aus OpenStreetMap, Döner-Beiträge aus Berlin (Bluesky, Mastodon, mydealz), Preise daraus. Schreibt nur `netz-daten.js` und `netz/`, nie `doener-daten.js`.
- `cloudflare/` – Worker für „Preis melden“ und Anleitung (auch für die kostenlose KI)
