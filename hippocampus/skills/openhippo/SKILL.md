---
description: Open the Hippocampus app, the window that shows what Claude remembers about the user. Use when the user types /openhippo or asks to open, show or see Hippocampus or their memories.
---

Open the Hippocampus app for the user.

If the Hippocampus tool `open_app` is available, call it. Otherwise run this command in the background (it keeps running while the app is open, so do not wait for it to finish):

```
{command}
```

If that command is not found, try `hippocampus ui --auto-exit`, then `python3 -m hippocampus ui --auto-exit`.

If the app is already open, this brings its window to the front. Reply with one short line, such as: "Hippocampus is open."
