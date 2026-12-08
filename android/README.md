# Tempus for Android (companion)

Phone side of Tempus: see your current block and today's plan, start / pause / complete blocks,
answer plan questions and free-time prompts, and earn unlock minutes by finishing blocks. Works
offline: everything you do is queued and reaches the PC through the Supabase relay.

**License:** GPL-2.0. The blocker is adapted from [Mindful](https://github.com/akaMrNagar/Mindful)
by Pawan Nagar (GPL-2.0), so this app is GPL-2.0 as well. Fine for personal use; if you ever
distribute it, ship the source.

## How it works
- **Sync** (`data/Repository.kt`, `sync/SyncWorker.kt`): every 15 min with network and right after
  each action: upload queued actions to `tempus_mobile_outbox`, read back which ones the PC applied,
  refresh the mirror (tasks, blocks, goals, pending plans, comments, free time, reward ledger, PC status).
  The screen shows the mirror **plus** your not-yet-applied actions, so taps feel instant offline.
- **Blocking** (`blocker/`): an accessibility service (Mindful's event handling, Reels/Shorts view-id
  detection and browser URL reading) enforces `FocusPolicy`:
  during a Tempus task block, distracting apps and short-video feeds are blocked and rewards can't be
  spent; outside blocks they stay locked unless you've unlocked earned time (switchable to "only during focus").
- **Rewards** (`rewards/RewardRules.kt`, same rule as the PC's `services/rewards.py`): finishing at
  least half of a scheduled block earns 20% of it (5–30 min). Pausing or skipping earns nothing.
  Spending unlocks distractions immediately, even offline.

## Outside the app
- **Live notification:** while a block runs, the notification bar shows a countdown, progress, the next
  subtask and **Done / Pause / +10 min**. Tempus asks for the notification permission once (Android 13+).
  Alarms at block boundaries make it appear and disappear even when the app is closed.
- **Android 16 Live Updates:** on Android 16 the running block is a Live Update: a countdown chip in
  the status bar and a progress bar split into one coloured segment per subtask, with a point at each
  boundary. Android 13–15 (or if you turn Live Updates off for Tempus) get the classic ongoing
  notification with the same buttons. The app compiles against SDK 36: the first sync in Android Studio
  downloads *Android SDK Platform 36* (about 60 MB) if you don't have it.
- **Widgets** (long-press the home screen → Widgets → Tempus): **Now** (block, minutes left, Done),
  **Today** (colour strip of the day) and **Earned** (balance + Quick add, which goes to the planning chat).

## Open in Android Studio (recommended)

1. On the PC, run `./bin/tempus supabase setup` first. The app build reads `SUPABASE_URL` and
   `SUPABASE_ANON_KEY` (public values; never the service key) from Tempus's `.env`, so the phone
   only ever asks for your **email and password**.
2. **File → Open →** select the `tempus/android` folder (not the repo root). Studio syncs Gradle and
   writes `local.properties` with your SDK path.
3. Press **Run ▶** with your phone connected (USB debugging on), or an emulator from Device Manager.

If you set up Supabase after building, just rebuild. (You can override the two values with
`tempus.supabaseUrl` / `tempus.supabaseAnonKey` in `local.properties`.)

## Build and install from the terminal

```bash
cd ~/Downloads/Tempus/tempus/android
./gradlew testDebugUnitTest assembleDebug        # ~1.5 GB RAM cap; first run downloads dependencies
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

## Supabase: push the phone schema + RLS, create your phone login

On the PC, from the Tempus folder:
```bash
./bin/tempus supabase setup      # pushes supabase/migrations (incl. 20261209000000_tempus_mobile.sql) with --remote
```
Then in the Supabase dashboard: **Authentication → Users → Add user** (email + password, auto-confirm).
Allow that login to use the relay:
```bash
./bin/tempus up && ./bin/tempus supabase owner you@example.com
```
On the phone: sign in with that email/password → Settings → **Enable Tempus blocker** (Accessibility)
and **Allow usage access**. On Android 13+ a sideloaded app first needs *Settings → Apps → Tempus →
⋮ → Allow restricted settings* before Accessibility can be turned on.
