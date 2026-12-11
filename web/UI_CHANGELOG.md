# UI changelog

Newest first. Every UI change adds an entry: what changed, and what it needs from the backend (or
"nothing"). Rules: `web/AGENTS.md`.

## 2026-12-11 (moving stars)

Changed: the space and chat starfields drift in three parallax layers (`index.css` star-drift*), two shooting stars in
chats, and the chat starfield is brighter (`.chat-stars` opacity .6).

Needs from backend: nothing.

## 2026-12-11 (always dark + your accent, Talk more, why it didn't happen, resizing)

Changed:
- **Always dark**: the theme switch is gone (top bar, sidebar, Ctrl K). The default accent is a soft white; the palette
  button in the top bar (`components/AppearancePicker.tsx`) picks a preset or any colour, and the sky-dome location.
  Saved on the PC (`/v1/appearance`); the phone follows on its next sync. `lib/theme.ts` applies it as CSS variables.
- **Talk more** (`components/TalkMore.tsx`) under Apply / Discard on every proposal (task, goal, money, assistant):
  puts "I like it, but …" (or a quick start) in the message box; the old proposal shows "Replaced by a newer proposal".
  "Which task?" cards get "Something else…".
- **Why it didn't happen**: the "why" nudge card has one-tap reasons (Too tired, Something came up, …) and
  "Explain in the task chat"; the AI's question is also in that task's chat.
- **Stars in chats**: a faint starfield with the odd shooting star behind every chat (`ChatStars`).
- **Resizing**: grid columns can't be pushed wider than the window (min-width 0), the dashboard's rows go 2-up before
  3-up, side panels (task, goal, tasks) wait for wide windows, the chat page stacks with a usable height.

Needs from backend: nothing (added: `/v1/appearance`, `/v1/blocks/{id}/skip`, nudge kind `why` with `block_id`).

## 2026-12-11 (TigerBeetle theme, real sky, timeline analytics, 12-hour clock)

Changed:
- **Theme** (`index.css`, `main.tsx`, `components/ui.tsx`): TigerBeetle-style. True black, white-alpha hairlines, a faint top
  sheen on tiles, mint accent (primary button is the mint pill), signal palette (`--color-tb-*`), Work Sans + JetBrains Mono
  (bundled via @fontsource). Status: lime running, cyan planned, coral missed, yellow paused, dim green done. Text on the accent
  uses `text-on-accent`. The light theme keeps the same meanings.
- **Space backdrop** (`components/tb.tsx` `SpaceBackdrop`, dashboard only, dark only): drifting star layers, nebula light,
  shooting stars, a dot field and an eclipsed planet with an orbiting moon. Tiles there are slightly see-through.
- **Real sky dome** (`lib/celestial.ts`, `components/CelestialClockDial.tsx`): real sun and moon positions (suncalc formulas)
  for your location (guessed from the time zone; the "≈ India" button saves the device location). Today's true sun path,
  the moon's real phase shape and track, sky colour interpolated from the sun's altitude, a horizon glow, stars that fade
  in with dusk, a meteor, drifting tinted clouds, hills the sun sets behind, golden/blue-hour bands and hour ticks on the
  ring, and a footer with daylight length, noon height and moon %. Header chip and dashboard wash use the same colours.
- **Timeline analytics** (`components/CelestialTimeline.tsx`, "Stats" toggle, on by default): Planned / Done / Left / Free /
  Missed / On plan (or Complete) figures that count up; life-area and status dot strips; a Plan dot lane (and Actual,
  with ActivityWatch) with one dot per 10 minutes under the hour axis.
- **Dashboard**: stat tiles use mono figures; 7-day momentum is a dot-matrix chart.
- **12-hour clock**: every time shows as AM/PM (`hm`, `clock12`, `hourLabel`); the timeline's 24h view is replaced by
  **AM** and **PM** halves (opens on the current one); Tracker axis and header too.

Needs from backend: nothing.

## 2026-12-11 (celestial dome, queue timeline, tracker & goals/money/task polish): 180° dome, adaptive header, auto-scrolling timeline

Changed:
- **180° Celestial Dome & Adaptive Header** (`components/CelestialClockDial.tsx`, `lib/celestial.ts`, `views/DashboardView.tsx`): converted the 360° circle into a sleek 180° semi-circular sky dome above the horizon baseline (Rise ↔ Set), removed the range slider and "Live" badge, gave the entire top Command/Greeting section an adaptive time-of-day atmospheric color wash, and tightened the 4 KPI stat tiles (`Focus today`, `Blocks done`, `Streak`, `Earned`) with progress bars and sub-labels to eliminate gaps.
- **Auto-Scrolling Queue-Aware Timeline** (`components/CelestialTimeline.tsx`): removed the sky/sun/moon animation strip from the timeline; added an always-visible `NOW` + `Queue (#1, #2, #3)` header banner, clear inline status/queue labels + subtask bars on every block, and a horizontally scrollable track that auto-scrolls to the active task / `now` needle (with a `Focus active` button).
- **Time Tracker** (`views/TrackerView.tsx`): added Prev/Today/Next week/day stepping, clickable life-area filter tiles, a `Routines` overlay toggle, tier badges and step counts in status lanes, and a live `HH:MM` badge on the grid's `now` line.
- **Goals & Money** (`views/GoalsFinanceView.tsx`, `components/MoneyChat.tsx`): realigned the Money Workspace into a clean 2-column layout (inputs, ledger, and category breakdown on the left; sticky AI Money Coach right beside them on the right) and replaced hardcoded light-theme pill/chart colors with dark-mode tokens.
- **Task Page** (`views/TaskPage.tsx`): upgraded into a structured `.tile` workspace with a compact hero card, quick `Start block` button, clean Markdown note preview/edit toggle, and dark-mode-native cards.

Needs from backend: nothing (previous backend requests remain listed below).

## 2026-12-11 (orbit dial & animations): 24h solar/lunar clock dial, sky micro-animations, top-bar theme switch

Changed:
- **24h Celestial Orbit Dial** (`components/CelestialClockDial.tsx`, integrated in `views/DashboardView.tsx` Command Header): circular 24-hour Solar & Lunar clock dial with Sunrise–Sunset horizon axis, 180°-opposite Sun & Moon axis vector, today's scheduled work blocks rendered as status-colored arcs around the 24h ring, living ambient mood states (twinkling stars, drifting daylight clouds, sleeping cloud + animated `Zzz` at night/paused), contextual living time-of-day thought, and a 24-hour time-travel scrubber slider.
- **Celestial Timeline animations** (`components/CelestialTimeline.tsx`, `index.css`): added rotating sun rays, breathing solar/lunar coronas, pulsing live beacon ring, twinkling night stars, drifting clouds, and late-night sleepy `Zzz` cloud animation (all disabled automatically under `prefers-reduced-motion: reduce`).
- **Top header cleanup** (`components/TopNav.tsx`, `components/Sidebar.tsx`, `views/DashboardView.tsx`): removed the End-of-day review button from the top bar and placed the synced Theme changer (`dark` / `light` / `system`) in its spot; kept the review action on Dashboard only when a review is actually due (and always accessible via Insights & `Ctrl+K`).

Needs from backend: nothing (adds on top of the previous entry's backend list).

## 2026-12-11 (redesign): collapsible sidebar, celestial sun/moon timeline, telemetry bento dashboard & focus dock

Changed:
- **Navigation & shell** (`components/Sidebar.tsx`, `components/TopNav.tsx`, `App.tsx`): replaced the crowded 10-pill top navigation with a collapsible grouped sidebar (`Workspace` + `Mind & Strategy`, responsive mobile drawer at `400px`) pinned with a live running-block status tile, plus a slim sticky utility header showing live local time and current solar/lunar phase. Added global `F` keyboard shortcut to toggle Focus Mode when a block is active.
- **Global Focus Dock** (`components/FocusDock.tsx`): persistent floating focus bar shown across non-Dashboard views whenever a block is active/current, with live `mm:ss` countdown, next-step one-tap check-off, and `Start` / `Pause` / `Complete` / `Focus` actions.
- **Celestial Solar & Lunar Timeline** (`components/CelestialTimeline.tsx`, `lib/celestial.ts`): replaced the bottom `vis-timeline` strip on Dashboard with an atmospheric SVG/HTML circadian timeline:
  - Continuous 24h sky gradient (night starfield, dawn, sunrise, daylight, solar noon, golden hour, twilight), dashed solar & lunar orbital arcs, and a live Sun/Moon orb (including lunar phase shadow) pinned to the `now` laser beam.
  - Defaults to an auto-centered `Now (±4h)` rolling window (plus `← 2h` / `2h →` pan, `Jump to now`, `Day (06–23)`, `24h Orbit`, and `Actual (AW)` ActivityWatch overlay toggle).
  - Interactive hover scrubber readout, clickable future free-time gaps (`+ Xm free`), quiet routine anchor bands, and an inline block quick-inspector (`Start`, `Pause`, `Done`, `Focus`, `Open task ↗`).
- **Telemetry Bento Dashboard** (`views/DashboardView.tsx`): merged the duplicate greeting + `YourDay` brief into a single Command Telemetry Header with inline focus-cap bar, dark-mode-safe KPI delta pills, a Hero Now Card with live SVG orbital countdown ring + interactive inline subtasks, **Life orbit today** area-balance bar, inline **Playbook Today's Experiment** card, **7-day momentum** chart, and **Week orbit** SVG completion rings.
- **Surface tokens & dark-mode polish** (`index.css`, `components/ui.tsx`, `views/AnalyticsView.tsx`): layered true-black elevation (`--color-surface-2`, `--color-hairline`), flat `.tile` / `.tile-elevated` surfaces without light-mode shadows, and replaced remaining hardcoded light-theme colors in `DashboardView` and `AnalyticsView` with `--color-s-*` tokens.

Needs from backend:
1. **Direct block reschedule / resize (`POST /v1/blocks/{id}/reschedule` or `PATCH /v1/blocks/{id}`)**: accept `{ start_at, minutes?, verify_only? }` so the timeline can support drag-to-move / drag-to-resize blocks directly with live domino impact preview (currently `CalendarView` only moves via task `not_before`).
2. **Slot-aware gap candidates (`GET /v1/tasks/fit?start_at=...&end_at=...`)**: return top ranked backlog tasks that fit a specific empty gap on the timeline (matching duration, energy/cognitive window, and priority) when clicking `+ Xm free`.
3. **Accurate elapsed focus seconds on `Dashboard.current` (`elapsed_sec`, `paused_sec`)**: expose accumulated active seconds so paused-and-resumed blocks show true elapsed work time rather than wall-clock `end_at - now`.
4. **Calibrated duration & reschedule count (`rescheduled_count`, `calibrated_min` on `Task`)**: allow showing pacing hints on blocks (e.g. from `duration_calibration`).
5. **Single-shot dashboard payload (optional perf)**: bundling `day_plan`, today's `blocks`, and `playbook.today` into `GET /v1/dashboard` would remove the multi-request waterfall on Dashboard load.

## 2026-12-11 (latest): chat list shows what each chat is about

Changed: each chat has a kind badge (Task, New task, Goal, Day plan, Chat); task and goal chats get an
"Open task" / "Open goal" link in the list and the chat header; plain chats can be deleted (with Keep/Delete).
Helpers in `lib/chatKind.ts`. Session has `focus_slug` (goal chats).

Needs from backend: nothing.

## 2026-12-11 (later): studies on every technique, research fields, task research

Changed:
- Playbook cards: "The research" (authors, year, title, venue, Read it), Tempus's estimate for you, and why
  (your data); today's experiment says why; "What Tempus researches" (10 fields); how it picks (cited).
- Task page: "From research" tips with links, and "Research this task".

Needs from backend: nothing.

## 2026-12-11: Playbook page, task suggestions apart from notes

Changed:
- **Playbook** (`views/PlaybookView.tsx`, nav "Playbook"): today's experiment with Sounds good / Not today /
  Not for me, the ladder, research finds to approve, every technique with evidence, source and record,
  "Find new techniques", recent experiments coloured by outcome.
- **Task page**: "Tempus suggests" card (approach, tips, suggested steps with Add) next to your notes.

Needs from backend: nothing.

## 2026-12-10 (later): black Notion-style theme, status colours, tracker fit, notifications, step notes

Changed:
- **Theme** (`index.css`, `lib/theme.ts`): true black by default (light still in the theme switch),
  Notion-like flat cards with hairline borders, system sans everywhere (Varela Round dropped).
- **Status colours** (`lib/status.ts`, tokens `--color-s-*`): green = in progress, cyan = planned,
  red = missed/overdue, amber = paused, dim green = done. Used by the Now card (Dashboard), the tracker
  grid, the tracker lanes (new **Overdue** lane) and the day ribbon (`.vis-item.missed/.paused/.active`).
- **Time tracker** (`views/TrackerView.tsx`): the grid fits the window (no sideways scroll), covers every
  hour that has something, sizes rows to the screen height, puts overlapping items side by side, and
  opens in Day view on phones. Lanes show 6 items with "Show all".
- **Notifications** (`components/AiBell.tsx`, `components/NudgeCard.tsx`, `lib/nudges.ts`): a notification
  centre (Now / Feedback / Earlier, unread dots, Mark all read). The suggestion reads like a notification:
  "Free 14:30–16:00 · 90 min", ideas as rows with one-tap Add, rare answers behind "…". Desktop
  notifications use the same short title and body.
- **Dashboard**: the search/ask bar is gone (the PC is for planning; chat lives on the Chat page); a plain greeting instead.
- **Notification centre**: no inner scrolling; the latest 4 items with "Show more". Slim theme scrollbars app-wide.
- **Steps** (`views/TaskPage.tsx`): click a step to open its notes (what you did, your approach), saved
  on blur into `checklist[].notes`; the assistant reads them.

Needs from backend: nothing.

Still lavender-era and worth a pass on black: `GoalPage`, `GoalsFinanceView`, `AnalyticsView` charts, `TaskForm`.

## 2026-12-10: assistant chat, profile, live updates, one notification feed

Changed:
- **Chat** (`views/ChatView.tsx`, `components/AssistantChat.tsx`): conversations list on the left.
  "New chat" asks what it's about first: Plan my day, New task, Just chat, a scheduled task, or a goal.
  Change cards show what really happened, with Undo, or Apply/Discard in "Ask before changing" mode.
  "Are you talking about…?" chips, and "How Tempus did this" (pipeline stages and skills), folded by default.
- **Task page** (`views/TaskPage.tsx`): the side chat is this task's own assistant conversation
  (`TaskAssistant`); the old comment-based chat UI is gone from here.
- **Profile** (`views/MemoryView.tsx`): "About me" document (view by section, edit as Markdown) and the
  one-time interview. The interview no longer appears in chat; it opens here once on first run.
- **Live** (`lib/live.ts`, `App.tsx`): refreshes when anything changes; the 30 s poll became a 5 min safety net.
- **Notifications** (`components/AiBell.tsx`, `lib/notify.ts`): the bell holds the current suggestion or
  check-in plus feedback and AI activity; desktop notifications once you allow them. Removed the
  on-page pop-ups (`FreeTimePrompt`, `DriftNudge`) and the nudge card on Dashboard and Today.

Needs from backend: nothing (all endpoints in the contract exist).

Open for a UI pass:
- Task notes are Markdown with "## How to approach it" / "## Suggestions" sections but are shown raw in
  the notes editor; render them nicely and keep editing simple.
- The chat list could group by focus (Today / Tasks / Goals) and search.
- `components/ChatDrawer.tsx` is now only used for `Interview` (and `TrackRecord`); its old chat
  parts can be removed once nothing imports them.
