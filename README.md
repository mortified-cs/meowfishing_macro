# <img src="Meowfishing.png" width="56" alt=""> Meowfishing Macro

[**Download the multi-area branch**](https://github.com/mortified-cs/meowfishing_macro/archive/refs/heads/feature/multi-area-selling.zip) · [Branch install checks](https://github.com/mortified-cs/meowfishing_macro/actions/workflows/install.yml?query=branch%3Afeature%2Fmulti-area-selling)

To try this branch, extract the whole ZIP. Run **Install.cmd** on Windows or `bash Install.command` in the extracted folder on Mac. These installers use the usual app location and can replace a previous installation. The [published installer](https://github.com/AloeVeraZ/meowfishing_macro/releases/latest) and the app's update button still use upstream releases. Accepting an upstream update can replace this branch.

**F8** starts fishing in Roblox. **F9** stops. Switch away from the game to pause.

## Install the upstream release

For the upstream release, download **Meowfishing-Setup.cmd** once. The same file works on both systems and selects the native build automatically. You need an internet connection. Setup installs its own Python and libraries in your account. No separate Python install, administrator access or sudo is required.

| Device | How to run the downloaded file | Where to find the app |
| --- | --- | --- |
| Windows 10 or 11, x64 or ARM64 | Double-click **Meowfishing-Setup.cmd** | Start menu and optional desktop shortcut |
| macOS 14+, Apple Silicon or Intel | In Terminal run `bash ~/Downloads/Meowfishing-Setup.cmd` | `~/Applications/Meowfishing Macro.app` |

**Choose Yes at the desktop prompt** to add a shortcut with the fishing cat icon. Pressing Enter selects Yes. Choose No to skip it. If you already have a shortcut from setup, it keeps working after an update.

On Mac, allow **Accessibility** and **Screen Recording** for the app when prompted and reopen it. Keep the entire game on one display. Use **Fn+F8** and **Fn+F9** if your keyboard uses the function row for media controls. If macOS restricts key monitoring, use the panel buttons.

A 32-bit Windows shell on a 64-bit PC selects the native runtime. [Roblox requires 64-bit Windows](https://en.help.roblox.com/hc/en-us/articles/203312800-Computer-Hardware-Operating-System-Requirements), so setup stops on a 32-bit OS.

<details>
<summary>Install from a terminal without downloading by hand</summary>

Windows PowerShell

```powershell
$setup = Join-Path $env:TEMP ("Meowfishing-" + [guid]::NewGuid() + ".cmd")
curl.exe -fsSL -o $setup https://github.com/AloeVeraZ/meowfishing_macro/releases/latest/download/Meowfishing-Setup.cmd
if ($LASTEXITCODE -eq 0) { & $setup }
```

macOS Terminal

```bash
setup=$(mktemp) && curl -fsSL -o "$setup" https://github.com/AloeVeraZ/meowfishing_macro/releases/latest/download/Meowfishing-Setup.cmd && bash "$setup"
```

The readable [setup script template](package.py) checks the downloaded package against a pinned SHA-256 digest. The OS installers verify the standalone Python archive and use hashed package locks. For a source checkout, run `Install.cmd` on Windows or `bash Install.command` on Mac from the extracted folder.

</details>

## Start fishing

| Simple | Advanced |
| --- | --- |
| ![Simple controls](docs/Simple.png) | ![Advanced controls](docs/Advanced.png) |
| Stand by the water, point at a clear casting spot and press **F8**. Casting, hooking, reeling and collection repeat at that aim point. | Choose a shore in **Locations**. The macro adjusts the game view toward 16:9, travels, aims and recovers from misses. |

Simple leaves movement and camera controls alone. Press **F9** before changing aim or modes. **Activity** shows recent events. Leave Roblox visible, focused and unobstructed. The app stops when the game closes and does not reconnect to a disconnected server.

### Christmas mode

In **Simple** or **Advanced**, open **Fishing** and turn on **Christmas mode**. The switch starts off, works during a run and keeps its setting when you switch modes. The macro fishes for the first ten minutes of each hour on your computer's clock. After that it makes a short standby cast every five minutes until the next hour. Turn it off to resume continuous fishing. Simple keeps your chosen spot and aim throughout.

### Bite prompts

Both modes scan the entire Roblox game window on every rod. The macro checks the whole view for likely outlines, verifies their shapes at native resolution, and keeps watching near the last known float between scans. A line near the edge can still match when part of the search area falls outside the window. Keep the prompt visible and Roblox focused. It looks for the exclamation stem above an ordinary dot, gear or charm. The detector uses the outline and position of the lower symbol instead of relying on a particular rod name or icon color. It checks for a second matching frame before hooking a visible prompt. If the camera shifts, it can use the line to find the prompt again.

### Advanced options

**Open crates** keeps the loop going through crate prompts.

#### Auto sell every 10 fish

**Auto sell is off by default. A sale can permanently sell every eligible fish in your bag, including fish collected before you started.** Protect anything you want to keep. Stop fishing, select **Advanced → Locations**, then enable **Auto sell every 10 fish** in **Fishing**.

Every area has its own inland water and its own access to the ocean bay. Area selection controls Travel. The shore switch controls where the macro walks within that area.

| Area | Seller | Inland route | Ocean bay route |
| --- | --- | --- | --- |
| Town | Biscuit | Pond | Town dock |
| Creek Woods | Hazel | Creek | Creek Woods pier |
| The Marsh | Tansy | Marsh | Marsh boardwalk |
| The Beach | Biscuit in Town | Beach pond | Beach bay |
| Crystal Cave | Quartz | Cave pool | Walk still needs mapping |
| Ice Lake | Auto sell unavailable | Lake | Walk still needs mapping |

Choose where to fish in **Advanced → Locations** before pressing **F8**. Both switches start off.

- **Fish the ocean bay** uses the bay in the area you selected. The app remembers this preference separately for each area until you close it. The **Beach bay** shortcut opens the same route as selecting **The Beach** with its ocean switch on, without changing your saved Beach choice.
- **Best unlocked spot after selling** takes priority after a confirmed sale. The order is Crystal Cave pond, Beach pond, The Marsh bay, Creek Woods bay, Town bay. The first two are pond preferences. The macro checks Travel for a usable **Go** button or a confirmed current area. Ice Lake is excluded. The next sale uses the seller for the new area. Leave this switch off to keep returning to your selected area and shore.
- **Current spot** starts where you are. On a reset or local return, Travel identifies the area. **Use the local bay where mapped** selects that area's bay when the walk is available. Otherwise the macro uses its inland route. It cannot restore arbitrary coordinates.

The Town walk crosses the square and follows the hedge path. The Creek Woods and Marsh walks follow the road, turn right at the junction and check the approach to the pier. They look for the dock edge and clear water before starting the fishing loop. The Beach uses its existing shoreline landmarks. The automatic walks still need live testing.

#### What happens during a sale

- The counter advances on collected catch cards. Crates, missed casts and fish already in the bag do not advance it. F9 and F8 preserve progress in the open app. Turning the switch off resets it. Simple mode never sells.
- The macro checks the current area in Travel. It clicks the teal **Go** button or the gold quest **Go** button and verifies the landing before walking. Both shores of The Beach use **Town → Go** to reach Biscuit. If a required button stays unavailable, the macro stops.
- At a verified Town spawn the macro holds **W** for about two seconds to walk past the fountain. It then looks for Biscuit on the right and steers using the visible name or striped stall. The nearby **Talk** prompt is ignored.
- After Travel to Creek Woods or The Marsh, the camera looks straight down and zooms out to find Hazel or Tansy. If the quest banner covers Hazel’s coin, her name and nearby striped awning must both be visible. During a run it can reuse a successful overhead view to adjust the camera once on a later landing. It still needs a fresh sighting before following a vendor. Camera calibration and these visual references expire when you stop.
- In Crystal Cave the macro lines up at spawn facing the pond path and holds **D** toward Quartz until **Shop / Sell** appears. The coin can be offscreen. After the shop closes, it retraces that walk to a temporary view of the stone path, checks the stairs by Clover and verifies the glowing pond before casting. If it loses the route, it uses the normal Travel reset to return to the Cave. A Town stop during that reset is for Travel only.
- During the approach the macro holds movement keys while checking the screen. It releases them when the prompt appears, the target disappears, progress stalls, Roblox loses focus or you press **F9**. If a search ends cleanly without a prompt, it returns to shore and tries again after 10 more fish.
- Only a verified **Shop / Sell** prompt allows interaction. The macro clicks it first and tries **E** only if the click fails and the prompt remains. It verifies the open shop and uses **Select all** or **Add all**. The fish count and price in **SELLING** must match the blue-green **Sell … fish** button, including thousands separators. It rechecks on hover before clicking, waits for the tray to stay clear and verifies the shop closed. The Sold message can briefly cover the prompt, so the macro waits for it to reappear. An uncertain transaction stops the run.
- The area determines which seller to look for. Biscuit and Hazel have nameplate checks. Tansy uses the coin and green striped awning. The macro cannot verify a server credit directly. [Live gameplay checks](docs/selling-checks.md) are still needed for each approach and sale.

### If a route gets stuck

Advanced mode reads the Travel map again after a teleport. If it loses the route, cannot equip the rod, encounters a fishing error or repeatedly fails to catch anything, it travels through **Town** and back to your selected shore. **Activity** shows each attempt. Two attempts are available between catches. If both fail, the macro stops so it won't teleport indefinitely.

- **Creek woods** checks the bridge entrance before crossing. The **Beach bay** shortcut uses The Beach as its Travel destination.
- When fishing in **Town**, the reset goes through The marsh because the game disables travel to your current location.
- With **Current spot**, a reset identifies the area on Travel and uses the selected local shore. To stay at a specific location, choose it by name and leave **Best unlocked spot after selling** off.
- **F9** cancels recovery. Switching away from Roblox pauses input. Simple mode never travels. If a sale is interrupted with the tray open, check the shop before restarting.

### If the title screen returns

After at least one catch in an Advanced session, the macro checks for the game's title and **Play** button if the hotbar disappears. It verifies the screen again before clicking, tries at most twice and stops if the hotbar never returns. It never relaunches Roblox or clicks a Roblox disconnect prompt.

After Play, a named location sends you back to that shore. With **Current spot**, a respawn can put you in a different area. The macro checks the Travel map and uses that area's selected shore. Choose **The marsh** in Locations if you want to return there even after a respawn. Simple mode never clicks Play. Title recovery has been tested on simulated layouts and still needs a live title-screen test.

### Checking an auto sale

The macro clicks the **Shop / Sell** banner first. It only tries **E** if the shop failed to open and the same prompt remains visible. It looks for the shop panel, selects **Sell**, checks that the tray is empty, then uses **Select all** or **Add all**. Each control has up to three attempts.

The large blue-green **Sell … fish** button is at the bottom right. The count and price must match the **SELLING** header. The macro checks them again with the pointer over the button before clicking. A confirmation dialog must match the original count and price. The macro looks for a cleared tray on successive frames, checks for more eligible fish, verifies the shop has closed and checks for a decrease when the bag count is readable. It does not read your coin balance. If the result is uncertain, inspect the tray and inventory before pressing F8 again. **Activity** shows the last step.

With Auto sell enabled, the app saves a local event log for each sale attempt. It takes snapshots of the visible game area during the sale trip, from the Travel check through the shop interaction. Keep Roblox unobstructed. Overlays, chat and player names visible there may be included. No replay is uploaded. Simple mode and ordinary fishing do not record replays.

Open **Activity → Sale replays**, open the newest dated folder and double-click **index.html**. Use **Previous** and **Next** to check the click positions and the game's response. An attempt interrupted before the first game frame may have only an event log.

The app keeps the last three attempts, with up to 240 images per attempt. To remove a recording, delete its dated folder. You can also remove the entire Sales folder after closing the app.

- Windows stores the recordings in `%LOCALAPPDATA%\MeowfishingMacro\Sales`.
- macOS stores them in `~/Library/Application Support/MeowfishingMacro/Sales`.

## Updates and removal

The **MEOWFISHING** logo checks the latest stable GitHub release at startup and every six hours. It shows your installed version. Click the logo to check again or install an available update.

- **Green · Up to date** means the installed version is current.
- **Red · Update needed** means a newer version is available. Click and confirm to stop fishing, verify the installer against GitHub's SHA-256 digest, and install it. The app reopens without starting a fishing session. Press **F8** when ready.
- **Amber · Check failed** means the latest version could not be verified. Click to retry or wait for the next automatic check in 30 minutes.

Checks run in the background and do not send game screenshots or fishing logs. Installation requires your confirmation. If you still have a version before 1.5.0, run the [latest installer](https://github.com/AloeVeraZ/meowfishing_macro/releases/latest/download/Meowfishing-Setup.cmd) once to get the update button. Use the same installer to recover from a failed update.

On Mac, remove the optional Desktop link separately when uninstalling. On Windows, remove the app's shortcuts and its folder at `%LOCALAPPDATA%\Programs\MeowfishingMacro` to uninstall. On macOS, remove `~/Applications/Meowfishing Macro.app`. The Mac launcher writes startup errors to `~/Library/Logs/Meowfishing Macro.log`.

## Verification

The [running-baseline tag](https://github.com/AloeVeraZ/meowfishing_macro/tree/running-baseline) preserves the original Windows program and shoreline data byte for byte. The cross-platform release shares the fishing engine and adds a native macOS adapter. The macro uses visible game frames and keyboard and mouse input. Use it only where automation is allowed.

[GitHub Actions](https://github.com/AloeVeraZ/meowfishing_macro/actions/workflows/install.yml) exercises native installs, panel rendering, mode selection and shoreline loading on all four targets. Those checks do not run Roblox. Live fishing was tested on Windows x64. Gameplay on Windows ARM64 and macOS still needs live testing.

For maintainers, `python build_icons.py` compiles the SVG into PNG, ICNS and ICO resources using `resvg-py`. Running `python package.py v1.5.0` creates the universal launcher, application archive and checksums in `dist/`. Publish all three together under the matching tag. Update `setup.sha256` to the launcher's digest for the published-install check.
