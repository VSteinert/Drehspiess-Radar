// DREHSPIESS-RADAR Worker für Cloudflare: nimmt von Besuchern gemeldete Döner-Preise an.
//
//   POST /melden     {laden_id, typ, preis_eur, website, dauer_ms}  -> speichert eine Meldung
//   GET  /meldungen  -> alle Meldungen (öffentlich, die Karte zeigt sie als "gemeldet, ungeprüft")
//
// Gespeichert werden nur Laden, Produkt, Preis und Datum. Keine IP-Adresse, kein Name, kein Freitext.
// Speicher: ein KV-Namensraum, im Worker eingebunden unter dem Namen MELDUNGEN (siehe ANLEITUNG.md).
// Alles im kostenlosen Rahmen von Cloudflare: höchstens TAGES_GRENZE Meldungen am Tag.

const SEITE = "https://vsteinert.github.io";
const PRODUKTE = ["Döner", "Dürüm", "Döner-Teller", "Dönerbox"];
const PREIS_MIN = 3, PREIS_MAX = 20;
const TAGES_GRENZE = 300;        // KV erlaubt kostenlos 1000 Schreibvorgänge am Tag, jede Meldung braucht zwei
const JE_LADEN_UND_TAG = 5;      // mehr Meldungen für denselben Laden an einem Tag werden abgelehnt
const HOECHSTENS = 5000;         // so viele Meldungen werden insgesamt aufbewahrt (die ältesten fallen raus)

export default {
  async fetch(request, env, ctx) {
    const cors = {
      "Access-Control-Allow-Origin": SEITE,
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Content-Type": "application/json; charset=utf-8",
    };
    const antwort = (daten, status = 200, extra = {}) =>
      new Response(JSON.stringify(daten), { status, headers: { ...cors, ...extra } });
    if (request.method === "OPTIONS") return new Response(null, { headers: cors });
    if (!env.MELDUNGEN) return antwort({ fehler: "Speicher MELDUNGEN ist nicht eingebunden" }, 500);
    const url = new URL(request.url);

    if (request.method === "GET" && url.pathname === "/meldungen") {
      const alle = (await env.MELDUNGEN.get("alle", "json")) || [];
      return antwort({ meldungen: alle }, 200, { "Cache-Control": "public, max-age=60" });
    }

    if (request.method === "POST" && url.pathname === "/melden") {
      // nur von der eigenen Seite
      const herkunft = request.headers.get("Origin") || "";
      if (herkunft !== SEITE) return antwort({ fehler: "Nur über die Karte möglich" }, 403);
      let d;
      try { d = await request.json(); } catch (e) { return antwort({ fehler: "Ungültige Anfrage" }, 400); }
      // Falle für Programme: das unsichtbare Feld "website" bleibt bei Menschen leer, und Menschen brauchen ein paar Sekunden
      if (d.website || !(Number(d.dauer_ms) >= 1500)) return antwort({ ok: true });
      const laden = String(d.laden_id || "");
      const typ = String(d.typ || "");
      const preis = Math.round(Number(d.preis_eur) * 100) / 100;
      if (!/^[a-z0-9-]{2,80}$/.test(laden)) return antwort({ fehler: "Unbekannter Laden" }, 400);
      if (!PRODUKTE.includes(typ)) return antwort({ fehler: "Unbekanntes Produkt" }, 400);
      if (!(preis >= PREIS_MIN && preis <= PREIS_MAX)) return antwort({ fehler: `Preis muss zwischen ${PREIS_MIN} und ${PREIS_MAX} Euro liegen` }, 400);

      const datum = new Date().toISOString().slice(0, 10);
      const zaehlerName = "tag:" + datum;
      const zaehler = (await env.MELDUNGEN.get(zaehlerName, "json")) || { gesamt: 0, laeden: {} };
      if (zaehler.gesamt >= TAGES_GRENZE) return antwort({ fehler: "Für heute sind genug Meldungen eingegangen. Bitte morgen noch mal." }, 429);
      if ((zaehler.laeden[laden] || 0) >= JE_LADEN_UND_TAG) return antwort({ fehler: "Für diesen Laden sind heute schon genug Meldungen da." }, 429);

      const alle = (await env.MELDUNGEN.get("alle", "json")) || [];
      alle.push({ id: crypto.randomUUID().slice(0, 12), laden_id: laden, typ, preis_eur: preis, datum });
      zaehler.gesamt += 1;
      zaehler.laeden[laden] = (zaehler.laeden[laden] || 0) + 1;
      await env.MELDUNGEN.put("alle", JSON.stringify(alle.slice(-HOECHSTENS)));
      await env.MELDUNGEN.put(zaehlerName, JSON.stringify(zaehler), { expirationTtl: 3 * 86400 });
      return antwort({ ok: true });
    }

    return new Response("DREHSPIESS-RADAR Worker läuft.", { headers: { ...cors, "Content-Type": "text/plain; charset=utf-8" } });
  },
};
