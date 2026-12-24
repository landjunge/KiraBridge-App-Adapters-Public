# Apple Fotos über PhotoKit (`macos.photos`)

Direkter Weg zu Fotos und Alben ohne Fotos-App, AppleScript oder Bildschirm. macOS erteilt den
Fotos-Zugriff nur einer App, deshalb baut und signiert der Host einmal eine kleine Hilfs-App.

## Einrichten

Auf jedem Mac über den Installer: [PHOTOS_INSTALL.md](PHOTOS_INSTALL.md). Von Hand:

```sh
python -m kirabridge_app_adapters.adapters.photos <Ausgabeordner> "<Signaturidentität>"
```

Braucht die Xcode-Werkzeuge. Die Identität muss stabil sein (z. B. „Apple Development“), sonst
fragt macOS nach jedem Neubau erneut. Danach:

```python
adapter = PhotosAdapter("<Ausgabeordner>/KBAAPhotos.app")
invoke(adapter, "request_access", grants={"app-adapters:macos.photos:consent"}, timeout=600)
```

Ändert sich der Quelltext der Hilfs-App, meldet der Adapter `helper_outdated`, bis neu gebaut
ist. Die Quelltexte gehören zum `execution_fingerprint`.

## Fester Installationsort und Build-Nachweis (0.5.0)

Genau **eine** Kopie je Mac-Benutzer, gemeinsam für alle Verbraucher:

```
~/Library/Application Support/KiraBridge App Adapters/KBAAPhotos.app
```

Verbraucher bekommen den Pfad als Einstellung (Atlas: `APPATLAS_PHOTOS_HELPER`); er steht in keiner
Karte und keinem Beleg. KiraBridges Installer, Sicherung und Entfernen verwalten diesen Ordner
nicht. Ob KiraBridge ihn übernimmt, ist nicht entschieden.

Gebaut am 2026-12-24 aus dem Release-Paket, nicht aus dem Arbeitsstand, und **nicht gestartet**:

| Nachweis | Wert |
|---|---|
| Release | v0.5.0, Commit `d251c6e5431373f2687f9afbe721bfe74ed3ef16` |
| Wheel SHA-256 | `a8b83f4187c31fbb8cd6d2444e55d0d2fb8ee1b4481b413aafa99d6c2fa6fb43` |
| `KBAASourceSHA` (= `source_hash()`) | `b1946b61e8afebea028fdc1b4070e4ef1ea71c90cef52092d5a8cdeb55ddd922` |
| `execution_fingerprint` | `332b00c52b20432bc6f226c4c6c9166ea22b72f08f7fec020d4df6d2813b2455` |
| Programm SHA-256 | `d1da60b67ed2eec0f3df7108f6d918432d44a009d315464ee8681617a12cdba1` |
| CDHash | `278418a1cee9c90975f2ca9d06a28d8e8ce1bc86` |
| Signatur | „Apple Development“, Hardened Runtime; `codesign --verify --strict` ok |
| Signaturanforderung | wie beim Build mit erteilter Fotos-Freigabe (gleiche Prüfsumme) |
| Umgebung | macOS 15.7.4, x86_64, Swift 6.0 |

Programm-Prüfsumme und CDHash gelten nur für genau diesen Build. Die vorhandene Freigabe gilt auch
für diese Kopie: `status` meldete am 2026-12-24 `authorized`.
Das Zertifikat läuft am 2027-12-12 ab. Ohne Notarisierung ist die App nur für diesen Mac gedacht.

Prüfen ohne Start und ohne Fotos-Zugriff:

```sh
APP="$HOME/Library/Application Support/KiraBridge App Adapters/KBAAPhotos.app"
codesign --verify --strict "$APP"
/usr/libexec/PlistBuddy -c 'Print :KBAASourceSHA' "$APP/Contents/Info.plist"
```

Neu bauen (nur nach geänderten Quellen, `helper_outdated`): denselben Befehl wie unter
„Einrichten“ mit dem Ordner oben, aus dem Paket der neuen Version.

## Operationen

| Operation | Recht | Parameter | Beleg |
|---|---|---|---|
| `status` | read | – | Adapter live |
| `request_access` | consent | – | Adapter live |
| `album_assets` | read | `album`, `limit` (≤500) | Adapter live |
| `asset` | read | `id`, `hashes` | Adapter live |
| `export` | write | `id`, `path` (darf nicht existieren), `version` | Adapter live |
| `album_create` | write | `name` | Adapter live |
| `album_add` | write | `album`, `ids` | Adapter live |
| `import` | write | `files` (nur Bilder), `album` | Adapter live |
| `set_favorite` | write | `id`, `favorite` | Adapter live (setzen und aufheben) |
| `edit` | write | `id`, `image` (gleiche Pixelgröße, noch unbearbeitet) | Adapter live |
| `revert` | destructive | `id` (verwirft **alle** Bearbeitungen) | Adapter live |
| `delete_assets` | destructive | `ids` (≤100, nie „alle eines Albums“) | Adapter live |
| `delete_album` | destructive | `album` (Fotos bleiben) | Adapter live |

„Adapter live“: am 2026-12-24 über diesen Adapter ausgeführt.

- Lesend am Testalbum (11 Bilder): gelistet, Prüfsumme eines Originals gleich der des Exports,
  unbekannte id `rejected`/`target_missing`.
- Schreibend an zwei selbst angelegten Bildern ([`photos_adapter.py`](../tests/native/macos/photos_adapter.py),
  Bericht und Dialoge in [`evidence/photos-adapter`](../tests/native/macos/evidence/photos-adapter)):
  alle Prüfungen bestanden, danach Bilder und Album gelöscht. macOS fragt je einmal für die Fotos
  und für das Album; die Bilder liegen 30 Tage unter „Zuletzt gelöscht“.

Danach kamen in 0.5.0 Abweisungen vor der Änderung und die Beachtung der Drehung dazu; der
Schreiblauf wurde damit nicht wiederholt.

Die GitHub-Prüfung auf macOS übersetzt und signiert die Hilfs-App (ad hoc); sie startet sie nicht.
Der vorherige Prototyp: [`experiments/photokit-probe`](../experiments/photokit-probe/README.md).

`ids` und `album` sind der PhotoKit-`localIdentifier` (gleich der AppleScript-id).

## Ergebnisse

- `unavailable`: sicher nichts geschehen (Hilfs-App fehlt/veraltet, keine Freigabe).
- `rejected`: Ziel fehlt oder Parameter unzulässig; kein anderer Weg.
- `unknown`: unklar. **Nach einem Zeitablauf läuft die Hilfs-App weiter**; ein später bestätigter
  Dialog wirkt noch. Nicht wiederholen.
- `unknown` + `declined_by_user`: Dialog abgelehnt; kein anderer Weg (ungeprüft).

## Grenzen

- Ändern, Zuordnen und Löschen nur bei eigenen, normalen Alben; geteilte und synchronisierte
  Alben werden abgewiesen (ungeprüft).
- Nur Bilder; Videos, Live Photos (nur der Fotoanteil), RAW und geteilte Mediatheken ungeprüft.
- Nur lokal vorhandene Originale; aus iCloud wird nichts nachgeladen.
- Titel und Stichwörter bietet PhotoKit nicht; dafür bleiben die Apple-Event-Wege.
- Keine Ordner und kein Entfernen aus einem Album (noch nicht belegt).
- Die bisherigen JXA-Wege (`from_atlas_route`) bleiben unverändert; es gibt keinen automatischen
  Wechsel zwischen beiden.
