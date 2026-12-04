# RingForge progress

_Last updated: Dec 4, 2026_

## Status

**Feature-complete for submission** (deadline Dec 6, 2026 23:59; planned Dec 5).

| Part | Files | Status |
|---|---|---|
| SDF primitives and operations | `ringforge/sdf.py` | done (Nov 9, PR #1) |
| Grid sampling, near-surface sampling | `ringforge/grid.py` | done Dec 4 |
| Marching tetrahedra (own mesher) | `ringforge/marching.py` | done Dec 4 |
| Mesh checks, STL / GLB writers | `ringforge/mesh.py` | done Dec 4 |
| Gems (round brilliant, carat) | `ringforge/gems.py` | done Dec 4 |
| Settings: prong 4/6, bezel, channel | `ringforge/settings.py` | done Dec 4 |
| Patterns, morph, engraving, pierced | `ringforge/patterns.py` | done Dec 4 |
| Sizes (US / KR / JP / mm), metals | `ringforge/sizes.py` | done Dec 4 |
| Builder and manufacturing rules | `ringforge/ring.py` | done Dec 4 |
| `.ring` recipe language | `ringforge/recipe.py`, `examples/` | done Dec 4 |
| Merge: union, morph, breed | `ringforge/merge.py` | done Dec 4 |
| Thumbnail renderer | `ringforge/render.py` | done Dec 4 |
| Web app, command line | `app.py`, `ringforge/__main__.py` | done Dec 4 |
| Tests (91), CI, benchmarks | `tests/`, `benchmarks/` | done Dec 4 |
| README with images and GIF | `README.md`, `docs/` | done Dec 4 |

## Not done (from proposal v2)

Photo-merge analyzer, AI merge assistant, thickness heatmap, ring size from photo. Listed
under "Limitations and future work" in the README. Optional extras if time remains before
submission: thickness heatmap, AI merge assistant (both would only need to plug into the
existing recipe / builder).

## Known numbers

| Check | Value |
|---|---|
| Plain US 7 band 2.3 x 1.7 mm, 0.07 mm grid | 230.27 mm³ vs exact 230.42 (−0.065 %); scikit-image −0.076 % |
| 6-prong solitaire, 6.5 mm stone, 0.08 mm grid | 249.3 mm³, 3.88 g 18k, 1.04 ct, 730k triangles, watertight |
| Near-surface sampling speed-up (solitaire) | 3.7x (15.5 s -> 4.1 s), identical signs everywhere |
| All 7 examples | watertight, 1.5-6.4 s each |

## Decisions log

- Oct 28: idea chosen (RingForge), proposal v1.
- Nov 9: professor approved; asked for gem support -> engine switched to SDF; proposal v2
  (with AI merge assistant).
- Nov 9 - Dec 3: no work (only Stage 1.1 in PR #1).
- Dec 4: scope cut to a complete core for the deadline (photo merge, AI assistant,
  thickness heatmap, size from photo moved to future work). Mesher is marching
  tetrahedra (16 cases, no ambiguity, watertight by construction) instead of classic
  marching cubes. Korean sizes use the KS new gauge (= JIS): 14호 = 17.33 mm = US 7.
  Outside engraving runs the other way round from inside engraving so neither is mirrored.
