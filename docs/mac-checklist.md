# Check on a Mac

CI runs every test on a real Mac, but it cannot see the screen: a system window that never appears,
a permission prompt, the app icon, setup, Gatekeeper or a download can only be confirmed by a person
at a Mac. This list is how the Windows PC and the MacBook hand that over; an empty list means the Mac
side is fully checked. The `mac-check` skill works through it.

- **On Windows:** when a change is visible or clickable on a Mac in a way the tests cannot prove
  (system dialogs, Finder / Trash, `desktop.py`, the `.app` bundle, `setup.sh`, the updater, the
  downloads), add a line below in the same commit: what to click, what should happen, the code
  concerned, and the version it first shipped in. Pure logic and page content need no line.
- **On the MacBook:** after `git pull`, work through the list with the owner, fix anything that does
  not work, delete each line once it works (with a short note in the commit message), and push.
- **Before a release:** if an unchecked line covers a change going into the release, say so before
  publishing. The owner decides; a change that only touches Windows code need not wait.

## Waiting to be checked

- **A batch folder the Mac will not let the app open, first in the release after 1.1.7** (`desktop.unreadable_folder`, `review.batches`, `settings.environment`, `config.batch_dirs`). With a batch kept on the Desktop and Depop Seller not allowed into it: (1) the Batches page still lists every batch, and that one says "cannot open" with how to allow access, no photo count, and only Open folder (no Add photos, Import folder, Rename or Delete batch, and dropping photos on it does nothing). (2) Settings shows all its panels, Install as an app included, and that batch's row carries the same note. (3) System Settings > Privacy & Security > Files and Folders lists **Depop Seller** (not Python or Chrome); switch on Desktop Folder, close and reopen the app: the batch shows its photos again. If Depop Seller is not in that list, change the wording in `desktop.unreadable_folder`.
- **Its own app (Settings > Install as an app), first in the release after 1.1.6** (`desktop.py` "the installed app", `static/settings.html`, `static/sw.js`). (1) Open the app from its usual icon; Settings shows the panel with "not installed". Press **Install as an app** and install it, either straight away or from the Chrome tab it opens (button or address-bar icon). (2) Close every window and reopen with the usual icon: the window should now be the installed app - the Dock, a minimised window, full screen and Mission Control say **Depop Seller** with its icon, and Settings says "installed". If it still opens as Chrome, `desktop.app_id` or the profile check is wrong. (3) Check whether the Chrome icon also stays in the Dock while only Depop Seller is open (tell the owner either way). (4) Press the Depop button on the Sell tab: Depop's form fills in as before (the helper works in the installed window). (5) Quit the app, then open Applications > Chrome Apps > Depop Seller: the window says **Depop Seller is not open**. (6) Check that `chrome://apps` > right-click > Remove from Chrome removes it, as the Delete Depop Seller screen says.
