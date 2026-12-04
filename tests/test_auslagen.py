"""Auslagen: Soll-Liste aus Kalendern, Abgleich mit der Tabelle und Erinnerungen. Alle Termine sind erfunden."""
import unittest
from datetime import date

import hilfen  # noqa: F401  (setzt den Suchpfad auf generator/)
import auslagen

TZ = hilfen.TZ
CFG = dict(start="2026-12-01", schiri_mannschaften=["U17"], heim_muster="gro(ß|ss)hadern", ohne_gebuehr="festival")


def ical(*termine):
    zeilen = ["BEGIN:VCALENDAR"]
    for t in termine:
        zeilen += ["BEGIN:VEVENT", *t, "END:VEVENT"]
    return "\r\n".join(zeilen + ["END:VCALENDAR"])


SPIELERPLUS = ical(
    ["UID:tournament.1", "SUMMARY:Altes Turnier", "DTSTART;TZID=Europe/Berlin:20260920T100000"],
    ["UID:tournament.2", "SUMMARY:Hallenturnier Musterdorf", "DTSTART;TZID=Europe/Berlin:20261213T133000",
     "LOCATION:Weg 1\\, 80000 Musterdorf\\, Deutschland",
     "X-APPLE-STRUCTURED-LOCATION;VALUE=URI;X-ADDRESS=Weg 1\\, 80", " 000 Musterdorf;X-TITLE=:geo:48.1,11.5"],
    ["UID:tournament.3", "SUMMARY:Kinderfestival Beispielstadt", "DTSTART;TZID=Europe/Berlin:20261220T100000"],
    ["UID:tournament.4", "SUMMARY:Abgesagter Cup", "DTSTART;TZID=Europe/Berlin:20261227T100000", "STATUS:CANCELLED"],
    ["UID:training.5", "SUMMARY:Training", "DTSTART;TZID=Europe/Berlin:20261207T164500"],
    ["UID:game.6", "SUMMARY:Spiel", "DTSTART;TZID=Europe/Berlin:20261212T100000"],
)
KALENDER = ical(
    ["UID:bfv-a@x", "SUMMARY:TSV Großhadern – FC Beispiel", "DTSTART;TZID=Europe/Berlin:20270313T110000", "CATEGORIES:Fußball,Spiel"],
    ["UID:bfv-b@x", "SUMMARY:SV Muster – TSV Großhadern", "DTSTART;TZID=Europe/Berlin:20270320T110000", "CATEGORIES:Fußball,Spiel"],
    ["UID:bfv-c@x", "SUMMARY:TSV Großhadern-SV Muster-Dorf", "DTSTART:20270327T230000Z", "CATEGORIES:Fußball,Spiel"],
    ["UID:rec1@x", "SUMMARY:Hallenturnier U17", "DTSTART;VALUE=DATE:20270109", "CATEGORIES:Fußball,Turnier"],
    ["UID:rec2@x", "SUMMARY:Training U17", "DTSTART;TZID=Europe/Berlin:20261207T180000", "RRULE:FREQ=WEEKLY", "CATEGORIES:Fußball,Training"],
)


def zeile(id, posten="Posten", datum="2026-12-13", status="Offen", beleg=0, betrag=None, key="", form="",
          team="U9", art="Startgebühr"):
    return dict(id=id, posten=posten, datum=datum, team=team, art=art, betrag=betrag, beleg=beleg, status=status,
                form=form, key=key)


class SollListe(unittest.TestCase):
    def test_spielerplus_nur_turniere_ab_start_ohne_festivals_und_absagen(self):
        soll = auslagen.soll_aus({"mannschaft": "U9", "art": "spielerplus"}, SPIELERPLUS, CFG, TZ)
        self.assertEqual([(s["key"], s["datum"], s["art"], s["ort"]) for s in soll],
                         [("sp:tournament.2", "2026-12-13", "Startgebühr", "Weg 1, 80000 Musterdorf")])
        self.assertEqual(f"{soll[0]['beginn']:%d.%m. %H:%M}", "13.12. 13:30")

    def test_kalender_heimspiele_und_turniere(self):
        soll = auslagen.soll_aus({"mannschaft": "U17", "art": "kalender"}, KALENDER, CFG, TZ)
        self.assertEqual([(s["key"], s["datum"], s["art"]) for s in soll], [
            ("tsv:bfv-a@x", "2027-03-13", "Schiri-Spesen"),
            ("tsv:bfv-c@x", "2027-03-28", "Schiri-Spesen"),      # 23 Uhr UTC ist in Berlin schon der nächste Tag
            ("tsv:rec1@x", "2027-01-09", "Startgebühr")])

    def test_ohne_schiri_mannschaft_keine_spesen(self):
        soll = auslagen.soll_aus({"mannschaft": "U9", "art": "kalender"}, KALENDER, CFG, TZ)
        self.assertEqual([s["art"] for s in soll], ["Startgebühr"])


class Abgleich(unittest.TestCase):
    def test_nichts_doppelt_und_verschiebung_nur_solange_offen(self):
        soll = [dict(key="sp:1", posten="Cup", datum="2026-12-20", team="U9", art="Startgebühr", ort=""),
                dict(key="sp:2", posten="Pokal", datum="2026-12-21", team="U9", art="Startgebühr", ort=""),
                dict(key="sp:3", posten="Von Hand", datum="2026-12-22", team="U9", art="Startgebühr", ort=""),
                dict(key="sp:4", posten="Neu", datum="2026-12-23", team="U9", art="Startgebühr", ort="")]
        zeilen = [zeile("r1", "Cup", "2026-12-13", key="sp:1"),
                  zeile("r2", "Pokal", "2026-12-14", status="Beleg da", key="sp:2"),
                  zeile("r3", "Turnier", "2026-12-22")]
        neu, aendern = auslagen.abgleich(soll, zeilen)
        self.assertEqual([s["key"] for s in neu], ["sp:4"])
        self.assertEqual(aendern, [{"id": "r1", "fields": {"Posten": "Cup", "Datum": "2026-12-20", "Ort": ""}}])

    def test_beleg_schliesst_posten_und_leerer_status_wird_offen(self):
        zeilen = [zeile("r1", beleg=1), zeile("r2", status=""), zeile("r3", status="", beleg=2)]
        _, aendern = auslagen.abgleich([], zeilen)
        self.assertEqual(aendern, [{"id": "r1", "fields": {"Status": "Beleg da"}},
                                   {"id": "r2", "fields": {"Status": "Offen"}},
                                   {"id": "r3", "fields": {"Status": "Beleg da"}}])
        self.assertEqual([z["status"] for z in zeilen], ["Beleg da", "Offen", "Beleg da"])


class Meldungen(unittest.TestCase):
    def titel(self, zeilen, heute, fehler=()):
        return [m["title"] for m in auslagen.meldungen(zeilen, heute, list(fehler), lambda i: f"link/{i}")]

    def test_fehlt_taeglich_bis_erledigt_und_abholen_am_tag_selbst(self):
        zeilen = [zeile("r1", "Cup", "2026-12-13"), zeile("r2", "Pokal", "2026-12-15"),
                  zeile("r3", "Erledigt", "2026-12-10", status="Keine Auslage")]
        self.assertEqual(self.titel(zeilen, date(2026, 12, 12)), ["Cup: Beleg abholen"])
        self.assertEqual(self.titel(zeilen, date(2026, 12, 13)), ["Quittung fehlt: Cup"])
        self.assertEqual(self.titel(zeilen, date(2026, 12, 14)), ["Quittung fehlt: Cup", "Pokal: Beleg abholen"])
        self.assertEqual(self.titel(zeilen, date(2026, 12, 11)), [])

    def test_beleg_abholen_eine_stunde_vor_beginn(self):
        from datetime import datetime
        zeilen = [zeile("r1", "Cup", "2026-12-13", key="sp:1"), zeile("r2", "Ganztags", "2026-12-13", key="tsv:2", team="U17"),
                  zeile("r3", "Schon da", "2026-12-13", status="Beleg da", key="sp:3", team="U10")]
        zeiten = {"sp:1": datetime(2026, 12, 13, 13, 30, tzinfo=TZ), "sp:3": datetime(2026, 12, 13, 10, 0, tzinfo=TZ)}
        m = {x["title"]: x for x in auslagen.meldungen(zeilen, date(2026, 12, 12), [], lambda i: "x", zeiten, TZ)}
        self.assertEqual(m["Cup: Beleg abholen"]["delay"], str(int(datetime(2026, 12, 13, 12, 30, tzinfo=TZ).timestamp())))
        self.assertIn("Beginn 13:30 Uhr", m["Cup: Beleg abholen"]["message"])
        self.assertEqual(m["Ganztags: Beleg abholen"]["delay"], str(int(datetime(2026, 12, 13, 9, 0, tzinfo=TZ).timestamp())))
        self.assertNotIn("Schon da: Beleg abholen", m)        # Beleg hängt schon dran
        self.assertFalse([t for t in m if t.startswith("Morgen")])   # keine Erinnerung am Vortag

    def test_montags_uebersicht_und_kalenderfehler(self):
        zeilen = [zeile("r1", status="Beleg da", betrag=45.0), zeile("r2", status="Beleg da", form="Nur digital – noch drucken")]
        m = auslagen.meldungen(zeilen, date(2026, 12, 14), ["U17 (kalender): URLError"], lambda i: "x")
        self.assertEqual([x["title"] for x in m], ["2 Belege abzugeben (45,00 €)", "Auslagen: Es hakt"])
        self.assertIn("1× fehlt noch der Betrag.", m[0]["message"])
        self.assertIn("1× noch ausdrucken.", m[0]["message"])
        self.assertEqual(self.titel(zeilen, date(2026, 12, 15)), [])

    def test_abgeben_erst_nach_dem_termin(self):
        zeilen = [zeile("r1", datum="2026-12-12", status="Beleg da", betrag=50.0),
                  zeile("r2", datum="2026-12-19", status="Beleg da", betrag=100.0),
                  zeile("r3", datum="2027-01-02", status="Beleg da", betrag=60.0)]
        self.assertEqual(self.titel(zeilen, date(2026, 12, 7)), [])            # alle Turniere stehen noch aus
        m = auslagen.meldungen(zeilen, date(2026, 12, 14), [], lambda i: "x")
        self.assertEqual([x["title"] for x in m], ["1 Beleg abzugeben (50,00 €)"])
        self.assertIn("2 weitere Belege warten noch auf den Termin.", m[0]["message"])
        m = auslagen.meldungen(zeilen, date(2026, 12, 21), [], lambda i: "x")
        self.assertEqual(m[0]["title"], "2 Belege abzugeben (150,00 €)")
        self.assertIn("1 weiterer Beleg wartet noch auf den Termin.", m[0]["message"])

    def test_arten_ohne_erinnerung_werden_ignoriert(self):
        zeilen = [zeile("r1", "Cup", "2026-12-13"), zeile("r2", "Fahrt: Cup", "2026-12-13", art="Fahrt (Pkw)"),
                  zeile("r3", "Fahrt: Pokal", "2026-12-15", art="Fahrt (Pkw)"),
                  zeile("r4", "Fahrt: Liga", "2026-12-10", status="Beleg da", betrag=9.0, art="Fahrt (Pkw)")]
        m = auslagen.meldungen(zeilen, date(2026, 12, 14), [], lambda i: "x", ohne=["Fahrt (Pkw)"])
        self.assertEqual([x["title"] for x in m], ["Quittung fehlt: Cup"])   # keine Fahrt, keine Montagssumme
        m = auslagen.meldungen(zeilen, date(2026, 12, 14), [], lambda i: "x")
        self.assertIn("Quittung fehlt: Fahrt: Cup", [x["title"] for x in m])   # ohne Einstellung wie bisher

    def test_mehr_als_sechs_werden_zusammengefasst(self):
        zeilen = [zeile(f"r{i}", f"T{i}", "2026-12-01") for i in range(8)]
        self.assertEqual(self.titel(zeilen, date(2026, 12, 2))[-1], "… und 2 weitere Quittungen fehlen")


if __name__ == "__main__":
    unittest.main()
