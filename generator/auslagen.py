#!/usr/bin/env python3
"""Auslagen: offene Posten aus den Kalendern anlegen und an fehlende Quittungen erinnern.

Wer Startgebühren oder Schiedsrichter-Spesen vorstreckt, bekommt sie nur gegen Quittung zurück.
Dieses Skript läuft einmal am Tag (GitHub Actions) und sorgt dafür, dass keine vergessen wird:

1. Soll-Liste: Jedes Turnier und jedes Heimspiel aus den Kalendern wird zu einem Posten mit Status
   „Offen“ in der Airtable-Tabelle „Auslagen“. Das Feld „Schlüssel“ verhindert Doppelte.
2. Hängt an einem offenen Posten ein Beleg, wird der Status „Beleg da“.
3. Push-Mitteilungen über ntfy: „Quittung fehlt“ täglich, solange ein vergangener Posten offen ist,
   „… Beleg abholen“ am Tag selbst, eine Stunde vor Beginn (am Vorabend zeitversetzt bei ntfy hinterlegt), montags die Übersicht der Belege, die abgegeben werden können
   (erst nach dem Termin).

Gelöscht wird nie etwas. Einstellungen stehen in config/verein.toml unter [auslagen], Zugänge in
Secrets: AIRTABLE_TOKEN (mit Schreibrecht), AIRTABLE_BASE, AUSLAGEN_QUELLEN, NTFY_TOPIC.

AUSLAGEN_QUELLEN ist eine JSON-Liste, z. B.
  [{"mannschaft": "U9", "art": "spielerplus", "url": "https://…/events/ics?…"},
   {"mannschaft": "U17", "art": "kalender", "url": "https://…/2010-1.ics"}]
art „spielerplus“: jedes Turnier = Startgebühr. art „kalender“ (ein Feed dieses Generators):
Kategorie „Turnier“ = Startgebühr, Heimspiele = Schiri-Spesen.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time as uhr
import tomllib
import urllib.error
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode
from zoneinfo import ZoneInfo

WURZEL = Path(__file__).resolve().parent.parent
FELDER = ["Posten", "Datum", "Mannschaft", "Art", "Betrag", "Beleg", "Status", "Beleg-Form", "Schlüssel"]


# --------------------------------------------------------------------------
# Kalender lesen
# --------------------------------------------------------------------------
def lies_ical(text: str) -> list[dict]:
    glatt = re.sub(r"\n[ \t]", "", text.replace("\r\n", "\n"))
    termine = []
    for block in glatt.split("BEGIN:VEVENT")[1:]:
        e = {}
        for zeile in block.split("END:VEVENT")[0].split("\n"):
            m = re.match(r"^([A-Z-]+)(;[^:]*)?:(.*)$", zeile)
            if m and m[1] not in e:
                e[m[1]] = m[3].strip()
        termine.append(e)
    return termine


def klar(s: str | None) -> str:
    return re.sub(r"\\([,;\\])", r"\1", re.sub(r"\\n", " ", s or "", flags=re.I)).strip()


def tag(wert: str | None, tz: ZoneInfo) -> str | None:
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})(Z)?)?", wert or "")
    if not m:
        return None
    if m[7]:
        return datetime(*map(int, m.groups()[:6]), tzinfo=timezone.utc).astimezone(tz).date().isoformat()
    return f"{m[1]}-{m[2]}-{m[3]}"


def beginn(wert: str | None, tz: ZoneInfo) -> datetime | None:
    """Startzeit eines Termins; None bei ganztägigen Terminen."""
    m = re.match(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z)?", wert or "")
    if not m:
        return None
    return datetime(*map(int, m.groups()[:6]), tzinfo=timezone.utc if m[7] else tz).astimezone(tz)


def heimspiel(titel: str, muster: str) -> bool:
    """Der eigene Verein steht vorn: „Heim – Gast“ (so schreibt der Generator BFV-Spiele)."""
    m = re.search(muster, titel, flags=re.I)
    if not m:
        return False
    strich = titel.find(" – ")
    return m.start() < strich if strich >= 0 else m.start() < len(titel) / 3


def soll_aus(quelle: dict, text: str, cfg: dict, tz: ZoneInfo) -> list[dict]:
    team, art = quelle["mannschaft"], quelle["art"]
    ohne = cfg.get("ohne_gebuehr", "")
    out = []
    for e in lies_ical(text):
        uid, d, titel = e.get("UID", ""), tag(e.get("DTSTART"), tz), klar(e.get("SUMMARY"))
        if (not uid or not d or not titel or d < cfg["start"] or "RECURRENCE-ID" in e
                or e.get("STATUS", "").upper() == "CANCELLED"):
            continue
        ort = re.sub(r", Deutschland$", "", klar(e.get("LOCATION")))
        posten = dict(datum=d, team=team, ort=ort, beginn=beginn(e.get("DTSTART"), tz))
        if art == "spielerplus":
            if uid.startswith("tournament.") and not (ohne and re.search(ohne, titel, flags=re.I)):
                out.append(dict(posten, key="sp:" + uid, posten=titel, art="Startgebühr"))
        else:
            kats = [k.strip() for k in klar(e.get("CATEGORIES")).split(",")]
            if "Turnier" in kats:
                if not (ohne and re.search(ohne, titel, flags=re.I)):
                    out.append(dict(posten, key="tsv:" + uid, posten=titel, art="Startgebühr"))
            elif ((uid.startswith("bfv-") or "Spiel" in kats) and team in cfg.get("schiri_mannschaften", [])
                  and heimspiel(titel, cfg["heim_muster"])):
                out.append(dict(posten, key="tsv:" + uid, posten="Schiri: " + titel, art="Schiri-Spesen"))
    return out


# --------------------------------------------------------------------------
# Abgleich und Meldungen (ohne Netz, damit es sich testen lässt)
# --------------------------------------------------------------------------
def abgleich(soll: list[dict], zeilen: list[dict]) -> tuple[list[dict], list[dict]]:
    """zeilen: [{id, posten, datum, team, art, betrag, beleg, status, form, key}] – wird fortgeschrieben.
    Liefert (neu anzulegende Posten, Änderungen als {id, fields})."""
    nach_key = {z["key"]: z for z in zeilen if z["key"]}
    belegt = {(z["team"], z["datum"], z["art"]) for z in zeilen}
    neu, aendern = [], []
    for s in soll:
        da = nach_key.get(s["key"])
        if da:
            # Termin verschoben oder umbenannt: nur solange noch nichts erfasst ist
            if da["status"] == "Offen" and (da["datum"] != s["datum"] or da["posten"] != s["posten"]):
                aendern.append({"id": da["id"], "fields": {"Posten": s["posten"], "Datum": s["datum"], "Ort": s["ort"]}})
                da["datum"], da["posten"] = s["datum"], s["posten"]
            continue
        doppelt = (s["team"], s["datum"], s["art"])
        if doppelt in belegt:      # steht schon aus einer anderen Quelle oder von Hand drin
            continue
        belegt.add(doppelt)
        neu.append(s)
    for z in zeilen:
        if not z["status"]:        # über das Formular nachgetragen: noch ohne Status
            z["status"] = "Offen"
            if not z["beleg"]:
                aendern.append({"id": z["id"], "fields": {"Status": "Offen"}})
        if z["status"] == "Offen" and z["beleg"]:
            aendern.append({"id": z["id"], "fields": {"Status": "Beleg da"}})
            z["status"] = "Beleg da"
    return neu, aendern


def kurz(iso: str) -> str:
    return f"{int(iso[8:10])}.{int(iso[5:7])}."


def meldungen(zeilen: list[dict], heute: date, fehler: list[str], link, zeiten: dict | None = None,
              tz: ZoneInfo | None = None, ohne: list[str] | tuple = ()) -> list[dict]:
    """zeiten: Schlüssel → Startzeit aus dem Kalender, für die Erinnerung eine Stunde vor Beginn.
    ohne: Arten ohne Erinnerung (z. B. Fahrtkosten, die ein anderes Werkzeug samt Nachweis pflegt)."""
    zeilen = [z for z in zeilen if z["art"] not in ohne]
    h, morgen = heute.isoformat(), (heute + timedelta(days=1)).isoformat()
    offen = sorted((z for z in zeilen if z["status"] == "Offen" and z["datum"]), key=lambda z: z["datum"])
    fehlt = [z for z in offen if z["datum"] <= h]
    out = []
    for z in fehlt[:6]:
        tage = (heute - date.fromisoformat(z["datum"])).days
        seit = "heute" if tage == 0 else "gestern" if tage == 1 else f"seit {tage} Tagen"
        out.append(dict(title=f"Quittung fehlt: {z['posten']}", priority=4, tags=["receipt"], click=link(z["id"]),
                        message=f"{z['team']} · {z['art']} · {kurz(z['datum'])} ({seit})\n"
                                "Antippen, fotografieren, Betrag eintragen. Nichts bezahlt? Status „Keine Auslage“."))
    if len(fehlt) > 6:
        out.append(dict(title=f"… und {len(fehlt) - 6} weitere Quittungen fehlen", priority=4, tags=["receipt"],
                        click=link(None), message="\n".join(f"{kurz(z['datum'])} {z['posten']}" for z in fehlt[6:])))
    for z in offen:
        if z["datum"] == morgen:
            # Erinnerung am Tag selbst: am Vorabend bei ntfy hinterlegt, zugestellt eine Stunde vor Beginn (sonst 9 Uhr)
            start = (zeiten or {}).get(z["key"])
            wann = start - timedelta(hours=1) if start else datetime.combine(date.fromisoformat(morgen), time(9), tz or ZoneInfo("Europe/Berlin"))
            out.append(dict(title=f"{z['posten']}: Beleg abholen", priority=4, tags=["receipt"], click=link(z["id"]),
                            delay=str(int(wann.timestamp())),
                            message=f"{z['team']} · {z['art']}" + (f" · Beginn {start:%H:%M} Uhr" if start else "")
                                    + "\nQuittung geben lassen, fotografieren, hier anhängen."))
    if heute.weekday() == 0:
        # Abgeben darf man einen Beleg erst, wenn das Turnier oder Spiel stattgefunden hat
        da = [z for z in zeilen if z["status"] == "Beleg da"]
        reif = [z for z in da if z["datum"] and z["datum"] < h]
        if reif:
            summe = f"{sum(z['betrag'] or 0 for z in reif):.2f}".replace(".", ",")
            ohne = sum(1 for z in reif if z["betrag"] is None)
            drucken = sum(1 for z in reif if z["form"] == "Nur digital – noch drucken")
            warten = len(da) - len(reif)
            zeilen_text = [f"{ohne}× fehlt noch der Betrag." if ohne else "", f"{drucken}× noch ausdrucken." if drucken else "",
                           "Nach der Übergabe den Status auf „Erstattet“ setzen.",
                           f"{warten} weitere{'r' if warten == 1 else ''} Beleg{'' if warten == 1 else 'e'} "
                           f"warte{'t' if warten == 1 else 'n'} noch auf den Termin." if warten else ""]
            out.append(dict(title=f"{len(reif)} Beleg{'' if len(reif) == 1 else 'e'} abzugeben ({summe} €)", priority=4,
                            tags=["file_folder"], click=link(None), message="\n".join(t for t in zeilen_text if t)))
    if fehler:
        out.append(dict(title="Auslagen: Es hakt", priority=3, tags=["warning"], message="\n".join(fehler)))
    return out


# --------------------------------------------------------------------------
# Netz: Kalender, Airtable, ntfy
# --------------------------------------------------------------------------
def hole(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "vereinskalender-auslagen"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8")
    if "BEGIN:VCALENDAR" not in text[:300]:
        raise ValueError("kein Kalender")
    return text


class AirtableFehler(Exception):
    pass


def airtable(token: str, methode: str, url: str, daten: dict | None = None) -> dict:
    req = urllib.request.Request(url, method=methode, data=json.dumps(daten).encode() if daten else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    for versuch in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if versuch == 2 or (e.code < 500 and e.code != 429):
                raise AirtableFehler(f"Airtable antwortet mit {e.code} ({methode})"
                                     + (" – der Token braucht Schreibrecht (data.records:write)" if e.code == 403 and methode != "GET" else "")) from None
        except Exception:
            if versuch == 2:
                raise
        uhr.sleep(10 * (versuch + 1))


def lade_zeilen(token: str, basis: str) -> list[dict]:
    zeilen, offset = [], None
    while True:
        q = [("pageSize", "100")] + [("fields[]", f) for f in FELDER] + ([("offset", offset)] if offset else [])
        antwort = airtable(token, "GET", f"{basis}?{urlencode(q)}")
        for r in antwort["records"]:
            f = r["fields"]
            zeilen.append(dict(id=r["id"], posten=f.get("Posten", ""), datum=f.get("Datum", ""), team=f.get("Mannschaft", ""),
                               art=f.get("Art", ""), betrag=f.get("Betrag"), beleg=len(f.get("Beleg", [])),
                               status=f.get("Status", ""), form=f.get("Beleg-Form", ""), key=f.get("Schlüssel", "")))
        offset = antwort.get("offset")
        if not offset:
            return zeilen


def main() -> None:
    cfg = tomllib.loads((WURZEL / "config" / "verein.toml").read_text(encoding="utf-8")).get("auslagen")
    if not cfg:
        raise SystemExit("FEHLER: Abschnitt [auslagen] fehlt in config/verein.toml")
    env = os.environ
    fehlend = [n for n in ("AIRTABLE_TOKEN", "AIRTABLE_BASE", "AUSLAGEN_QUELLEN", "NTFY_TOPIC") if not env.get(n)]
    if fehlend:
        raise SystemExit("FEHLER: Secrets fehlen: " + ", ".join(fehlend))
    tz = ZoneInfo(cfg.get("zeitzone", "Europe/Berlin"))
    heute = datetime.now(tz).date()
    tabelle = cfg.get("tabelle", "Auslagen")     # Name oder besser die ID (tbl…), dann öffnen die Links den Posten
    basis = f"https://api.airtable.com/v0/{env['AIRTABLE_BASE']}/{quote(tabelle)}"

    soll, fehler = [], []
    for q in json.loads(env["AUSLAGEN_QUELLEN"]):
        try:
            soll += soll_aus(q, hole(q["url"]), cfg, tz)
        except Exception as e:          # ein Kalender fällt aus: die anderen trotzdem verarbeiten
            fehler.append(f"{q['mannschaft']} ({q['art']}): {type(e).__name__}")   # ohne Link – der ist geheim

    def sende(liste: list[dict]) -> None:
        for m in liste:
            req = urllib.request.Request("https://ntfy.sh/", data=json.dumps({"topic": env["NTFY_TOPIC"], **m}).encode(),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=30).read()

    try:
        zeilen = lade_zeilen(env["AIRTABLE_TOKEN"], basis)
    except AirtableFehler as e:     # ohne Tabelle keine Erinnerungen: wenigstens Bescheid geben
        sende([dict(title="Auslagen: Tabelle nicht lesbar", priority=4, tags=["warning"], message=str(e))])
        raise SystemExit(f"FEHLER: {e}")
    neu, aendern = abgleich(soll, zeilen)
    # Schreiben darf scheitern, ohne dass die Erinnerungen ausfallen: neue Posten gelten für diesen Lauf trotzdem
    try:
        for i in range(0, len(neu), 10):
            teil = neu[i:i + 10]
            for s in teil:
                zeilen.append(dict(id=None, posten=s["posten"], datum=s["datum"], team=s["team"], art=s["art"], betrag=None,
                                   beleg=0, status="Offen", form="", key=s["key"]))
            antwort = airtable(env["AIRTABLE_TOKEN"], "POST", basis, {"typecast": True, "records": [{"fields": {
                "Posten": s["posten"], "Datum": s["datum"], "Mannschaft": s["team"], "Art": s["art"], "Status": "Offen",
                "Ort": s["ort"], "Schlüssel": s["key"]}} for s in teil]})
            for z, r in zip(zeilen[-len(teil):], antwort["records"]):
                z["id"] = r["id"]
        for i in range(0, len(aendern), 10):
            airtable(env["AIRTABLE_TOKEN"], "PATCH", basis, {"records": aendern[i:i + 10]})
    except AirtableFehler as e:
        fehler.append(f"Posten nicht gespeichert: {e}")

    def link(rec_id):
        return f"https://airtable.com/{env['AIRTABLE_BASE']}/{quote(tabelle)}" + (f"/{rec_id}" if rec_id else "")

    liste = meldungen(zeilen, heute, fehler, link, {s["key"]: s["beginn"] for s in soll if s["beginn"]}, tz,
                      cfg.get("ohne_erinnerung", []))
    sende(liste)
    print(f"auslagen    {len(neu)} neu, {len(aendern)} geändert, {len(liste)} Mitteilungen, {len(fehler)} Fehler")
    for f in fehler:
        print(f"FEHLER: {f}")
    if fehler:
        sys.exit(1)     # Lauf als fehlgeschlagen markieren – die Mitteilung ist schon raus


if __name__ == "__main__":
    main()
