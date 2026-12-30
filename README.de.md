<p align="center"><a href="README.md">English</a> &nbsp;|&nbsp; <strong>Deutsch</strong></p>

# KiraBridge App Adapters

<p align="center"><a href="https://github.com/landjunge/KiraBridge-App-Adapters-Public/archive/refs/heads/main.zip">Quellcode herunterladen (ZIP)</a></p>

## Einstieg

**Ein technischer Bedienweg sollte nicht für jedes Werkzeug neu entwickelt werden müssen.**

App Adapters ist die gemeinsame Schnittstellenbibliothek für [App Atlas](https://github.com/landjunge/KiraBridge-App-Atlas/blob/main/README.de.md) und [KiraBridge](https://github.com/landjunge/KiraBridge/blob/main/README.de.md). Atlas entdeckt und prüft Bedienwege. KiraBridge nutzt die geprüften Wege zur Ausführung. Die Bibliothek stellt dafür versionierte Adapter bereit, mit denen beide Werkzeuge dieselben technischen Funktionen verwenden können.

## Was ist bereits verfügbar?

- Der plattformübergreifende Kern und die Schnittstellenbeschreibungen sind im Quellcode verfügbar. Die geprüften macOS-Adapter umfassen unter anderem Apple Events und die Ermittlung von App-Funktionen; weitere Wege werden erforscht.
- Nicht jede recherchierte Schnittstelle ist implementiert oder praktisch abgenommen. Die technische Referenz unterscheidet Fähigkeiten, Voraussetzungen und Prüfstand.
- Die Bibliothek erteilt keine zusätzlichen Zugriffsrechte. Die ausführende Anwendung und das Betriebssystem bestimmen die tatsächlichen Freigaben.

## Einbindung in KiraBridge

KiraBridge liefert die Bibliothek nicht als festen Bestandteil seines Installers mit. Sie wird im passenden Python-Umfeld oder als Modul im KiraBridge-App-Karten-Verzeichnis eingerichtet. Atlas und KiraBridge verwenden dieselbe Ausführung für unterstützte Apple-Events-Routen. Der Fingerabdruck des tatsächlich verwendeten Adaptercodes gehört zum Kartenprüfbeleg. Bei abweichendem Stand muss die betroffene Aktion erneut geprüft werden. [Konkrete KiraBridge-Integration](https://github.com/landjunge/KiraBridge/blob/main/docs/APP-CARDS.md)

## Installation und erste Schritte

Python ab 3.11. Dies ist eine technische Bibliothek, keine eigenständige Desktop-App. Der Quellcode ist als ZIP oder über Git verfügbar; Atlas verwendet die öffentliche Bibliothek mit einer festgelegten Version.

```sh
uv sync
uv run kirabridge-app-adapters --help
uv run kirabridge-app-adapters catalog
```

## Dokumentation und Mitmachen

- [Ausführliche technische Referenz, Schnittstellen und bisherige Prüfstände](README-TECHNICAL.de.md)
- [Hinweise zu Drittbestandteilen](THIRD_PARTY_NOTICES.md)
- [KiraBridge Family](https://github.com/landjunge/KiraBridge-Family#readme)

Beiträge zur Erweiterung der Adapter, Schnittstellenrecherche, Praxistests, Fehlerberichte und Verbesserungen sind willkommen. [Aufgaben und Fehler](https://github.com/landjunge/KiraBridge-App-Adapters-Public/issues).

## Lizenz

**Netzwerkpunkt Personal Use License 1.0 — individuelle Source-available-Lizenz.**

Private, nicht geschäftliche Nutzung ist kostenlos erlaubt, einschließlich Installation, privater Anpassungen und privatem Self-Hosting. Interner Firmeneinsatz, berufliche Nutzung, Weiterverkauf und kostenpflichtige Dienste benötigen eine vorherige schriftliche Erlaubnis oder gesonderte Lizenz. Es gibt keine allgemeine Weiterverteilungserlaubnis.

Maßgeblich ist die [vollständige Lizenz auf Deutsch mit englischer Übersetzung](LICENSE). Dies ist keine Open-Source-Standardlizenz. Bereits eingeräumte Rechte historischer Fassungen bleiben erhalten.
