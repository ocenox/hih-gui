# hih-gui

[English](README.md) · Deutsch

**Alles, was auf deine Entscheidung wartet, auf einer Seite.** hih-gui ist eine kleine Oberfläche im Browser für die Hybride Implementierungshypothese (HIH): Agenten schreiben Vorgaben und schlagen Architekturentscheidungen (ADRs) vor, du liest, beantwortest und entscheidest sie hier.

![Liste der offenen Entscheidungen: einen ADR annehmen, eine Frage beantworten, zwei Vorgaben freigeben](docs/images/tasks.png)

Sie läuft lokal neben deinem Projekt, ohne Server und ohne etwas aus dem Internet zu laden. Eintrag öffnen, Frage beantworten, entscheiden:

![Eine geöffnete Vorgabe mit Status und einer Frage zum Beantworten](docs/images/decide.png)

Alle Regeln kommen aus [hih-kit](https://github.com/ocenox/hih-kit). hih-gui liest und schreibt nur über dessen Store.

## Einrichtung

hih-gui gehört in dieselbe Python-Umgebung wie hih-kit (0.12 oder neuer). Beide werden von GitHub installiert, auf PyPI liegen sie nicht:

```
.venv/bin/pip install "hih-kit @ git+https://github.com/ocenox/hih-kit.git" "hih-gui @ git+https://github.com/ocenox/hih-gui.git"
```

## Start

```
cd my-project
hih gui                                  # dieses Projekt
hih gui ../project-a ../project-b  # mehrere auf einmal
```

| Option | Bedeutung |
|---|---|
| `--port 8790` | fester Port; ohne Angabe 8790 oder der nächste freie |
| `--host <address>` | auch von anderen Rechnern erreichbar, siehe „Sicherheit“; Standard ist `127.0.0.1` |
| `--public-url https://hih.example.com` | Adresse hinter einem Reverse Proxy, ohne Pfad; der ausgegebene Link verwendet sie dann |
| `--user "<name>"` | Name, der in Freigaben eingetragen wird; Standard ist der Git-Benutzer |
| `--no-browser` | den Browser nicht öffnen |
| `--set-password` | optionales Passwort setzen, ändern oder (leer) entfernen |

**Über SSH:** Beim Start gibt `hih gui` den passenden Tunnel-Befehl aus, zum Beispiel `ssh -L 8790:127.0.0.1:8790 name@machine`. Danach den ausgegebenen `localhost`-Link auf dem eigenen Rechner öffnen.

## Was möglich ist

- **„My tasks“:** vorgeschlagene ADRs (zuerst die, die eine HIH braucht), offene Fragen, Rückfragen und Abweichungen aus der Umsetzung, Freigaben, Abnahmen. Außerdem steht dort, welche angenommenen ADRs ein Agent noch gegen bestehenden Code und HIHs prüfen muss. Mehrere ADRs lassen sich auf einmal annehmen. Dieselbe Liste im Terminal: `hih inbox`.
- **„ADRs“:** lesen, Titel und Text bearbeiten, den Status ändern. Die Änderung an einem angenommenen ADR wird als Überarbeitung gespeichert: Die angenommene Fassung gilt weiter, bis du die neue annimmst.
- **„HIHs“:** lesen, offene Fragen beantworten, auf Rückfragen aus der Umsetzung antworten, kommentieren. Abschnitte (als YAML) bearbeiten, solange die HIH ein Entwurf oder in Prüfung ist.
- **„Status“:** Die Liste bietet nur Übergänge an, die der Zustandsautomat einem Menschen erlaubt, und nennt, was noch fehlt. Ein vollständiger Entwurf kann direkt freigegeben werden; der Schritt „in review“ wird dann mit aufgezeichnet. Eine Begründung ist beim Freigeben und Abnehmen optional, beim Ablehnen, Zurückgeben und Falsifizieren Pflicht.
- **„Specification“:** öffnet einen neuen Tab mit dem, was der Code über sich selbst sagt: Zweck, Regeln und Grenzen seiner Teile, verknüpft mit ADRs und HIHs, mit Lücken und Suche. Die Seite wird bei jedem Laden aus den aktuellen Dateien erzeugt (dieselbe Seite wie bei `hih docs --open`).

Was hier nicht geht: eingefrorene HIHs überarbeiten, Umsetzungsberichte schreiben, neue ADRs oder HIHs anlegen, in Git committen. Die Oberfläche ändert nur Dateien und zeigt, was noch nicht committet ist.

Hat jemand anderes, etwa ein Agent, die Datei seit dem Öffnen geändert, wird nichts überschrieben und es erscheint eine Meldung.

Die Oberfläche ist auf Englisch. ADRs und HIHs werden in der Sprache angezeigt, in der sie geschrieben sind.

## Sicherheit

- `hih gui` erzeugt bei jedem Start einen Link mit einem zufälligen Token. Wer ihn öffnet, ist angemeldet; ohne den Link gibt es keinen Zugang. Link und Sitzung gelten, bis `hih gui` beendet wird. Das Token steht hinter `#`, landet also nicht in Proxy-Logs, und es verschwindet aus der Adresszeile, sobald die Seite offen ist. Um direkt eine Seite zu öffnen, hängst du sie an den Link an: `…#token=<token>&to=/p/0/adr/ADR-0015` (oder `/p/0/hih/<ID>`; `0` ist das erste Projekt).
- **Regel für Agenten:** Wer die Oberfläche startet, sieht den Link. Ein Agent gibt ihn an den Menschen weiter, öffnet ihn nicht und entscheidet nichts im Namen des Menschen. Technisch verhindert das nichts.
- Als zusätzliche Hürde lässt sich mit `hih gui --set-password` ein Passwort setzen. Es ersetzt den Link und wird als scrypt-Hash in `~/.config/hih/gui.json` gespeichert. Eine leere Eingabe entfernt es.
- `--host` macht die Oberfläche im Netzwerk erreichbar, unverschlüsselt über HTTP, deshalb nur in einem vertrauenswürdigen Netzwerk verwenden. Für Verschlüsselung einen Reverse Proxy mit `--public-url` verwenden.
- Von anderen Servern wird nichts geladen.

## Entwicklung

```
python3 -m venv .venv && .venv/bin/pip install -e ../hih-kit -e '.[dev]'
.venv/bin/pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

## Lizenz

[MIT](LICENSE), © HEPTAMS LIMITED. HeptaMS™ und Hepta Management System™ sind Marken der Hoyerperium Limited; die Lizenz umfasst sie nicht.

Teile von Dritten behalten ihre eigenen Lizenzen: Schrift Montserrat (SIL OFL 1.1, `src/hih_gui/static/fonts/OFL.txt`), Symbole aus ocenox-icons, einige davon auf Basis von Lucide und Feather (`licenses/`).
