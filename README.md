<p align="center"><strong>English</strong> &nbsp;|&nbsp; <a href="README.de.md">Deutsch</a></p>

# KiraBridge App Adapters

<p align="center"><a href="https://github.com/landjunge/KiraBridge-App-Adapters-Public/archive/refs/heads/main.zip">Download source code (ZIP)</a></p>

## Start here

**The same technical control path should not have to be implemented twice.**

App Adapters is the shared interface library for [App Atlas](https://github.com/landjunge/KiraBridge-App-Atlas#readme) and [KiraBridge](https://github.com/landjunge/KiraBridge#readme). Atlas discovers and checks control paths. KiraBridge uses the checked paths to execute actions. The library provides versioned adapters so both tools can use the same technical functions.

## What is available today?

- The cross-platform core and interface descriptions are available in the source. Checked macOS adapters include Apple Events and app function discovery; additional control methods are being investigated.
- Not every researched interface is implemented or practically verified. The technical reference distinguishes capabilities, prerequisites and test status.
- The library grants no extra access rights. Actual permissions depend on the executing application and the operating system.

## Integration with KiraBridge

KiraBridge does not bundle this library in its ordinary installer. It is installed in the appropriate Python environment or as a module in the KiraBridge app-card directory. Atlas and KiraBridge use the same execution implementation for supported Apple Events routes. The card evidence includes a fingerprint of the actual adapter code; affected actions must be rechecked when it changes. [Actual KiraBridge integration (German)](https://github.com/landjunge/KiraBridge/blob/main/docs/APP-CARDS.md)

## Installation and first steps

Python 3.11 or later. This is a technical library, not a standalone desktop application. Source code is available as a ZIP or through Git; Atlas uses a pinned version of the public library.

```sh
uv sync
uv run kirabridge-app-adapters --help
uv run kirabridge-app-adapters catalog
```

## Documentation and contributions

- [Detailed technical reference, interfaces and previous test evidence (German)](README-TECHNICAL.de.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)
- [KiraBridge Family](https://github.com/landjunge/KiraBridge#the-kirabridge-family)

Contributions to adapter development, interface research, practical testing, bug reports and improvements are welcome. [Tasks and issues](https://github.com/landjunge/KiraBridge-App-Adapters-Public/issues).

## License

**Netzwerkpunkt Personal Use License 1.0 — custom source-available terms.**

Private, non-business use is free, including installation, private modifications and private self-hosting. Internal business or professional use, resale and paid services require prior written permission or a separate license. No general redistribution permission is granted.

See the [full German license and English translation](LICENSE); the German text governs. This is not a standard open-source license. Previously granted historical rights remain intact.
