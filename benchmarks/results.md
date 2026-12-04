# RingForge benchmarks

Measured on: x86_64, 2 CPU cores, Python 3.13.18

## Accuracy of marching tetrahedra

Exact volume (Pappus' theorem): **230.42 mm³**

| Grid step | Triangles | RingForge volume | Error | scikit-image MC error | Watertight | Time |
|---|---|---|---|---|---|---|
| 0.14 mm | 198,044 | 229.79 mm³ | -0.275 % | -0.326 % | ✅ | 0.15 s |
| 0.1 mm | 385,056 | 230.11 mm³ | -0.136 % | -0.160 % | ✅ | 0.31 s |
| 0.07 mm | 787,300 | 230.27 mm³ | -0.065 % | -0.076 % | ✅ | 0.70 s |
| 0.05 mm | 1,531,312 | 230.34 mm³ | -0.034 % | -0.041 % | ✅ | 1.72 s |

## Near-surface sampling (6-prong solitaire, 0.08 mm grid)

| Sampling | Grid points | Blocks evaluated | Time |
|---|---|---|---|
| everywhere | 9,830,160 | 100 % | 15.5 s |
| near the surface only | 9,992,192 | 28 % | 4.1 s |

Speed-up: **3.7×**, same inside/outside result at every grid point: yes

## Example rings (0.08 mm grid)

| Example | Metal | Volume | Weight | Stones | Triangles | Watertight | Build time |
|---|---|---|---|---|---|---|---|
| `bezel_pierced.ring` | gold14k | 290.2 mm³ | 3.79 g | 1 × 5 mm = 0.47 ct | 839,448 | ✅ | 3.9 s |
| `channel.ring` | platinum950 | 360.0 mm³ | 7.45 g | 9 × 2 mm = 0.27 ct | 877,484 | ✅ | 3.2 s |
| `four_prong.ring` | platinum950 | 168.1 mm³ | 3.48 g | 1 × 5 mm = 0.43 ct | 538,708 | ✅ | 2.7 s |
| `grooves_to_voronoi.ring` | silver925 | 468.7 mm³ | 4.86 g | - | 1,126,076 | ✅ | 3.0 s |
| `hammered.ring` | silver925 | 301.9 mm³ | 3.13 g | - | 788,232 | ✅ | 3.7 s |
| `name_band.ring` | silver925 | 537.1 mm³ | 5.56 g | - | 1,167,408 | ✅ | 1.5 s |
| `solitaire.ring` | gold18k | 249.3 mm³ | 3.88 g | 1 × 6.5 mm = 1.04 ct | 730,160 | ✅ | 6.4 s |
