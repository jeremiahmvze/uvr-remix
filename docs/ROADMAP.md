# UVR Remix roadmap

Parked ideas, not scheduled. Newest first.

## Animation sweep
Give the web UI (gui_web/) a consistent motion pass, in the Goodhertz spirit: subtle, quick and purposeful.
- **Tabs:** crossfade or slide between Separate / Models / Settings instead of a hard swap.
- **Lists:** files fade in and out when added or removed; leaderboard rows re-sort smoothly when "Rank by" changes; detail panel fades its content when a different model is picked.
- **Feedback:**
  - progress bar eases rather than jumps;
  - Start button gets a pressed state and a running pulse;
  - a short "done" flourish when a separation finishes;
  - download progress fills inside the model row.
- **Drag and drop:** the drop zone highlights and scales slightly while files are dragged over the window.
- **Presets:** a brief highlight on the preset chip that was just applied or saved.
- **Background:** the colour washes drift slowly; this must stay cheap on CPU.
- **Rules:**
  - CSS transitions only, no animation library;
  - 120–250 ms durations, ease-out;
  - honour `prefers-reduced-motion`;
  - check that nothing stutters while a separation is using the GPU.
