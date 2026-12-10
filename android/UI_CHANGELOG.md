# Phone UI changelog

Newest first. Every UI change adds an entry: what changed, and what it needs from the backend (or
"nothing"). Rules: `android/AGENTS.md`.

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
