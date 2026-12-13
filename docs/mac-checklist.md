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

- **A batch folder the Mac will not let the app open, first in the release after 1.1.7** (`desktop.unreadable_folder`, `review.batches`, `settings.environment`, `config.batch_dirs`). With a batch kept on the Desktop and Depop Seller not allowed into it: (1) the Batches page still lists every batch, and that one says "cannot open" with how to allow access, no photo count, and only Open folder (no Add photos, Import folder, Rename or Delete batch, and dropping photos on it does nothing). (2) Settings shows all its panels, and that batch's row carries the same note.
- **Depop Seller's own window, first in the release after 1.1.9** (`installer/mac_app.m`, the signed `Depop Seller.app`, `updates.replace_file`). After **Check for updates > Update** from 1.1.9 (the old window is a Chrome one), close it and open Depop Seller from its usual icon: (1) a window titled Depop Seller says "Starting Depop Seller..." and then shows Batches; the Dock icon stops bouncing; minimise it - the Dock shows the **Depop Seller** icon, not Chrome; full screen and Mission Control say Depop Seller. (2) macOS asks once "Depop Seller would like to access files in your Desktop folder" (with the line from Info.plist); Allow, and a batch kept on the Desktop shows its photos. Quit, reopen: it does not ask again. If it never asks and the batch still cannot open, run `tccutil reset SystemPolicyDesktopFolder dev.doyoungp.depopseller` and reopen. (3) In the window: Add photos opens the file picker; dragging photos from Finder onto a batch adds them; Rename and Delete batch show their dialogs; Cmd+C / Cmd+V work in a text box; Shop > Export CSV saves into Downloads and shows it in Finder. (4) Sell > the Depop button opens Depop in **Google Chrome** and the helper fills the form; Settings > the Claude sign-in link opens in the browser. (5) Close the window: the app quits within about 10 seconds, and opening it straight after works. (6) A second double-click while it is open brings the same window forward, with no second one. (7) The next update after this one: the window stays open while it installs, the pages reconnect, and macOS does not ask for the Desktop again. (8) The Chrome app from 1.1.7 (Applications > Chrome Apps > Depop Seller) can be removed in `chrome://apps`.
