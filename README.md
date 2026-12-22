# N.I.X. Economy

> **This project is unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games.**

A small Windows app for Star Citizen players that keeps a ledger of your in-game aUEC balance. It reads the game's own local telemetry service, notices every time your balance changes, and logs what you were doing at that moment: where you were, which ship you were in and which contract you were tracking.

Made by and for members of the N.I.X. org, and free for anyone to use.

## Before you install: what it does and doesn't do

**What it does**

- Shows your balance live, with income, expenses, net and net per hour for the current play session.
- Logs every balance change as a transaction and sorts it into *Contract*, *Income*, *Expense* or *Fine*.
- Shows your tracked contract and its current objective.
- Gives a summary when a session ends, and a history page in your browser (balance over time, per day, per category, per location, best-paying contracts).
- Keeps characters apart: switching character starts a new session, and the history page has one view per character.
- Languages: English, Norsk, Deutsch, Français (switch at the top right of the window).
- Adjustable UI size (any size from 50 to 300 %, also with Ctrl + mouse wheel), sharp on high-resolution screens, and collapsible sections, so it can sit as a small overlay on the game screen or be read from a distance.

**What it can't do (limitations of the game's telemetry)**

- The game only reports your **balance**, not a list of transactions. The app works out each transaction from the change in balance, so it can't see item names, prices or quantities.
- Two balance changes within about 2 seconds are merged into one transaction.
- Only the **tracked** contract is visible. A payout is labelled *Contract* when it arrives right as the tracked contract ends, or while all its objectives are done. Other income is labelled *Income*.
- Contract rewards, cargo, inventory and equipment are not available, so they are not shown.
- The game's telemetry interface can change between patches. If it does, the app may need an update.

**What it never does**

- It **only reads**. It never sends commands to the game, never presses keys and never automates anything.
- It never sends your data anywhere. See [Data and privacy](#data-and-privacy).

## Requirements

- Windows 10 or 11
- [Python 3.10 or newer](https://www.python.org/downloads/). Tick **"Add python.exe to PATH"** during installation.
- Star Citizen with **Game Telemetry** switched on (see below)

## Install

1. Download this repository: **Code → Download ZIP**, and unpack it in a folder of your choice. Or use `git clone`.
2. Double-click **`start.bat`**. On the first start it sets up its own Python environment in the folder; this takes about a minute and needs an internet connection once.
3. The window opens and asks for your **telemetry passphrase**. Get it from the game (see below) and paste it in.

Next time, just double-click `start.bat` again.

### Switch on telemetry in Star Citizen

In the game, open **Options > Comms, FOIP, VR & Head Tracking** and set:

- **Game Telemetry**: *Yes*
- **Local Services Access**: *Local Only*

Then click **Game Telemetry Passphrase** on the same page to copy your passphrase. Leave **Game Telemetry Actions** off; this app doesn't need it.

If you make a new passphrase in the game later, the app asks for the new one.

## Using it

- **History** opens the history page in your browser. With more than one character, use the buttons at the top to switch between them or show all.
- **End session** closes the current session and shows its summary. A new session starts with the next balance from the game. Sessions also end when you close the app, switch character, or have been away from the game for 10 minutes.
- **Passphrase** lets you enter a new passphrase.
- **Always on top** keeps the window above the game (use windowed or borderless mode).
- **Size** (the % box at the top right) scales the whole window. Pick a size from the list, or type your own (50–300 %) and press Enter. You can also hold **Ctrl** and turn the **mouse wheel** over the window, or press **Ctrl +** / **Ctrl −**, to change it in 5 % steps; **Ctrl 0** goes back to 100 %. The window keeps its position and remembers the size.
- **High-resolution screens:** the app follows Windows display scaling (for example 150 % on a 4K screen), so it stays sharp and 100 % looks about the same size on every screen.
- **Collapsible sections:** click the **Session**, **Contract**, **Transactions** or **Controls** heading to fold it away or open it again. With the transaction list folded away, the window shrinks to fit. For example, fold away everything except **Contract** for a minimal overlay with just your balance and tracked contract. The app remembers your choice.

## Data and privacy

- **What is stored:** your balance changes with time, amount, category, location, jurisdiction, ship, seat, movement state, CrimeStat and tracked contract; sessions (start, end, balances, character name); contract titles, givers and objective counts; deaths, downs and respawns.
- **Where:** only on your own PC, in `economy.db` in the app folder. Settings, including your passphrase, are in `config.json` in the same folder. The history page is written to `history.html` (and `history_<character>.html`).
- **Network:** the app only connects to the game's telemetry service on your own computer (`127.0.0.1:2942`). Installing it downloads Python packages from PyPI once. The app and the history page load nothing from the internet and send nothing anywhere.
- **Sharing:** nothing is shared with N.I.X., the author or anyone else. Telemetry is never pooled across players.
- **Keep it private:** don't share your `config.json` (it contains your passphrase). The `.gitignore` keeps these files out of Git.
- **Retention and deletion:** data is kept until you delete it. To delete everything, close the app and delete `economy.db`, `config.json` and the `history*.html` files, or delete the whole folder.

## Translating

All text is in `lang/<code>.json`. To add a language, copy `lang/en.json` to a new file (for example `lang/es.json`), translate the values, keep the keys and the `{placeholders}` as they are, and set `_language_name`, `_number_locale`, `_thousands_sep` and the date formats. It then appears in the language menu. Missing keys fall back to English.

## Updating

Download the new version and copy it over the old folder. Your `economy.db` and `config.json` are kept. If the update changes the telemetry interface files, delete the `gen` folder so they are made again on the next start.

## Support and privacy contact

Questions, bugs and privacy questions: open an issue on this repository's **Issues** page. Don't post your passphrase or your `economy.db` there.

A security problem in **the game's telemetry service itself** should not be posted publicly. Report it to Cloud Imperium Games at responsibledisclosure@cloudimperiumgames.com.

## Rules

This app follows the *Star Citizen Developer Terms and Licence*: it is free, non-commercial and for Star Citizen only, it uses only the interface RSI provides for third-party tools, it only reads data about the player using it, it keeps that data on the player's own device, and it never triggers game actions or automates gameplay. Your use of the game is governed by the Star Citizen Terms of Service.

## Licence

This project, including its own code, is distributed under the **Star Citizen Developer Terms and Licence** (see [LICENSE](LICENSE)). In short: you may use, adapt and share it for free, non-commercial Star Citizen projects. See [NOTICE.md](NOTICE.md) for third-party components.

## Trademarks

Star Citizen, Squadron 42, Roberts Space Industries, Cloud Imperium and related names and logos are trademarks of Cloud Imperium Games. This project is for Star Citizen, but is not affiliated with it.
