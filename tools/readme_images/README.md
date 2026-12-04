# README images

How `docs/hero.png` and `docs/turntable.gif` were made. Not needed to use RingForge.

1. Build GLB files: `python -m ringforge examples/solitaire.ring --step 0.06 --out out`
2. In this folder: `npm install three@0.160.0` and `pip install playwright`
   (`npx playwright install chromium`), then serve it: `python -m http.server 8770`
3. `node shot.js hero.png 1020 680 '[["solitaire.glb","label",[-40,26,36],[0,3,0]]]' 340 3`
   (each item: GLB file, label, camera position, look-at point, optional up vector;
   copy the GLB files here first)
4. `node turntable.js solitaire.glb frames 36 420 52 20 3`, then join the frames into a GIF
   with Pillow.

Rendering uses three.js (MIT license) in headless Chromium.
