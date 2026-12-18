# Multi-area selling in Roblox

Use this checklist on a server where automation is allowed. Automated tests use synthetic observations. They cannot establish where a seller stands, whether a particular prompt belongs to that seller, or whether coins reached the account.

## Before testing

1. Install from the extracted feature branch. Keep Roblox visible and unobstructed on one display. On macOS, allow Accessibility and Screen Recording.
2. Protect all valuable fish. **Select all can sell older eligible fish too.** Use a small, expendable inventory. Record the eligible count, protected count and coin balance.
3. In **Advanced → Fishing**, check the initial off state. In **Locations**, confirm the seller shown for each area. Verify The Beach and Bay show Biscuit in Town. The switch should be unavailable for Ice Lake and Crystal Cave.
4. Check F8, F9 and switching focus while fishing with auto sell off. Turn it on only after stopping.

## Run a complete cycle in each area

| Selection | Expected seller | Expected shore | Live result |
| --- | --- | --- | --- |
| Town | Biscuit | Pond | Pending |
| Creek Woods | Hazel | Creek | Pending |
| The Marsh | Tansy | Marsh | Pending |
| The Beach | Biscuit in Town | Beach | Pending |
| Bay | Biscuit in Town | Bay via The Beach | Pending |
| Current spot in each supported area | Same as the matching row | Usual shore for that area | Pending |

- Verify no trip occurs at nine new fish even with a full starting counter on the bag. Check crates separately. At ten, watch Travel, any detour and the return landing. Check that the visible seller is the expected NPC. Stop with **F9** if the macro approaches an unrelated prompt.
- In Town, repeat after Travel with level and overhead cameras. From verified spawn, watch for one continuous **W** hold of about two seconds, even if Biscuit’s name appears early. Check for a smooth approach to the right once the stall is visible. Expect no backtracking or spawn check once the walk starts. Press **F9** mid-walk on one attempt, then try switching away from Roblox on another. Check that the character stops moving and that no interaction follows.
- When Biscuit comes into view, check that the macro steers toward the stall. Try sunset lighting, a coin covering part of the name and a player blocking the view. With both the name and striped roof hidden during approach, the macro should wait in place. It must never click the coin or respond to the nearby **Talk** banner.
- After Travel to Creek Woods and The Marsh, verify that the camera tilts straight down before searching. Check Hazel with the quest banner over her coin and Tansy with the quest marker overlapping her name. Look for sustained movement toward each awning. Confirm the camera stops turning when the stall appears, that the character reaches interaction range and that no click lands on the sign. Repeat with Biscuit and Hazel and note any difference in stall appearance.
- With The Beach pinned above Town, check that the cursor hits **Go** in Town’s short card beside **Your house**. Repeat with Town pinned as the quest and its **Go** button gold. Verify Travel shows Town before walking, then The Beach after the return. Check the Bay route separately.
- Verify that a banner click opens the real shop. If the click fails, watch for **E** only while the same prompt remains. Check that **Sell** is selected before any inventory action.
- Compare the count and price in **SELLING** with the bottom-right **Sell … fish** button at rest and on hover, then with any confirmation. Check that every eligible batch clears, protected fish remain, the actual coin increase matches the sale, and the shop closes. A visually empty tray alone cannot prove a server credit.
- Confirm the correct shore, aim, next successful catch and a second sale after another ten fish. Check that stopping and starting after a completed sale does not repeat it.

## Recovery and controls

- With a locked destination, verify no locked row is clicked. With no usable detour, expect a verified local route or a safe stop. Check an unsupported **Current spot** and a missing seller prompt.
- Switch away during ordinary fishing and resume. Press **F9** while moving, waiting for Travel and in the shop. Check that movement keys and mouse buttons release. An interrupted sale should stop for inspection. Inspect any unsold tray before restarting.
- Check both Select all and Add all layouts if available, a protected-only bag, a slow shop response, and a dropped click. Never deliberately confirm an unexpected price.
- Repeat on Windows x64, Windows ARM64, Intel Mac and Apple Silicon, including a scaled display. Record the build, area, resolution, display scaling and first unexpected step. If the stall is outside the search, record the path from a verified spawn with landmarks and the visible seller name. Avoid guessing coordinates.

Use **Activity → Sale replays** to inspect the last three attempts locally. Review images for player names, chat and other private information before sharing.
