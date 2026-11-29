# Boot splash and game selector (#71)

The firmware draws its own boot screens before ScummVM starts:

1. **No colour bars.** Both boards clear their framebuffers to black and keep the
   backlight off until the first intentional frame (the splash) is presented.
2. **Splash.** A project-owned "ESP of the Beholder" image with build info and a
   "Powered by ScummVM" credit, shown as soon as the display is ready.
3. **Game selector.** A touch-first screen listing the supported games (EOB1
   and EOB2). Games whose data is not found on the SD card are greyed out with
   "Not found on SD card". Tapping an available game starts ScummVM on that game.

A resume record (#68) still skips the selector. A deliberate quit
(title menu Quit) clears the resume record and restarts to the selector.

## Boot artwork asset spec

All artwork is **project-original**. Never commit official box art, publisher
logos, game screenshots or anything extracted from game files. Greg's
`games/` directory on the SD card is read-only user data.

### Files

| File | Size (px) | Purpose |
|---|---|---|
| `assets/boot/splash.png` | 320x200 | Boot splash: project logo/title art |
| `assets/boot/selector.png` | 320x200 | Selector background, incl. header art |
| `assets/boot/tile-eob.png` | 120x150 | EOB1 tile ("Eye of the Beholder") |
| `assets/boot/tile-eob2.png` | 120x150 | EOB2 tile ("Eye of the Beholder II") |

Tile file names use the ScummVM game id (`tile-<gameid>.png`). A future game
adds `tile-<gameid>.png` plus one row in the game table
(`main/game_catalog.c`). Swapping art means replacing the committed PNGs only;
the build converts them (see [Tooling](#tooling)).

### Pixel format and palette rules

- Exact sizes above, non-interlaced PNG, 8-bit depth.
- Either indexed colour (PNG colour type 3, at most 256 palette entries) or
  RGB/RGBA with at most 256 distinct colours. Alpha, if present, must be 255
  everywhere: no transparency.
- Each PNG has its own palette; files do not need to share one.
- The build converts every colour to RGB565 (5/6/5 bits). Colours that differ
  only in their low bits merge, so avoid subtle gradients that rely on them.
- The screens are drawn in game coordinates (320x200) and scaled by the board
  with the game's placement: 1152x720 centred on the Waveshare's 1280x720
  landscape surface, 768x480 on the Sunton's 800x480 panel. Black letterbox
  bars fill the rest. Nearest-neighbour scaling (3.6x and 2.4x) makes uneven
  pixel widths, so prefer pixel-art shapes at least 2 px wide.

### Firmware-drawn colours

The firmware draws text, frames and grey-outs with these fixed colours. Pick
backgrounds that contrast with them:

| Use | RGB |
|---|---|
| Text (build info, captions) | `#F0E0B0` parchment |
| Text shadow (1 px right/down) | `#000000` |
| Selection frame | `#E0B040` gold |
| Unavailable caption | `#A09080` |

### Splash layout (320x200)

- Art area: y 0–163. Put the "ESP of the Beholder" logo and boot art here.
- **Build-info band: y 164–199 (36 px), full width.** Keep it dark (for
  example below 25% luminance) and low-detail. The firmware draws three
  centred lines of 5x8 text at y 166, 177 and 188:
  1. board name, e.g. `Waveshare ESP32-P4-WIFI6-Touch-LCD-5`;
  2. `build <rev12>[ vendor-dirty] <YYYY-MM-DD> IDF <version>`;
  3. `Powered by ScummVM <tag>`.
  Lines are at most 64 characters (5 px advance).
- Do not draw build info, version numbers or the ScummVM credit into the art.

### Selector layout (320x200)

- **Header art: y 0–25.** Title lettering for the selector ("Choose your
  quest" or similar) belongs in the art; the firmware draws nothing here.
- **Tile slots** (art from `tile-<gameid>.png`, 120x150 each):
  - slot 1 at x 28–147, y 31–180;
  - slot 2 at x 172–291, y 31–180.
- **Selection frame:** 3 px wide, drawn by the firmware just outside the
  selected tile (x 25–150 or 169–294, y 28–183). Keep the background around
  the tiles plain enough for the gold frame to read.
- **Caption band: y 186–199.** The firmware centres one 8 px line under each
  tile at y 189: the game title, or `Not found on SD card` in the unavailable
  colour. Keep this band dark and plain.
- The rest of the background (x 0–24, 151–168, 295–319 between y 26 and 185)
  is decorative.

### Tile rules (120x150)

- The tile is box-art style: the game's title lettering and a key scene,
  reimagined in the project's style. The title lettering is art, not firmware
  text.
- **Safe zone:** keep lettering and key detail inside x 6–113, y 6–143 (6 px
  margin). The edges may be cropped visually by the frame on some panels.
- **Unavailable games:** the firmware draws the tile in greyscale at about 45%
  brightness. Make sure the title lettering still reads in that state (strong
  luminance contrast, not colour-only contrast).

### Placeholders

Until the final art lands, the committed PNGs are programmatic placeholders
(flat colours and the 5x8 bitmap font), regenerated with:

```sh
python3 -m tools.boot_assets placeholders --out-dir assets/boot
```

Replacing a placeholder with final art needs no code change.
