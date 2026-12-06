# Contributing

Bug reports and small, focused pull requests are welcome. For a larger change, please open an issue
first so the approach can be agreed on before you write the code. Report security problems
privately, as described in [SECURITY.md](SECURITY.md).

## Ground rules

- The core stays standard-library only and runs on Python 3.9 and later. An optional feature may
  import a third-party package lazily, and everything else must keep working without it.
- Hooks run on every prompt and on every matching tool call. Keep them fast, and keep `hook route`
  silent when nothing matches.
- Never print or store a secret value. Findings are reported as `path:line`, kind and a SHA-256 prefix.
- `init` must not overwrite existing files, and must not write `env` or `model` keys into project
  settings.
- Templates and generated text are in English; keep the Turkish support in the tokenizer and the
  parsers working (the tests cover it).

## Running the tests

```bash
python -m unittest discover -s tests -v
```

CI runs the same command on Linux (Python 3.9, 3.11, 3.12 and 3.13) and on Windows (Python 3.12).

## Pull requests

- One topic per pull request, with a test for every behavior change.
- Say in the description what you ran to verify the change, and what it printed.
- Plain commit messages; the prefixes `feat:`, `fix:`, `docs:` and `test:` are preferred.
