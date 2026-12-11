GLITCHER FOR MAC - HOW TO OPEN IT

1. Drag Glitcher onto the Applications folder (the arrow next to it).
2. Open Applications and double-click Glitcher.

The first time, macOS says it cannot verify the app (it is not signed by Apple).
This is expected. To unblock it, once only:

  - Close the warning (Done / Cancel).
  - Open System Settings > Privacy & Security.
  - At the bottom of the page, next to "Glitcher", click "Open Anyway" and confirm.

If macOS says instead that the app "is damaged": open Terminal
(Applications > Utilities > Terminal), paste this line and press Return:

  xattr -cr /Applications/Glitcher.app

then open Glitcher normally.

Screen Recording: on launch Glitcher asks for permission to record the screen.
It is only used for the startup animation (the desktop that "breaks"); nothing is
saved or sent. Click "Open System Settings", enable Glitcher and then, when macOS
offers it, "Quit & Reopen": Glitcher restarts by itself with the full animation.
If you decline, the app still works and the animation starts from a dark screen.

This single app runs on every Mac, Apple silicon (M1, M2, M3, M4 and later) and Intel.
