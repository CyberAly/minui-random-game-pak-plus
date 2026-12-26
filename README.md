# Random Game Plus

An enhanced fork of Jose Diaz-Gonzalez's [`minui-random-game-pak`](https://github.com/josegonzalez/minui-random-game-pak) for MinUI and NextUI handhelds—adds an interactive game preview screen with cover art, instant re-rolling, optional NextUI RetroAchievements progress & filtering, console filtering, hidden games management, smarter ROM scanning, and a one-command build & deploy script.

> [!NOTE]
> **AI-Coded Enhancement Notice**
>
> **Random Game Plus** (`minui-random-game-pak-plus`) is an **AI-coded enhancement** built on top of [`josegonzalez/minui-random-game-pak`](https://github.com/josegonzalez/minui-random-game-pak) (upstream `v0.7.0`). All new features, scripts, and documentation in this fork were created with AI coding assistance and tested on real hardware. Full credit for the original pak concept, platform support, and `minui-presenter` goes to [Jose Diaz-Gonzalez](https://github.com/josegonzalez).

## Why Use This Version Over the Original?

The original `Random Game` pak (`minui-random-game-pak`) picks a random file from `/Roms` and immediately launches it. **Random Game Plus** keeps the same lightweight shell-script footprint while adding quality-of-life improvements:

- **Interactive Game Preview with Cover Art**: Before launching, displays the rolled game's title, system name, and box/cover art (if available) with a translucent pill overlay for readability.
- **Optional NextUI RetroAchievements Preview**: Automatically activates when RetroAchievements is enabled and authenticated in NextUI Settings (no separate login required, invisible no-op on MinUI or when RA is disabled/invalid):
  - Displays softcore progress (e.g. `RA: 34/50`), whether the game is cached in NextUI for offline play (`RA Offline Ready`, plus pending unsynced count from NextUI's offline ledger), cached achievement totals when offline (`RA: 50 Achievements`), `RA: Disconnected` when offline with no cached count, as well as `RA None` (no official set), `RA Incompatible ROM` (wrong region/version or untested dump), and `RA Unsupported` (unmatched ROM/hash).
  - If you press `A` (**PLAY**) on a game that requires an internet connection to earn achievements while offline or while Wi-Fi is disabled in NextUI Settings, warns you before launching (`A` to play anyway, `B` to exit to the main menu so you can enable/connect Wi-Fi—relaunching **Random Game Plus** returns directly to that same game).
  - Shows NextUI's native top-right hardware bar (Wi-Fi status, clock, and battery) so you can immediately tell if you're connected.
  - Uses a small static C helper (`ra-helper`, built with `rcheevos` + `libchdr` + `miniz`) for 100% ROM hashing parity with NextUI across cartridge, archive (`.zip`), arcade, and disc (`.chd`/`.cue`/`.iso`/`.pbp`) systems, with lazy per-roll caching and strictly read-only inspection of NextUI's `.ra/offline/` cache and ledger.
- **More Options & Filters Menu (`X`)**: Press `X` on the preview screen to open the **More Options** menu (powered by `minui-list`):
  - **Filters**: Use `UP`/`DOWN` to move between filter types, `LEFT`/`RIGHT` to cycle options within each filter, `A` (**SEARCH**) to immediately search with all selected options, `Y` (**RESET**) to reset selections back to `Any`, and `B` (**BACK**) to cancel:
    - **Console** (`Any` / populated console tags such as `GB`, `GBC`, `GBA`, `PS`, `SFC`): Only lists consoles that actually have unhidden ROMs on the device.
    - **RetroAchievements** (`Any` / `Required`, shown when RA is enabled in NextUI): Shuffles without repeats until finding a game with at least one official RetroAchievement, staying active for subsequent `Y` re-rolls and automatically falling back to local/NextUI caches if Wi-Fi is unavailable.
  - **Hide Game**: Permanently excludes the currently previewed game from future shuffles and immediately rolls another game. Hidden ROM paths are saved relative to the SD card root in `$USERDATA_PATH/<Pak Name>/hidden_games.txt`.
  - **Clear Hidden Games List**: Shown whenever at least one game is hidden (and also accessible via `X` on the `"All games are hidden."` screen). Opens a warning showing how many games will be unhidden and requires entering the `X` → `Y` → `A` button sequence to confirm (`B` cancels at any step), immediately restoring all hidden games and consoles to the shuffle pool.
- **Instant Re-roll & Cancel Controls**: Not in the mood for the picked game? Press `Y` to roll another game immediately, `X` to open **More Options**, or `B` to return to the menu—no more launching a game just to quit and re-open the pak.
- **Faster, Smarter ROM Scanning**:
  - Scans your `Roms/` directory **once** per session so re-rolling is near-instant (no repeated `find` scans or artificial startup delay).
  - Skips `*.disabled` folders and systems that don't have an installed emulator pak (`Emus/<PLATFORM>/<EMU>.pak` or `.system/<PLATFORM>/paks/Emus/<EMU>.pak`).
  - Filters out non-game files commonly stored alongside ROMs: artwork folders and images (`Imgs/*`, `.png`, `.jpg`, `.jpeg`, `.bmp`, `.webp`), metadata/databases (`.xml`, `.json`, `.db`), save files (`.sav`, `.srm`), hidden files, `.txt`, and `.log`.
- **Clean Titles & `map.txt` Support**: Reads MinUI `map.txt` files to display proper game names (especially helpful for arcade/MAME sets), falls back to stripping region/revision tags like `(USA)` and `[!]`, and cleans system folder names (e.g., `01) Game Boy Advance (GBA)` → `Game Boy Advance`).
- **Better Randomness & No Back-to-Back Repeats**: Uses `/dev/urandom` (with a deterministic fallback) instead of `(timestamp + PID) % total`, and avoids picking the exact same game twice in a row when re-rolling.
- **Built-in Multi-Transport Deploy Script (`scripts/deploy.sh`)**: Automatically fetches the matching `minui-presenter` and `minui-list` binaries for your platform, builds `ra-helper` (via local cross-compiler or Docker if available), and deploys directly from your computer via USB (ADB), Wi-Fi (SSH), or a mounted microSD card—plus built-in remote debug log viewing.

## Supported Platforms

| Platform ID | Device Aliases (`deploy.sh`) | Devices |
| --- | --- | --- |
| `tg5040` | `brick`, `brick-hammer`, `smart-pro`, `tsp` | TrimUI Brick, TrimUI Brick Hammer (formerly `tg3040`), TrimUI Smart Pro |
| `tg5050` | `smart-pro-s`, `tsps` | TrimUI Smart Pro S |
| `h700` | `anbernic`, `anbernic-h700` | Anbernic RG28XX, RG34XX, RG34XX SP, RG35XX Plus/2024/H/Pro/SP, RG40XX H/V, RG CubeXX, RG SP (NextUI on BaseOS) |
| `miyoomini` | `miyoo-mini`, `miyoo-mini-plus`, `mmp` | Miyoo Mini, Miyoo Mini Plus |
| `my282` | `miyoo-a30`, `a30` | Miyoo A30 |
| `my355` | `miyoo-flip`, `flip` | Miyoo Flip |
| `rg35xxplus` | `rg35xx-plus`, `rg35xx`, `rg34xx`, `rg40xx` | Anbernic RG-35XX Plus, RG-34XX, RG-35XX H, RG-35XX SP |

## Usage & Controls

On your handheld, open `Tools > Random Game Plus` (or whatever custom name you deployed it under). After a brief scan, a random game preview will appear:

| Button | Action |
| --- | --- |
| `A` | **PLAY** — Launch the selected game and add it to MinUI Recents |
| `Y` | **REROLL** — Pick another random game (respecting any active filters) |
| `X` | **OPTIONS** — Open the **More Options** menu (**Filters**, **Hide Game**, and **Clear Hidden Games List**) |
| `B` | **QUIT** — Exit back to the main menu |

**Cover art lookup:** The pak automatically checks `<rom_dir>/.media/<rom_name>.{png,jpg,jpeg}`, `<rom_dir>/.media/<rom_filename>.png`, `<rom_dir>/Imgs/<rom_name>.{png,jpg}`, and `<parent_dir>/.media/<rom_name>.{png,jpg}`. If no art is found, it falls back to a clean centered text layout.

---

## Quick Install (Prebuilt Release)

The easiest way to install **Random Game Plus** (no Docker, CMake, or cross-compilers needed) is to grab the latest prebuilt universal release archive—it already includes binaries for all 7 supported platforms (including TrimUI Brick / Brick Hammer / Smart Pro on `tg5040`) plus prebuilt `ra-helper` binaries for both `arm64` and `arm`.

1. Download **`Random.Game.Plus.pak.zip`** from the [Latest GitHub Release](https://github.com/CyberAly/minui-random-game-pak-plus/releases/latest).
2. Mount your MinUI/NextUI microSD card on your computer.
3. Extract the contents of `Random.Game.Plus.pak.zip` into `/Tools/<PLATFORM>/Random Game Plus.pak/` on your SD card (for TrimUI Brick / Brick Hammer / Smart Pro, use `/Tools/tg5040/Random Game Plus.pak/`).
4. Confirm that `/Tools/<PLATFORM>/Random Game Plus.pak/launch.sh` exists directly inside that folder (not nested inside an extra subfolder).
5. Safely eject the SD card, insert it into your handheld, and launch **`Tools > Random Game Plus`**.

> [!IMPORTANT]
> The installed folder name must end in `.pak` (for example, `Random Game Plus.pak`). If it appears as a nested folder under `Tools > Random Game Plus`, move its files up one level and make sure the folder ends with `.pak`.

---

## Building & Deploying from Source

The core pak is a POSIX shell script (`launch.sh`) paired with prebuilt [`minui-presenter`](https://github.com/josegonzalez/minui-presenter) and [`minui-list`](https://github.com/josegonzalez/minui-list) binaries and an optional static C helper (`src/ra-helper`) for NextUI RetroAchievements support. If `ra-helper` isn't built or you're on MinUI, the pak still runs cleanly without RetroAchievements.

### Prerequisites

- **All methods:** `git`, `curl`, and `bash` (built into macOS and Linux; use WSL or Git Bash on Windows)
- **RetroAchievements helper (`ra-helper`):**
  - **macOS (easiest, via Docker):** `brew install docker colima && colima start` (or OrbStack / Docker Desktop) — `scripts/deploy.sh` uses it automatically
  - **macOS (native, no Docker):** `brew install cmake messense/macos-cross-toolchains/aarch64-unknown-linux-gnu`
  - **Linux:** `sudo apt install build-essential cmake gcc-aarch64-linux-gnu gcc-arm-linux-gnueabihf` (or Docker)
- **USB (ADB) deploy:** Android Platform Tools (`adb`)
- **Wi-Fi (SSH) deploy:** `ssh` (built into macOS/Linux) and NextUI Pak Store's **SSH Server**
- **Building a standalone `.pak.zip` via `make`:** `make`, `jq`, `zip`, `cmake`, and ARM cross-compilers

### Step 1: Clone the Repository

```sh
git clone https://github.com/CyberAly/minui-random-game-pak-plus.git
cd minui-random-game-pak-plus
```

### Step 2: Deploy Directly with `scripts/deploy.sh` (Recommended for Development)

`scripts/deploy.sh` is the fastest way to build and install the pak onto your handheld from source. On its first run, it automatically downloads and caches the correct `minui-presenter` and `minui-list` binaries under `bin/<platform>/`, compiles `bin/<arch>/ra-helper` if a toolchain or Docker is available, stages only the needed files (`launch.sh`, `pak.json`, and your platform's binaries), and copies them to `/Tools/<PLATFORM>/Random Game Plus.pak/` on your SD card.

> [!TIP]
> By default, `scripts/deploy.sh` installs under `Tools > Random Game Plus` so it can sit alongside the original `Random Game` pak without overwriting it. Pass `--name "Random Game"` to any command below if you want to overwrite the original instead.

#### Option A: USB via ADB (Easiest for TrimUI Brick / Smart Pro on NextUI)

NextUI on `tg5040` devices enables ADB out of the box over the **bottom USB-C port** (not the top/back OTG port).

1. Install Android Platform Tools:
   - **macOS:** `brew install android-platform-tools`
   - **Ubuntu/Debian:** `sudo apt install adb`
2. Connect a data-capable USB-C cable to the **bottom** USB-C port of your powered-on handheld and verify it appears:
   ```sh
   adb devices
   ```
3. Build & deploy (replace `brick-hammer` with your device alias or platform ID from the table above):
   ```sh
   ./scripts/deploy.sh --device brick-hammer
   ```

*(If ADB stops responding after unplugging, reboot the handheld or run the **Restart ADB** pak from the Pak Store.)*

#### Option B: Wi-Fi via SSH

1. On your handheld, open **Pak Store**, install **SSH Server** (Dropbear), and enable it under `Tools > SSH Server`.
2. Check your handheld's IP address in NextUI's Wi-Fi settings.
3. Build & deploy (default NextUI credentials are `root` / `tina`, or `trimui` / `trimui`):
   ```sh
   ./scripts/deploy.sh --method ssh --ip <DEVICE_IP> --platform <PLATFORM>
   ```
4. *(Optional)* Copy your SSH public key once to skip password prompts on future deploys:
   ```sh
   cat ~/.ssh/id_ed25519.pub | ssh root@<DEVICE_IP> 'mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys'
   ```

#### Option C: Mounted microSD Card

1. Insert your MinUI/NextUI microSD card into your computer.
2. Build & deploy directly to the mounted card:
   - **macOS** (using the volume name shown in `/Volumes`, e.g., `NEXTUI`):
     ```sh
     ./scripts/deploy.sh --method local --storage NEXTUI --platform <PLATFORM>
     ```
   - **Linux** (using the full mount path):
     ```sh
     ./scripts/deploy.sh --method local --storage /media/$USER/NEXTUI --platform <PLATFORM>
     ```
3. Safely eject the SD card and put it back into your handheld.

#### Optional: Save Your Deploy Settings

To avoid retyping flags on every run, copy `.deploy.env.example` to `.deploy.env` (gitignored) and fill in your device details:

```sh
cp .deploy.env.example .deploy.env
```

CLI flags always override values in `.deploy.env`. Other handy flags include `--clean` (wipe the target `.pak` folder before copying), `--dry-run` (preview actions without changing anything), and `--help` (full option reference).

---

### Alternative: Build a Standalone `.pak.zip` Locally via `make`

If you want to build your own portable multi-platform `.pak.zip` archive locally, use the `Makefile`:

1. Download `minui-presenter` and `minui-list` for all supported platforms and compile `bin/arm64/ra-helper` + `bin/arm/ra-helper`:
   ```sh
   make build
   ```
2. Package the committed repository and binaries into `dist/Random Game Plus.pak.zip`:
   ```sh
   RELEASE_VERSION=1.0.0 make release
   ```
   *(Note: `make release` archives `HEAD` and updates the `version` field in `pak.json`. Run `git checkout -- pak.json` afterwards if you want to keep your working tree clean.)*
3. Install onto your SD card manually:
   - Mount your MinUI/NextUI SD card on your computer.
   - Extract `dist/Random Game Plus.pak.zip` into `/Tools/<PLATFORM>/Random Game Plus.pak/` on the SD card.
   - Confirm that `/Tools/<PLATFORM>/Random Game Plus.pak/launch.sh`, `/Tools/<PLATFORM>/Random Game Plus.pak/bin/<PLATFORM>/minui-presenter`, `/Tools/<PLATFORM>/Random Game Plus.pak/bin/<PLATFORM>/minui-list`, and `/Tools/<PLATFORM>/Random Game Plus.pak/bin/<ARCH>/ra-helper` exist.
   - Safely eject the SD card, insert it into your handheld, and launch `Tools > Random Game Plus`.

## Troubleshooting & Debug Logs

Every run writes a full trace log to your SD card at:

```text
$SDCARD_PATH/.userdata/$PLATFORM/logs/<Pak Name>.txt
```

If you deployed over ADB or SSH, you can inspect or stream logs directly from your computer:

```sh
# Print the latest debug log
./scripts/deploy.sh --logs-only

# Stream logs live while testing on the handheld
./scripts/deploy.sh --follow-logs
```

*(If you installed with a custom `--name`, pass the same `--name` flag when viewing logs.)*

## Credits & License

- Original project: [`josegonzalez/minui-random-game-pak`](https://github.com/josegonzalez/minui-random-game-pak) by Jose Diaz-Gonzalez
- UI presenter binary: [`josegonzalez/minui-presenter`](https://github.com/josegonzalez/minui-presenter)
- UI menu/list binary: [`josegonzalez/minui-list`](https://github.com/josegonzalez/minui-list)
- Licensed under the [MIT License](LICENSE).
