# Installer-Vertrag für die Fotos-Hilfs-App

`macos.photos` braucht auf **jedem** Mac eine dort gebaute und signierte Hilfs-App. Es gibt keine
auslieferbare Fertig-App. Der Installer ist noch in keiner veröffentlichten Version; die Hilfs-App,
die er baut, hat denselben Quellstand wie 0.5.0.

## Voraussetzungen

| Voraussetzung | Wer erledigt es |
|---|---|
| macOS 13 oder neuer | – |
| Command Line Tools (`xcode-select --install`) | Nutzer |
| Zertifikat „Apple Development“ oder „Developer ID Application“ im Schlüsselbund (Xcode → Einstellungen → Accounts) | Nutzer, mit eigener Apple-ID |
| Fotos-Freigabe | Nutzer, im Systemdialog |

## Aufrufe

```sh
python -m kirabridge_app_adapters.photos_install check [--permission] [--dir <Ordner>]
python -m kirabridge_app_adapters.photos_install install [--identity <SHA-1>] [--replace-identity] [--dir <Ordner>]
```

Standardordner: `~/Library/Application Support/KiraBridge App Adapters`. Ausgabe ist JSON;
Exit 0 bei Bericht oder Erfolg, 2 bei Ablehnung oder nicht unterstütztem System.

## `check` – nur lesen

| Feld | Werte |
|---|---|
| `helper.state` | `missing`, `invalid` (beschädigt oder ad hoc), `outdated`, `current` |
| `permission` | `authorized`, `notDetermined`, `denied`, `restricted`, `limited`, `unknown`, `not_checked` |
| `ready` | nur `current` **und** `authorized` |
| `swift_tools`, `identities` | vorhanden; Zertifikate nur als SHA-1 und Art, ohne Namen |

Ohne `--permission` wird nichts gestartet. Mit `--permission` startet die Hilfs-App nur, wenn sie
`current` ist, und liest den Freigabestatus; macOS zeigt dabei nichts an.

| `next` | Was der Verbraucher tut |
|---|---|
| `install_command_line_tools`, `create_signing_identity` | dem Nutzer anzeigen |
| `install` | `install` anbieten |
| `request_access` | Operation `request_access` **nur auf ausdrückliche Nutzeraktion** |
| `allow_in_privacy_settings` | auf Datenschutz & Sicherheit → Fotos hinweisen |
| `restricted_by_this_mac`, `unsupported_system` | Weg als nicht verfügbar zeigen |
| `check_again` | später erneut prüfen |
| `none` | nichts; bei `not_checked` ist die Freigabe offen |

## `install`

Baut in einem Zwischenordner, prüft Signatur und Quellstand und tauscht erst dann. Bei jeder
Ablehnung bleibt die vorhandene App unverändert. Ergebnis `installed` oder `unchanged`; ein
Nachweis (Version, Quell-Hash, Architektur, Zeit) steht in `install.json`.

| `reason` | Bedeutung |
|---|---|
| `unsupported_system`, `no_swift_tools`, `no_identity` | Voraussetzung fehlt |
| `identity_ambiguous` | mehrere Zertifikate: mit `--identity` wählen und dabei bleiben |
| `identity_unusable` | angegebenes Zertifikat nicht nutzbar (auch ad hoc) |
| `identity_would_change` | neue Signaturanforderung: macOS würde erneut fragen; nur mit `--replace-identity` |
| `helper_running` | Anfrage oder Dialog noch offen |
| `install_running` | zweiter Installer; ein liegengebliebenes `.install.lock` erst nach Prüfung löschen |
| `build_failed` | Übersetzen, Signieren oder Prüfen gescheitert |

`same_identity_as_before` vergleicht nur mit der vorher installierten Kopie. Ob eine Freigabe
besteht, sagt allein `check --permission`.

## Stabile Identität

Bundle-ID `de.netzwerkpunkt.kbaa.photos` und die Signaturanforderung bestimmen, ob macOS die App
wiedererkennt. Neubauten mit demselben Zertifikat behielten die Freigabe. Ein erneuertes oder
anderes Zertifikat kann eine neue Freigabe verlangen (nicht geprüft).

## Was der Installer nicht tut

Keine Änderung an der Datenschutz-Datenbank, kein Entfernen von Quarantäne-Merkmalen, keine
ad-hoc-Installation, kein automatischer Freigabedialog, keine Notarisierung, kein Deinstallieren.
Zum Entfernen den Ordner löschen; die Freigabe entzieht der Nutzer in den Systemeinstellungen.

## Belege und Grenzen (2026-12-24, ein Mac, x86_64)

- Wegwerf-Ordner mit Leerzeichen: `missing` → `installed` → `unchanged` → `authorized` → Neubau mit
  gleicher Signaturanforderung; laufende Hilfs-App wird erkannt.
- Feste Installation: `check --permission` meldet `current`, `authorized`.
- CI (macOS ohne Zertifikat, arm64): Übersetzen und ad-hoc-Signieren als Baucheck; `check` meldet
  `create_signing_identity`, der Installer lehnt mit `no_identity` ab und legt nichts an.
- Nicht geprüft: Installation und Freigabedialog auf einem zweiten Mac, Apple Silicon mit echtem
  Zertifikat, „Developer ID“, erneuertes Zertifikat.
