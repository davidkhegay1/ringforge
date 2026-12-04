# RingForge benchmarks

Measured on: x86_64, 2 CPU cores, Python 3.13.18

## Accuracy of marching tetrahedra

Exact volume (Pappus' theorem): **230.42 mm³**

| Grid step | Triangles | RingForge volume | Error | scikit-image MC error | Watertight | Time |
|---|---|---|---|---|---|---|
| 0.14 mm | 198,044 | 229.79 mm³ | -0.275 % | -0.326 % | ✅ | 0.18 s |
| 0.1 mm | 385,056 | 230.11 mm³ | -0.136 % | -0.160 % | ✅ | 0.33 s |
| 0.07 mm | 787,300 | 230.27 mm³ | -0.065 % | -0.076 % | ✅ | 0.84 s |
| 0.05 mm | 1,531,312 | 230.34 mm³ | -0.034 % | -0.041 % | ✅ | 1.81 s |

## Near-surface sampling (6-prong solitaire, 0.08 mm grid)

| Sampling | Grid points | Blocks evaluated | Time |
|---|---|---|---|
| everywhere | 9,866,568 | 100 % | 14.5 s |
| near the surface only | 9,992,192 | 39 % | 5.6 s |

Speed-up: **2.6×**, same inside/outside result at every grid point: yes

## Example rings (0.08 mm grid)

| Example | Metal | Volume | Weight | Stones | Triangles | Watertight | Build time |
|---|---|---|---|---|---|---|---|
| `bezel_pierced.ring` | gold14k | 301.9 mm³ | 3.95 g | 1 stone(s) = 0.47 ct | 846,112 | ✅ | 5.8 s |
| `channel.ring` | platinum950 | 360.2 mm³ | 7.46 g | 9 stone(s) = 0.27 ct | 877,864 | ✅ | 3.6 s |
| `four_prong.ring` | platinum950 | 169.4 mm³ | 3.51 g | 1 stone(s) = 0.43 ct | 544,124 | ✅ | 3.9 s |
| `grooves_to_voronoi.ring` | silver925 | 477.1 mm³ | 4.94 g | - | 1,137,972 | ✅ | 3.7 s |
| `hammered.ring` | silver925 | 304.1 mm³ | 3.15 g | - | 787,524 | ✅ | 4.2 s |
| `name_band.ring` | silver925 | 537.1 mm³ | 5.56 g | - | 1,167,380 | ✅ | 1.8 s |
| `solitaire.ring` | gold18k | 250.8 mm³ | 3.91 g | 1 stone(s) = 1.04 ct | 734,264 | ✅ | 7.5 s |
| `three_stone.ring` | gold14k | 383.9 mm³ | 5.02 g | 3 stone(s) = 0.90 ct | 893,064 | ✅ | 7.5 s |
