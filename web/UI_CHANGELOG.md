# UI changelog

Newest first. Every UI change adds an entry: what changed, and what it needs from the backend (or
"nothing"). Rules: `web/AGENTS.md`.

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
