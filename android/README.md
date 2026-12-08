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

## Open in Android Studio (recommended)

**File → Open →** select the `tempus/android` folder (not the repo root). Studio syncs Gradle, writes
`local.properties` with your SDK path, and offers to install anything missing (SDK 35, build-tools).
Add `tempus.supabaseUrl` / `tempus.supabaseAnonKey` to `local.properties` if you want them prefilled,
then press **Run ▶** with your phone connected (USB debugging on) to install and launch.

## Build and install from the terminal

Prerequisites: JDK 17 and the Android SDK (Android Studio installs both; or command-line tools +
`sdkmanager "platforms;android-35" "build-tools;35.0.0" "platform-tools"`).

```bash
cd ~/Downloads/Tempus/tempus/android            # wherever your Tempus checkout lives
cp local.properties.example local.properties   # then edit; or let Android Studio create it
cat > local.properties <<PROPS
sdk.dir=$HOME/Android/Sdk
tempus.supabaseUrl=https://<your-project-ref>.supabase.co
tempus.supabaseAnonKey=<SUPABASE_ANON_KEY from Tempus's .env>
PROPS
./gradlew testDebugUnitTest assembleDebug        # ~1.5 GB RAM cap, first run downloads dependencies
adb install -r app/build/outputs/apk/debug/app-debug.apk   # USB debugging on, or copy the APK to the phone
```

(`supabaseUrl` / `supabaseAnonKey` in `local.properties` are optional: you can type them on the sign-in screen.)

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
