<p align="center">
  <img src="docs/images/readme-banner.png" alt="ESP of the Beholder: a torchlit stone panel with the emerald-eyed gate beside Eye of the Beholder running on the handheld">
</p>

<h3 align="center">The classic Gold Box–era dungeon crawlers, reborn as a touchscreen handheld.</h3>

<p align="center">
  <a href="https://www.nullmethod.com/esp-of-the-beholder/"><b>⚔️ Open the installer</b></a>
  &nbsp;·&nbsp;
  <a href="https://www.nullmethod.com/esp-of-the-beholder/#guide">📜 Field guide</a>
  &nbsp;·&nbsp;
  <a href="https://docs.waveshare.com/ESP32-P4-WIFI6-Touch-LCD-5">🛠️ The hardware</a>
</p>

---

**ESP of the Beholder** turns a Waveshare ESP32-P4 five-inch touchscreen into a dedicated handheld for **Eye of the Beholder** and **Eye of the Beholder II: The Legend of Darkmoon** (DOS). It runs ScummVM's engine for these games on the ESP32-P4, adds controls designed for fingers and boots straight into your adventure. Flash it from your browser, put your own game files on a microSD card and step into the sewers of Waterdeep.

<p align="center">
  <img src="docs/images/selector.png" width="49%" alt="Choose Your Quest boot screen with Eye of the Beholder and Eye of the Beholder II tiles">
  <img src="docs/images/splash.png" width="49%" alt="ESP of the Beholder boot splash loading Eye of the Beholder II">
</p>

<p align="center">
  <img src="docs/images/eob2-forest.png" width="70%" alt="A party of four in the forest outside Darkmoon in Eye of the Beholder II, with on-screen movement arrows and the battery indicator">
  <br><sub>Into the forest of Darkmoon in Eye of the Beholder II: hold an arrow to keep walking</sub>
</p>

## ✨ Features

### Built for touch

- **Tap to fight, hold to grab.** Tap a weapon hand to attack or use an item, or long-press it to pick the item up. Tap a portrait to open the inventory, or long-press it to swap party positions.
- **Big movement arrows that repeat.** The on-screen arrows respond across the whole compass block. Hold one to keep walking or turning.
- **Optional swipe pad.** Switch **Camp → Preferences → Movement** to **Swipe pad**, then flick up, down, left or right to step and turn.
- **Native on-screen keyboard.** Name your heroes and saves on a keyboard drawn in the game's own style, with **HIDE**, **DEL** and number keys.
- **Touch-ready menus.** Character creation, spell memorizing and prayer, Yes/No prompts and dialogue choices all respond to a single tap. Save and load lists add ▲/▼ page buttons.
- **Tap the compass for the map.** It opens a full-screen automap with **Up**, **Down** and **Back** buttons for browsing the floors you've explored.
- **Clean screen.** The mouse pointer stays hidden; only a held item follows your finger.

| ![Native on-screen keyboard naming a fighter in Eye of the Beholder](docs/images/keyboard.png) | ![The same keyboard naming a save in Eye of the Beholder II](docs/images/eob2-keyboard.png) |
|:---:|:---:|
| On-screen keyboard in Eye of the Beholder | …and in Eye of the Beholder II |
| ![Swipe pad replacing the movement arrows](docs/images/swipe-pad.png) | ![Full-screen automap with Up, Down and Back buttons](docs/images/automap.png) |
| Optional swipe pad | Compass automap with touch buttons |

### Pick up where you left off

- **Choose Your Quest.** Every boot opens a game selector. **Tap** a game to continue your last save, or **hold** it to start from the title screen.
- **Game auto save.** Your progress is saved every two minutes and appears as **Autosave** at the top of the Load menu. Turn it on or off in **Camp → Preferences**.
- **Your saves live on the card.** Saves are kept on the microSD card in `beholder/saves/`, so they survive firmware installs and move with the card to another handheld. They are ordinary ScummVM saves: copy them to or from desktop ScummVM to keep playing on a computer. See [Where saves live](docs/boot-ux.md#where-saves-live).
- **Bring your party to EOB II.** Both games share the save folder, so a new EOB II game can transfer your party from an EOB I save or its final save. No import prompts interrupt either game.
- **Quit to title.** **Camp → Game Options → Quit Game** returns to the game's title screen without restarting the handheld.

| ![Preferences menu with Volume, Game auto save and Movement settings](docs/images/preferences.png) | ![Load menu with the Autosave row first and page buttons](docs/images/load-autosave.png) |
|:---:|:---:|
| Handheld settings in Camp → Preferences | Autosave row and ▲/▼ page buttons |

### Easy to install

- **Flash from Chrome or Edge.** The [web installer](https://www.nullmethod.com/esp-of-the-beholder/) writes the firmware over USB at up to 921600 baud and checks your board before it writes anything.
- **Update keeps your settings.** **Update** replaces only the firmware, leaving settings in place. **First-time install** sets up a fresh handheld. Saves are on the microSD card either way; the first boot after updating from an older release copies saves from the handheld to the card.
- **Your games stay yours.** The firmware contains no game data. It reads your own DOS game files from the microSD card and never writes to them; it writes only inside the card's `beholder/` folder.

### Sights and sounds

- Sharp 1280×720 landscape presentation on the five-inch panel.
- Game sound through the board's speaker header, with **Volume** in **Camp → Preferences**.

## 🗺️ Quick start

1. **Get the board.** You need the [Waveshare ESP32-P4-WIFI6-Touch-LCD-5](https://docs.waveshare.com/ESP32-P4-WIFI6-Touch-LCD-5), a microSD card and a USB-C cable. A speaker on the board's speaker header adds sound.
2. **Flash it.** Open the [installer](https://www.nullmethod.com/esp-of-the-beholder/) in desktop Chrome or Edge, plug into the board's **USB TO UART** port and choose **First-time install**. Use **Update** for later releases.
3. **Add your games.** Copy each DOS game into its own folder under `games/` on the microSD card, for example `games/EOB/` and `games/EOB2/`.
4. **Play.** Pick a quest, roll a party and save early. The [field guide](https://www.nullmethod.com/esp-of-the-beholder/#guide) covers the controls.

## 📚 Learn more

| Guide | What's inside |
|---|---|
| [Touch controls](docs/touch-controls.md) | Every gesture, the swipe pad and the compass automap |
| [On-screen keyboard](docs/touch-keyboard.md) | How the native keyboard works and where it appears |
| [Boot splash and game selector](docs/boot-ux.md) | Continue-or-title behavior, quitting, save tracking and where saves live |
| [Development guide](docs/build.md) | Start here for builds, tests, flashing and installer development |
| [ScummVM source](docs/scummvm.md) | The vendored engine and its [downstream changes](docs/scummvm-downstream.md) |
| [Architecture](docs/decisions.md) and [serial protocol](docs/serial-protocol.md) | Design boundaries and the host/device protocol |

The roadmap lives in [issue #22](https://github.com/gregose/esp-of-the-beholder/issues/22).

## ⚖️ Credits and licenses

Project code is licensed under the [GNU GPL v3 or later](LICENSE). Powered by [ScummVM](https://www.scummvm.org/) (GPLv3-or-later), vendored at `v2026.4.0`. The installer uses Espressif's esptool-js and the Jacquard 24 and Jersey 25 fonts (SIL OFL 1.1). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for component licenses.

*Eye of the Beholder* and *Advanced Dungeons & Dragons* are trademarks of their respective owners. This is an unofficial fan project. No game data is included; bring your own copies of the DOS games.
