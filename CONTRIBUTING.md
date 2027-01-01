# Contributing

Bug reports and pull requests are welcome, in English or German. For larger changes, please open an issue first.

```
git clone https://github.com/ocenox/hih-gui.git
cd hih-gui
python3 -m venv .venv
.venv/bin/pip install "hih-kit @ git+https://github.com/ocenox/hih-kit.git" -e '.[dev]'
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/python -m pytest -q
```

- **No rules here.** hih-gui reads and writes only through the store of [hih-kit](https://github.com/ocenox/hih-kit).
- No JavaScript framework and no build step. The interface is in English; ADRs and HIHs are shown in their own language.
- Code, messages and identifiers are in English. Documentation exists in English and German; if you change one, change the other too, or say in the pull request that the translation is missing.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/).

By contributing you agree that your contribution is published under the license of this repository (MIT, see `LICENSE`).
