"""SpielerPlus als Quelle für eine Mannschaft: Trainings, Spiele und Turniere kommen von dort."""
import contextlib
import io
import json
import unittest
from datetime import date, timedelta
from unittest import mock

from hilfen import TZ, build, lade_cfg, termin, zeit

CFG = lade_cfg()
SLUG = CFG["verein"]["slug"]


def ical(*termine):
    zeilen = ["BEGIN:VCALENDAR", "PRODID:-//spielerplus.de", "VERSION:2.0"]
    for t in termine:
        zeilen += ["BEGIN:VEVENT", *t, "END:VEVENT"]
    return "\r\n".join(zeilen + ["END:VCALENDAR"]) + "\r\n"


# Erfundene Termine im Format, das SpielerPlus liefert
TEXT = ical(
    ["UID:training.1", "SUMMARY:Training", "DESCRIPTION:https://www.spielerplus.de/training/view?id=1",
     "URL:https://www.spielerplus.de/training/view?id=1", "DTSTART;TZID=Europe/Berlin:20261130T164500",
     "DTEND;TZID=Europe/Berlin:20261130T180000", "LOCATION:Sportplatz\\, Weg 1\\, 80000 Musterdorf\\, Deutschland",
     "STATUS:CONFIRMED"],
    ["UID:training.2", "SUMMARY:Training", "DESCRIPTION:https://www.spielerplus.de/training/view?id=2",
     "DTSTART;TZID=Europe/Berlin:20261207T175500", "DTEND;TZID=Europe/Berlin:20261207T190000",
     "LOCATION:Hallenweg 2\\, 80000 Musterdorf\\, Germania",
     "X-APPLE-STRUCTURED-LOCATION;VALUE=URI;X-ADDRESS=Hallenweg 2\\, 80000 Musterdorf;X-TITLE=:geo:48.1,11.5",
     "STATUS:CONFIRMED"],
    ["UID:training.3", "SUMMARY:Training", "DTSTART;TZID=Europe/Berlin:20261211T170500",
     "DTEND;TZID=Europe/Berlin:20261211T180000", "STATUS:CANCELLED"],
    ["UID:training.4", "SUMMARY:Training", "DTSTART;TZID=Europe/Berlin:20270101T170500",
     "DTEND;TZID=Europe/Berlin:20270101T180000", "STATUS:CONFIRMED"],
    ["UID:tournament.5", "SUMMARY:Hallenturnier Musterdorf", "DTSTART;TZID=Europe/Berlin:20261213T133000",
     "DTEND;TZID=Europe/Berlin:20261213T190000", "LOCATION:Am Ring 3\\, 80000 Musterdorf\\, Germany",
     "STATUS:CONFIRMED"],
    ["UID:tournament.6", "SUMMARY:Hallentage U9/1", "DTSTART;TZID=Europe/Berlin:20270131T083000",
     "DTEND;TZID=Europe/Berlin:20270131T120000", "STATUS:CONFIRMED"],
    ["UID:game.7", "SUMMARY:Spiel: SV Beispiel - TSV Muster JG 2018", "DTSTART;TZID=Europe/Berlin:20270313T110000",
     "DTEND;TZID=Europe/Berlin:20270313T124500", "STATUS:CONFIRMED"],
    ["UID:event.8", "SUMMARY:Mannschaftsabend", "DTSTART;TZID=Europe/Berlin:20261219T180000",
     "DTEND;TZID=Europe/Berlin:20261219T200000", "STATUS:CONFIRMED"],
    ["UID:training.9", "SUMMARY:", "DTSTART;TZID=Europe/Berlin:20261214T175500"],
)
AB = date(2026, 12, 5)


def lies(ab=AB):
    return {t.id: t for t in build.spielerplus_termine(TEXT, "U9", "Fußball", ab, TZ)}


class Umwandlung(unittest.TestCase):
    def test_erst_ab_dem_stichtag(self):
        self.assertNotIn("sp-training.1", lies())
        self.assertIn("sp-training.2", lies())
        self.assertIn("sp-training.1", lies(ab=date(2026, 11, 1)))

    def test_training(self):
        t = lies()["sp-training.2"]
        self.assertEqual((t.titel, t.kategorie, t.mannschaft, t.abteilung), ("Training U9", "Training", "U9", "Fußball"))
        self.assertEqual((t.sichtbarkeit, t.zielgruppe, t.wiederholung, t.quelle), ("oeffentlich", "Jugend", "", "spielerplus"))
        self.assertEqual((t.start, t.ende), (zeit(2026, 12, 7, 17, 55), zeit(2026, 12, 7, 19, 0)))

    def test_turnier_und_spiel(self):
        t = lies()
        self.assertEqual((t["sp-tournament.5"].kategorie, t["sp-tournament.5"].titel), ("Turnier", "Hallenturnier Musterdorf (U9)"))
        self.assertEqual(t["sp-tournament.6"].titel, "Hallentage U9/1")          # Mannschaft steht schon drin
        self.assertEqual((t["sp-game.7"].kategorie, t["sp-game.7"].titel), ("Spiel", "SV Beispiel – TSV Muster JG 2018 (U9)"))

    def test_sonstige_termine_als_veranstaltung(self):
        t = lies()["sp-event.8"]
        self.assertEqual((t.titel, t.kategorie, t.mannschaft, t.abteilung), ("Mannschaftsabend (U9)", "Veranstaltung", "U9", "Fußball"))
        self.assertEqual((t.sichtbarkeit, t.zielgruppe, t.beschreibung), ("oeffentlich", "Jugend", ""))
        self.assertEqual((t.start, t.ende), (zeit(2026, 12, 19, 18), zeit(2026, 12, 19, 20)))

    def test_unbekannte_arten_werden_nicht_uebernommen(self):
        text = ical(["UID:poll.1", "SUMMARY:Umfrage", "DTSTART;TZID=Europe/Berlin:20261219T180000"])
        self.assertEqual(build.spielerplus_termine(text, "U9", "Fußball", AB, TZ), [])

    def test_ohne_titel_wird_uebersprungen(self):
        self.assertNotIn("sp-training.9", lies())

    def test_ort_ohne_land(self):
        t = lies()
        self.assertEqual(t["sp-training.2"].ort, "Hallenweg 2, 80000 Musterdorf")
        self.assertEqual(t["sp-tournament.5"].ort, "Am Ring 3, 80000 Musterdorf")
        self.assertEqual(t["sp-tournament.6"].ort, "")

    def test_keine_beschreibung_und_keine_links(self):
        """Der Kalender ist öffentlich: Notizen und Links aus SpielerPlus bleiben draußen."""
        for t in lies().values():
            self.assertEqual(t.beschreibung, "")
            self.assertNotIn("spielerplus.de", "\n".join(build.vevent(t, SLUG, "Europe/Berlin", "20260101T000000Z")))

    def test_absage_aus_spielerplus(self):
        t = lies()["sp-training.3"]
        self.assertIn(date(2026, 12, 11), t.absagen)
        zeilen = build.vevent(t, SLUG, "Europe/Berlin", "20260101T000000Z")
        self.assertIn("STATUS:CANCELLED", zeilen)
        self.assertIn(f"UID:sp-training.3@{SLUG}", zeilen)

    def test_landet_in_den_richtigen_kalendern(self):
        feeds = {f["id"]: build.Feed(**f) for f in CFG["feed"]}
        drin = lambda t: {fid for fid, f in feeds.items() if f.passt(t)}
        t = lies()
        self.assertEqual(drin(t["sp-training.2"]), {"alle", "fussball", "2018-1"})
        self.assertEqual(drin(t["sp-tournament.5"]), {"alle", "jugend", "fussball", "fussball-jugend", "2018-1"})
        self.assertEqual(drin(t["sp-game.7"]), {"alle", "fussball", "fussball-jugend", "2018-1"})
        self.assertEqual(drin(t["sp-event.8"]), {"alle", "jugend", "fussball", "fussball-jugend", "2018-1"})


class Regeln(unittest.TestCase):
    def test_feiertag_gilt_auch_fuer_spielerplus_trainings(self):
        t = lies()
        build.wende_feiertage_an(list(t.values()), CFG, heute=date(2026, 12, 4))
        self.assertEqual(t["sp-training.4"].absagen, {date(2027, 1, 1): "Feiertag (Neujahr)"})
        self.assertEqual(t["sp-training.2"].absagen, {})
        self.assertEqual(t["sp-tournament.5"].absagen, {})

    def test_einzeltermine_aus_airtable_bleiben_an_feiertagen(self):
        t = termin(start=zeit(2027, 1, 1))
        build.wende_feiertage_an([t], CFG, heute=date(2026, 12, 4))
        self.assertEqual(t.absagen, {})

    def test_absage_formular_trifft_auch_spielerplus_trainings(self):
        t = lies()
        fall = {"id": "recA", "fields": {"Datum": "2026-12-07", "Mannschaft": "U9", "Grund": "Halle gesperrt"}}
        self.assertEqual(build.wende_ausfaelle_an(list(t.values()), [fall], CFG), 1)
        self.assertEqual(t["sp-training.2"].absagen, {date(2026, 12, 7): "Halle gesperrt"})

    def test_bfv_spiel_am_selben_tag_ersetzt_das_spielerplus_spiel(self):
        sp = list(lies().values())
        bfv = termin(id="bfv-abc", kategorie="Spiel", mannschaft="U9", start=zeit(2027, 3, 13, 11))
        andere = termin(id="bfv-xyz", kategorie="Spiel", mannschaft="U17", start=zeit(2027, 3, 13, 11))
        ids = {t.id for t in build.ohne_doppelte_spiele(sp + [bfv, andere])}
        self.assertNotIn("sp-game.7", ids)
        self.assertTrue({"bfv-abc", "bfv-xyz", "sp-training.2", "sp-tournament.5"} <= ids)
        self.assertIn("sp-game.7", {t.id for t in build.ohne_doppelte_spiele(sp + [andere])})


class EineQuelleJeMannschaft(unittest.TestCase):
    """Ab dem Stichtag zählt für Training, Spiel und Turnier der Mannschaft nur noch SpielerPlus."""
    cfg = {"spielerplus": {"ab": {"U9": "2026-12-05"}}}

    def kuerze(self, *termine):
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            return build.kuerze_fuer_spielerplus(list(termine), self.cfg), log.getvalue()

    def test_serie_endet_am_tag_vor_dem_stichtag(self):
        serie = termin(id="recA", mannschaft="U9", start=zeit(2026, 12, 4, 17, 15), wiederholung="FREQ=WEEKLY;UNTIL=20270226T225959Z")
        (rest,), log = self.kuerze(serie)
        tage = [s.date() for s in build.vorkommen(rest, date(2026, 11, 1), date(2027, 3, 31))]
        self.assertEqual(tage, [date(2026, 12, 4)])
        self.assertEqual(rest.id, "recA")
        self.assertIn("1", log)

    def test_serie_ohne_ende_wird_auch_gekuerzt(self):
        serie = termin(id="recA", mannschaft="U9", start=zeit(2026, 11, 20, 17), wiederholung="FREQ=WEEKLY")
        (rest,), _ = self.kuerze(serie)
        tage = [s.date() for s in build.vorkommen(rest, date(2026, 11, 1), date(2027, 3, 31))]
        self.assertEqual(tage, [date(2026, 11, 20), date(2026, 11, 27), date(2026, 12, 4)])

    def test_serie_die_schon_frueher_endet_bleibt(self):
        serie = termin(id="recA", mannschaft="U9", start=zeit(2026, 11, 16), wiederholung="FREQ=WEEKLY;UNTIL=20261130T225959Z")
        (rest,), _ = self.kuerze(serie)
        self.assertEqual(rest.wiederholung, "FREQ=WEEKLY;UNTIL=20261130T225959Z")

    def test_termine_ab_dem_stichtag_fallen_weg(self):
        serie = termin(id="recB", mannschaft="U9", start=zeit(2026, 12, 7, 18), wiederholung="FREQ=WEEKLY")
        einzel = termin(id="recC", mannschaft="U9", kategorie="Turnier", start=zeit(2026, 12, 13, 10))
        vorher = termin(id="recD", mannschaft="U9", kategorie="Turnier", start=zeit(2026, 11, 14, 10))
        rest, _ = self.kuerze(serie, einzel, vorher)
        self.assertEqual([t.id for t in rest], ["recD"])

    def test_alles_andere_bleibt(self):
        abend = termin(id="recE", mannschaft="U9", kategorie="Veranstaltung", start=zeit(2026, 12, 18, 19))
        u17 = termin(id="recF", mannschaft="U17", start=zeit(2026, 12, 7, 18), wiederholung="FREQ=WEEKLY")
        verein = termin(id="recG", abteilung="Hauptverein", kategorie="Veranstaltung", start=zeit(2026, 12, 12, 18))
        rest, log = self.kuerze(abend, u17, verein)
        self.assertEqual([t.id for t in rest], ["recE", "recF", "recG"])
        self.assertEqual(u17.wiederholung, "FREQ=WEEKLY")
        self.assertEqual(log, "")

    def test_ohne_einstellung_passiert_nichts(self):
        serie = termin(id="recA", mannschaft="U9", start=zeit(2026, 12, 7, 18), wiederholung="FREQ=WEEKLY")
        self.assertEqual(build.kuerze_fuer_spielerplus([serie], {}), [serie])


class Antwort:
    def __init__(self, text):
        self.text = text

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.text.encode()


GEHEIM = "https://www.spielerplus.de/events/ics?t=GEHEIMER-SCHLUESSEL&u=NUTZER"
QUELLEN = json.dumps([{"mannschaft": "U9", "art": "spielerplus", "url": GEHEIM},
                      {"mannschaft": "U17", "art": "kalender", "url": "https://example.invalid/2010-1.ics"},
                      {"mannschaft": "U11", "art": "spielerplus", "url": GEHEIM + "2"}])


class Laden(unittest.TestCase):
    cfg = {**CFG, "spielerplus": {"ab": {"U9": "2026-12-05"}}}
    feeds = [build.Feed(**f) for f in CFG["feed"]]

    def lade(self, *antworten, roh=QUELLEN):
        aus, fehler_log = io.StringIO(), io.StringIO()
        with mock.patch.object(build.urllib.request, "urlopen", side_effect=list(antworten)) as abruf, \
                mock.patch.object(build.time, "sleep"), \
                contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler_log):
            try:
                ergebnis = build.lade_spielerplus(self.cfg, self.feeds, TZ, roh)
            except SystemExit:
                ergebnis = "abbruch"
        return ergebnis, abruf.call_count, aus.getvalue() + fehler_log.getvalue()

    def test_nur_freigeschaltete_mannschaften(self):
        # U11 steht im Secret, aber nicht in der Konfiguration; "kalender"-Einträge sind für die Auslagen
        termine, abrufe, log = self.lade(Antwort(TEXT))
        self.assertEqual(abrufe, 1)
        self.assertEqual({t.mannschaft for t in termine}, {"U9"})
        self.assertEqual({t.abteilung for t in termine}, {"Fußball"})
        self.assertIn("spielerplus", log)

    def test_ohne_secret_oder_ohne_einstellung_nichts(self):
        self.assertEqual(self.lade(roh="")[:2], ([], 0))
        with mock.patch.object(build.urllib.request, "urlopen") as abruf:
            self.assertEqual(build.lade_spielerplus({}, self.feeds, TZ, QUELLEN), [])
        self.assertEqual(abruf.call_count, 0)

    def test_stoerung_wird_wiederholt(self):
        termine, abrufe, _ = self.lade(OSError("kein Netz"), Antwort(TEXT))
        self.assertEqual(abrufe, 2)
        self.assertTrue(termine)

    def test_nicht_erreichbar_bricht_ab_und_verraet_den_link_nicht(self):
        # Lieber der alte Stand bleibt online als ein Kalender ohne die Trainings der Mannschaft
        ergebnis, abrufe, log = self.lade(*[OSError(f"Fehler bei {GEHEIM}")] * 3)
        self.assertEqual((ergebnis, abrufe), ("abbruch", 3))
        self.assertIn("FEHLER", log)
        self.assertIn("U9", log)
        self.assertNotIn("GEHEIMER-SCHLUESSEL", log)

    def test_keine_kalenderdatei_bricht_ab(self):
        ergebnis, _, log = self.lade(Antwort("<html>Bitte anmelden</html>"))
        self.assertEqual(ergebnis, "abbruch")
        self.assertNotIn("GEHEIMER-SCHLUESSEL", log)

    def test_echte_konfiguration_schaltet_die_u9_frei(self):
        self.assertEqual(list(CFG["spielerplus"]["ab"]), ["U9"])
        date.fromisoformat(CFG["spielerplus"]["ab"]["U9"])


class Website(unittest.TestCase):
    def test_regelmaessige_trainings_werden_zusammengefasst(self):
        trainings = [termin(id=f"sp-training.{i}", titel="Training U9", mannschaft="U9", ort="Halle",
                            start=zeit(2026, 12, 7, 17, 55) + timedelta(weeks=i)) for i in range(4)]
        for t in trainings:
            t.quelle = "spielerplus"
        einmal = termin(id="sp-training.99", titel="Training U9", mannschaft="U9", ort="Halle", start=zeit(2026, 12, 9, 16))
        einmal.quelle = "spielerplus"
        regeln, rest = build.fasse_trainings_zusammen(trainings + [einmal], date(2026, 12, 4))
        self.assertEqual(len(regeln), 1)
        self.assertEqual((regeln[0]["titel"], regeln[0]["regel"], regeln[0]["mannschaft"]), ("Training U9", "jeden Mo, 17:55 Uhr", "U9"))
        self.assertEqual([t.id for t in rest], ["sp-training.99"])


if __name__ == "__main__":
    unittest.main()
