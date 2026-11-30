# FinancialTracker

Personal desktop finance tracker built with [Flet](https://flet.dev).

## Setup

```
uv sync
```

## Usage

```
uv run flet run              # run the app (dev mode, hot reload)
uv run pytest                # run tests
```

## Logging expenses from your iPhone

Expenses can be captured on your phone with an Apple Shortcut and picked up by the app the next
time it starts. Nothing is entered into your books automatically: on launch, the app shows a
review dialog where every pending entry can be corrected, re-assigned, or discarded first.

There is no server and no third-party service involved. The phone and the Mac exchange a plain
file through iCloud Drive:

```
iCloud Drive/Financial Tracker/
  inbox.jsonl       written by the Shortcut, drained by the app
  imported.jsonl    what was imported (last 1000 lines)
  rejected.jsonl    unreadable or discarded entries (last 1000 lines)
  categories.txt    written by the app - one category per line, the Shortcut's picker
  profiles.txt      written by the app - one profile per line
  cards.txt         written by the app - "No card", then one credit card per line
```

Run the app once first. It creates that folder, writes `categories.txt` / `profiles.txt` /
`cards.txt` for the Shortcut's pickers, and seeds an empty `inbox.jsonl` - the Shortcut appends by reading that
file and saving it back, so it has to exist before the first run.

This needs iCloud Drive to actually be enabled (**System Settings → Apple Account → iCloud →
iCloud Drive**). If it isn't, the app leaves the folder alone rather than creating a local one
that never syncs, and says so in the log.

### Building the Shortcut

All three pickers are read out of the app, so neither the category, the profile nor the card list
ever has to be kept in step by hand. In the Shortcuts app, tap **+** and add these in order.

**Category picker**

1. **Get File** - *Service* **iCloud Drive**, **Show Document Picker** off, *File Path*
   `/Financial Tracker/categories.txt`
2. **Get Text from Input** - the file from step 1
3. **Split Text** - the text from step 2, *Separator* **New Lines**
4. **Choose from List** - the list from step 3, prompt `Category`
5. **Set Variable** - name it `Cat`, value **Chosen Item**

**Profile picker**

6. **Get File** - same settings, *File Path* `/Financial Tracker/profiles.txt`
7. **Get Text from Input** - the file from step 6
8. **Split Text** - *Separator* **New Lines**
9. **Choose from List** - prompt `Profile`
10. **Set Variable** - name it `Prof`, value **Chosen Item**

**Amount and description**

11. **Ask for Input** - *Input Type* **Number**, prompt `Amount`
12. **Set Variable** - name it `Amt`, value **Provided Input**
13. **Ask for Input** - *Input Type* **Text**, prompt `Description`
14. **Set Variable** - name it `Desc`, value **Provided Input**

**Date**

15. **Date** - leave it set to *Current Date*
16. **Set Variable** - name it `Day`, value **Current Date**

    This records when you *logged* the expense, on the phone. Leave it out and the app instead
    stamps the entry with the day it was **imported** - so anything captured on a Monday and
    imported on the Friday would land in your books dated Friday. Sending the date is what makes
    it safe to let the inbox sit for a few days.

**Card picker**

17. **Get File** - same settings, *File Path* `/Financial Tracker/cards.txt`
18. **Get Text from Input** - the file from step 17
19. **Split Text** - *Separator* **New Lines**
20. **Choose from List** - prompt `Paid with`
21. **Set Variable** - name it `Card`, value **Chosen Item**

    The first entry is always **No card**, for anything not paid by credit card.

**Write the line**

22. **Text** - paste this, replacing each `<...>` with the variable of that name from the
    suggestion bar:

    ```
    {"amount":"<Amt>","category":"<Cat>","description":"<Desc>","profile":"<Prof>","date":"<Day>","paid_with":"<Card>"}
    ```

    Keep the quotes exactly as shown, **including the ones around `<Amt>` and `<Day>`**. The
    Number field formats using your phone's locale, so on a comma-decimal device it produces
    `58,7`, which unquoted is not valid JSON; the date is worse, since its spaces break the line
    outright. Quoted, the amount is read with the same convention as every amount field in the
    app: `,` for decimals, `.` for thousands.

23. **Append to Text File** - *Service* **iCloud Drive**, *File Path*
    `/Financial Tracker/inbox.jsonl`, **Make New Line** on

Name it something short ("Log expense"), then add it to your Home Screen or run it with Siri.

Notes on the actions:

- **The six `Set Variable` steps are the point of this layout.** Three **Choose from List**
  actions all output a variable called *Chosen Item*, and two **Ask for Input** actions both
  output *Provided Input* - so without distinct names it is very easy for the Text action to
  pick up the wrong one and file every expense under the wrong category, profile or card. Naming
  them makes step 22 unambiguous. (If you'd rather keep it to fewer actions, you can instead tap
  each magic variable in step 22 and rename it there, but it's fiddlier to get right.)
- Steps 2-3 are the dependable way to turn a file into a picker: **Split Text** by new lines
  produces a plain list, which is why the app exports these as line-per-entry text rather than
  JSON. Do not use **Get Dictionary from Input** - it builds a dictionary, and **Choose from
  List** then shows keys with value previews instead of a flat list of names.
- File paths in **Get File** and **Append to Text File** are relative to the **iCloud Drive
  root**, so `/Financial Tracker/...` is the folder this app creates.
- Run the Mac app once before building this, so all three `.txt` files exist.
- Add or rename a category, create a new profile or mark an account as a credit card, and the
  pickers follow on the app's next launch with nothing to change on the phone.
- The date comes from the phone at capture time, not from the Mac at import time - see step 15.
  `22 Sep 2026 at 11:16` is the display style your phone will send, and it reads fine; the
  trailing clock time is dropped, since an expense is dated to a day rather than a moment.

### Notes on the format

- One JSON object per line. Only `amount` and `category` are required.
- `date` is technically optional - omitted, it defaults to the day of **import**, which is why
  the Shortcut above sends it. Its **year decides which database the expense lands in**, so a
  New Year's Eve expense imported in January still goes to the right year.

  Accepted shapes: ISO `2026-09-22`, ISO with a time, `22 Sep 2026`, `22 September 2026`,
  `Sep 22 2026`, `22.09.2026` and `22/09/2026`, each with an optional trailing clock time.
  Anything else is rejected rather than guessed at - it never silently falls back to today.

  Slash- and dot-separated dates are read **day first**, so `03/04/2026` is 3 April. Insert a
  **Format Date** action with a custom format of `yyyy-MM-dd` between steps 15 and 16 if you'd
  rather remove all doubt.
- To log an expense from a *past* day rather than the moment you're standing in the shop, change
  step 15's **Date** action to *Ask Each Time* - you'll get a date picker when the Shortcut runs.
- `profile` is optional and defaults to `Personal`, though the Shortcut above always sends it.
  A profile that has no data yet won't appear in `profiles.txt` (it lists profiles that already
  have a database), so create it once in the app before logging to it from the phone.
- `amount` can be a JSON number (`12.5`, dot-decimal, as JSON requires) or a **string**. A
  string follows the app's own display convention - `.` for thousands and `,` for decimals - and
  may contain arithmetic, e.g. `"12,50 + 3"`. Beware that the string `"12.50"` therefore means
  *twelve hundred fifty*.
- Quoting the amount, as the Shortcut above does, is what makes a comma-decimal phone work. If
  an amount does slip through unquoted (`"amount":58,7`), the app quotes it and reads it as
  `58,7` rather than rejecting the line - but the quotes in the Shortcut are the real fix.
- `paid_with` is optional: the name of a credit-card account (see *Credit cards* below). Missing,
  blank or `"No card"` means it wasn't paid by card. The review dialog checks it against the cards
  of the entry's target year and profile, and blocks the import until an unknown card is changed
  to a real one or to *No card*. A card only exists in a year once that year has been opened in
  the app (opening it copies the previous year's accounts), so log a January card expense from the
  phone only after opening the new year once.
- `description` is optional. `type` is optional too, and reserved for future entry kinds;
  if present, anything other than `"expense"` is ignored.
- A line the app can't read is moved to `rejected.jsonl` rather than being retried forever.
  An entry you *skip* in the review dialog stays in `inbox.jsonl` and comes back next launch -
  only importing or explicitly discarding it removes it.
- Entries can also be reviewed on demand from **Settings → Maintenance → Import from iPhone**.

## Transfer accounts

A transfer's **Source** and **Destination** are picked from the year's accounts (or *None*; at
least one must be set), so a typo can't create a stray account. A *Debt* or *Credit* transfer only
lists accounts of that kind; every other kind lists all accounts. To log a Debt/Credit transfer with
someone new, choose the kind first, then click **+** next to Source or Destination to create the
account (with an optional opening balance) and select it. An account can't be deleted while that
year still has transfers naming it.

## Credit cards

A credit card is a **Debt** account marked as a credit card: tick *Credit card* when adding it
in **Accounts**, or click the card icon on an existing Debt account's tile. Its monthly balance is
computed, never typed in:

- every expense with **Paid with** set to the card adds its cost to what you owe, from that
  expense's month on;
- paying the bill is a **Transfer** of kind *Debt* with the card as **destination** and the
  **source set to None**, which brings the balance back down. (A Debt transfer only offers Debt
  accounts in its Source/Destination, so your checking account isn't listed there.)

A refund is logged by lowering or deleting the original expense. The card's December balance
carries over into next year's opening balance, as with any Debt account, and **Settings →
Maintenance → Recompute Debt/Credit Balances** rebuilds cards too. A card can't be deleted, or
unmarked, while that year still has expenses paid with it.

## App password

Optionally, the app can ask for a password at startup. Set one from **Settings → Security → Require
password at startup** (minimum 10 characters, with at least one uppercase letter and one special character).
Three wrong attempts close the window.

This is a convenience lock, not encryption: the database files stay readable on disk to anyone with
filesystem access. It only stops someone who launches the app.

There is no in-app recovery. If you forget the password, clear it by hand:

```
sqlite3 ~/Library/Application\ Support/Financial\ Tracker/config.db \
  "DELETE FROM preferences WHERE key IN ('password_hash', 'password_salt');"
```

## Managing your data

The welcome page can rename, archive and delete your data:

- **Rename a profile** — the ⋮ menu at the end of its row. Every year is renamed together.
- **Archive** — the ⋮ menu (whole profile) or right-click a year. Archived data disappears from the
  app but is kept in the `Archive` folder inside the data folder, and can be brought back from
  **Archived** at the bottom of the welcome page.
- **Delete** — same menus. It's permanent, so you have to type the profile name to confirm.

**Back up all data** (on the welcome page, and in **Settings → Maintenance**) saves the whole data
folder — every year, every profile, the settings (`config.db`) and the archive — into one zip file.
To restore a backup, quit the app, unzip it, and replace
`~/Library/Application Support/Financial Tracker/` with the unzipped `Financial Tracker` folder
(**Show data folder** opens it in Finder). To restore a single year by hand, drag its
`{year}_{profile}_data.db` file back into that folder.

## Install as macOS app

See [Flet](https://flet.dev/docs/publish/macos/) for the prerequisite, then run:

```
uv run flet build macos
```

Builds `Financial Tracker.app` into `build/macos/`. Move the app to `/Applications` to install.

With Xcode 27 the first build fails: Flet's macOS template targets macOS 11.0, but Xcode 27 only
supports 12.0 and up, and Flet has no setting for it. The failed build still generates the Xcode
project under `build/flutter/macos/`, so raise its target there and build again:

- In `Podfile`, set `platform :osx, '12.0'`. Then, in the `post_install` block, add this line right
  after `flutter_additional_macos_build_settings(target)`:
  `target.build_configurations.each { |config| config.build_settings['MACOSX_DEPLOYMENT_TARGET'] = '12.0' }`.
  The pods keep their own targets otherwise.
- In `Runner.xcodeproj/project.pbxproj`, set every `MACOSX_DEPLOYMENT_TARGET` to `12.0`.

Flet regenerates `build/flutter` whenever its build inputs change, such as the Flet or project
version, which undoes these edits. After bumping either, expect the first build to fail again and
redo them.

## Requirements

Python >= 3.12
