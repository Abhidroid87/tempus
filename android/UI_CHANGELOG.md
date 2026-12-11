# Phone UI changelog

Newest first. Every UI change adds an entry: what changed, and what it needs from the backend (or
"nothing"). Rules: `android/AGENTS.md`.

## 2026-12-11 (task chat sheet, chat order)

Changed: the task page no longer has the chat inline: a ✦ Chat button (shows "thinking…" while the PC answers) opens
`TaskChatSheet`, a full-height sheet; swipe down or back returns to the task. Chat messages sort by `CHAT_ORDER`
(time, then the PC message number, unsent last): a question and its reply share one transaction time on the PC.

Needs from backend: nothing.

## 2026-12-11 (sync page, simpler)

Changed: PC sync page is now a status card (Syncing… with the current step / Up to date / Can't sync with the reason),
last synced time, Sync now, and an Auto sync switch (`Settings.autoSync`: off stops the periodic worker, the live
listener and sync-after-change). Connection checks and recent actions are folded under Troubleshoot.

Needs from backend: nothing.

## 2026-12-11 (sync page): PC sync button on Home

Changed: the Home header + (add task) became ↻ PC sync (red dot when something is wrong; add stays on the tab bar +).
It opens the PC sync page (`SyncScreen`): what the PC sent, then the connection check (moved out of Settings),
which syncs once as it opens. Sync history shows the last 7 days; older finished entries are deleted on sync.

Needs from backend: nothing.

## 2026-12-11 (newest): chat list kinds, open task, delete

Changed: chat rows show a kind badge, "Open task ↗" / "Open goal ↗" (also in the chat header), and plain chats
have Delete (`repo.deleteChat`, op `assistant.delete`, hidden at once via `Settings.hiddenChats`).

Needs from backend: nothing.

## 2026-12-11 (latest): studies, estimates, research fields, task research

Changed: Habits cards show their studies (tap to read), Tempus's estimate and why; today's experiment says
why; "What Tempus researches"; task suggestions show research tips and "Research this task"; money insights
cite their source.

Needs from backend: nothing.

## 2026-12-11 (later): Habits (playbook), task suggestions, tasks never vanish

Changed:
- **Goals tab → Habits** (`Habits.kt`): today's experiment with Sounds good / Not today / Not for me, the ladder,
  research finds to approve, techniques with evidence and record.
- **Task page**: notes show only yours; "Tempus suggests" card with Add for suggested steps.
- **Data**: a task whose details contain something unexpected is still shown (before, it vanished and its
  page said "isn't on the phone yet").

Needs from backend: nothing.

## 2026-12-11: Goals tab (goals, money, stats), PC listening status

Changed:
- **Goals tab** (`GoalsTab.kt`, replaces the Stats tab): Goals (habit goals, savings goals with progress),
  Money (quick add: amount, category, needed/useful/not needed, note; this month's spent/earned/net;
  where it went; "What Tempus sees" insights; recent entries with delete), Stats (the old screen).
- **Chat**: the header says whether the PC is listening live, checking every 15 s, or not listening.

Needs from backend: nothing.

## 2026-12-10: black theme, tiles, the PC's assistant, keyboard, running task, alarms check

Changed:
- **Theme** (`Brand.kt`, `Theme.kt`): always black, flat tiles with hairline borders, status colours (`Status`).
- **Home** (`HomeScreen.kt`): the block you're in first, lit in its status colour (paused state with Resume);
  four tiles (Today, Next up, Missed, Earned); today's tasks as tiles with a status edge and a Missed pill.
- **Chat** (`Assistant.kt`, replaces `ChatTab.kt`): the PC's assistant. Chat list, "what is this about"
  picker, full-screen conversation (no tab bar), Tempus replies as plain text with a violet mark, change cards
  with Undo or Apply/Discard, "which task?" chips, "How Tempus did this", honest waiting/error states with retry.
- **Task page** (`TaskScreen.kt`): steps you can tick and annotate; the notes show "How to approach it" and
  "Suggestions"; its chat is the task's assistant conversation.
- **Settings**: "Are alarms working?" (each permission with Fix, next alarm, Test alarm in 10 s) and how the
  running task shows (now-playing card or Live Update chip).
- **Widgets**: black tiles, status colours, Pause/Resume and Done on the Now widget.

Needs from backend: nothing.
