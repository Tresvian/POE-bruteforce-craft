# Exile Forge

A standalone Windows crafting planner for Path of Exile 2. The packaged application opens a local window using Edge, Chrome or the default browser. It does not read game memory, send inputs to the game, watch the clipboard or require an account.

![Exile Forge showing Pilgrim Vestments, target affixes and the modifier browser](workshop.png)

## Using the workshop

1. Open **Exile Forge** on the Windows Desktop or start **ExileForge.exe**. The example pairs a blank level 75 Pilgrim Vestments with the supplied level 2 Craft of Exile export. The app uses the **starting** item’s level.
2. Hover your item in PoE2 and copy its English advanced tooltip with **Ctrl + Alt + C**. Select **Paste item**, press **Ctrl + V**, then import. Standard item text can merge multiple modifiers. Resolve uncertain entries by clicking the affix and selecting its actual tier.
3. There is one shared equipment base. You can also choose it manually by group, class, and defence or skill, or search by name. Confirming a change clears both sets of affixes. Use **Paste target** for a [Craft of Exile](https://beta.craftofexile.com/?game=poe2) item JSON or share link containing item details. Both panels accept either format and English game text. Compatible affixes from another base of the same class can be used as a template without switching the current base.
4. Click **Modifiers** on either item or select a slot. Filter by source or tag and expand a prefix or suffix family. Click a tier to add it, a different tier to replace it, or the selected tier to remove it. Single-tier rows toggle immediately. Right-click an affix or use its **⋮** menu to edit flags. T1 is the highest tier in the planner. Equal or stronger tiers of the same family count by default. Use **Require exact tier** to change this. Numeric rolls, target rarity and target level are for reference. The item export supplies affixes, so set any separate calculator requirements here. Uncheck ignored targets or choose how many checked affixes must match.
5. Check the league and choose **Find craft**. Compare the three priorities with the buttons above the route. Paste your current item again after each roll. A different successful branch can require different currencies. A miss ends the modeled attempt, but the resulting item may still be worth keeping.
6. To avoid risking an affix, right-click it in **Current item** and choose **Protect from removal**. This filters out actions that could remove it. An actual fracture is different. **Options** can model a Fracturing Orb attempt, including the chance of permanently locking the wrong affix.

## Interpreting a result

- **Best odds** maximizes the probability of reaching the selected affixes in a single modeled attempt. **Lowest cost** favors fully quoted strategies and minimizes estimated spend per success within the search. **Lowest risk** minimizes the chance of losing an already matched affix, then prefers higher success probability. Different priorities may give the same plan.
- The search uses dynamic programming over affix groups, available slots, rarity and the crafted modifier. It aggregates equivalent winning tiers and stops at 1,800 explored states per pass. It prunes misses, repeated reroll loops and non-progress steps. A bounded cost refinement considers earlier spending when comparing later choices. This can miss viable or cheaper crafts.
- Step percentages show the combined probability of the listed progress outcomes. The path shows the branch with the largest contribution to success at each step. Expand a step to see alternatives. The overall chance includes all successful paths in the selected policy. Monte Carlo rolls sample that policy independently. A rare craft can have zero wins in the simulation.
- Per-attempt cost weights later actions by the chance of reaching them. Per-success cost assumes equivalent fresh starts after misses. For probability p, expected currency spend C and optional replacement price B, it is (C + (1 − p) × B) / p. The first item is owned. Set B in **Options** in Exalted Orbs. Zero is the default. The app does not price individual rare items or their resale value.
- Exchange quotes come from [poe.ninja](https://poe.ninja/docs/api). They are cached in memory for at least five minutes. Use the refresh button for a new check. Offline plans work without costs. Missing quotes stay unknown. Item data stays on the local machine. The window stores no persistent item history. The local service uses a random loopback port, a per-launch path and a 90-second idle timeout after the window stops sending heartbeats.

## Coverage and assumptions

The bundled catalogue covers normal, magic and rare equipment in 31 classes. It does not support every item type or every league-specific mechanic. The search includes Transmutation, Augmentation, Regal, Exalted, Annulment and Chaos orbs, Greater and Perfect variants, side-restricting Omens, Whittling, direct Essence outcomes, Preserved bones, selected Desecration Omens, Fracturing and limited Alchemy. Alchemy is considered when four or more affixes are needed and all four rolls contribute. It can overwrite an unprotected magic item. No route means no supported path was found.

Only explicit affixes are goals. Quality, sockets, runes, implicits, exact numbers within a tier, special augments, multiple crafted modifiers, corrupted special Essences, trading and recovery after an unwanted outcome are outside the calculation. Corrupted and mirrored starts are blocked. Check any ambiguous affix, fracture, crafted or desecrated flag in the original item before spending currency.

Eligibility uses RePoE data. Actual probabilities are unknown. The model uses legacy community weights where available and weight 1,000 otherwise. Higher-grade orbs enforce their listed minimum levels with the strongest available tier retained per family. Ties on random removals and multiple eligible Essence outcomes use equal probabilities. Whittling is limited to known starting levels. The planner assumes one eligible exclusive option per Desecration reveal and treats an Echoes reroll as independent. Real Well of Souls outcomes can differ. The level 65 Kurgal suffix in the example is gated by default. An experimental option allows Preserved bones to ignore that level based on [reported exceptions](https://craftgaz.com/guides/desecration/). This is unverified on the level 2 example.

## Sources and attribution

- Path of Exile 2 data © Grinding Gear Games. Unofficial fan software. [RePoE](https://repoe-fork.github.io/poe2/) provides the equipment and mod records. Source identifiers, hashes and the snapshot version are in `data/catalog.json`.
- Estimated weights from Krakenbul 0.4 via [craft_simulator](https://github.com/solven-eu/craft_simulator) © 2026 Benoit Chatain, adapted to current equipment tags under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The adapted weights carry the same license.
- [Path of Building Community](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/dev/src/Data/Essence.lua) for Essence outcomes, filtered by equipment eligibility. [Crafting](https://poe2db.tw/us/Crafting), [Desecration](https://poe2db.tw/us/Desecrated_Modifiers), [crafted modifiers](https://www.pathofexile.com/forum/view-thread/3932540) and [orb tier rules](https://www.poe2wiki.net/wiki/Perfect_Regal_Orb) inform the model.

## Development

Run these commands in this source folder with Python 3.12. The app itself uses only the standard library.

```powershell
python -B -m unittest
python -B app.py --self-test
python -B app.py --test-market
python -B app.py
```

The optional `python -B check_ui.py` test uses Playwright and Edge to exercise both paste panels, the shared base, modifier selection and close controls. It runs without market access.

With PyInstaller 6 installed, run `./build.ps1` in PowerShell. It builds and tests `ExileForge.exe` in `%USERPROFILE%\Documents\ChatGPT\general\outputs` and keeps build files in the workspace’s `.work\poe2-build` directory. Use `-Output` and `-Build` to override those locations. For a data refresh, run `python -B build_data.py` then `python -B build_essences.py` and rerun the tests before rebuilding. Recheck weights and mechanics separately after a game update.
