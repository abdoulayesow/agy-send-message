# Contributing

Bug reports and pull requests are welcome. For anything larger than a fix, open an issue first.

1. Test: `python3 -I tests/test_edge.py` (offline, no agy needed) must pass, and `python3 -I tests/test_install.py` if you
   change the scripts. GitHub runs it on every pull request.
2. Keep it small: one Python file, standard library only, Python 3.8 or newer (GitHub tests its default version only).
3. A behaviour change needs a test, and an update of [docs/PROTOCOL.md](docs/PROTOCOL.md) and the
   [CHANGELOG](CHANGELOG.md).
4. Say what you tested live, and with which agy version. Leave out tokens, account data and private conversations.

Rules for changing the code: [AGENTS.md](AGENTS.md#changing-this-repository). Security model:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#security-model).
