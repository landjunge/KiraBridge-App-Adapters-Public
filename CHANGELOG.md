# Änderungen

## Unveröffentlicht

- `python -m kirabridge_app_adapters.photos_install check|install`: die Fotos-Hilfs-App auf jedem
  Mac selbst bauen und signieren ([docs/PHOTOS_INSTALL.md](docs/PHOTOS_INSTALL.md)). Adapter und
  Hilfs-App sind gegenüber 0.5.0 unverändert.

## 0.5.0 – 24.12.2026

- Neu: `macos.photos`, Apple Fotos über PhotoKit mit einer vom Host gebauten und signierten
  Hilfs-App ([docs/PHOTOS.md](docs/PHOTOS.md)).
- Neu: Fähigkeitenverzeichnis über die KiraBridge-Operationen und Frameworks
  ([docs/CAPABILITIES.md](docs/CAPABILITIES.md)); nur Daten und Auswahlregel.
- `macos.photos`, vor der Veröffentlichung behoben: PDF-Dateien wurden als Bild angenommen; leere
  und doppelte Kennungen, fehlende Exportordner, fremde Alben und von Fotos nicht erlaubte
  Änderungen werden jetzt vorher abgewiesen; Bearbeiten beachtet die Drehung der Bilddatei; eine
  sehr schnelle Antwort der Hilfs-App galt wegen eines Fehlers von `open -W` als unklar.
- Die Apple-Event-Adapter sind unverändert, ihre Fingerabdrücke wie in 0.4.0.
- Der vollständige Schreiblauf von `macos.photos` fand vor diesen Korrekturen statt.

## 0.4.0 – 24.12.2026

- `from_atlas_route(route, values, bundle_id)`: System-Events-Übersetzung aus App Atlas übernommen.
- Behebt aus 0.3.0: Dateien per POSIX-Pfad bei System Events und das XML-Wurzelelement werden nicht mehr an der neuen Prüfung abgewiesen.
- Atlas-Argumente: Kalender per Name, Termin mit `calendar`, `start`/`end`/`due` beim Anlegen.
- Übersetzungen für Kontakte, Image Events und QuickTime (`bundle_id`).
- Fotos: `import`, `export`, `add` übersetzt (noch nicht an der App gelaufen).
- Fotos: unbekannte Albumkennungen gelten nicht mehr als vorhanden; `make` setzt den Namen; `parent` liefert eine Kennung.
- Kontakte: `make` eines Details liefert die Kennung des neuen Eintrags.
- Befehle auf fehlende Objekte oder Dateien werden vor dem Senden abgewiesen (`target_missing`).
- Ältere Apps ohne Wörterbuchdatei (TextEdit) werden über Apples `sdef` gelesen.
- Datumseigenschaften mit dem Typ „Datum oder leer“ werden als Datum übergeben.
- Kontakte: Löschen von Adresse, eigenem Datum und Social-Profil ist gesperrt (ohne Wirkung in der App).
- Termine verschieben ist gesperrt: Kalender antwortet -10025 und der Termin geht verloren (Befund App Atlas).

## 0.3.0 – 24.12.2026

- Apple Events: mehrfach vorhandene Namen werden abgewiesen (`target_not_unique`); Positionsangaben (`index`) nur noch zum Lesen.
- Fensterbindung: Windows über `window_handle` und `runtime_id`, Linux `windows` und `window_name`, macOS `window_identifier`.
- Dauerprozess je App (Apple Events) bzw. für PowerShell; ein gesendeter Auftrag wird nie wiederholt.
- Objektreferenzen (`ref`/`refs`, `kbref:`) aus `make` und `list`; Termine per `uid`; Datumswerte als ISO 8601 mit Zeitzone.
- `from_atlas_route`: richtige Behälterklasse für Termine, Erinnerungen und Listen.
- Öffentlicher Fingerabdruck des Ausführungscodes (`execution_fingerprint`, Befehl `fingerprint`, Deskriptor-`extensions`).
- Skriptwörterbücher werden ohne `sdef`-Aufruf gelesen. Dadurch ändert sich der Fingerabdruck aus `describe` einmalig.

## 0.2.0 – 24.12.2026

- Sicherheit: Nach `make`, `duplicate`, `move` und Befehlen werden Referenzen über Name oder Position nicht mehr aufgelöst (`stable: false`), weil sie ein fremdes gleichnamiges Objekt treffen können. Betrifft 0.1.0; Hinweis aus App Atlas zu Safari.
- Erkennung installierter App-Versionen (auch mehrere nebeneinander) mit Build und Architektur auf macOS, Windows und Linux.
- Schnittstellen je Fassung mit Zustand und Beleg, Fingerabdruck und Vergleich nach Updates; Adapter `system.apps` und Befehl `apps`.

## 0.1.0 – 24.12.2026

Erster versionierter Stand.

- Gemeinsamer Aufrufvertrag: ausdrückliche Rechte, keine Wiederholung bei unklarem Ausgang, Modul-Deskriptor V1.
- Adapter für macOS, Windows, Linux, Browser, Host-Programme (3D, CAD, Bild, Audio, Video, Office) sowie Kommandozeile, JSON-RPC und OSC.
- Windows UI Automation mit Elementliste; in der CI gegen ein echtes Fenster geprüft.
- Apple-Events-Adapter je App mit Übersetzung der App-Atlas-Routen.
- Netzwerkpunkt Personal Use License 1.0. Blender aus Lizenzgründen nicht enthalten.

Prüfstand je Adapter: siehe README. Nicht jede Schnittstelle ist gegen die echte App geprüft.
