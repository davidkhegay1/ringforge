# 🎓 Jeweller's school

RingForge is a **trainer**: a safe place to try a ring idea, see what it would weigh and
cost, and learn why a workshop would say "this can't be made". These short lessons explain
the rules RingForge checks, with the numbers it uses. When you outgrow RingForge, the last
section says where to go next.

## 1. How a ring is made (lost-wax casting)

1. **Design** in CAD (or here) and export a closed 3D model (STL).
2. **Wax model**: printed in castable wax or resin (or carved by hand).
3. **Tree**: the wax is attached to a wax "tree" with sprues, the channels the metal will
   flow through.
4. **Investment**: the tree is put in a flask and covered with liquid plaster.
5. **Burnout**: the flask is heated to about 700 °C; the wax melts and burns away, leaving a
   hollow mould.
6. **Casting**: molten metal is poured or sucked into the mould (silver and gold at about
   1000 °C, platinum at about 1800 °C).
7. **Clean-up**: the plaster is broken off, sprues are cut, the ring is filed and sanded.
8. **Setting**: stones are set, prongs bent over, bezels pushed down.
9. **Polishing** (and plating for white gold).

Why it matters in RingForge: stones that sit in the wax during casting ("cast in place")
must survive steps 5 and 6. Diamond, sapphire, ruby, moissanite and cubic zirconia
usually do; emerald, opal, topaz, amethyst and tourmaline don't, and no stone survives
platinum casting.

## 2. Settings: how a stone is held

| Setting | What it is | Good for | Watch out |
|---|---|---|---|
| **Prong** (claw) | 4 or 6 metal wires that grip the stone | Lets the most light in; the classic solitaire | Prongs snag and bend; thin or silver prongs can open |
| **Bezel** | A metal rim around the whole stone | The most secure; protects soft stones | Hides the stone's edge; a bit less sparkle |
| **Flush** (gypsy) | Stone sunk into the band, metal hammered over its edge | Very durable, nothing sticks out | Only small, hard stones; the band must be thick enough |
| **Channel** | A row of stones between two metal walls | Rows of small stones along the band | Needs a wide, thick band; each stone needs its own seat |

RingForge's rules of thumb: a flush stone needs a band at least stone + 0.8 mm wide and
0.61 × stone + 0.4 mm thick; stones and holes keep 0.25 mm (0.4 mm next to a hole) of metal
between their seats.

## 3. Metals

| Metal | Precious metal | Density | Casting | Character |
|---|---|---|---|---|
| Sterling silver 925 | 92.5 % silver | 10.36 g/cm³ | ~1000 °C | Cheapest; soft, tarnishes |
| 14k gold | 58.5 % gold | 13.07 g/cm³ | ~1000 °C | Harder, everyday rings |
| 18k gold | 75 % gold | 15.58 g/cm³ | ~1050 °C | Richer colour, a bit softer |
| Platinum 950 | 95 % platinum | 20.7 g/cm³ | ~1800 °C | White, heavy, no tarnish |

The same design weighs twice as much in platinum as in silver: weight = volume × density.
RingForge shows every metal for your design under **₩ Price details and other metals**.
Minimum band thickness used here: 1.4 mm for silver, 1.2 mm for gold and platinum.

## 4. Stones: hardness and heat

Hardness is on the Mohs scale (1 talc ... 10 diamond). Everyday dust contains quartz
(7), so stones under 7 get scratched in a ring worn every day.

| Stone | Mohs | Survives cast-in-place? |
|---|---|---|
| Diamond (natural or lab-grown) | 10 | yes |
| Moissanite | 9.25 | yes |
| Sapphire, ruby | 9 | yes |
| Cubic zirconia | 8-8.5 | yes |
| Topaz | 8 | no |
| Emerald | 7.5-8 (brittle) | no |
| Tourmaline | 7-7.5 | no |
| Amethyst | 7 | no |
| Opal | 5.5-6.5 | no |

**Carats** are weight: 1 ct = 200 mg. RingForge computes the stone's real volume from its
facets and multiplies by the density: a 6.5 mm round diamond is about 59 mm³ × 3.52 mg/mm³
= 208 mg = 1.04 ct.

## 5. Beginner mistakes RingForge catches

| Mistake | What happens | RingForge rule |
|---|---|---|
| Band too thin | Bends, wears through, breaks when resized | ≥ 1.2 mm (gold), 1.4 mm (silver) |
| Seats too close | The metal between stones disappears | ≥ 0.25 mm, 0.4 mm next to a hole |
| Big head on a narrow band | The band bends under the head | Warning when the stone is > 3.2 × the band width |
| Holes or stones cut the band | It breaks at the weakest cross-section | Warning under 65 % of a plain band, error under 40 % |
| Soft stone in a daily ring | Scratched and dull | Warning under Mohs 7 |
| Heads on the palm side | Knocked all day | Warning beyond ±60° from the top |

Press **✨ Fix it for me** in the Design tab to see how each one can be solved.

## 6. Where to go next: professional tools

RingForge only makes rings, from parameters (no free sculpting). Real jewellery is drawn in
CAD programs that can model any shape. A rough map:

| Program | Kind | What it is good at | Closest thing in RingForge |
|---|---|---|---|
| **MatrixGold** | Jewellery CAD (built on Rhino) | Ready-made builders for heads, prongs, pavé, shanks; production models | Settings, band map, checks |
| **RhinoGold** | Jewellery plug-in for Rhino | Gem placement, settings, rings, rendering | Settings, stones anywhere |
| **3Design** | Parametric jewellery CAD | Every step can be changed later; stone setting tools | The `.ring` recipe (parameters you can edit) |
| **JewelCAD** | Classic jewellery CAD | Fast modelling of common jewellery shapes | Ring, band and setting parameters |
| **Rhino 3D, MoI** | General precise 3D (NURBS) | Exact curves and surfaces of any shape | The SDF engine underneath |
| **ZBrush** | Digital sculpting | Organic forms: leaves, animals, faces, textures | Vines, hammered and Voronoi textures |
| **Blender** | Free general 3D | Sculpting, rendering, animation | 3D preview; you must check meshes yourself |
| **Tinkercad** | Free, in the browser | First steps with simple shapes | The editor's band map |
| **Tripo AI and similar** | Image → 3D mesh with AI | Quick concept meshes from a photo | Inspiration & mixing (RingForge makes a checked recipe instead) |

What those programs can do that RingForge can't yet: any stone shape, pavé fields of
hundreds of stones, split and open shanks, free-form sculpting (moons, flowers, vein
patterns), photoreal rendering, and production details such as sprues and shrinkage.

What RingForge does that most of them don't: it explains every manufacturing problem in
plain words, fixes them for you, prices the ring in won, measures your finger from a photo
and tries the ring on, so you can learn what makes a ring "makeable" before you buy a CAD
licence.
