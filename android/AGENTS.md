# Tempus phone app: rules for UI work

Native Kotlin + Jetpack Compose. If you are working on the phone UI, these rules override anything else
you'd normally do. Repo-wide guide: `../AGENTS.md`. PC UI rules: `../web/AGENTS.md`.

## Scope: UI only

- **Edit only** `app/src/main/java/app/tempus/ui/**` (screens and composables), `widgets/Widgets.kt` (the
  widget layouts only), and `app/src/main/res/**` (strings, drawables).
- **Never edit**:
  - `data/`: models, Repository, sync, outbox, Supabase
  - `sync/`, `live/`: the one Tempus notification (Hub), alarms, sounds (Sound), receivers
  - `blocker/`, `rewards/`
  - `AndroidManifest.xml`, `build.gradle.kts`
  - anything outside `android/`
- Screens call `Repository` functions; they never talk to Supabase, never build outbox payloads, and never
  compute schedule facts themselves (times, conflicts, what's free). If the UI needs data or an action that
  `Repository`/`Snapshot` doesn't offer, write it under "Needs from backend" in `android/UI_CHANGELOG.md`
  with the exact shape you want, and build the UI with an empty state.
- Keep notification behaviour as it is: changing what a notification *says* belongs in `live/`, which is
  backend work. Ask for it in the changelog.

## Log every change

Add an entry at the top of `android/UI_CHANGELOG.md` for every change: date, what changed (files and screens),
and **Needs from backend** (or "nothing").

## How to verify

`cd android && ./gradlew testDebugUnitTest assembleDebug` must pass (JDK 17, SDK 36). No new dependencies
without asking in the changelog. Test on a small phone (360 dp wide) and with the keyboard open.

## Design system (`ui/Brand.kt`, `ui/Theme.kt`)

- Always the black theme. Page `Brand.Mist` (black), tiles `SoftCard` (flat, hairline `Brand.Line` border),
  `StatusCard(color)` for something lit by its status, `GlassCard` once per screen at most.
- **Colour means status** (`Status` in `Brand.kt`, same as the PC): `Status.Progress` green = in progress,
  `Status.Planned` cyan = upcoming, `Status.Missed` red = missed/overdue, `Status.Paused` amber,
  `Status.Done` dim green. `Status.of(block)` decides; never use these colours decoratively.
- **Mint (`Brand.Violet`, kept its old name; text on it `Brand.OnAccent`) is only the AI and the primary action.**
  The palette matches the PC (TigerBeetle-style). Times show as 12-hour (`h:mm a`). Life areas keep their hues (`Areas.kt`).
- No pop-ups for suggestions: they are notifications (the phone's notification bar) and the Home nudge card.
- An open chat is full screen (no tab bar); inputs use `imePadding()`. The activity uses
  `windowSoftInputMode="adjustResize"`, so don't add extra keyboard offsets.

## What the UI can rely on (data contract)

- `Snapshot` (from `repo.snapshot`):
  - `tasks`, `blocks` (with `status`), `current(now)`, `paused(now)`, `upcoming(now)`, `resumeTarget(block, now)`
  - `sessions` (chat sessions), `chat` (messages, with `card` and `local_state`)
  - `day`, `nudge`, `stats`, `activity`, `ledger`/`balance`, `pc.state`
- Chat:
  - `repo.sessionFor(snap, focusKind, focusId)`
  - `repo.assistantSend(session, text, mode)`
  - `repo.assistantOp("apply" | "discard" | "undo" | "choose" | "pending.remove", session) { … }`
- Cards follow the PC contract (`web/AGENTS.md`, "Message cards"). `RChat.local_state` is
  `sending | waiting | error: …` for messages the PC hasn't answered yet.
- Blocks: `repo.start(b)`, `repo.pause(b, reason, "later", note, startedAt)`, `repo.complete(...)`, `repo.extend(b, 10)`.
- Tasks: `repo.updateChecklist(taskId, items)` (steps, with `notes`), `repo.updateTask(...)`.
- Money: `snap.money` (last 60 days), `snap.moneyState` (month, insights, savings goals, categories, currency),
  `repo.addMoney(amount, direction, category, necessity, note, day)`, `repo.deleteMoney(id)`.
- Playbook: `snap.playbook` (today, cards, recent), `repo.playbookToday("ok"|"not_today"|"not_for_me")`,
  `repo.playbookSet(key, "active"|"off"|"declined")`. Task suggestions: `RTask.ai` (approach, tips, steps);
  notes are the person's own; `ai.research` = tips with sources; `repo.researchTask(id)`. Playbook cards carry
  `references`, `estimate`, `fit`; show references with `ReferenceLine` (`Habits.kt`). Chats: `RChatSession.focus_slug` (goal chats), `repo.deleteChat` (op `assistant.delete`). Open a task from anywhere: `UiRequests.task.value = id`.
- `snap.pc.listening`: `realtime | watching | off` (how the PC hears the phone).
- Reusable pieces: `Conversation`, `assistantMessages`, `AssistantInput` (`ui/Assistant.kt`); `Pill`, `PillNav`,
  `Ring`, `CircleIcon` (`ui/Brand.kt`).
