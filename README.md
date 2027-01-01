# hih-gui

English · [Deutsch](README.de.md)

**Everything that waits for your decision, on one page.** hih-gui is a small interface in the browser for the Hybrid Implementation Hypothesis (HIH): agents write briefs and propose architecture decisions (ADRs), you read, answer and approve them here.

![List of open decisions: accept an ADR, answer a question, approve two briefs](docs/images/tasks.png)

It runs locally next to your project, without a server and without loading anything from the internet. Open an entry, answer the question, decide:

![An open brief with its status and a question to answer](docs/images/decide.png)

All rules come from [hih-kit](https://github.com/ocenox/hih-kit). hih-gui reads and writes only through its store.

## Setup

hih-gui belongs in the same Python environment as hih-kit (0.12 or later). Both are installed from GitHub, they are not on PyPI:

```
.venv/bin/pip install "hih-kit @ git+https://github.com/ocenox/hih-kit.git" "hih-gui @ git+https://github.com/ocenox/hih-gui.git"
```

## Start

```
cd my-project
hih gui                                  # this project
hih gui ../project-a ../project-b  # several at once
```

| Option | Meaning |
|---|---|
| `--port 8790` | fixed port; without it 8790 or the next free one |
| `--host <address>` | also reachable from other machines, see "Security"; default is `127.0.0.1` |
| `--public-url https://hih.example.com` | address behind a reverse proxy, without a path; the printed link then uses it |
| `--user "<name>"` | name written into approvals; default is the Git user |
| `--no-browser` | do not open the browser |
| `--set-password` | set, change or (empty) remove an optional password |

**Over SSH:** at start, `hih gui` prints the matching tunnel command, for example `ssh -L 8790:127.0.0.1:8790 name@machine`. Then open the printed `localhost` link on your own machine.

## What you can do

- **My tasks:** proposed ADRs (first those that a HIH needs), open questions, questions and deviations from the implementation, approvals, acceptances. It also shows which accepted ADRs an agent still has to check against existing code and HIHs. You can accept several ADRs at once. The same list in the terminal: `hih inbox`.
- **ADRs:** read, edit title and text, change the status. A change to an accepted ADR is saved as a revision: the accepted version stays in force until you accept the new one.
- **HIHs:** read, answer open questions, reply to questions from the implementation, comment. Edit sections (as YAML) while the HIH is a draft or in review.
- **Status:** the list offers only transitions that the state machine allows a human, and names what is still missing. A complete draft can be approved directly; the step "in review" is then recorded as well. A reason is optional when you approve or accept, and required when you reject, send back or falsify.
- **Specification:** opens a new tab with what the code says about itself: purpose, rules and boundaries of its parts, linked with ADRs and HIHs, with gaps and search. It is built from the current files on every load (the same page as `hih docs --open`).

What you cannot do here: revise frozen HIHs, write implementation reports, create new ADRs or HIHs, commit to Git. The interface only changes files and shows what is not committed yet.

If someone else, such as an agent, has changed the file since you opened it, nothing is overwritten and you get a message.

The interface is in English. Your ADRs and HIHs are shown in the language they are written in.

## Security

- `hih gui` creates a link with a random token at every start. Whoever opens it is signed in; without the link there is no access. Link and session are valid until `hih gui` stops. The token comes after `#`, so it does not end up in proxy logs, and it disappears from the address bar once the page is open. To open a page directly, append it to the link: `…#token=<token>&to=/p/0/adr/ADR-0015` (or `/p/0/hih/<ID>`; `0` is the first project).
- **Rule for agents:** whoever starts the interface sees the link. An agent passes it on to the human, does not open it and decides nothing in the human's name. Nothing prevents this technically.
- For an additional barrier, set a password with `hih gui --set-password`. It replaces the link and is stored as a scrypt hash in `~/.config/hih/gui.json`. An empty entry removes it.
- `--host` makes the interface reachable in the network, unencrypted over HTTP, so use it only in a trusted network. For encryption, use a reverse proxy with `--public-url`.
- Nothing is loaded from other servers.

## Development

```
python3 -m venv .venv && .venv/bin/pip install -e ../hih-kit -e '.[dev]'
.venv/bin/pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

## License

[MIT](LICENSE), © HEPTAMS LIMITED. HeptaMS™ and Hepta Management System™ are trademarks of Hoyerperium Limited; the license does not cover them.

Third-party parts keep their own licenses: Montserrat font (SIL OFL 1.1, `src/hih_gui/static/fonts/OFL.txt`), symbols from ocenox-icons, some based on Lucide and Feather (`licenses/`).
