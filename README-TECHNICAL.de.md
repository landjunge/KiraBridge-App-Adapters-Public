> Historischer technischer README-Stand vor der zweisprachigen Neuordnung. Die aktuellen Einstiegsschritte und Abhängigkeiten stehen in [README.de.md](README.de.md) und [pyproject.toml](pyproject.toml). Historische Prüfungen werden nicht als neue Abnahmen ausgegeben.

# KiraBridge App Adapters

Eigenständige, versionierte, plattformübergreifende Adapterbibliothek für **KiraBridge App Atlas** (Entdeckung, Prüfung) und **KiraBridge** (Ausführung geprüfter App-Funktionen). Gemeinsame Schnittstellenmodule statt doppelter Implementierung; wiederverwendbar auf macOS, Windows und Linux entsprechend der jeweiligen Verfügbarkeit.

## Recherchierte Schnittstellen (Kandidaten, noch keine Abnahmen)

| Gruppe | Schnittstelle / Beispiel | Offizielle Dokumentation |
|---|---|---|
| macOS | Apple Events / OSA / AppleScript / JXA, SDEF-Introspektion, Scripting Bridge | https://developer.apple.com/documentation/scriptingbridge |
| macOS | Accessibility AXUIElement | https://developer.apple.com/documentation/applicationservices/axuielement |
| macOS | Kurzbefehle/Shortcuts | https://support.apple.com/guide/shortcuts-mac/welcome/mac |
| Windows | UI Automation (UIA), COM, Win32 | https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-uiautomationoverview |
| Windows/Office | Office-VBA/COM Objektmodelle, JavaScript Add-ins je Plattform | https://learn.microsoft.com/office/vba/library-reference/concepts/getting-started-with-vba-in-office |
| Linux | AT-SPI2, D-Bus (keine Bindung an einen bestimmten Desktop) | https://wiki.freedesktop.org/Accessibility/at-spi/ ; https://www.freedesktop.org/projects/dbus/ |
| Browser | WebDriver / WebDriver BiDi, CDP für Chromium-Entwicklertools (versionsabhängig) | https://www.w3.org/TR/webdriver-bidi/ ; https://chromedevtools.github.io/devtools-protocol/ |
| 3D | Houdini Python HOM | https://www.sidefx.com/docs/houdini/hom/ |
| CAD | FreeCAD Python (Kandidat, lokal zu prüfen) | https://wiki.freecad.org/Python_scripting_tutorial |
| Bilder | Photoshop UXP JavaScript / batchPlay | https://developer.adobe.com/photoshop/uxp/ps_reference/ |
| Bilder | GIMP Python / libgimp (versionsabhängig) | https://developer.gimp.org/resource/api/ |
| Audio | Audacity mod-script-pipe; explizite lokale Aktivierung, kein öffentlich erreichbarer Pipe-Dienst | https://manual.audacityteam.org/man/scripting.html |
| Audio | REAPER ReaScript (Lua/EEL2/Python), Host-API | https://www.reaper.fm/sdk/reascript/reascript.php |
| Office | LibreOffice UNO | https://api.libreoffice.org/ |
| Video | OBS Studio WebSocket, Skripte und Plug-ins | https://obsproject.com/kb/developer-guide |

Weitere allgemeine Schnittstellentypen: dokumentierte Kommandozeilen, SDKs, REST/OpenAPI, JSON-RPC, lokale Socket-/Pipe-Protokolle, MCP, OSC/MIDI, Plugin-/Extension-APIs und dokumentierte Tastenkürzel. Sichtbare Bedienung mit Accessibility, Tastatur, visuellen Ankern und Fenster-Layern bleibt ein weiterer Weg. Die Liste ist erweiterbar; keine Aussage über bereits funktionierende oder installierte Schnittstellen.

Atlas erzeugt die geprüften App-Karten; Adapter liefern die technische Ausführung, KiraBridge verwendet die gleichen versionierten Adapter. Plattform-/App-Version und tatsächlich nachgewiesene Fähigkeiten sind getrennt von bloßer API-Verfügbarkeit zu dokumentieren.

## Bibliothek (0.1.0)

Python ≥ 3.11, eine Laufzeitabhängigkeit (`websockets`).

```sh
uv run pytest -q
uv run kirabridge-app-adapters probe        # was sieht auf diesem Rechner nutzbar aus?
uv run kirabridge-app-adapters catalog      # Operationen, Rechte, Parameter-Schemas
uv run kirabridge-app-adapters descriptor   # KiraBridge module-descriptor V1
```

```python
from kirabridge_app_adapters import invoke
from kirabridge_app_adapters.adapters.macos import SdefAdapter

result = invoke(SdefAdapter(), "inspect", {"app_path": "/System/Applications/Notes.app"},
                grants={"app-adapters:macos.sdef:read"})
```

## Vertrag

- **Karten liefern nur Parameter.** Programme, Endpunkte, D-Bus-Methoden und Kommandozeilen legt der Host fest, Skripte stammen aus der Bibliothek. Kein Shell-Aufruf.
- **Keine Rechte durch Import.** Jeder Aufruf braucht `app-adapters:<adapter>:<read|write|execute>`, ausdrücklich vom Host übergeben.
- **Netz nur lokal** (Loopback, ohne Proxy und HTTP-Weiterleitungen).
- **Ein Versuch, keine Wiederholung.**

| `status` | Bedeutung | Anderer Weg erlaubt? |
|---|---|---|
| `ok` | Quittung des Adapters, **kein unabhängiger Ergebnisbeleg** | – |
| `rejected` | Recht, Parameter oder Ziel stimmt nicht; nichts ausgelöst | nein |
| `unavailable` | Schnittstelle fehlt; nichts ausgelöst | ja |
| `failed` | Lesen fehlgeschlagen | nein |
| `unknown` | Schreiben/Ausführen eventuell geschehen: erst Ist-Zustand prüfen | nein |

Ergebnisprüfung, Fenster-/Objektbindung über mehrere Aufrufe und Kartenfreigabe bleiben Aufgabe von App Atlas bzw. KiraBridge. `module_descriptor()` meldet deshalb immer `binding: unbound`.

## Apple-Events-Adapter für App Atlas

Je App ein Adapter `macos.apple-events.<bundle-id>`, erzeugt aus dem Skriptwörterbuch der installierten App. Die Rechte gelten damit **pro App**.

```python
from kirabridge_app_adapters.adapters.apple_events import AppleEventsAdapter

notes = AppleEventsAdapter.for_app("/System/Applications/Notes.app")
folder = [{"class": "folder", "id": "x-coredata://…"}]     # Objektpfad ab der App; [] = App
invoke(notes, "count", {"object": folder, "element": "note"},
       grants={f"app-adapters:{notes.id}:read"})
```

- Operationen: `consent`, `get`, `count`, `list`, `exists`, `set`, `make`, `duplicate`, `move`, `delete`, `launch` und je Wörterbuchbefehl `command.<name>`.
- Klassen, Eigenschaften, Elemente und Befehlsparameter werden vor dem Aufruf gegen das Wörterbuch geprüft.
- `write`/`execute` decken drei Dinge **nicht** ab, dafür braucht es eigene Rechte: `destructive` (löschen, beenden, leeren …), `code` (`do script`, `do JavaScript`, alle Befehle von Terminal, Skripteditor, Kurzbefehle, Automator, Xcode) und `send` (Nachrichten/Mail senden). `javascript:`- und `data:`-URLs werden abgewiesen. Die Einordnung folgt Befehlsnamen und ist keine Sandbox.
- Außer `launch` startet keine Operation eine App. `consent` fragt die Automation-Freigabe ab, ohne Dialog.
- `from_atlas_route(route, values)` übersetzt eine `apple_event`-Route aus App Atlas in Operation und Parameter.

```sh
uv run kirabridge-app-adapters apple-apps            # Abdeckung und Freigaben aller Apps
uv run kirabridge-app-adapters apple-apps --live     # Version per Apple Event gegen Info.plist, ohne Dialoge
uv run kirabridge-app-adapters apple-apps --launch   # startet die Apps; macOS fragt je App nach Freigabe
uv run python tests/native/macos/notes_roundtrip.py  # Schreib-Rundlauf mit eigenen Testobjekten
tests/native/linux/run.sh                            # Linux-Container (Docker)
```

## Eindeutige Ziele

| Wo | Bindung | Bei Mehrdeutigkeit |
|---|---|---|
| Apple Events | `id`; `name` nur wenn genau ein Objekt so heißt; `index` nur zum Lesen | `rejected` / `target_not_unique` |
| `windows.uia` | `window_handle` und/oder `window_name`; `automation_id` und/oder `runtime_id` | ebenso |
| `linux.atspi` | `pid`, `window_name` | ebenso |
| `macos.ax` | `pid`, `window_title` und/oder `window_identifier` | ebenso |

Die Prüfung gilt im Moment des Aufrufs. Kennungen von Fenstern und Elementen gelten nur, solange diese bestehen; zwischen Lesen und Handeln kann sich die App ändern. Die Namensprüfung liest alle Namen der Sammlung und kostet bei sehr großen Sammlungen Zeit.

## Anbindung an App Atlas

`from_atlas_route(route, values)` übersetzt eine `apple_event`-Route in `(operation, parameter)`.

- `make` und `list` liefern neben `value` eine Referenz (`ref` bzw. `refs`), eine Zeichenkette `kbref:…` mit der vollständigen Kette aus Kennungen. Sie kann als `object` oder `container` zurückgegeben werden.
- Behälter: Termin → Kalender, Erinnerung → Liste, Liste → Konto, sonst Ordner.
- Kalender werden per Name genannt (oder per `kbref:`); Termine nehmen den Kalender als `container` oder `calendar`. Beim Anlegen stehen `start`, `end`, `due` für die Datumseigenschaften.
- System Events: dritter Parameter `bundle_id="com.apple.systemevents"`; `object` und `container` sind absolute Pfade, darunter `item`, `element`, `attribute`.
- Kontakte (`com.apple.AddressBook`): Details hängen unter einer Person (`object`, `item`); `add`/`remove` mit `container` als Gruppe. Änderungen sichert erst der Befehl `save`. Adressen, eigene Datumsfelder und Social-Profile lassen sich nicht löschen (die App behält sie) und werden abgewiesen.
- Fotos: `media item` mit `import` (`file`, `container`), `export` (`object`, `folder`, `originals`), `add` (`object`, `container`). Nur im Test geprüft, nicht an der App.
- Image Events und QuickTime: `object` ist der Dateiname; nur `get`, `set`, `exists`.
- Ohne Wirkung oder mit Fehler bei System Events: `duplicate` ohne Ziel, Property-List-Eintrag löschen, XML-Element oder -Attribut setzen, XML-Element anlegen.
- Termine verschieben ist gesperrt, weil Kalender den Termin dabei verliert.
- Ein Termin als bloße `uid` braucht `container` (seinen Kalender). Verschieben braucht die Referenz.
- Datumseigenschaften nehmen ISO 8601 mit Zeitzone.
- Bekannte Grenze: Kalender verweigert das Löschen eines **Kalenders** per Kennung (Fehler -10000, Ergebnis `unknown`). Per eindeutigem Namen klappt es. Termine lassen sich per `uid` löschen.

`execution_fingerprint(adapter)` liefert `fingerprint` (SHA-256), `version` und die einzelnen Dateien. Er erfasst den Ausführungscode dieser Bibliothek für genau diesen Adapter, nicht die App-Version und nicht die Übersetzung in App Atlas. Er steht auch unter `extensions` im Modul-Deskriptor; `kirabridge-app-adapters fingerprint` gibt alle aus.

## Apple Fotos über PhotoKit

`PhotosAdapter` (`macos.photos`) erreicht Fotos und Alben direkt, über eine kleine Hilfs-App, die der
Host selbst baut und signiert und der macOS den Fotos-Zugriff erteilt. Vertrag, Einrichtung, Belege
und Grenzen: [docs/PHOTOS.md](docs/PHOTOS.md). Seit 0.5.0.

## App-Versionen und ihre Schnittstellen

Liest nur Installationsdaten (Info.plist, Paketdatenbank, Dateiversion, Registry) und startet keine App.

```sh
uv run kirabridge-app-adapters apps                      # alle gefundenen Installationen
uv run kirabridge-app-adapters apps com.apple.Notes      # Bundle-ID, Desktop-ID oder exe-Name
uv run kirabridge-app-adapters apps /Applications/Safari.app
```

Als Adapter `system.apps` (`find`, `inspect`) mit dem Recht `app-adapters:system.apps:read`. Zwei Fassungen derselben App ergeben zwei Einträge.

| `state` | Bedeutung |
|---|---|
| `declared` | die installierten Dateien geben die Schnittstelle an |
| `possible` | die App-Familie bietet sie, diese Kopie wurde nicht geprüft |
| `incompatible` | Version zu alt für den Adapter (GIMP < 3, OBS < 28) |
| `excluded` | nicht ausgeliefert (Blender) |
| `unknown` | nur an der laufenden App feststellbar oder unklar (z. B. Audacity 4) |

`verified` (`read` / `read_write`) steht nur bei exakt der Version, gegen die diese Bibliothek gelaufen ist. `fingerprint` ändert sich mit Version, Build oder Schnittstellen; `compare(alt, neu)` sagt, was neu zu prüfen ist.

Grenzen: Ein `declared` heißt nicht, dass eine Funktion klappt. Portable oder nicht registrierte Programme findet die Suche unter Windows nur an bekannten Orten. Bei Start-Skripten unter Linux bleibt die Architektur leer.

## Prüfstand (24.12.2026)

### Die 18 skriptfähigen Apple-Apps (macOS 15.7.4, x86_64)

Auswahl: Apple-Apps in `/Applications` und `/System/Applications` mit deklariertem Skriptwörterbuch. Finder liegt in `CoreServices` und zählt hier nicht mit.

| Stufe | Apps |
|---|---|
| Wörterbuch gelesen, Adapter erzeugt, jede Eigenschaft adressierbar, Deskriptor schemagültig | **alle 18** |
| Live-Lesen per Apple Event (Version gegen Info.plist) | Erinnerungen, Fotos, Kalender, Kontakte, Notizen, Systemeinstellungen, Terminal |
| Live Schreiben (anlegen, ändern, löschen) | **Notizen** (auch verschieben), **Kalender** (Termine), **Erinnerungen**, **Kontakte**, **Fotos** (leeres Album) |
| Automation-Freigabe fehlt noch | Nachrichten |
| Nicht gestartet, daher live ungeprüft | Bluetooth-Datenaustausch, Bildschirmfreigabe, Konsole, Kurzbefehle, Mail, Musik, QuickTime, Safari, TV, Xcode |

### Übrige Adapter

| Adapter | Geprüft |
|---|---|
| `linux.dbus`, `linux.atspi` | **Linux nativ** (Debian trixie, Container); AT-SPI-Klick durch Datei belegt |
| `browser.cdp`, `.webdriver`, `.bidi` | **Linux nativ**: Chromium/ChromeDriver 156; Navigation am Testserver belegt |
| `office.libreoffice`, `image.gimp`, `cad.freecad` | **Linux nativ** (GIMP 3.0.4, FreeCAD 1.0.0) |
| `macos.sdef`, `macos.osa` (nur `probe`) | **macOS nativ** |
| `video.obs`, `audio.audacity`, JSON-RPC, OSC, Kommandozeile | nur nachgebildete Gegenstelle |
| `windows.uia`, `.win32` | **Windows nativ** (CI, Windows-Server-Runner): Fenster, Elemente, Klick durch Datei belegt |
| `system.apps` | **macOS** lokal und CI, **Linux** Container (Versionen gegen Paketdatenbank), **Windows** CI (Dateiversion, Suche) |
| `windows.office-com` | **ungeprüft** |
| `macos.ax` | **macOS nativ**: zwei eigene Dialoge, Klick nur im benannten Fenster |
| `macos.shortcuts`, `3d.houdini`, `audio.reaper` | ungeprüft |

„Linux nativ“ und „macOS nativ“ heißt: die genannte Version auf diesem Stand, nicht jede Version. Container auf x86_64 ohne echten Desktop.

**Nicht enthalten:** `3d.blender` ist aus Lizenzgründen nicht Teil der Bibliothek.

**Noch nicht umgesetzt:** Scripting Bridge (funktional über Apple Events), Office-JavaScript-Add-ins und Photoshop UXP (brauchen ein Plug-in in der App), REST/OpenAPI, MCP, MIDI, weitere Sockets/Pipes, Tastenkürzel, visuelle Fenster-Layer.

Das Schema unter `tests/fixtures/` ist eine Kopie aus KiraBridge (`docs/contracts/module-descriptor.v1.schema.json`, Stand `bdd8621`).

## Lizenz

**Netzwerkpunkt Personal Use License 1.0 — individuelle Source-available-Lizenz.**

Private, nicht geschäftliche Nutzung ist kostenlos erlaubt, einschließlich Installation, eigener privater Anpassungen und privatem Self-Hosting. Interner Firmeneinsatz, berufliche Nutzung, Weiterverkauf und kostenpflichtige Dienste benötigen eine vorherige schriftliche Erlaubnis beziehungsweise gesonderte Lizenz des Rechteinhabers. Es gibt keine allgemeine Weiterverteilungserlaubnis.

Maßgeblich ist die [vollständige Lizenz auf Deutsch mit englischer Übersetzung](LICENSE). Dies ist keine Open-Source-Standardlizenz; eine anwaltliche Prüfung wurde nicht durchgeführt. Bereits eingeräumte Rechte historischer Fassungen von KiraBridge App Adapters bleiben erhalten.

## License

**Netzwerkpunkt Personal Use License 1.0 — custom source-available terms.**

Private, non-business use is free, including installation, private modifications and private self-hosting. Internal business or professional use, resale and paid services require prior written permission or a separate license from the rightsholder. No general redistribution permission is granted.

See the [full German license and English translation](LICENSE); the German text governs. This is not a standard open-source license and has not undergone legal review. Historical license grants for KiraBridge App Adapters remain intact.

Drittbestandteile: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
