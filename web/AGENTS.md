# Tempus web UI: rules for UI work

This folder is the PC dashboard (Vite + React 19 + Tailwind v4). If you are working on the UI, these
rules override anything else you'd normally do. The repo-wide guide is `../AGENTS.md`; read its "Design
system" section too.

## Scope: UI only

- **Edit only files under `web/`** (`src/`, `index.html`, `public/`, `package.json` for a UI dependency).
- **Never edit** `api/`, `android/`, `supabase/`, `n8n/`, `bin/`, `config/`, `docker-compose.yml` or any
  `Dockerfile`. Do not add or change endpoints, database fields, migrations or AI prompts.
- If the UI needs something the API doesn't give, **don't work around it in the UI and don't invent an
  endpoint**. Write it under "Needs from backend" in `web/UI_CHANGELOG.md`: what, why, the exact shape
  you'd want. Then build the UI with a clear empty or "coming soon" state.
- Keep business logic out of the UI. Times, free slots, conflicts, what was scheduled and whether a
  change worked all come from the API. The UI shows them; it never computes or guesses them.

## Log every change

Add an entry at the top of `web/UI_CHANGELOG.md` for every change: date, what changed (files and
screens), and **Needs from backend** (or "nothing"). The backend side reads that file before its next round.

## How to verify

- `cd web && npm ci && npm run build` must pass (TypeScript strict, no unused variables).
- Run as the normal user, never as root (the repo is shared with the owner's IDE).
- No new runtime dependencies unless needed; pin exact versions at least two weeks old.
- Light and dark themes both work (tokens in `src/index.css`, `@theme`); test at 1280 px and at 400 px wide.

## Design system (short)

- True black by default (Notion-like: flat `.tile` cards, hairline borders, system sans); light theme
  available. Top pill navigation (`components/TopNav.tsx`).
- **Look: TigerBeetle-style** (`index.css`): true black, hairline borders, Work Sans + JetBrains Mono
  (`tb-figure` / `tb-label` for numbers), dot-matrix charts (`components/tb.tsx`), space backdrop on the dashboard.
  Times are 12-hour everywhere (`hm`, `clock12`, `hourLabel` in `api.ts`).
- **Colour means status** (`lib/status.ts`): lime in progress, cyan planned, coral missed/overdue, yellow
  paused, dim green done. Never use these colours decoratively.
- **Mint (`accent`, text on it `text-on-accent`) is only for the AI and primary actions.** Life areas have their own hues
  (`--color-a-work`, `-learning`, `-health`, `-home`, `-money`, `-people`, `-other`); use `lib/areas.ts`.
- No pop-ups over the page for suggestions or reminders. Those go to the bell (`components/AiBell.tsx`) and
  to desktop notifications (`lib/notify.ts`). Dialogs are only for things the person opened themselves.
- Clicking any task anywhere opens its page (`openTaskPage(id)` from `lib/router.ts`).

## Backend contract (what the UI can rely on)

All calls go through `api()` in `src/api.ts` (it adds the `X-Tempus-Key` header). Types for everything
below are in `src/api.ts`. Paths are under `/v1`.

**Live updates**: `GET /events` streams `data: <version>` whenever anything changes (this browser, the
phone, the AI). Use `subscribeLive()` from `src/lib/live.ts`; `App.tsx` already refreshes on it. Don't poll.

**Assistant (chat)**
- `GET /chat/sessions?status=open|archived|all` gives `ChatSessionInfo[]`, newest first.
- `POST /chat/sessions {focus_kind, focus_id?}` returns `ChatSessionInfo` with `messages`. `focus_kind` is
  `general | task | goal | plan | day | new_task`. Tasks, goals and plans reuse their one session.
- `GET /chat/sessions/{id}` gives the session with `messages`. `PATCH` takes `{title?, status?}`; `DELETE` removes it.
  Sessions carry `focus_slug` (goal chats; task chats link by `focus_id`); use `lib/chatKind.ts` (`KIND`, `openFocus`).
- `POST /chat/sessions/{id}/messages {message, mode: "auto"|"ask"}` returns `{session, messages}` (the
  replies only; reload the session to get the user message with its real id).
- Message cards (`AssistantCard`):
  - `kind: "changes"`: `status` is `applied | pending | undone | superseded`; `lines` (what really
    happened, `ok:false` = needs attention); `actions` (pending ones can be removed by `id`).
  - `kind: "which"`: "Are you talking about…?" with `candidates`; answer with
    `POST /chat/messages/{id}/choose {kind: "task"|"new", id?}`.
  - `kind: "info"`: a plain answer.
  - Any card may carry `pipeline` (stages with `ms`) and `trace` (skills read and written). Show them
    folded under "How Tempus did this".
- `POST /chat/sessions/{id}/apply` and `/discard`: for pending changes ("ask before changing" mode).
- `POST /chat/sessions/{id}/pending/remove {action_id}` takes one item out of the pending changes.
- `POST /chat/messages/{id}/undo` undoes an applied change card.
- `GET /chat/focus-options` gives `{tasks (soonest first, next_at), goals, plans}` for the "new chat" picker.

**Profile**
- `GET /profile/doc` returns `{doc (Markdown, "## Section" headings), sections, interview_done}`; `PUT` with `{doc}` saves it.
- `POST /profile/interview/skip`. The interview itself is `POST /profile/interview` (see `Interview` in
  `components/ChatDrawer.tsx`). It is asked once, on the Profile page (`#/memory`), **never inside chat**.

**Skills (transparency)**: `GET /ai/skills` lists `{key, name, reads, writes, ops, background_check}`.

**Notifications feed**: `GET /nudges/current` (the current suggestion or check-in, with one-tap ideas;
answer with `POST /nudges/{id}` or `POST /nudges/{id}/use`); `GET /ai/activity` (`kind: advised` =
feedback). Both appear in the bell.

**Tasks**: `GET /tasks/{id}/detail`: `notes` are the person's own; `ai` = Tempus's suggestions
({approach, tips, steps}) shown separately ("Tempus suggests", steps added only on Add); `checklist` = steps
(each may have `notes`); `comments`; `upcoming` blocks. `PATCH /tasks/{id}` (changing `notes` refreshes `ai`).

**Playbook**: `GET /playbook` → {today: {label, task_id, answer}, cards: [{key, name, area, source, status,
what, why, evidence, source_url, wins, losses, rate, level, levels}], recent}; `POST /playbook/today
{answer: ok|not_today|not_for_me}`; `PATCH /playbook/{key} {status: active|off|declined}`;
`POST /playbook/research` → {proposed: [names]} or {skipped: reason}. Cards also have `references`
([{authors, year, title, venue, url, finding}]), `estimate` (0-1) and `fit` (lines); the playbook has `method`
(a reference) and `fields` ([{key, name}]); `today.why` (lines). Show references as readable citations with a link.
`POST /tasks/{id}/research` → {tips: [{tip, title, url}]} or {skipped}; tips also appear in `detail.ai.research`.

Everything else the existing views use (`/dashboard`, `/schedule`, `/insights`, `/analytics/*`, goals,
finance) is unchanged; read the calling component for its shape.
