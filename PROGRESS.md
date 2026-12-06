# RingForge progress

_Last updated: Dec 6, 2026, 22:30 (submission)_

## Status

Deadline Dec 6, 2026 23:59 KST; planned submission Dec 6 around 20:00 (repo URL + source
zip on E-class).

**Scope (David, Dec 4 19:52):** main functions are finger measurement (Korean size only),
a 3D ring editor with an instant "can it be made?" check for ordinary people, an
approximate price, and reference-photo analysis with style mixing. BYOK hybrid for AI
(Dec 4 20:09): no key -> free built-in analysis, key -> Claude.

| Part | Files | Status |
|---|---|---|
| SDF primitives and operations | `ringforge/sdf.py` | done (Nov 9, PR #1) |
| Grid sampling, near-surface sampling | `ringforge/grid.py` | done Dec 4 |
| Marching tetrahedra (own mesher) | `ringforge/marching.py` | done Dec 4 |
| Mesh checks, STL / GLB writers (+ vertex colours) | `ringforge/mesh.py` | done Dec 4 |
| Gems (round brilliant, carat, 10 materials) | `ringforge/gems.py` | done Dec 4 |
| Settings: prong 4/6, bezel, flush, channel | `ringforge/settings.py` | done Dec 4 |
| Patterns, morph, engraving, pierced | `ringforge/patterns.py` | done Dec 4 |
| Several stones and holes anywhere, rules, builder | `ringforge/ring.py` | done Dec 4 |
| Can-it-be-made checks (rules + cross-sections) | `ringforge/checks.py` | done Dec 4 |
| Price range in won | `ringforge/pricing.py` | done Dec 4 |
| Editor band map | `ringforge/bandmap.py` | done Dec 4 |
| Finger size (homography, snapping, thread) | `ringforge/finger.py` | done Dec 4 |
| Reference photos (built-in / Claude), AI mix | `ringforge/reference.py` | done Dec 4 |
| `.ring` recipe language (stone/hole lines) | `ringforge/recipe.py`, `examples/` | done Dec 4 |
| Merge: union, morph, breed | `ringforge/merge.py` | done Dec 4 |
| Web app: Editor, Finger size, Recipe, Mix designs, How it works | `app.py` | done Dec 4 |
| Tests (158), CI, benchmarks | `tests/`, `benchmarks/` | done Dec 5; +7 on Dec 6 |
| Dec 6 night (David's feedback) | finger, reference, engine, app | KS size rule, Gemini key, wavy band, vines, tourmaline, photos in AI mix |
| README (new features, BYOK, changes from proposal, screenshots) | `README.md` | done Dec 5; submission-checker fixes Dec 6 |

## Next

1. Done Dec 5 01:00-02:00: code-reviewer (14 findings, all fixed) and geometry-verifier
   (all checks pass; only stale numbers), benchmarks refreshed, how_it_works.md updated.
2. Done Dec 6: submission-checker dry run (no F risk, ~2 points at risk); README fixes
   (real CLI output, test install line, key via environment variable, synthetic-image
   captions, commit-timing note).
3. Test with David's real photos: finger + bank card, 2-4 reference rings (photos are
   never committed). Test the AI mix with David's own key on his computer.
4. Source zip (`git archive`) (`git archive`) and the cheat sheet
   for the professor's questions.
5. Stretch only if everything else is done: try-on on a hand photo.

## Dec 6 night: David's feedback

- Finger size: a 56 mm thread is 13호 in Korean shops (KS table: 호 = circumference − 43),
  RingForge said ~15.5호 (it used C/π as the ring diameter). Fixed for photo and thread.
- Finger photo gave 26호 and then a bare "Error" on re-upload: could not reproduce here
  (several formats tried). Added readable errors, tighter snapping limits and a fallback to
  the raw clicks if snapping changes the width by > 4 %. Waiting for David's photo and the
  terminal traceback.
- AI mix ignored "leaves / wavy / green gem": it only saw recipe text, and the engine had
  no wavy band, leaves or green stone. Now: photos go to the AI, `wave`/`waves`, raised
  `vines` pattern, `tourmaline`, coloured stones, and a "Not possible:" line for what the
  engine can't build (raw crystals, marquise stones, crescent moons).
- David asked for free AI: Google Gemini (free tier for the Flash text models; image
  generation has no free tier) added as a second key option, auto-detected by the `AIza`
  prefix, via REST with the standard library. Not yet tested with a real key.

## Dec 6 morning: trainer for beginners (David's direction)

- Oval, marquise and emerald cuts with outline-following prongs and bezels; cut and
  length/width in the editor; the AI knows them.
- "Fix it for me" (autofix.py), try-on on the hand photo (tryon.py), metal comparison,
  "why jewellers care / in pro CAD" on every check, Jeweller's school tab.
- English UI whatever the browser language; new design; iPhone HEIC photos; oval finger
  model (C = 0.95 pi w; David's photo -> 12-13호, thread 13호).
- code-reviewer: 9 findings on the Dec 6 changes, all fixed. 173 tests.

## Open problems

- The built-in photo analysis is reliable for metal colour only; stones and texture are
  guesses (honestly labelled in the app and README). Not measured on real labelled photos.
- The AI paths (Claude and Gemini) were tested only with fake models (no key here); David
  can test Gemini for free.
- No real 3D print.

## Known numbers

| Check | Value |
|---|---|
| Plain US 7 band 2.3 x 1.7 mm, 0.07 mm grid | 230.27 mm³ vs exact 230.42 (−0.065 %); scikit-image −0.076 % |
| 6-prong solitaire, 6.5 mm stone | 1.04 ct (rule of thumb 1.02 ct) |
| Near-surface sampling speed-up (solitaire, 0.08 mm) | 2.6x (14.5 s -> 5.6 s, 39 % of blocks), identical signs everywhere (was 3.7x before the multi-stone refactor: bigger safety margin) |
| All 8 examples at 0.08 mm | watertight, 1.8-7.5 s; solitaire 250.8 mm³ = 3.91 g 18k |
| Editor preview (0.14 mm grid) | about 2 s per change, ~230k triangles |
| Finger photo, synthetic 17.00 mm finger, clicks 2-3 px off | 17.32 mm without snapping, 16.98 mm with snapping |
| Korean size | d = 13.0 + (호 − 1) / 3 mm; 13호 = 17.00 mm, 14호 = 17.33 mm |
| Metal prices (Dec 1, 2026) | 18k 136,600 won/g, 14k 106,548, Pt950 67,184, silver925 2,203 |

## Decisions log

- Oct 28: idea chosen (RingForge), proposal v1.
- Nov 9: professor approved; asked for gem support -> engine switched to SDF; proposal v2
  (with AI merge assistant).
- Nov 9 - Dec 3: no work (only Stage 1.1 in PR #1).
- Dec 4 (day): complete core engine, recipe language, merge/evolve, app, README.
  Mesher is marching tetrahedra (16 cases, no ambiguity, watertight by construction)
  instead of classic marching cubes. Korean sizes use the KS new gauge (= JIS).
- Dec 4 19:52: re-scoped to editor + checks + price + finger size + reference mixing; KR
  sizes only in the UI. Live camera AR judged unrealistic for the deadline.
- Dec 4 20:09: hybrid BYOK for the AI features; key only from the UI field (memory only)
  or ANTHROPIC_API_KEY / .env; never stored.
- Thickness heatmap replaced by the cross-section strength check (fine details such as
  letters and channel bridges are not structural; the band's cross-section is).
- From Dec 4 evening, commits are authored by David Khegay with the Co-Authored-By line
  (earlier ones show Claude as the author; disclosed in the README).
