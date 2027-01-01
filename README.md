# N.I.X. Economy

**A live aUEC ledger for Star Citizen. Free, read-only and private.**

*Unofficial fan project. This project is unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games.*

N.I.X. Economy is a small Windows app that keeps track of your in-game aUEC balance. It reads the game's own local telemetry service, notices every time your balance changes, and logs what you were doing at that moment: where you were, which ship you were in and which contract you were tracking.

Made by and for members of the N.I.X. org, and free for anyone to use.

**Player guide (PDF, with pictures):** [docs/NIX-Economy-Player-Guide.pdf](docs/NIX-Economy-Player-Guide.pdf)

## Contents

1. [Features](#features)
2. [Install](#install)
3. [Turn on telemetry in Star Citizen](#turn-on-telemetry-in-star-citizen)
4. [Using the app](#using-the-app)
5. [How transactions are labelled](#how-transactions-are-labelled)
6. [Limitations](#limitations)
7. [Data and privacy](#data-and-privacy) (and the [optional Game.log feature](#optional-pick-up-points-from-gamelog))
8. [Troubleshooting](#troubleshooting)
9. [Updating, translating and support](#updating-translating-and-support)
10. [Rules, licence and trademarks](#rules-licence-and-trademarks)

## Features

| Feature | What you get |
|---|---|
| **Live balance** | Your aUEC balance, with income, expenses, net and net per hour for the current session |
| **Transaction log** | Every balance change is logged and labelled *Contract*, *Income*, *Expense* or *Fine* |
| **Tracked contract** | Title, contract giver and current objective |
| **N.I.X. Logistics** | A route, cargo and fuel planner in its own window: contracts, best stop order, quantum fuel, earnings per hour. It follows your ship and location, and can fill in the contracts you accept |
| **Pick-up point** *(optional)* | Where to collect the cargo, read from the game's own Game.log, for example *Baijini Point (ArcCorp)* |
| **Session summary** | Shown when a session ends: income, expenses, net, per hour, by category, largest income |
| **History page** | Opens in your browser: balance over time, per day, per category, per location, best-paying contracts |
| **Several characters** | Each character gets its own sessions and its own view on the history page |
| **Overlay-friendly** | Any size from 50 to 300 %, collapsible sections, "Always on top" |
| **Sharp on any screen** | Follows Windows display scaling on high-resolution screens |
| **Languages** | English, Norsk, Deutsch, Français |

**It only reads.** It never sends commands to the game, never presses keys and never automates anything. It never sends your data anywhere.

By default it uses only the telemetry interface RSI provides for third-party tools. The optional pick-up feature also reads the game's local Game.log; see [Optional: pick-up points from Game.log](#optional-pick-up-points-from-gamelog).

## Install

You need **Windows 10 or 11** and **Star Citizen** with telemetry switched on (see the next section). Pick one of the two options.

| | Option A: ready-made app | Option B: with Python |
|---|---|---|
| **For** | Most players | Players who already have Python |
| **Needs** | Nothing else | Python 3.10 or newer |
| **Download** | About 16 MB | Small |
| **Start with** | `NIX-Economy.exe` | `start.bat` |

### Option A: ready-made app (no Python needed)

1. Download **`NIX-Economy-<version>-windows.zip`** from this repository's **Releases** page.
2. Unzip it into a folder you can write to, for example `Documents\NIX Economy`. Not in *Program Files*.
3. Double-click **`NIX-Economy.exe`**.
4. Windows may show *"Windows protected your PC"*, because the app isn't signed by a paid publisher certificate. Click **More info**, then **Run anyway**. This only happens the first time.
5. Paste your **telemetry passphrase** when the app asks for it (see below).

### Option B: with Python

1. Install [Python 3.10 or newer](https://www.python.org/downloads/) and tick **"Add python.exe to PATH"** during installation.
2. Download this repository (**Code → Download ZIP**) and unzip it, or use `git clone`.
3. Double-click **`start.bat`**. The first start sets up its own Python environment in the folder. This takes about a minute and needs an internet connection once.
4. Paste your **telemetry passphrase** when the app asks for it.

From then on, just double-click `NIX-Economy.exe` or `start.bat` to start the app.

## Turn on telemetry in Star Citizen

In the game, open **Options → Comms, FOIP, VR & Head Tracking**:

| Setting | Value |
|---|---|
| **Game Telemetry** | Yes |
| **Local Services Access** | Local Only |
| **Game Telemetry Actions** | Leave it off. This app doesn't need it. |

Then click **Game Telemetry Passphrase** on the same page to copy your passphrase, and paste it into the app. If you make a new passphrase in the game later, the app asks for the new one.

## Using the app

| Control | What it does |
|---|---|
| **% box** (top right) | Size of the whole window. Pick from the list, or type your own (50–300) and press Enter |
| **Language** (top right) | Switches language straight away |
| **Section headings** (▾ / ▸) | Click **Session**, **Contract**, **Transactions** or **Controls** to fold it away or open it again |
| **History** | Opens the history page in your browser, with one view per character |
| **End session** | Ends the session now and shows its summary |
| **Passphrase** | Enter a new telemetry passphrase |
| **Logistics** | Shows or hides N.I.X. Logistics, the route, cargo and fuel planner (see below) |
| **Always on top** | Keeps the window above the game (use windowed or borderless mode) |
| **Pick-up points from Game.log** | Optional, off by default. Shows where to collect a contract's cargo. See below. |
| **Hide title bar** | Removes the Windows title bar for a cleaner overlay. Move the window by dragging the top row, close it with **✕**, and resize it with the grip in the bottom-right corner. Right-click the top row to bring the title bar back. |
| **Opacity** | How solid the window is, from 100 % down to 20 %, so the game shows through it. Pick a value or type one, e.g. 65. **Ctrl + Shift + mouse wheel** over a window changes it in 5 % steps. |

**Keyboard and mouse**

| Shortcut | What it does |
|---|---|
| **Ctrl + mouse wheel** | Larger or smaller, in 5 % steps |
| **Ctrl + Plus** / **Ctrl + Minus** | Larger or smaller, in 5 % steps |
| **Ctrl + 0** | Back to 100 % |
| **Ctrl + Shift + mouse wheel** | More or less see-through, in 5 % steps |

**Overlay tip:** for the smallest overlay, set the size to 60–80 %, tick **Hide title bar** and fold away everything except **Contract**. The window shrinks to show just your balance and your tracked contract. The app remembers your choices.

**Sessions** end when you click *End session*, close the app, switch character, or have been away from the game for 10 minutes. The next balance from the game starts a new session.

## N.I.X. Logistics

A route, cargo and fuel planner in a second window with the same look as N.I.X. Economy: dark, any size, always on top if you like and without the Windows title bar if you like, so it can sit on top of the game in windowed or borderless mode. Enter your contracts with their pick-ups and drop-offs, and it orders the stops, tracks cargo load and quantum fuel, and shows earned and potential aUEC per hour.

**Show and hide it** with the **Logistics** button, or with a key that works while you play (**Ctrl+Shift+L** unless you choose another under *Controls*). Click **▴** to fold it to one line that shows only the next stop; **▾** opens it again. **✕** hides it. Ctrl + mouse wheel or Ctrl +/− changes its size, as in the main window, and Ctrl + Shift + mouse wheel its opacity (also under *Controls*). Right-click the top row for *Always on top* and *Hide title bar*.

| Section | What it does |
|---|---|
| **Overview** | Earned, potential, time and aUEC per hour; cargo on board, quantum fuel, and how many of the game's 10 contract slots you use. Earned, time and aUEC per hour start from zero with each new session; your contracts stay |
| **Route** | The stops in order and what to load or unload at each. ▲▼ change the order, and **↻ Reset route** plans the best order again. At the first stop, **Done ✓** asks what you actually moved and the quantum fuel shown in NAV mode; the fuel reading teaches the planner the real distance of that route |
| **From the game** | Hauling, courier, delivery and retrieval contracts you accept (needs *Pick-up points from Game.log*) |
| **Add contract** | Name, reward, and a line per pick-up and drop-off. Big contracts are split into trips if they don't fit in the ship |
| **Contracts** | Your active contracts, their progress and reward. **Edit** puts a contract back in the form to correct any detail, also how much has been picked up and delivered. **End ▾** abandons it, marks it as failed (bugged) or as completed: it leaves the route and its earnings so far stay. Ended contracts are listed below, where **Restore** makes one active again and **Forget** deletes it |
| **Ship and location** | Your location, ship, cargo size, fuel tank, fuel now and quantum drive. The list shows the drives that fit your ship's size, with its standard drive first. Telemetry doesn't say which drive is fitted, so pick yours if you have swapped it; the choice is remembered for each ship. Cargo size is the ship's cargo grid only, not ore pods or a salvage ship's internal buffer |
| **Controls** | Backup, Restore, Report, Reset, window options and the show/hide key |
| **Log** | What you have done this session |

**It follows the game.** While N.I.X. Economy is connected, the planner picks the ship you sit in and the place you are at. You can still choose something else; it follows again the next time you move or change ship. If a ship's cargo size isn't known, type it once and it is remembered.

**Ship and drive data** (cargo, quantum tank, drive size and fuel use) is game data from the [Star Citizen Wiki](https://api.star-citizen.wiki), stored in `gamedata.py`. The app never contacts the wiki. After a game update, `python tools/fetch_gamedata.py` rebuilds the file.

**It follows your route, not only its own.** If you fly somewhere else than the next planned stop, the route is planned again from where you are. While you sit in the pilot seat it reads your quantum fuel, and each quantum jump measures the fuel your ship and drive really use per Gm and the real distance between the two places, so the fuel estimates get better as you fly.

**It learns as you play.** Places you visit, ships you fly, contract titles and commodities are added to the lists by themselves. With **Pick-up points from Game.log** on, it also learns the named destinations in your contracts and, the first time you complete a pick-up or drop-off, the name of that place. Old logs in the game's `logbackups` folder are read once, so you start with what you have done before.

**From the game.** With **Pick-up points from Game.log** on, the hauling, courier, delivery and retrieval contracts you accept appear here with their cargo, pick-ups and drop-offs. Bounties, patrols, story missions and other work are never listed, so they can't end up in the route (they still count toward the game's 10 contract slots). A contract counts as cargo work when its giver is a hauling company (Covalex, Ling Family, Red Wind and any new one), it is a courier, delivery or retrieval contract, it asks you to deliver SCU of cargo, or it has both a pick-up and a drop-off. A retrieval names its pick-up and drop-off only when you reach the wreck; until then you can type them yourself. A wreck or other site the app doesn't know is shown in yellow with its planet or moon, for example *Cutlass wreck site (Daymar)*, and isn't saved as a place. Click **Fill form**, type the reward (the log doesn't say it) and click **Add contract**. A place the app can't name yet is shown in yellow, for example *near Daymar*; you can type the right name in the form. Courier contracts don't say how much SCU they are: type it yourself. Amounts can have decimals for the small boxes, for example 0.25 or 0,25 SCU. For contracts with several pick-ups and one drop-off the game only gives the total to deliver: it is shared evenly between the pick-ups as a yellow estimate, and when you correct one, the rest is shared again.

**Only the tracked contract is logged.** Since the game update of 25 December 2026, Game.log lists a contract's cargo only if the contract is tracked at the moment you accept it. The game tracks a new contract by itself when no other contract is tracked, so untrack your contracts before you accept the next one.

**Read from screen (optional).** **📷 Read from screen** in *Add contract* shows a frame with a see-through middle. Place it over the contract in mobiGlas (title, Reward and PRIMARY OBJECTIVES) and click **Read**, or press **Ctrl+Shift+R** in the game. The app takes a picture of the area inside the frame, reads the text with Windows' own text recognition and fills in the form: title, every commodity, amount, pick-up and drop-off, and the reward when it can read it. Names it can't match to a place or commodity it knows are listed to check. It works for any contract, tracked or not, but the game must run in windowed or borderless mode. Like the Game.log option, reading the screen is not one of the interfaces RSI designates for third-party tools, so it is off until you turn it on (*Controls* → *Read contracts from the screen*). You start every reading yourself, and the picture and text of the last reading are kept in the app folder (*contract_read.png*, *contract_read.txt*) so you can see what was read.

Windows reads the words well but often misreads the game's slanted digits, so the reward is read by the app's own small digit reader instead. It starts empty and learns from you: when you add a contract that was read from the screen, the reward in the form is taken as the right value for those digits, and when the game pays a contract in full, the payout corrects a reward that was typed wrong. Until it has seen every digit it fills in Windows' reading and asks you to check it; after a few contracts it reads the reward by itself. What it has learned is kept in *glyphs.json* in the app folder, made from your own screen only. It needs Pillow, which *start.bat* installs.

**Contracts follow the game** (with *Pick-up points from Game.log* on). When you hand in a contract in the game, it is marked completed here and its earnings set to what the game actually paid. When you abandon it in the game, it is abandoned here too. The game drops all contracts when you leave the universe, by going back to the menu, being logged out for being AFK, or restarting, so those contracts are ended as abandoned here too. If one of them was wrong to end, click **Restore**.

**Backup and restore.** The planner's data is saved in `logistics.json`. **Backup** writes a copy to a file of your choice and **Restore** loads one, also a BACKUP file from the earlier web version of the planner. **Report** writes a shorter summary that can't be restored.

**The keyboard shortcut** only notices the key combination (Windows *RegisterHotKey*); it never sends anything to the game.

## Optional: pick-up points from Game.log

The game's telemetry only gives a contract's main objective, usually the drop-off. Star Citizen also writes a log file, `Game.log`, in its `LIVE` folder. When you accept a contract, the log records where its objectives are: the planet or moon, and the position relative to it. With **Pick-up points from Game.log** ticked, the app reads that file and shows the pick-up point in the Contract section:

| Where the pick-up is | Shown as |
|---|---|
| A place the app has learned | Its name, for example **Shubin Mining Facility SCD-1** |
| In orbit around Hurston, Crusader, ArcCorp or microTech | The planet's station, for example **Baijini Point (ArcCorp)** |
| On or near the surface of those planets | **ArcCorp (surface)** |
| Anywhere else (moons, other systems) | **near Daymar** |

**Good to know**

- It **only reads** `Game.log` (and the old logs in `logbackups`, once). Place names and positions, contract titles and commodities are saved in `knowledge.json` on your PC. Nothing is sent anywhere.
- It works for contracts accepted during the current game session. The game starts a new log each time you start it.
- If several open contracts have the same title, the app picks the one whose objective matches your tracked contract.
- The app looks for `Game.log` in the usual install folders. If it can't find it, it asks you to choose the file.
- **Rules:** `Game.log` is **not** one of the interfaces RSI designates for third-party tools in the *Star Citizen Developer Terms*. Many community tools read it, and it only shows what the game already shows you in the contract and on your HUD, but there is no written permission from RSI for it. That's why the feature is **off by default**: turning it on is your own choice.

## How transactions are labelled

| Label | When |
|---|---|
| **Contract** | Money comes in while all objectives of your tracked contract are done, or within 45 seconds of the tracked contract ending |
| **Income** | Any other money coming in, for example sales |
| **Expense** | Money going out, for example purchases, repairs, refuelling, food |
| **Fine** | Money going out within 15 seconds of your CrimeStat dropping |

## Limitations

These come from what the game's telemetry offers:

- The game reports only your **balance**, not a list of transactions. The app works out each transaction from the change in balance, so it can't see item names, prices or quantities.
- Balance changes within about **2 seconds** of each other become one transaction.
- Only the **tracked** contract is visible. Payouts for other contracts are labelled *Income*.
- Contract rewards, cargo, inventory and equipment are not available.
- The telemetry interface can change between game patches. If it does, the app may need an update.

## Data and privacy

Everything stays **on your own PC**. Nothing is shared with N.I.X., the author or anyone else, and telemetry is never pooled across players.

| File (in the app folder) | Contains |
|---|---|
| `economy.db` | Your balance changes (time, amount, label, location, ship, seat, movement, CrimeStat, tracked contract), sessions with character name, contracts and objectives, deaths and respawns |
| `config.json` | Your settings and your **telemetry passphrase**. Don't share this file. |
| `history.html`, `history_<character>.html` | The history pages, made when you click *History* |
| `knowledge.json` | What the app has learned: place names with their positions relative to a planet or moon, ships you have flown and the cargo sizes, contract titles, commodities, and which old logs it has read |
| `contract_read.png`, `contract_read.txt` | Only with *Read contracts from the screen* on: the picture and text of the last contract you read |
| `glyphs.json` | Only with *Read contracts from the screen* on: the game's digits as the reader has learned them from your contracts |
| `Game.log` and old logs in `logbackups` (only if you turn on pick-up points) | Read only. Only what is listed under `knowledge.json` is kept. |
| `logistics.json` | N.I.X. Logistics: your contracts, route, earnings, log, ship settings and measured route distances |

- **Network:** the app only talks to the game's telemetry service on your own computer (`127.0.0.1:2942`). The history page loads nothing from the internet. Option B downloads Python packages from PyPI once, during setup.
- **Keeping and deleting:** data is kept until you delete it. To delete everything, close the app and delete the files above, or the whole folder.

## Troubleshooting

| Problem | What to do |
|---|---|
| *"Windows protected your PC"* | Click **More info**, then **Run anyway**. The app isn't signed with a paid certificate. |
| Status says **Waiting for the game** | Start Star Citizen and check the telemetry settings above. |
| Status says **Wrong passphrase** | Copy the passphrase from the game again and paste it in. If you made a new one in the game, use that. |
| The balance shows **— aUEC** | The game sends your balance once you're in the game world, not in the main menu. |
| `start.bat` says Python is needed | Install Python from python.org with **"Add python.exe to PATH"** ticked, or use Option A. |
| The window is too big or too small | **Ctrl + mouse wheel** over the window, or type a size in the % box. |

## Updating, translating and support

**Updating.** Download the new version and put its files in the same folder, replacing the old ones. Your `economy.db`, `config.json`, `knowledge.json` and `logistics.json` are kept. With Option B, delete the `gen` folder if the release notes say the telemetry files changed.

**Translating.** All text is in `lang/<code>.json`. Copy `lang/en.json` to a new file, for example `lang/es.json`, translate the values, and keep the keys and the `{placeholders}` as they are. Also set `_language_name`, `_number_locale`, `_thousands_sep` and the date formats. The language then appears in the menu. Missing text falls back to English.

**Player guide.** `docs/NIX-Economy-Player-Guide.pdf` is made from the program itself by `tools/guide/make_guide.py`. Whenever a change to the program changes what players see (a feature, a button, a text, the version number), run `python tools/guide/make_guide.py` and commit the new PDF together with the change. It runs in a throw-away copy of the program with simulated play data, so it never touches your own data. What it needs is listed at the top of `make_guide.py`.

**Support and privacy questions.** Open an issue on this repository's **Issues** page. Don't post your passphrase or your `economy.db` there.

**Security problems in the game's telemetry service itself** should not be posted publicly. Report them to Cloud Imperium Games at responsibledisclosure@cloudimperiumgames.com.

## Rules, licence and trademarks

**Rules.** This app follows the *Star Citizen Developer Terms and Licence*. It is free and non-commercial, for Star Citizen only, only reads data about the player using it, keeps that data on the player's own device, and never triggers game actions or automates gameplay. By default it uses only the interface RSI provides for third-party tools. The optional pick-up feature also reads the game's local `Game.log`, which RSI has not designated for third-party tools, so it is off unless you turn it on. Your use of the game is governed by the Star Citizen Terms of Service.

**Licence.** This project, including its own code, is distributed under the *Star Citizen Developer Terms and Licence*. See [LICENSE](LICENSE). In short: you may use, adapt and share it for free, non-commercial Star Citizen projects. Third-party components are listed in [NOTICE.md](NOTICE.md).

**Trademarks.** Star Citizen, Squadron 42, Roberts Space Industries, Cloud Imperium and related names and logos are trademarks of Cloud Imperium Games. This project is for Star Citizen, but is not affiliated with it.
