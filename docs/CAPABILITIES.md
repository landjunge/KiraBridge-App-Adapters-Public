# Fähigkeiten und Bedienwege

Erzeugt aus `src/kirabridge_app_adapters/capabilities.json` (`python -m kirabridge_app_adapters.capabilities`). Nicht von Hand ändern.

Quellen: operation catalog of KiraBridge; survey of installed Apple apps; KiraBridge App Atlas, dist/macos.

Die Namen der Apple-Fähigkeiten sind Gruppen über Atlas' `capability` je Aktion (`group_of`); Karten werden dafür nicht geändert.

Rückfall nur nach `unavailable`, nie nach `unknown`, `failed` oder `rejected`.

## Fähigkeiten mit mehreren Wegen

| Fähigkeit | Plattform | Bevorzugt | Automatischer Rückfall | Nur von Hand oder offen |
|---|---|---|---|---|
| `apps.list` | darwin | apps.list (existing) | – | – |
| `apps.list` | win32 | windows.app.list (existing) | – | – |
| `apps.launch` | darwin | apps.launch (existing) | – | – |
| `apps.launch` | win32 | windows.app.launch (existing) | – | – |
| `app.focus` | darwin | app.focus (existing) | – | – |
| `app.focus` | win32 | windows.app.focus (existing) | – | – |
| `file.copy` | darwin | macos.cp#copy-file (verified) | macos.ditto#copy-file (verified) | – |
| `directory.copy` | darwin | macos.cp#copy-directory (verified) | macos.ditto#copy-directory (verified) | – |
| `file.move` | darwin | file.move (existing) | – | macos.mv#rename-file (verified)<br>macos.com.apple.finder#script.move (verified) |
| `file.mkdir` | darwin | file.mkdir (existing) | – | macos.com.apple.finder#script.make.folder (verified) |
| `file.delete` | darwin | file.delete (existing) | – | from_atlas_route delete (System Events) (verified) |
| `archive.extract` | darwin | macos.ditto#extract-zip (verified) | – | macos.unzip#extract-all (verified) |
| `note.read` | darwin | macos.com.apple.notes#get.note.plaintext (verified) | – | accessibility.action + keyboard.* (candidate) |
| `note.write` | darwin | macos.com.apple.notes#script.make.note (verified) | – | accessibility.action + keyboard.* (candidate) |
| `reminder.manage` | darwin | macos.com.apple.reminders#* (verified) | – | EventKit (candidate)<br>accessibility.action + keyboard.* (candidate) |
| `event.manage` | darwin | from_atlas_route (Calendar) (verified) | – | EventKit (candidate)<br>accessibility.action + keyboard.* (candidate) |
| `contact.manage` | darwin | from_atlas_route (Contacts) (verified) | – | Contacts (candidate)<br>accessibility.action + keyboard.* (candidate) |
| `photo.library` | darwin | from_atlas_route (Photos albums) (verified) | – | macos.photos (PhotoKit helper) (verified)<br>accessibility.action + keyboard.* (candidate) |

## Die 119 KiraBridge-Operationen

Kein Werkzeug wird entfernt. „eigene“ heißt: ein Weg, nichts zu vereinheitlichen.

| Operation | Fähigkeit | Wege |
|---|---|---|
| `accessibility.action` | `accessibility.action` | eigene |
| `accessibility.inspect` | `accessibility.inspect` | eigene |
| `accessibility.inspect_metadata` | `accessibility.inspect` | eigene |
| `accessibility.press_metadata` | `accessibility.action` | eigene |
| `accessibility.set` | `accessibility.set` | eigene |
| `accessibility.status` | `accessibility.status` | eigene |
| `admin.execute` | `admin.execute` | eigene |
| `agent.execute` | `agent.execute` | eigene |
| `agent.status` | `agent.status` | eigene |
| `app.focus` | `app.focus` | 2 |
| `appcard.run` | `accessibility.action` | eigene |
| `apps.inspect` | `apps.inspect` | eigene |
| `apps.launch` | `apps.launch` | 2 |
| `apps.list` | `apps.list` | 2 |
| `apps.quit` | `apps.quit` | eigene |
| `capture.display` | `capture.display` | eigene |
| `capture.window` | `capture.window` | eigene |
| `clipboard.info` | `clipboard.info` | eigene |
| `clipboard.read` | `clipboard.read` | eigene |
| `clipboard.write` | `clipboard.write` | eigene |
| `connection.check` | `connection.check` | eigene |
| `etc.play_cue` | `admin.execute` | eigene |
| `etc.record_group` | `admin.execute` | eigene |
| `etc.select_channel` | `admin.execute` | eigene |
| `etc.select_group` | `admin.execute` | eigene |
| `file.delete` | `file.delete` | 2 |
| `file.image` | `file.image` | eigene |
| `file.list` | `file.list` | eigene |
| `file.mkdir` | `file.mkdir` | 2 |
| `file.move` | `file.move` | 3 |
| `file.read` | `file.read` | eigene |
| `file.write` | `file.write` | eigene |
| `files.abort` | `files.transfer` | eigene |
| `files.inventory` | `files.inspect` | eigene |
| `files.pause` | `files.transfer` | eigene |
| `files.prepare` | `files.prepare` | eigene |
| `files.status` | `files.inspect` | eigene |
| `files.transfer` | `files.transfer` | eigene |
| `fourallpass.section.open` | `fourallpass.section.open` | eigene |
| `fourallpass.show` | `fourallpass.show` | eigene |
| `fourallpass.vault.lock` | `fourallpass.vault.lock` | eigene |
| `handoff.answer` | `handoff.answer` | eigene |
| `handoff.decide` | `handoff.decide` | eigene |
| `handoff.inbox` | `handoff.inbox` | eigene |
| `handoff.issue` | `handoff.issue` | eigene |
| `handoff.reconcile` | `handoff.reconcile` | eigene |
| `handoff.start` | `handoff.start` | eigene |
| `handoff.status` | `handoff.status` | eigene |
| `keyboard.action` | `keyboard.execute` | eigene |
| `keyboard.chord` | `keyboard.execute` | eigene |
| `keyboard.control` | `keyboard.execute` | eigene |
| `keyboard.inspect` | `keyboard.inspect` | eigene |
| `keyboard.key` | `keyboard.execute` | eigene |
| `keyboard.profiles.delete` | `keyboard.profiles.manage` | eigene |
| `keyboard.profiles.get` | `keyboard.profiles.read` | eigene |
| `keyboard.profiles.list` | `keyboard.profiles.read` | eigene |
| `keyboard.profiles.put` | `keyboard.profiles.manage` | eigene |
| `keyboard.profiles.resolve` | `keyboard.profiles.read` | eigene |
| `keyboard.sequence` | `keyboard.execute` | eigene |
| `keyboard.shortcuts.discover` | `keyboard.shortcuts.read` | eigene |
| `keyboard.system_inventory` | `keyboard.inspect` | eigene |
| `keyboard.system_key` | `keyboard.execute` | eigene |
| `keyboard.text` | `keyboard.execute` | eigene |
| `logic.control` | `accessibility.action` | eigene |
| `logic.project_generate` | `file.write` | eigene |
| `logs.live` | `logs.live` | eigene |
| `mouse.click` | `mouse.click` | eigene |
| `mouse.move` | `mouse.move` | eigene |
| `mouse.scroll` | `mouse.scroll` | eigene |
| `notifications.post` | `notifications.post` | eigene |
| `notifications.status` | `notifications.status` | eigene |
| `observations.read` | `observations.read` | eigene |
| `overview.refresh` | `threaddesk.manage` | eigene |
| `platform.status` | `bridge.health` | eigene |
| `policy.inspect` | `policy.inspect` | eigene |
| `preferences.read` | `preferences.read` | eigene |
| `preferences.reset` | `preferences.reset` | eigene |
| `preferences.write` | `preferences.write` | eigene |
| `process.inspect` | `process.inspect` | eigene |
| `process.list` | `process.list` | eigene |
| `process.output` | `process.inspect` | eigene |
| `process.terminate` | `process.terminate` | eigene |
| `queue.control` | `task.cancel` | eigene |
| `session.catalog` | `session.inspect` | eigene |
| `session.close` | `session.input` | eigene |
| `session.focus` | `session.input` | eigene |
| `session.input` | `session.input` | eigene |
| `session.open` | `session.open` | eigene |
| `session.read` | `session.inspect` | eigene |
| `system.displays` | `system.displays` | eigene |
| `system.info` | `system.info` | eigene |
| `system.permission_request` | `system.permission_request` | eigene |
| `system.permissions` | `system.permissions` | eigene |
| `system.process` | `system.process` | eigene |
| `system.processes` | `system.processes` | eigene |
| `system.report` | `system.report` | eigene |
| `system.signal` | `system.signal` | eigene |
| `system.volumes` | `system.volumes` | eigene |
| `terminal.execute` | `terminal.execute` | eigene |
| `terminal.visible` | `terminal.execute` | eigene |
| `threaddesk.dynamic` | `threaddesk.manage` | eigene |
| `threaddesk.knowledge` | `threaddesk.knowledge` | eigene |
| `threaddesk.manage` | `threaddesk.manage` | eigene |
| `threaddesk.read` | `threaddesk.read` | eigene |
| `tollgate.admission.set_frozen` | `tollgate.admission.set_frozen` | eigene |
| `tollgate.admission.status` | `tollgate.admission.status` | eigene |
| `tollgate.budget.set_policy` | `tollgate.budget.set_policy` | eigene |
| `tollgate.budget.status` | `tollgate.budget.status` | eigene |
| `tollgate.worker_budget.set_limit` | `tollgate.worker_budget.set_limit` | eigene |
| `tollgate.worker_budget.status` | `tollgate.worker_budget.status` | eigene |
| `windows.app.focus` | `app.focus` | 2 |
| `windows.app.launch` | `apps.launch` | 2 |
| `windows.app.list` | `apps.list` | 2 |
| `windows.console.handoff` | `windows.console.handoff` | eigene |
| `windows.console.status` | `windows.console.status` | eigene |
| `windows.focus` | `windows.focus` | eigene |
| `windows.inspect` | `windows.inspect` | eigene |
| `windows.list` | `windows.list` | eigene |
| `workflow.stop` | `workflow.stop` | eigene |

## Die 55 Framework-Kandidaten

`in_use`: KiraBridge nutzt es bereits. `candidate`: möglicher besserer Weg, unbelegt. `not_needed`: ersetzt nichts. `new_capability`: nur bei neuem Bedarf.

| Framework | Stand | Fähigkeit | Grund |
|---|---|---|---|
| AVFAudio | new_capability | – | no existing operation to replace; only on a concrete need |
| AVFoundation | candidate | – | file content; today covered by command line cards where they exist |
| AVKit | new_capability | – | no existing operation to replace; only on a concrete need |
| AppIntents | not_needed | – | offers an app's own intents to the system; no verified way to call another app's intents directly |
| AppKit | in_use | `apps.launch` | native app and Python helpers: app control, pasteboard |
| AppleScriptKit | not_needed | – | same Apple event path the adapters already use (about 8 ms per call once running) |
| AppleScriptObjC | not_needed | – | same Apple event path the adapters already use (about 8 ms per call once running) |
| ApplicationServices | in_use | `accessibility.inspect` | AXUIElement behind accessibility and window operations |
| AudioToolbox | new_capability | – | no existing operation to replace; only on a concrete need |
| Automator | not_needed | – | same Apple event path the adapters already use (about 8 ms per call once running) |
| CloudKit | not_needed | – | own cloud containers only |
| ColorSync | new_capability | – | no existing operation to replace; only on a concrete need |
| Contacts | candidate | `contact.manage` | needs a signed app with a usage description |
| CoreAudio | in_use | – | audio and MIDI work outside these 119 operations |
| CoreBluetooth | new_capability | – | no existing operation to replace; only on a concrete need |
| CoreGraphics | in_use | – | input events and displays |
| CoreImage | in_use | – | native app |
| CoreMIDI | in_use | – | audio and MIDI work outside these 119 operations |
| CoreML | new_capability | – | no existing operation to replace; only on a concrete need |
| CoreMedia | new_capability | – | no existing operation to replace; only on a concrete need |
| CoreServices | in_use | – | application lookup |
| CoreWLAN | new_capability | – | no existing operation to replace; only on a concrete need |
| DiskArbitration | new_capability | – | no existing operation to replace; only on a concrete need |
| EventKit | candidate | `event.manage` | needs a signed app with a usage description |
| FileProvider | not_needed | – | extension points, not remote control of the app |
| FinderSync | not_needed | – | extension points, not remote control of the app |
| Foundation | in_use | – | native app; file operations use POSIX directory handles, keep them |
| IOKit | in_use | – | native app: displays, keys, system data |
| ImageCaptureCore | new_capability | – | no existing operation to replace; only on a concrete need |
| ImageIO | in_use | – | native app |
| MailKit | not_needed | – | extension points, not remote control of the app |
| MapKit | new_capability | – | no existing operation to replace; only on a concrete need |
| MusicKit | candidate | – | no music capability among the operations yet |
| NaturalLanguage | new_capability | – | no existing operation to replace; only on a concrete need |
| Network | new_capability | – | no existing operation to replace; only on a concrete need |
| OSAKit | not_needed | – | same Apple event path the adapters already use (about 8 ms per call once running) |
| OSLog | new_capability | – | no existing operation to replace; only on a concrete need |
| PDFKit | candidate | – | file content; today covered by command line cards where they exist |
| Photos | candidate | `photo.library` | adapter macos.photos exists; not built or consented in KiraBridge |
| QuickLook | new_capability | – | no existing operation to replace; only on a concrete need |
| QuickLookThumbnailing | new_capability | – | no existing operation to replace; only on a concrete need |
| SafariServices | not_needed | – | extension points, not remote control of the app |
| ScreenCaptureKit | in_use | `capture.window` | behind capture.* |
| ScriptingBridge | not_needed | – | same Apple event path the adapters already use (about 8 ms per call once running) |
| ServiceManagement | new_capability | – | no existing operation to replace; only on a concrete need |
| SoundAnalysis | new_capability | – | no existing operation to replace; only on a concrete need |
| Speech | new_capability | – | no existing operation to replace; only on a concrete need |
| SystemConfiguration | in_use | – | native app: displays, keys, system data |
| UniformTypeIdentifiers | in_use | – | native app |
| UserNotifications | in_use | `notifications.post` | behind notifications.* |
| VideoToolbox | new_capability | – | no existing operation to replace; only on a concrete need |
| Vision | new_capability | – | no existing operation to replace; only on a concrete need |
| VisionKit | new_capability | – | no existing operation to replace; only on a concrete need |
| WebKit | in_use | – | KiraBridge's own views only; does not control Safari |
| iTunesLibrary | candidate | – | no music capability among the operations yet |
