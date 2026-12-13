# Hinweise für Claude Code

Aufbau, Datenmodell und Regeln stehen in der README: @README.md

Diese Datei ergänzt, wie hier gearbeitet wird und was offen ist. Das Repository ist öffentlich,
deshalb stehen hier keine Namen und keine Vereinsinterna.

## Wer und wozu

Der Betreiber ist ehrenamtlich im Vorstand des TSV München-Großhadern und Jugendtrainer (U9, U17).
Er ist kein Vollzeit-Entwickler, kann aber Code lesen. Das Projekt soll später als Vereinstool auch
anderen Vereinen dienen, also nichts TSV-Spezifisches in den Code schreiben, sondern in
`config/verein.toml`.

## Arbeitsweise

- Antworten auf Deutsch, kurz, Ergebnis zuerst. Fachbegriffe erklären oder weglassen.
- Vor größeren Umbauten kurz sagen, was sich ändert. Kleine Korrekturen direkt machen.
- Oberstes Ziel ist einfache Bedienung für Ehrenamtliche: lieber eine Regel im Generator als ein
  weiteres Feld im Formular.
- Vereinstexte (Website, Formulare, Mails): locker und natürlich, nicht werblich. „Übungsleitende“
  statt „Übungsleiter“, „Trainer:innen“.
- Proaktiv Ideen nennen, wie sich das Tool weiterentwickeln lässt.
- Nur Python-Standardbibliothek, kein Build-Schritt, keine externen Skripte oder Schriften von CDNs.

## Was du nie tust

- Secrets setzen, ändern oder ausgeben (`AIRTABLE_TOKEN`, `AIRTABLE_BASE`, `VK_INTERN_TOKENS`).
  Das macht der Betreiber selbst in den GitHub-Einstellungen. Du nennst ihm den genauen Inhalt.
- Persönliche Links oder Tokens in Antworten, Commits, Issues oder Logs schreiben.
- In Airtable etwas löschen, ohne vorher zu fragen. Formulare und Interface nicht veröffentlichen,
  das passiert erst nach Freigabe durch den Vorstand.
- Termin-IDs, Feed-IDs oder Dateinamen der Kalender ändern. Bestehende Abos würden brechen oder
  Termine doppelt zeigen. Wenn es unvermeidbar ist: vorher fragen und eine Weiterleitung einplanen.
- Echte interne Termine oder Namen in `data/termine.csv`, Tests oder Beispiele übernehmen.

## Ändern, prüfen, ausliefern

1. `git pull`, dann ändern.
2. `python -m unittest discover tests` und `python generator/build.py` lokal laufen lassen (ohne
   Secrets, mit Beispieldaten). Tests grün, Build ohne FEHLER; Warnungen lesen. Ändert sich eine
   Regel oder ein Kalender absichtlich, den Test im selben Commit anpassen.
3. Bei Änderungen an der iCal-Ausgabe eine erzeugte `.ics` ansehen: Zeilenenden CRLF, Zeilen
   gefaltet, `UID` unverändert. Bei Änderungen an der Website `public/index.html` im Browser prüfen,
   auch in schmaler Breite (die meisten kommen übers Handy).
4. Push auf `main` veröffentlicht sofort. Danach `gh run watch` oder `gh run list -L 3`.

Die Live-Daten kommen aus Airtable und sind lokal nur mit Token sichtbar. Ob echte Termine richtig
ankommen, zeigt das Build-Log (Zeilen `airtable`, `feiertage`, `extern`, `öffentlich`, `kombi`).

## Termine und Absagen auf Zuruf

Der Betreiber schreibt oft nur „Training U17 fällt heute aus“ oder „neuer Termin am …“. Mit dem
Airtable-Connector:

- Neuer Termin: Datensatz in „Termine“ anlegen. Status „Freigegeben“ nur, wenn er das so sagt;
  sonst als Vorschlag zeigen.
- Absage: Datensatz in „Ausfälle“ mit Datum, Mannschaft oder verknüpftem Termin und Grund.
- Die Automationen bauen den Kalender danach selbst neu. Ohne Connector: sagen, was er im Formular
  eintragen soll.
- Ausnahme U9: Trainings, Spiele und Turniere kommen aus SpielerPlus (README, „SpielerPlus“). Dort
  eintragen lassen, nicht in Airtable; ein Airtable-Eintrag dieser Art würde ignoriert.

IDs: Base `appWarqQIpadIrt7W`, Termine `tblxiEBXMwyz8Nh4H`, Ausfälle `tblI2kDv3CP8A8Sou`.
Auswahloptionen (z. B. neue Abteilung) lassen sich über die API nicht ändern, nur per
`typecast` beim Anlegen eines Datensatzes erzeugen.

## Wer den Kalender sonst noch liest

Ein weiteres Skript außerhalb dieses Repositorys wertet die Mannschaftskalender aus und zählt
dabei jedes Training, das nicht `STATUS:CANCELLED` ist. Daraus folgt:

- Absagen müssen rückwirkend im Feed bleiben, mindestens ein Quartal. Deshalb liest der Generator
  Ausfälle der letzten 200 Tage (`AUSFALL_FORMEL`). Nicht wieder verkürzen.
- Kategorie `Training` in `CATEGORIES`, Feed-IDs und UIDs nicht ändern.
- U9-Trainings kommen ab dem Stichtag in `[spielerplus.ab]` aus SpielerPlus (UID `sp-training.…`,
  einzeln statt als Serie, Kategorie weiterhin `Training`). Den Stichtag nicht nachträglich
  verschieben: Davor zählen die Airtable-Trainings, danach die aus SpielerPlus, nie beide.

## Daily Note & Vault

Vault-Struktur (Obsidian „Notizen“): 00 Inbox · 01 Daily Notes · 02 Business · 03 TSV Großhadern ·
04 Fußball · 05 Hobby · 99 Vorlagen. Ordner ohne Nummer nie verwenden oder neu anlegen.

Am Ende jeder abgeschlossenen Aufgabe (nicht bei reinen Fragen): Ist der Ordner „Notizen“ in dieser
Session verbunden, ergänze „01 Daily Notes/YYYY-MM-DD.md“ – nur ergänzen, nie überschreiben; fehlt
die Note, nach „99 Vorlagen/Daily Note.md“ anlegen und `<% tp.file.title %>` durch das Datum
ersetzen. Ist er nicht verbunden, gib mir am Ende einen kurzen Markdown-Block zum Reinkopieren.

- Abschnitte: Erledigt / Offen / Entscheidungen / Stunden
- Präfix: Name dieses Repos in eckigen Klammern, z. B. [U9 Teammanager]
- Stunden immer als „Team/Tätigkeit – X h“

## Offene Punkte

Vor dem Start mit weiteren Personen:

- Echte persönliche Zugänge, bevor eine zweite Person interne Termine sieht. Heute liegt alles in
  einem Secret, das nur der Betreiber pflegen kann, und der Name aus dem Secret taucht bei einer
  Warnung im öffentlichen Build-Log auf.
- Im Secret die Kurznamen `u9`/`u17` durch `2018-1`/`2010-1` ersetzen (macht der Betreiber).
- Prüfen, wie Google Kalender und Outlook `STATUS:CANCELLED` ohne Titel-Präfix darstellen. Auf dem
  iPhone passt es.

Technik:

- Zuverlässigerer Taktgeber für den regelmäßigen Abgleich (GitHub-Zeitplan läuft real nur etwa alle
  9 Stunden).
- Zahl der Kombi-Kalender begrenzen, sobald viele Mannschaften dazukommen.
- Lösung für den Saisonwechsel zum Stichtag (Namen hochzählen, BFV-IDs prüfen).
- Entscheiden, ob Spiele auch aus dem Feed `fussball-jugend` herausfallen sollen.
- Optionales Häkchen je Ausfall „aus dem Kalender entfernen“ statt als abgesagt zeigen.
- Tabelle „Ausfälle“: optionales Feld „Abteilung“ anlegen, sobald es eine Mannschaft in zwei
  Abteilungen gibt (der Generator liest es schon).
- Das Formular „Termin absagen“ kennt nur Mannschaft und Tag und sagt damit nur Trainings ab.
  Turniere, Elternabende und Ähnliches gehen über die Tabelle oder das Interface (Feld „Termin“).
  Das Feld nicht ins Formular nehmen: Die Auswahl würde auch Titel interner Termine zeigen.
- Tests decken `Feed.passt`, Feiertage, Absagen, das Einlesen aus Airtable, die BFV-Umwandlung und
  SpielerPlus ab. Noch ohne Tests: persönliche Zugänge, Website.
- SpielerPlus: Sonstige Termine (Feier, Elternabend …) landen öffentlich samt Adresse im Kalender.
  Später eine Sichtbarkeit „nur Mannschaft“ (eigener Link je Team) oder den Ort solcher Termine
  weglassen. Heute unkritisch, weil der Kalender nur privat genutzt wird.
- SpielerPlus: Ob abgesagte Termine im Export als `STATUS:CANCELLED` kommen oder verschwinden, ist
  noch nicht an einem echten Fall geprüft. Beides wird verarbeitet.
- Der BFV-Feed enthält nur kommende Spiele. Gespielte fallen danach aus dem Kalender. Idee: beim Build
  die zuletzt veröffentlichte Datei (oder ein Archiv) einlesen und vergangene BFV-Spiele behalten.

Bekannte Abweichungen zwischen README und Code, noch nicht entschieden:

- Doppelbelegung prüft nur Einzeltermine, keine Serien.
- Dauer ohne Ende: 90 Minuten bei Airtable, 60 bei der CSV.
- Zu kurzer Token oder kaputtes JSON im Secret stoppt den Build.
- Reste: Kopfkommentar in `build.py`, unbenutztes `ausnahmen`/`EXDATE`, Kategorie „Jugend“ in der
  Beispiel-CSV.

Größer gedacht:

- Stufe 1: Zu- und Absagen über Links im Termin, die in Airtable landen.
- Stufe 2: Plattform mit Anmeldung, in der abgesagte Termine im eigenen Kalender verschwinden oder
  markiert werden.
- Anbindung des Ergebnistrackers (auf der Website bereits als „kommt bald“ vorgemerkt).
- Für andere Vereine: Feiertage je Bundesland, Website-Texte in die Konfiguration, eigenes Hosting
  ohne öffentliches Repository.
