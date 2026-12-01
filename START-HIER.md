# W-Trek-Wächter

Prüft alle 10 Minuten, ob für 4 Personen an den Nächten 2., 3. und 4. März 2027 eine
vollständige Kombination auf dem W-Trek frei ist (je Nacht ein Platz, alle 4 am selben Platz,
Richtung egal). Nur lesen, es wird nichts gebucht und nichts mit persönlichen Daten abgeschickt.

- West nach Ost: Paine Grande oder Grey, dann Francés oder Los Cuernos, dann Central oder Chileno.
- Ost nach West: umgekehrt.
- Eigenes Zelt hat Vorrang. Mietzelt (Fully/Semi Equipped, nur Las Torres) zählt als Notlösung
  und ist in der Meldung ausdrücklich so gekennzeichnet.

Meldung bei einer neuen Kombination: Push (ntfy, derselbe Kanal wie beim Nudie-Wächter) und
E-Mail an gunnarmech@gmail.com. Dieselbe Kombination kommt nicht doppelt. Verschwindet sie und
taucht später neu auf, kommt sie wieder.

## Quellen
- Las Torres (Central, Chileno, Francés, Cuernos): HTTP, ohne Login.
- Vertice (Paine Grande, Grey): eigener Chrome per Playwright. Headless blockt Cloudflare, darum
  läuft ein sichtbares Fenster, aber außerhalb des Bildschirms. Vertice wird nur abgefragt, wenn
  Las Torres überhaupt eine Kombination zulassen würde (`vertice_nur_wenn_noetig` in
  config.json). Fragt es nicht an, steht im Log "Vertice uebersprungen".
- Klappt Vertice nicht, gilt die Nacht als "unbekannt". Die Meldung sagt dann
  "Vertice-Nacht selbst prüfen".

## Betrieb (seit 01.12.2026 in der Cloud)
- Läuft auf GitHub Actions im öffentlichen Repo gunnarmech/wtrek-waechter, auch wenn der PC aus ist.
  Ein Lauf prüft 345 Minuten lang alle 10 Minuten; der stündliche Zeitplan stellt den nächsten
  Lauf in die Warteschlange. Vertice klappt dort per xvfb und Chrome (am 01.12. geprüft).
- ntfy-Kanal als Secret NTFY_KANAL. Mail: ein Issue im Repo, GitHub mailt es an gunnarmech@gmail.com.
- Zustand (schon gemeldete Kombinationen) liegt im Actions-Cache und wird von Lauf zu Lauf
  übernommen (am 01.12. geprüft).
- Gegen die 60-Tage-Abschaltung von Zeitplänen aktiviert jeder geplante Lauf den Workflow neu.
- Bedienen: `gh run list -R gunnarmech/wtrek-waechter`, Test `gh workflow run waechter.yml -f test=true`,
  Anhalten `gh workflow disable waechter.yml -R gunnarmech/wtrek-waechter`.
- Die lokale Windows-Aufgabe "WTrek-Waechter" ist seit 01.12.2026 deaktiviert (nicht gelöscht),
  damit nichts doppelt kommt. Wieder an: `Enable-ScheduledTask -TaskName WTrek-Waechter`.

## Lokal bedienen
- Aktuelle Werte ansehen, ohne zu senden: `python waechter.py --status --voll`
- Testnachricht (Betreff beginnt mit TEST): `python waechter.py --test`
- Logik testen: `python test_logik.py`

## Dateien
- `config.json`: Nächte, Plätze, Personen, Richtungen, Mailadresse, Links
- `lokal.json`: ntfy-Kanal (Kopie aus dem Nudie-Wächter, nicht weitergeben)
- `zustand.json`: schon gemeldete Kombinationen und Fehlerzähler
- `waechter.log`: Log (rotierend, 400 KB, 2 Sicherungen), zeigt je Platz und Nacht die erkannten Mengen
- `vertice-fehler.png`: Bildschirmfoto des letzten Vertice-Fehlers

Schlägt eine Quelle 6 Läufe in Folge fehl, kommt einmal die Push-Warnung "Wächter gestört".
