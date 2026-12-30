# Integration fixture agent instructions

This repository is an isolated test consumer, not a product. For normal test tasks modify only app.py and tests/test_app.py, as authorised by the issue. No edits to workflows, repository settings, credentials, protection, or Central pins. Keep the fixture deterministic and quick. Run `python -m unittest discover -s tests -v`. Never push directly to main, force-push, bypass native protection, publish credentials, or access production repositories. Only trusted Central publication may publish AI branches. Report actual evidence, not assumed outcomes. Fixture infrastructure maintenance uses a separate owner-approved PR.

Every PR that implements an issue must carry a closing keyword in its body — Fixes #<n> (or Closes/Resolves) — so GitHub auto-closes the issue on merge. A PR implementing several issues lists a keyword per issue. Linking without a keyword leaves implemented issues open.
