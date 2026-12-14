# Drehspieß-Radar: zwei Einrichtungsschritte bei Cloudflare

Beides ist kostenlos. Cloudflare fragt dafür weder nach einer Kreditkarte noch nach einem Bezahlplan.
**Falls doch irgendwo eine Kreditkarte oder ein Bezahlplan verlangt wird: abbrechen und Claude fragen.**

Die beiden Teile sind unabhängig. Man kann auch nur einen davon machen.

---

## Teil A: Kostenlose KI, die Preise aus den Beiträgen liest (ca. 5 Minuten)

Ohne diesen Teil liest das Netz-Radar Preise nur mit festen Regeln. Mit der KI erkennt es auch,
welcher Laden gemeint ist, und kann Eröffnungsaktionen in einem Satz zusammenfassen.

### 1. Schlüssel bei Cloudflare holen
1. Auf dash.cloudflare.com anmelden (dasselbe Konto wie beim Berlin-Radar).
2. Oben rechts auf das Personen-Symbol → **Profile** (oder „My Profile“) → links **API Tokens**.
3. **Create Token** → bei der Vorlage **Workers AI** auf **Use template** klicken.
4. Ganz unten **Continue to summary** → **Create Token**.
5. Den angezeigten Schlüssel kopieren. Er wird nur dieses eine Mal angezeigt.
6. Die **Account ID** findest du auf der Startseite des Kontos (Workers & Pages → rechts „Account ID“).

Tipp: Hast du die beiden Werte vom Berlin-Radar noch irgendwo notiert, kannst du genau dieselben nehmen.

### 2. Bei GitHub eintragen
1. github.com/VSteinert/Drehspiess-Radar öffnen → oben **Settings**.
2. Links **Secrets and variables** → **Actions** → **New repository secret**.
3. Name `CF_ACCOUNT_ID`, Wert: die Account ID → **Add secret**.
4. Noch einmal **New repository secret**: Name `CF_API_TOKEN`, Wert: der Schlüssel → **Add secret**.

Fertig. Beim nächsten stündlichen Lauf liest die KI mit. Claude kann im Protokoll prüfen, ob es klappt
(Zeile „KI: … neu gelesen“).

---

## Teil B: Knopf „€ melden“ auf der Karte (ca. 10 Minuten)

Damit können Besucher anonym den Preis eines Ladens melden. Gespeichert werden nur Laden, Produkt,
Preis und Datum, keine IP-Adresse und kein Name.

### 1. Speicher anlegen
1. Auf dash.cloudflare.com links **Storage & Databases** → **Workers KV** (heißt manchmal nur „KV“).
2. **Create** (oder „Create namespace“) → Name `drehspiess-meldungen` → **Add/Create**.

### 2. Worker anlegen
1. Links **Workers & Pages** → **Create** → **Create Worker** (bzw. „Start with Hello World“).
2. Name: `drehspiess-melden` → **Deploy**.
3. **Edit code** → alles im Editor löschen → den kompletten Inhalt von `cloudflare/worker.js`
   aus dem Drehspiess-Radar einfügen → **Deploy**.

### 3. Speicher mit dem Worker verbinden
1. Im Worker `drehspiess-melden` → **Settings** → **Bindings** → **Add** (oder „Add binding“).
2. **KV namespace** wählen.
3. Variable name: `MELDUNGEN` (genau so, groß geschrieben). KV namespace: `drehspiess-meldungen`.
4. **Add Binding** / **Deploy**.

### 4. Adresse an Claude schicken
Oben im Worker steht seine Adresse, etwa `https://drehspiess-melden.DEINNAME.workers.dev`.
Wenn du sie im Browser öffnest, steht dort „DREHSPIESS-RADAR Worker läuft.“
Diese Adresse an Claude schicken. Claude trägt sie in `einstellungen.js` ein und passt
Datenschutz-Seite und Whitepaper an. Erst dann erscheint der Knopf auf der Karte.

---

### Was kostenlos drin ist
- Workers AI: ein Tageskontingent, das für das Netz-Radar mehr als reicht (es fragt höchstens 40 Beiträge pro Stunde, meist viel weniger).
- Worker: 100.000 Aufrufe am Tag.
- KV: 1.000 Schreibvorgänge am Tag. Der Worker nimmt deshalb höchstens 300 Meldungen am Tag an und höchstens 5 je Laden.
