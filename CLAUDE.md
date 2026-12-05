# RingForge: rules for every Claude session

RingForge is David's Open Source Software term project: a web app that designs
manufacturable rings (bands, patterns, gemstones in prong / bezel / channel settings)
and exports watertight STL files, with weight, cost and carat estimates.
Deadline: Dec 6, 2026 23:59 (planned submission Dec 5). License: MIT.

## Start of every session

1. Read `PROGRESS.md`: current stage, what is done, what is next, known numbers.
2. Work only on the next unfinished stage unless David asks otherwise.

## How we work

- **Small steps.** Build one piece, run the tests, explain it, commit. Never one giant commit.
- **David must understand everything.** After each piece, explain it step by step with
  concrete numbers and an iteration table (or ask the `tutor` agent). He will be asked
  about this code by his professor.
- **End of every stage:** run the `geometry-verifier` and `code-reviewer` agents, fix what
  they find, then update `PROGRESS.md` and commit.
- **End of every session:** update `PROGRESS.md` (done / next / open problems) and push.
- **Before submission (and weekly as a dry run):** run the `submission-checker` agent.
- **Agents:** `code-reviewer`, `geometry-verifier`, `tutor` and `submission-checker` are
  defined in `.claude/agents/`. Claude Project cloud threads do not load that folder; there,
  run the same agent by starting a subagent whose instructions are the full text of
  `.claude/agents/<name>.md` (the part after the `---` header).
- **In a Claude Project thread:** work on the thread's own branch and open one pull request
  per piece of work, with `PROGRESS.md` updated in the same pull request. David reviews and
  merges it. Run one stage at a time, not parallel threads on the same files, so pull
  requests don't conflict.
- Commit messages: `area: what changed` (for example `engine: add marching cubes`), each
  ending with the Co-Authored-By trailer for Claude.

## Technical conventions

- Python 3.10+. Units are millimetres everywhere. Coordinates: finger axis = x, ring
  circle in the y-z plane, top of the ring (where the stone sits) at +z.
- Engine: signed distance fields (negative inside, positive outside), combined with
  min / max / smooth-min, turned into triangles with our own marching tetrahedra
  (`ringforge/marching.py`, a marching-cubes variant).
  Gemstones are exact convex polyhedra and are exported separately from the metal.
- Every exported metal mesh must be watertight with positive volume (tested).
- Layout: `ringforge/` (package), `tests/`, `benchmarks/`, `docs/` (images, GIFs),
  `examples/` (`.ring` recipes and sample STLs), `app.py` (web UI; `--smoke` builds one
  ring and exits), `prototypes/` (early experiments, kept for history).

## Own code vs. libraries

- Written in this repo: SDF primitives and operations, marching tetrahedra, gem polyhedra and
  seat cutters, settings, mesh checks, volume, STL writer, patterns, recipe language,
  merge / evolve, photo analyzer, AI merge assistant (prompt, validate-and-retry loop,
  change view), thickness analysis.
- Allowed libraries: NumPy, SciPy (convex hull), Pillow, OpenCV (image loading and basic
  filters), Gradio, three.js, pytest, Anthropic Python SDK (optional: AI merge assistant
  and photo style description). scikit-image and trimesh only in tests, as independent
  references.
- AI features (bring your own key): the API key comes from the user only: the app's
  password field (kept in that browser tab's memory) or the `ANTHROPIC_API_KEY` /
  `GEMINI_API_KEY` environment variable / `.env` in the repository root. Claude and Google
  Gemini (free tier, REST via the standard library) are both supported; the key's prefix
  picks the service. It is never written to disk,
  recipes or logs. Every AI answer must pass the recipe parser before it reaches the engine. The
  app must work fully without a key. Tests use a fake model and never call the real API.
- Anything adapted from elsewhere gets a source comment AND an entry in the README
  References. Never copy code from GPL projects (for example JewelCraft) into this MIT repo.
- Never commit API keys (`.env` is git-ignored) or user-uploaded photos.
