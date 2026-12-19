# Multi-area selling in Roblox

Use this checklist on a server where automation is allowed. Automated tests simulate input and game observations. Recorded frames also allow offline detector checks. They cannot establish where a seller stands, whether a particular prompt belongs to that seller, or whether coins reached the account.

## Before testing

1. Install from the extracted feature branch. Keep Roblox visible and unobstructed on one display. On macOS, allow Accessibility and Screen Recording.
2. Protect all valuable fish. **Select all can sell older eligible fish too.** Use a small, expendable inventory. Record the eligible count, protected count and coin balance.
3. In **Advanced → Fishing**, check the initial off state. In **Locations**, confirm the seller shown for each area. Verify both Beach shores show Biscuit in Town and Crystal Cave shows Quartz. The switch should be unavailable for Ice Lake.
4. Check F8, F9 and switching focus while fishing with auto sell off. Turn it on only after stopping.

## Run a complete cycle in each area

Leave **Best unlocked spot after selling** off for these checks. For each area with a mapped bay walk, repeat with **Fish the ocean bay** on. Switch areas and check that each remembers its own shore. Confirm the Crystal Cave and Ice Lake bay controls explain that their walks are unmapped.

| Selection | Expected seller | Expected shore | Live result |
| --- | --- | --- | --- |
| Town | Biscuit | Pond or ocean dock | Pending |
| Creek Woods | Hazel | Creek or ocean dock | Pending |
| The Marsh | Tansy | Marsh or ocean dock | Pending |
| The Beach | Biscuit in Town | Beach pond or Beach bay | Pending |
| Crystal Cave | Quartz | Cave pool | Pending |
| Beach bay shortcut | Biscuit in Town | The Beach ocean side | Pending |
| Current spot in each supported area | Same as the matching row | Selected local shore | Pending |

- Verify no trip occurs at nine new fish even with a full starting counter on the bag. Check crates separately. At ten, watch Travel, any detour and the return landing. Check that the visible seller is the expected NPC. Stop with **F9** if the macro approaches an unrelated prompt.
- In Crystal Cave start at the pond with **Current spot** and repeat with the Cave selected. Verify Travel confirms the Cave, the camera aligns to the pond path at spawn and the macro walks right continuously to Quartz. Try F9 and focus loss mid-walk. After a sale watch for the walk back to the same junction, alignment to the stairs beside Clover, and a cast into the glowing pond. Obscure the stairs and confirm it falls back to verified Travel without another sale. A spawn reset may briefly use Town. Record each stage separately.
- In Town, repeat after Travel with level and overhead cameras. From verified spawn, watch for one continuous **W** hold of about two seconds, even if Biscuit’s name appears early. Check for a smooth approach to the right once the stall is visible. Expect no backtracking or spawn check once the walk starts. Press **F9** mid-walk on one attempt, then try switching away from Roblox on another. Check that the character stops moving and that no interaction follows.
- When Biscuit comes into view, check that the macro steers toward the stall. Try sunset lighting, a coin covering part of the name and a player blocking the view. With both the name and striped roof hidden during approach, the macro should wait in place. It must never click the coin or respond to the nearby **Talk** banner.
- After Travel to Creek Woods and The Marsh, verify that the camera tilts straight down before searching. Check Hazel with the quest banner over her coin and Tansy with the quest marker overlapping her name. Look for sustained movement toward each awning. Confirm the camera stops turning when the stall appears, that the character reaches interaction range and that no click lands on the sign. Repeat with Biscuit and Hazel and note any difference in stall appearance.
- With The Beach pinned above Town, check that the cursor hits **Go** in Town’s short card beside **Your house**. Repeat with Town pinned as the quest and its **Go** button gold. Verify Travel shows Town before walking, then The Beach after the return. Check the Beach bay and pond routes separately.
- Verify that a banner click opens the real shop. If the click fails, watch for **E** only while the same prompt remains. Check that **Sell** is selected before any inventory action.
- Compare the count and price in **SELLING** with the bottom-right **Sell … fish** button at rest and on hover, then with any confirmation. Check that every eligible batch clears, protected fish remain, the actual coin increase matches the sale, and the shop closes. A visually empty tray alone cannot prove a server credit.
- Confirm the correct shore, aim, next successful catch and a second sale after another ten fish. Check that stopping and starting after a completed sale does not repeat it.

## Ocean walks and automatic returns

1. Check the Town fountain, the path between hedges and the wide dock with ocean ahead and to the right. In Creek Woods check the right branch past Juniper and the short pier beyond the gate. In The Marsh check the right branch by Sedge and the long boardwalk. Repeat in different lighting, especially nighttime and a heat wave.
2. Start at spawn, then repeat from an existing dock. Watch the rod equip if needed. Check the cast, charge meter, float landing in the intended water, bite and next catch. A camera correction or a successful walk alone does not complete this check.
3. Enable **Best unlocked spot after selling** and **Auto sell every 10 fish**. Check the highest currently usable choice in descending order — Crystal Cave pond, Beach pond, The Marsh dock, Creek Woods dock, Town dock. Check the **Go** button, destination after arrival, updated GUI, next cast and next seller. Check a locked Cave, a missing or cooling-down button, and a failed teleport. Never click a padlock or treat Ice Lake as a ranked target.
4. In Crystal Cave verify the local Quartz walk and pond cast with ranking both on and off. From Beach bay verify the separate Beach pond route when the ranking selects The Beach. With the ranking disabled, check that the return uses the chosen shore. Repeat from **Current spot** with its local bay switch on, including after Play and a route reset.
5. Check an obstructed junction, stalled walk, missing pier and inaccessible water. The macro should retry within its recovery budget or stop before casting. Try **F9** and focus changes during each leg. In a second seller trip verify the saved camera view only guides alignment, and a hidden marker never causes a blind prompt click.
6. Check the blue-green button with a small batch and a comma-separated price. If the Sold toast covers the shop prompt on close, wait for it to disappear. Confirm there is only one transaction per batch.

## Recovery and controls

- With a locked destination, verify no locked row is clicked. With no usable detour, expect a verified local route or a safe stop. Check an unsupported **Current spot** and a missing seller prompt.
- Switch away during ordinary fishing and resume. Press **F9** while moving, waiting for Travel and in the shop. Check that movement keys and mouse buttons release. An interrupted sale should stop for inspection. Inspect any unsold tray before restarting.
- Check both Select all and Add all layouts if available, a protected-only bag, a slow shop response, and a dropped click. Never deliberately confirm an unexpected price.
- Repeat on Windows x64, Windows ARM64, Intel Mac and Apple Silicon, including a scaled display. Record the build, area, resolution, display scaling and first unexpected step. If the stall is outside the search, record the path from a verified spawn with landmarks and the visible seller name. Avoid guessing coordinates.

Use **Activity → Sale replays** to inspect the last three attempts locally. Review images for player names, chat and other private information before sharing.
