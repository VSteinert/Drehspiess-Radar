// KARTEN-SCHLÜSSEL (freiwillig)
// Leer lassen = die App nimmt eine freie Straßenkarte. Das reicht völlig.
// Wer den alten Karten-Look (CARTO Voyager) zurück will, holt sich dort einen Schlüssel
//   https://carto.com/basemaps/apikey/
// und fügt ihn zwischen die beiden Anführungszeichen ein.
window.KARTEN_SCHLUESSEL = '';

// PREIS MELDEN (freiwillig)
// Wichtig: Wer diese Datei ändert, muss in radar.html die Zahl hinter "einstellungen.js?v=" ändern,
// sonst zeigen Browser noch bis zu einem Tag die alte Fassung.
// Leer lassen = auf der Karte gibt es keinen Knopf "€ melden".
// Sobald der Cloudflare-Worker läuft (siehe cloudflare/ANLEITUNG.md), steht hier seine Adresse,
// z. B. 'https://drehspiess-melden.NAME.workers.dev'.
window.MELDE_ADRESSE = 'https://drehspiess-melden.vincinator412.workers.dev';
