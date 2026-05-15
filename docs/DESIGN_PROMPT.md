# Claude Orchestrator — Design System Prompt

> **Note:** This is a Textual TUI (terminal UI), not a web app. Standard
> web-design concerns (Google Fonts, motion easing curves, responsive
> breakpoints, WCAG contrast for pixel rendering) are replaced with their
> terminal equivalents: 24-bit color palette + 256-color fallback, ANSI
> styling, Rich markup conventions, Textual CSS (`.tcss`) layout, and the
> user's terminal font. The **web companion** section (later in this doc)
> is what you feed into claude.ai/design — claude.ai/design produces web
> HTML/CSS, so the web mockups it generates are docs / README hero shots /
> marketing pages, *not* the running product.

---

## How to read this document

This file is a **prompt package**, not a style guide. Each major section is
written so you can copy the section verbatim into a fresh Claude or
claude.ai/design conversation and get a usable result back. Sections
escalate in scope:

1. **Foundation** — the design system itself: aesthetic, palette,
   typography, spacing, motion, anti-patterns. Copy this as the system /
   first message when starting any new design conversation.
2. **Per-screen briefs** — one self-contained prompt per TUI screen, each
   with intent, layout grammar, ASCII wireframe, states, copy, and
   forbidden moves.
3. **Web companion prompts** — what to send to claude.ai/design to produce
   the docs site and README hero shots from this same palette.
4. **claude.ai/design implementation playbook** — exact pasting order, what
   to expect, iteration loop.

If you only have time to read one section before starting work, read
**Foundation → Aesthetic intent** and **Foundation → Forbidden defaults**.
Everything else flows from those two.

---

## Prompt 1 — Design System Foundation

You are designing the visual language for **Claude Orchestrator**, a Linux
TUI built with [Textual](https://textual.textualize.io/) that lets a
developer run many parallel Claude Code sessions in isolated git
worktrees. The user is almost always a working software engineer with a
high-quality terminal (24-bit color, ligature-capable monospace font,
GPU-accelerated). They look at this app for hours at a time while shipping
real work. The aesthetic must feel like a serious craftsman's tool — calm,
warm, legible — not a flashy demo and not a default-Textual app.

The product replicates the Mac "Conductor" app concept on Linux. Every
workspace is a long-running unit of work the user has committed to. The UI
should make the user feel **in control of multiple parallel agents** without
feeling busy or noisy.

### Aesthetic intent (the "why")

Three reference points. Internalize them before touching any token.

1. **A well-loved terminal config.** Gruvbox without the saturation, Solarized
   Dark with the cyan exorcised, Tokyo Night turned warm. The user has spent
   years tuning their terminal to feel like home; this app should feel like
   it *belongs* in that terminal rather than colonizing it.

2. **Editorial restraint.** Think of Anthropic's brand surfaces, or the
   Stripe docs site rendered through a warm filter. Every cell of the
   layout was deliberated. Chrome is suppressed; meaning is loud.

3. **The workshop feeling of lazygit and k9s.** Dense information, low
   decoration, every action one keystroke away, the tool fades and the
   *work* becomes the foreground. The user knows where to look without
   being told.

**The opposite of:** default Tailwind dashboards; Material's cool grays;
"purple gradient SaaS" energy; the cheery animated mascots of modern CLI
tools; the "everything is a card with rounded corners and a drop shadow"
school of design. None of those — they are wrong for this user, at this
hour, on this surface.

**One-sentence test.** If you can describe a screen as *"a well-typeset
page in a warm-toned terminal"*, you are aligned. If you'd describe it as
*"a dashboard"* or *"a UI"*, stop and reconsider.

### Mood word battery

calm · warm · workbench · deliberate · craftsmanly · legible · serious ·
unhurried · low-chrome · monastic · earned · long-session

Every choice should test against at least three of these. A choice that
tests well against "playful", "energetic", or "modern" is probably wrong.

### Forbidden defaults

```xml
<forbidden_defaults>
  <item>Default Textual theme — its cool blue/violet accent and gray surfaces are everywhere; using them makes this app look stock.</item>
  <item>Cyan as accent color — instantly reads as "another terminal tool from 2014".</item>
  <item>Pure white text (#FFFFFF) on pure black (#000000) — too harsh for long sessions, betrays the warm palette.</item>
  <item>Emoji status icons (🟢 🔴 ⚠️) — they render inconsistently across terminals and break monospaced alignment.</item>
  <item>Heavy box-drawing for every panel (double-line borders, corner ornaments) — visual noise; reserve borders for true containment.</item>
  <item>Generic Rich named colors (`green`, `red`, `yellow`) — they pick up whatever the user's terminal scheme remaps them to and break our palette.</item>
  <item>Web-style purple-to-pink gradients in ASCII art / banner text.</item>
  <item>"Bouncy" or "spring" pseudo-animations via repeated screen redraw — Textual transitions should be quick & elegant, not playful.</item>
  <item>Wall-of-text help screens without hierarchy — even the help screen needs typographic structure.</item>
  <item>Status dots that animate constantly — running indicator should be calm (steady glyph, no spinner unless work is genuinely active).</item>
  <item>Right-aligned numerics in mid-sentence — keep numerics inline-left like prose, the mono font already aligns columns.</item>
  <item>Title-case section headers in body copy — sentence case for UI strings, ALL CAPS only for `WORKSPACES`-style header labels rendered on $primary.</item>
  <item>Trailing punctuation in single-line hints — `"Press n to create one"` not `"Press n to create one."` — a TUI status hint is a label, not a sentence.</item>
  <item>Quoted strings to denote keybindings — render keys bold inline (`bold n`), never `"n"`.</item>
  <!-- STOP-INSTRUCTION: If a design choice you are about to make matches anything in this list, replace it with the warm-palette alternative below. -->
</forbidden_defaults>
```

### Color system (24-bit; hex codes are canonical)

Single warm-dark palette. No light mode. A high-contrast mode is optional
future work and uses the same hues at AA-compliant luminance.

| Token              | Hex       | Role                                                    |
|--------------------|-----------|---------------------------------------------------------|
| `background`       | `#1a1614` | App canvas — warm near-black, slight red bias           |
| `surface`          | `#23201d` | Sidebar, log content, default panel fill                |
| `panel`            | `#2d2926` | Raised surfaces — modals, header bars, status line      |
| `border`           | `#3a342f` | Hairline borders, separators                            |
| `foreground`       | `#ede4d3` | Body text — warm cream, never pure white                |
| `muted`            | `#8a8074` | Secondary text, dim hints, branch/age metadata          |
| `primary` (clay)   | `#c96442` | Header bars, focused selection, brand accent            |
| `accent` (gold)    | `#d4a574` | Highlights, modal titles, "done" state                  |
| `success` (sage)   | `#7fa860` | Running session indicator, +added diff lines            |
| `warning` (amber)  | `#d9a441` | Paused state, confirmation modal borders                |
| `error` (brick)    | `#b3503e` | Error state, -removed diff lines, destructive confirms  |

#### Hue reasoning (so you can extend the palette safely)

The palette is intentionally a **narrow warm wedge** on the hue wheel:
roughly 15°–60° (red through gold) plus one carefully desaturated sage at
~90° for "alive / running." Nothing in cool territory; no blues, no
violets, no cyans. The sage green is the **single concession** to cool —
it must remain low-saturation (S≈40%) or the palette breaks.

When you must introduce a new color (rare; resist first), it must:

1. Live in the 15°–90° hue range.
2. Have HSL lightness between 35% (`primary`) and 75% (`foreground`) — no
   pitch-darks, no near-whites.
3. Have saturation ≤ 60% (`primary` is the saturation ceiling).
4. Be tested against `surface` (`#23201d`) for 4.5:1 contrast at minimum.

If those four constraints can't all be met, the answer is "reuse `accent`
with a bold/dim modifier", not "add a color."

#### Surface stacking & elevation

Elevation is conveyed by **fill, not shadow** (terminals can't shadow).
The fill ladder, dark → light:

```
background (#1a1614)   the canvas
  └─ surface (#23201d)   default panel fill (sidebar, log content, tabs)
       └─ panel (#2d2926)   raised surfaces (modals, header bars, status line)
            └─ primary 30%  focused-but-not-active selection
                 └─ primary 50%  focused & in the focused list
```

Never stack `panel` on `panel` — if two adjacent surfaces would both be
`panel`, separate them with a `border` hairline instead. The eye reads
border edges much more cheaply than fill-on-fill contrast.

#### Color in context (paired usage)

| Foreground color | On `background` | On `surface` | On `panel` |
|------------------|-----------------|--------------|------------|
| `foreground`     | ✅ body text     | ✅ body text  | ✅ body text |
| `muted`          | ✅ metadata     | ✅ metadata  | ⚠️ avoid for text — too close |
| `primary`        | ✅ headers/labels on $primary fill | ⚠️ avoid as inline text — too hot | ⚠️ avoid as inline text |
| `accent`         | ✅ titles, DONE state | ✅ titles | ✅ titles |
| `success`        | ✅ glyph, RUNNING word | ✅ +diff, status | ✅ status |
| `warning`        | ✅ PAUSED, modal frame | ✅ PAUSED | ✅ PAUSED |
| `error`          | ✅ ERROR, -diff | ✅ ERROR | ✅ ERROR |

**Rule of thumb:** load-bearing colored text goes on `surface`; chrome and
header-bar text goes on a colored fill.

#### Status mapping (single source of truth for both Textual CSS and Rich markup)

```
IDLE     → muted   #8a8074   glyph: ~
RUNNING  → success #7fa860   glyph: >
PAUSED   → warning #d9a441   glyph: ||
DONE     → accent  #d4a574   glyph: +
ERROR    → error   #b3503e   glyph: !
```

Color is **never** the only signal — every status carries a glyph, so red-
green colorblind users and braille-terminal users still get the state.

**256-color fallback:** if `$COLORTERM` is not `truecolor`/`24bit`, Textual
auto-quantizes to the nearest 256-color cell. Verify each palette entry has
a usable 256-color analogue — if `muted` collapses into `border`, bump one.

**Contrast targets (terminal-rendered, monospaced):**
- `foreground` on `background`: ≥ 9:1 (well above AA Body)
- `foreground` on `surface`: ≥ 8:1
- `muted` on `surface`: ≥ 4.5:1 (AA Body floor)
- `success`/`warning`/`error` on `surface`: ≥ 4.5:1 each
- Never put `muted` on `panel` for non-decorative text — too close.

### Typography (terminal-aware)

The terminal font is the user's choice — we do not load fonts. We optimize
*for* well-tuned monospace fonts (the user almost certainly has JetBrains
Mono, IBM Plex Mono, Berkeley Mono, Iosevka, or similar).

**Hierarchy budget.** A monospace TUI has exactly four typographic levers:
**color, weight, case, spacing.** Use them in that order. Never reach for
underline, italic, or strikethrough as primary hierarchy — they're tertiary
at best and broken on many terminals at worst.

**Weight discipline.**
- Bold is *load-bearing* only: workspace name, STATUS word, modal title,
  key prefixes in help. Anything you'd say with stress in speech.
- Regular weight is the default for *everything else*, including section
  headers when paired with `accent` color (color is doing the work).
- `dim` (Rich) → `muted` (`#8a8074`) — use for metadata (branch, age, pid),
  empty-state hints, instruction lines under modal inputs.
- Reserve `text-style: italic` for hover-equivalent annotations only; many
  terminals render italic poorly. If you find yourself wanting italic,
  you actually want `muted`.

**Case discipline.**
- Sentence case for UI strings: `"Create workspace"`, `"No checkpoints yet"`.
- ALL CAPS only for **header strip labels** rendered on `$primary` fill —
  e.g. ` WORKSPACES `, ` OUTPUT `, ` TODOS `. These are visual chrome, not
  prose.
- Status words rendered inline (`RUNNING`, `DONE`) are caps because they're
  load-bearing tokens, not sentences.

**Numerics & code.** Counts, pids, hashes, timestamps inherit the same
mono font — no special treatment. Don't right-align numbers in lists; the
mono grid already aligns them. Don't add thousand-separators inside the
TUI (they collide with the spare aesthetic); the web companion may.

**Punctuation as separator.** Use `  ` (double-space) or ` · ` (middle
dot, surrounded by spaces) as a soft separator. Avoid `|` for soft
separation — it reads as a column rule, which is structural. Reserve `|`
for the status line, where it *is* structural.

**Web companion typography.** Pair **Inter Tight** (display, weights
400/500/700) with **JetBrains Mono** (code/numerics, 400/500). Both
available on Google Fonts. Never use Inter (the non-Tight version) for
display — too soft against the warm palette. Use Inter Tight for headings
only; body should be either Inter Tight 400 *or* JetBrains Mono 400 — pick
one per page and stay there.

### Spacing & layout

Textual's unit is **cell** (one character). Named tokens:

| Token        | Cells | Use                                              |
|--------------|-------|--------------------------------------------------|
| `pad-tight`  | `0 1` | Inline labels, status line, header padding       |
| `pad-comfy`  | `1 2` | Modal interior, help screen, welcome state       |
| `pad-loose`  | `2 4` | Welcome state hero block                         |
| `gap-row`    | `1`   | Margin-bottom between major sections in a panel  |
| `sidebar-w`  | `35`  | Workspace list column (min `25`)                 |

**The 35-cell sidebar is not arbitrary.** It's chosen so that
`{glyph}{name(20)}{branch(8)}{age(4)}` fits without wrapping for typical
workspace names. If you change one column width, recompute the sidebar.

**Layout grammar (the only patterns).**

1. **Strip + body.** A 1-cell header strip on `$primary` containing an
   ALL CAPS label, then `$surface` body below. Used by `WORKSPACES`,
   `OUTPUT`, `TODOS`, `CHECKPOINTS`.
2. **Frame + content.** A `tall $primary` (or `$warning`) border with
   `$panel` fill, centered. Used by all modals.
3. **Two-pane.** `sidebar-w` column on the left with `border-right: tall
   $border`, content takes `1fr`. Used by the main shell.
4. **Header bar + tabs.** Session header strip on `$panel` (not `$primary`
   — it's secondary chrome), then `TabbedContent` below. Used by
   `SessionView`.

There is **no** card pattern. There is no grid. There is no carousel,
accordion, popover, drawer, or breadcrumb. Resist all of them — every
addition to the layout grammar is a tax on the user's eye.

Borders are **hairlines** by default (Textual `tall`), never `heavy` or
`double`. Use `border-right: tall $border` for sidebar/content separation.
Modal frames are `border: tall $primary` (input) or `border: tall $warning`
(confirm).

### Motion (Textual transitions)

Textual transitions exist but are limited. Use them sparingly:

- **Selection highlight:** instant, no transition. Latency feel matters here.
- **Modal in/out:** Textual's default fade — do not override.
- **List/tab switches:** instant. No slide.
- **Status changes (IDLE → RUNNING):** instant color swap; never animate.
- **No spinners, no progress bars** unless work has measurable progress. A steady `>` glyph in `success` color is the running indicator.
- **Status line refresh** every 2s; do not animate the refresh — the values just update in place.

For any web companion (docs, marketing), the parallel rule is **quick &
elegant**: 120–180ms ease-out, no bounce, hero moments at most 240ms.
Easing: `cubic-bezier(0.2, 0.0, 0, 1.0)`. Reduced-motion snaps to end
state and preserves opacity transitions only.

### Microcopy & tone of voice

The product talks to a senior engineer. Tone:

- **Direct, no hand-holding.** `"No workspaces yet"` not `"You don't have
  any workspaces! Let's create one together."`
- **Verbs, not gerunds, for actions.** `"Create workspace"`, `"Merge to
  base"`, `"Remove workspace"` — never `"Creating..."` or `"Workspace
  creation"`.
- **Key prefixes inline-bold.** `"Press **n** to create one"` — bold the
  key, no quotes, no `<kbd>`.
- **Sentence case in body, ALL CAPS in chrome strips.** (See typography.)
- **No exclamation marks.** Ever.
- **No first-person plural.** Avoid `"Let's..."`, `"We couldn't..."`.
  Prefer impersonal: `"Couldn't reach branch origin"`.
- **No empathetic apology.** `"Couldn't merge — base branch has new
  commits"`, not `"Oops! Looks like something went wrong."`
- **No emoji.** Not in copy, not in errors, not in success messages.

Standard string library (copy these verbatim where applicable):

```
No workspaces yet. Press n to create one.
No todos. Press t to add one.
No checkpoints yet. Press c to create one.
No changes.
Couldn't reach base branch.
Press y to confirm, n or Esc to cancel.
Enter to confirm, Escape to cancel.
```

### Iconography (glyph system)

Glyphs are drawn from the **BMP ASCII range only** — no Nerd Font, no
PUA, no emoji. The full set used by the product:

```
Status:    ~  >  ||  +  !
Tree/list: (none — indent with spaces, never with └─ ├─ unless rendering a git tree literally)
Separators: ·  |
Diff:       +  -  @@
Bullets:    (none — use blank cell + bold key prefix instead)
```

Each glyph is paired one-to-one with a semantic state. Do not reuse `>`
for "expand", `+` for "add", or `!` for "important" — those collide with
status semantics. If you need a new glyph, choose from the unused ASCII
punctuation (`*`, `#`, `=`, `:`) and document its meaning here before
shipping.

### Component specs (Textual widgets)

**`Header` / `Footer`:** Textual built-ins, themed via `$primary` /
`$panel`. Footer shows BINDINGS — let Textual render it default.

**Workspace list item (`WorkspaceListItem`):**
- One row, no internal padding (`padding: 0`).
- Format: ` {glyph} {name}  {branch}  {age}` — single leading space, double-space separators.
- `glyph` in status color (bold for RUNNING/DONE/ERROR).
- `name` in `foreground`.
- `branch`, `age` in `muted` (Rich `[dim]`).
- Hover: background → `$panel`.
- Highlighted (focused): background → `$primary 30%`; focused-within-focused-ListView: `$primary 50%`.

**Session header bar:** `panel` background, `pad-tight`, format:
`{name}  {STATUS}  branch: {branch}  age: {age}  pid: {pid}`. Status word
bold + status color. Metadata labels (`branch:`, `age:`, `pid:`) in `muted`.

**Modals:**
- Centered, `border: tall $primary` (input) or `border: tall $warning` (confirm).
- `panel` background.
- Title row bold in `accent` (gold).
- Instructions row in `muted`, format: `Enter to confirm, Escape to cancel`.

**Tabs (Output / Todos / Checkpoints):** Textual `TabbedContent`,
unstyled. Active tab inherits `$primary` underline.

**Diff view:**
- `+added` lines: `success` (`#7fa860`)
- `-removed` lines: `error` (`#b3503e`)
- `@@` hunk headers: `accent` (`#d4a574`)
- `diff ` file headers: bold `primary` (`#c96442`)
- All other lines: `foreground`, no styling.
- No background banding per-line; let the diff structure breathe.

**Status line (bottom dock):**
- `panel` background, one cell tall, `pad-tight`.
- Format: ` {repo-name} | {N} workspaces | {M running} | selected: {name}`.
- Repo name bold; "M running" in `success` if M>0 else `muted` "none running".

**Help screen:**
- Two-column logical structure even though monospace.
- Key prefix `bold` (default weight in `foreground`); description in `muted` after `\t`.
- Section headers (`Global Keybindings`, `Navigation`) bold + `accent`.

### State coverage (apply to every screen)

Every screen must answer all five questions, in this order:

1. **Empty.** What does it look like with zero data? (Always specify copy
   verbatim — see microcopy library.)
2. **One.** Single item. Often this is where decoration creeps in; resist.
3. **Many.** N=20, N=200. What scrolls? What stays anchored? Does the
   selection remain visible?
4. **Error.** Network failed, git failed, file missing. Status word
   `ERROR` in `error` color, message line in `foreground`, no modal — keep
   the user in context.
5. **In transit.** Work in progress. Almost always: don't show a spinner.
   Show the steady `>` glyph in `success` and the timestamp of the last
   output line in `muted`.

If a screen brief doesn't cover all five, fill in the gap before
implementing.

### Accessibility commitments

- **Color is never the only signal.** Every status color is paired with a
  glyph (`~ > || + !`). A user with red-green confusion still gets the
  state from the glyph.
- **Contrast floor 4.5:1** for every text-on-surface pair (see Color
  section). Verified manually; no algorithmic tool because terminal
  rendering varies.
- **No dependence on hover.** Every action has a keybinding (already true).
- **No motion that can't be skipped.** Textual respects user terminal; we
  add no JS-style animations.
- **Screen-reader / Braille terminal:** out of scope (no Textual support
  layer), but glyph-first status indicators degrade gracefully when read
  aloud.

### Platform constraints

- **Terminal:** assume xterm-256color or better. Verify on alacritty,
  kitty, wezterm, gnome-terminal.
- **Min size:** 90×30 cells recommended. Below 80×24 the sidebar squeezes
  unusably; document, don't silently degrade.
- **No mouse required.** Mouse-as-bonus.
- **No clipboard integration** beyond Textual's defaults.

---

## Prompt 2 — Screen-by-Screen Brief

> **How to use:** each screen below is a self-contained prompt. To work on
> one screen, paste **Prompt 1 (Foundation)** above, then the screen brief
> for the screen you want. Each brief covers intent, layout, ASCII
> wireframe, all five states, micro-interactions, copy, accessibility, and
> things explicitly not to do.

### 1. Main shell (`ConductorApp.compose`)

**Intent.** A calm two-pane workbench. Sidebar lists workspaces; content
area shows the focused one. Header and footer are thin and stay out of
the way. This is the screen the user looks at the longest — design for
hour-five, not hour-one.

**Layout grammar.** Two-pane (grammar pattern #3). Vertical stack:
`Header` (1) → `Horizontal(sidebar-w=35, content=1fr)` (1fr) → `#status-line`
(1, docked bottom) → `Footer` (1).

**ASCII wireframe** (90 cells wide, abbreviated):

```
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ Claude Orchestrator                                                                  │  ← Header (Textual)
├─────────────────────────────────┬────────────────────────────────────────────────────┤
│ WORKSPACES                      │ auth-refactor  RUNNING  branch: feat/auth  age: 3h │
│  > auth-refactor  feat/au  3h   │ ─── Output ─ Todos ─ Checkpoints ─                 │
│  ~ doc-pass      docs/p…  1d    │                                                    │
│  + ingest-pipe   pipes/r  2h    │  > running tests...                                │
│  ! flaky-test    fix/fl…  4h    │  ✓ src/auth/session.py  12 passed                  │
│                                 │  ✗ src/auth/oauth.py    1 failed                   │
│                                 │    ...                                             │
├─────────────────────────────────┴────────────────────────────────────────────────────┤
│ claude-orchestrator | 4 workspaces | 1 running | selected: auth-refactor             │  ← status-line
├──────────────────────────────────────────────────────────────────────────────────────┤
│ n new   d diff   m merge   r remove   ? help   q quit                                │  ← Footer
└──────────────────────────────────────────────────────────────────────────────────────┘
```

**Visual hierarchy.** (1) the focused session in content; (2) the
workspace list in sidebar; (3) the status line; (4) footer keybindings.

**Key components.** `Header`, `WorkspaceList`, `SessionView`,
`#status-line` (`Static`), `Footer`.

**Five states.**
- *Empty:* sidebar shows `[dim]No workspaces yet. Press [bold]n[/] to
  create one.`; content shows the welcome screen (screen #9).
- *One:* sidebar shows the single workspace; content auto-focuses it.
- *Many:* sidebar scrolls; selection stays visible; no "1 of N" indicator
  needed — count is in the status line.
- *Error:* shell does not enter error state itself; child components do.
- *In transit:* status line "M running" colored `success` if M>0.

**Micro-interactions.** Selection in sidebar instantly updates content
pane (no transition). Status line refreshes every 2s.

**Mood.** calm, workbench, deliberate, warm.

**Do not.** Add a sidebar collapse animation. Add a "tooltip" on hover.
Add a search bar in the header — search is a future modal, not a chrome
element. Add a clock or system stats — this is a workbench, not a
dashboard.

---

### 2. Workspace list (`WorkspaceList`)

**Intent.** At-a-glance roster. The user should be able to scan ten
workspaces and locate the one they want without reading any individual
row carefully — color + glyph + position do the work.

**Layout grammar.** Strip + body (pattern #1). Header label
` WORKSPACES ` on `$primary` (1 cell tall, sentence-leading space).
`ListView` below taking `1fr`. One `WorkspaceListItem` per row.

**ASCII wireframe** (35 cells wide):

```
 WORKSPACES                       ← $primary fill, ALL CAPS, single leading space
 > auth-refactor  feat/au  3h     ← glyph in success (bold), name in fg, branch+age in muted
 ~ doc-pass       docs/p…  1d     ← idle: glyph in muted
 + ingest-pipe    pipes/r  2h     ← done: glyph in accent (bold)
 ! flaky-test     fix/fl…  4h     ← error: glyph in error (bold)
 || paused-spike  spike/p  6h     ← paused: glyph in warning
```

**Column widths inside the 35-cell sidebar:**
- Leading space: 1
- Glyph: 1 (or 2 for `||`) + 1 trailing space → 2–3 cells
- Name: 14 cells, truncated with `…` if longer
- Double-space separator: 2
- Branch: 8 cells, truncated with `…` if longer
- Double-space separator: 2
- Age: 4 cells, right-padded

(Total ≤ 35; one trailing cell of slack absorbs `||`.)

**Visual hierarchy.** (1) status glyph (color carries meaning); (2)
workspace name; (3) branch + age in `muted`.

**Five states.**
- *Empty:* sidebar shows `[dim]No workspaces yet. Press [bold]n[/] to
  create one.` Centered vertically inside the sidebar, padding `pad-comfy`.
- *One:* one row; the welcome-state content pane explains next steps.
- *Many (>10):* list scrolls; on selection change, scroll so selection is
  in the middle third of the visible area when possible.
- *Error (workspace failed to load):* row still shown with `!` glyph in
  `error`; name remains so the user can `r`emove it.
- *In transit (creating):* row appears immediately with `~` glyph and
  name; on first output line glyph swaps to `>`.

**Micro-interactions.** Up/Down moves selection instantly. `Enter` posts
`WorkspaceSelected` to parent. `j/k` aliases for Up/Down (vim).

**Mood.** clean roster, no decoration.

**Do not.** Add zebra-striping. Add a "last activity" sparkline. Add a
checkbox column. Add a context menu. Truncate names from the *left* — only
from the right, with `…`.

---

### 3. Session view (`SessionView`)

**Intent.** All the live state of one workspace — output, todos,
checkpoints — in a tab strip. This is the right-hand pane. It is where
the user's *attention* lives; the sidebar is peripheral.

**Layout grammar.** Header bar + tabs (pattern #4). Session header strip
on `$panel` (1 cell tall) → `TabbedContent` with three panes
(`Output`/`Todos`/`Checkpoints`) → tab content takes `1fr`.

**ASCII wireframe** (~55 cells wide of the 90-cell shell):

```
 auth-refactor  RUNNING  branch: feat/auth  age: 3h  pid: 48201   ← $panel strip
 Output ─ Todos ─ Checkpoints                                     ← tab strip, active gets $primary underline
                                                                  
  > running tests...                                              ← Output pane: RichLog
  ✓ src/auth/session.py  12 passed                                
  ✗ src/auth/oauth.py    1 failed                                 
    ...                                                           
```

**Session header bar format** (single line, `pad-tight`):
`{name}  {STATUS}  branch: {branch}  age: {age}  pid: {pid}`

- `{name}`: bold, `foreground`
- `{STATUS}`: bold, status color (RUNNING in `success`, etc.)
- Metadata labels (`branch:`, `age:`, `pid:`): `muted`
- Metadata values: `foreground` (not bold)

**Visual hierarchy.** (1) workspace name + STATUS word; (2) tab content;
(3) metadata labels.

**Five states.**
- *Empty (no workspace selected):* welcome screen (#9) — header bar is
  hidden.
- *Output empty:* RichLog renders nothing — no placeholder needed.
- *Todos empty:* `[dim]No todos. Press [bold]t[/] to add one.[/]`
- *Checkpoints empty:* `[dim]No checkpoints yet. Press [bold]c[/] to
  create one.[/]`
- *Error (workspace failed):* header bar shows `STATUS=ERROR` in `error`
  color; first line of Output pane is the error message in `foreground`,
  no modal.
- *In transit:* STATUS=RUNNING; Output auto-appends; do not auto-scroll
  if user has scrolled up (preserve their reading position).

**Micro-interactions.** Tab switches are instant (no slide, no fade).
Output log auto-appends; no auto-scroll fight. Number keys `1`/`2`/`3`
jump to Output / Todos / Checkpoints.

**Mood.** focused workbench surface.

**Do not.** Add a "clear output" button (use `Ctrl+L`-style binding
instead). Add a search field per-tab. Add tab close buttons (tabs are
fixed). Animate the underline on tab switch — instant only.

---

### 4. Input modal (`InputModal`)

**Intent.** Single prompt → string. Used for workspace name, prompts,
todo text, checkpoint message. The interruption should feel like a
courteous tap on the shoulder, not a popup.

**Layout grammar.** Frame + content (pattern #2). Centered, width 60,
`border: tall $primary`, fill `$panel`, padding `pad-comfy`.

**ASCII wireframe** (60 cells wide):

```
┌─ Create workspace ─────────────────────────────────────────┐
│                                                            │
│  Name                                                      │
│  ┌────────────────────────────────────────────────────────┐│
│  │ |                                                      ││  ← Input
│  └────────────────────────────────────────────────────────┘│
│                                                            │
│  Enter to confirm, Escape to cancel                        │  ← muted
└────────────────────────────────────────────────────────────┘
```

**Title row.** Bold + `accent`, sentence case, no trailing punctuation.

**Label row.** Above the input, `foreground`, regular weight, no colon.

**Input.** Single-line Textual `Input`. Cursor block in `accent`. No
placeholder — the title says what to enter.

**Instructions row.** `muted`, format: `Enter to confirm, Escape to
cancel`. No bold, no key wrap.

**Five states.**
- *Empty (no input yet):* cursor visible, otherwise empty.
- *One char typed:* no validation feedback inline; validate on submit.
- *Many chars:* input horizontally scrolls; no wrap.
- *Error (invalid submission, e.g. duplicate name):* instructions row is
  replaced by error message in `error` color; bring instructions back on
  next keystroke.
- *In transit (submitting):* modal stays open until parent confirms; do
  not show a spinner — the keystroke handling is instant.

**Mood.** courteous interruption.

**Do not.** Add an explicit "Cancel" button. Add helper text under the
input. Add validation-as-you-type. Animate the modal slide-in (Textual
default fade only).

---

### 5. Confirm modal (`ConfirmModal`)

**Intent.** Yes/no gate for destructive or significant actions (merge,
remove workspace). Firm but not alarming.

**Layout grammar.** Frame + content (pattern #2). Centered, width 50,
`border: tall $warning`, fill `$panel`, padding `pad-comfy`.

**ASCII wireframe** (50 cells wide):

```
┌─ Remove workspace ───────────────────────────┐
│                                              │
│  Remove auth-refactor and delete worktree?   │
│  Branch feat/auth will be kept.              │
│                                              │
│  y to confirm   n or Esc to cancel           │  ← muted, keys bold
└──────────────────────────────────────────────┘
```

**Title row.** Bold + `accent`, sentence case.

**Message.** `foreground`, one or two short lines. Reference the
specific object (`auth-refactor`, `feat/auth`) — never generic
("this workspace"). State the consequence on the second line if it
isn't obvious.

**Key hints.** `muted` with bolded key prefixes. Format exactly:
`**y** to confirm   **n** or **Esc** to cancel`.

**Five states.**
- *Default:* as drawn.
- *In transit (action running):* close the modal immediately, return
  control to parent; status appears in the session view, not here.
- *Error:* not the modal's concern — pass back to caller, which surfaces
  it in the session header.

**Mood.** firm but not alarming. The `warning` border is the cue; no red
border, no `!` in the title.

**Do not.** Use `error` border for "destructive" actions — the warm
amber `warning` is the universal "stop and confirm" cue in this product.
Add a third option ("Yes to all"). Default to `y` on Enter — Enter does
nothing here; the user must press `y` or `n`.

---

### 6. Diff screen (`DiffScreen` → `DiffView`)

**Intent.** Full-screen syntax-colored diff vs base branch. Technical,
precise, palette-aligned. The user is reading code, not a presentation.

**Layout grammar.** Strip + body. Header bar (file/title) on `$primary`
(1 cell) → `RichLog` filling the rest.

**ASCII wireframe**:

```
 DIFF  auth-refactor vs main                                     ← $primary strip
                                                                 
 diff --git a/src/auth/session.py b/src/auth/session.py          ← bold primary
 @@ -42,7 +42,11 @@ def authenticate(token: str):                ← accent
     if not token:                                               ← foreground
         raise ValueError("token required")                      
-    return validate_legacy(token)                               ← error
+    if token.startswith("v2_"):                                 ← success
+        return validate_v2(token)                               ← success
+    return validate_legacy(token)                               ← success
```

**Line styling.**
- `+added`: `success` (`#7fa860`)
- `-removed`: `error` (`#b3503e`)
- `@@` hunk headers: `accent` (`#d4a574`)
- `diff `, `index `, `+++`, `---` file headers: bold `primary` (`#c96442`)
- Context lines: `foreground`, no styling
- **No per-line background banding.** The structure breathes.

**Five states.**
- *Empty (no changes):* `[dim]No changes.[/]` centered in the body.
- *One file:* render normally.
- *Many files:* render normally; rely on terminal scroll. Do not paginate.
- *Error (couldn't reach base):* header strip retains label; body shows
  `Couldn't reach base branch.` in `error` color, no styling.
- *In transit:* not applicable (diff is computed synchronously on entry).

**Mood.** technical, precise, palette-aligned.

**Do not.** Add line numbers as a gutter — they create visual columns
that fight the diff. Wrap long lines — let the terminal scroll
horizontally. Syntax-highlight code beyond the diff colors — colors are
already meaning-bearing.

---

### 7. Log screen (`LogScreen`)

**Intent.** Generic full-screen read-only viewer for git log, output,
file lists.

**Layout grammar.** Strip + body. Header bar (title) → read-only
`TextArea` filling the rest.

**ASCII wireframe**:

```
 GIT LOG  auth-refactor                                            ← $primary strip
                                                                   
 a2650ac  Add .gitignore, remove venv from tracking     3h         ← foreground for hash/msg, muted for time
 720aebd  Initial commit: Claude Orchestrator TUI       1d         
 ...                                                               
```

**Format conventions.**
- Short hash (7 chars): `foreground`.
- Message: `foreground`.
- Relative time at right edge of body width: `muted`.
- Lines separated by single newline, no blank lines between.

**Five states.** *Empty:* `[dim]No log entries.[/]`. *Error:* error
message in `error` on first line. Others map to the generic strip+body
template.

**Mood.** archival.

**Do not.** Decorate with graph lines (`* | / \`) by default — only when
the underlying command (`git log --graph`) emits them, and even then
keep them in `muted`.

---

### 8. Help screen (`HelpScreen`)

**Intent.** Keybinding reference. The hierarchy must hold up despite
being all-monospace.

**Layout grammar.** Strip + body. Header bar `HELP` on `$primary` → body
on `$surface`, padding `pad-comfy`.

**ASCII wireframe**:

```
 HELP                                                              ← $primary strip
                                                                   
 Global keybindings                                                ← bold + accent
   n     New workspace                                             ← key bold, desc fg
   d     Diff vs base                                              
   m     Merge to base                                             
   r     Remove workspace                                          
   ?     This help screen                                          
   q     Quit                                                      
                                                                   
 Navigation                                                        ← bold + accent
   j/k   Up/down in workspace list                                 
   1-3   Switch session tab (Output/Todos/Checkpoints)             
   Esc   Close modal / leave full-screen                           
                                                                   
 Session actions                                                   ← bold + accent
   t     Add todo                                                  
   c     Create checkpoint                                         
   l     View git log                                              
```

**Row format.** `  {key:4}  {description}` — two-space indent, key bold,
4-char-padded for column alignment, two-space gap, description in
`foreground`. Multi-key bindings (`j/k`, `1-3`) treated as a single
4-char token.

**Section headers.** Bold + `accent`, sentence case, no underline, blank
row before (except first).

**Five states.** Static content only. No empty/error states.

**Mood.** a well-typeset cheat sheet, not a dump.

**Do not.** Add a search-in-help input. Group by frequency instead of
function (the function grouping above is the canonical order). Add
descriptions of *what each action does in detail* — keep one short
phrase per line; details belong in `README.md`.

---

### 9. Welcome state (empty `SessionView`)

**Intent.** First-launch and no-selection state. Doubles as a quick
start. Should feel like *an inviting empty studio*, not a marketing
splash.

**Layout grammar.** Frame-less body on `$surface`, padding `pad-loose`
(2 rows / 4 cols).

**ASCII wireframe**:

```
                                                                   
    Claude Orchestrator                                            ← bold + foreground
    Parallel Claude Code sessions in isolated worktrees.           ← muted
                                                                   
    Keybindings                                                    ← bold + accent
      n     Create a workspace                                     
      ?     Show full help                                         
      q     Quit                                                   
                                                                   
    No workspace selected.                                         ← muted
                                                                   
```

**Hierarchy.** (1) product name (bold, `foreground`); (2) tagline
(`muted`, one line); (3) `Keybindings` header (bold + `accent`); (4)
three most-essential bindings (`n`, `?`, `q`); (5) "No workspace
selected" hint in `muted`.

**Five states.**
- *Empty (no workspaces, nothing selected):* as drawn.
- *Workspaces exist but none selected:* swap the final line to
  `Select a workspace from the sidebar.`
- *Many workspaces:* identical — this screen is only shown when
  selection is null.
- *Error:* not applicable here.
- *In transit:* not applicable.

**Mood.** an inviting empty studio.

**Do not.** Add an ASCII art logo. Add a "Quick start" wizard. List more
than three bindings (the rest live in `?`). Use exclamation marks.

---

## Prompt 3 — Web companion (claude.ai/design target)

> **This section is what you actually paste into claude.ai/design.** The
> TUI is rendered in a terminal; you don't ask claude.ai/design to design
> it directly. Instead, the web companion is the docs site, README hero
> image, and (someday) browser dashboard — all of which should feel like
> they come from the same studio as the TUI.

### Web companion canon

- **Surfaces.** A docs site (multi-page), a single-page marketing /
  README hero, and a future browser dashboard. All three share tokens.
- **Mode.** Dark only, same palette as TUI. No light mode.
- **Type.** Inter Tight for display (weights 400/500/700), JetBrains Mono
  for body and code (400/500). Headings: Inter Tight. Body: pick one of
  Inter Tight 400 or JetBrains Mono 400, *per page*, and stay there.
- **Layout.** Max content width 720px for prose, 1080px for hero / docs
  shell. Single column. No three-column docs layouts — left nav + center
  content only.
- **Spacing scale (px).** 4, 8, 12, 16, 24, 32, 48, 64, 96. Use these and
  only these.
- **Radii.** 4px (inputs, small chrome), 8px (cards if you must),
  0px (default — flat). Never > 12px. No `rounded-full` except for
  status dots in marketing diagrams.
- **Borders.** 1px hairline in `#3a342f` (`border` token). No 2px
  borders. No double borders.
- **Shadows.** Reserved for hero moments only:
  `box-shadow: 0 2px 24px rgba(0,0,0,0.32)`. Default is no shadow.
- **Motion.** 120/180/240ms ease-out
  (`cubic-bezier(0.2, 0.0, 0, 1.0)`). Reduced-motion: opacity only.
- **Code blocks.** JetBrains Mono 400, `surface` background, 1px
  `border`, 16px padding, no rounded corners on docs pages (4px on
  marketing).
- **Imagery.** Where the TUI would show ASCII screens, the web companion
  shows **literal terminal screenshots** (or pixel-perfect HTML mockups
  styled as terminals). No iconography sets, no illustration. The
  product *is* the imagery.

### Forbidden on web

- Drop shadows on cards.
- Rounded-2xl / rounded-full on anything that isn't a status dot.
- Gradient buttons. Gradient backgrounds. Gradient anything.
- Glassmorphism (`backdrop-filter: blur`).
- Animated SVG illustrations.
- Three-column docs layouts (left nav + center content only).
- Sticky CTAs that follow scroll.
- Cookie banners that block content.
- Carousels.
- "Trusted by" logo strips.

### Web companion pages (the three you actually need)

1. **Marketing hero (single page).** Headline, one-paragraph subhead,
   embedded terminal screenshot, three feature blocks below, install
   command in a code block, footer. No nav.
2. **Docs shell.** Left nav (sectioned, sentence case, `muted` for
   inactive), center content (720px), no right TOC. Code blocks
   prominent.
3. **Quickstart page.** A specific docs page: numbered steps (1–5),
   each step is a heading + one short paragraph + one code block.
   Concrete, no hand-holding.

For each of those pages, the per-page prompt template is:

```
[Paste Foundation (Prompt 1) above]
[Paste Web companion canon (this section) above]

You are designing the {marketing hero | docs shell | quickstart page} for
Claude Orchestrator. Generate production-quality HTML + CSS (single file,
no JS unless strictly necessary). Inter Tight + JetBrains Mono from
Google Fonts. Honor every constraint above. The page should feel like a
well-typeset terminal manpage rendered for the web — dense, calm, warm.

Content for this page: {paste content / outline}.

Generate the full file. No placeholders.
```

---

## Prompt 4 — claude.ai/design implementation playbook

Here is the exact, step-by-step way to take this design system into
claude.ai/design and produce shippable artifacts.

### Step 0 — Prerequisites

- Open https://claude.ai in your browser. Make sure you have access to
  the design tool (the "design" capability or the `/design` skill on
  your account).
- Have this directory open in your editor:
  - `design/DESIGN_PROMPT.md` (this file)
  - `design/design.tokens.json`
  - `design/prefix-full.txt`
- Decide your target. Most likely one of:
  - **A:** Web companion (marketing hero, docs shell, quickstart) — the
    common case.
  - **B:** A high-fidelity web mockup of the *TUI itself* (for a
    README hero shot or pitch deck).
  - **C:** A future browser dashboard (same palette, different content).

> claude.ai/design generates **web** (HTML/CSS, optionally React). It
> does **not** generate Textual `.tcss`. If your target is the running
> TUI, use the per-screen briefs above as prompts for a regular Claude
> coding session — not claude.ai/design. Use claude.ai/design only for
> targets A, B, or C above.

### Step 1 — Prime the conversation (the system message)

Start a new claude.ai/design conversation. As the **first message**,
paste:

1. The full contents of **Prompt 1 — Design System Foundation** above
   (from `## Prompt 1` down to `---` before `## Prompt 2`).
2. Then the full contents of **Prompt 3 — Web companion canon** (the
   "Web companion" section).
3. Then a one-line instruction:
   `Acknowledge the system. Do not produce any design yet — wait for the
   per-page brief.`

Claude should respond with a short acknowledgement. If it tries to
generate a design immediately, reply `Wait. Acknowledge only.` and
proceed.

### Step 2 — Inject the tokens (machine-readable)

As the **second message**, paste the full contents of
`design/design.tokens.json` inside a fenced code block, prefaced with:

```
Here is the W3C DTCG tokens file for this system. Treat these values as
canonical. When you generate CSS, define them as :root custom properties
named --color-background, --color-surface, etc., resolving the {color.x}
references. Acknowledge only — do not design yet.
```

This gives claude.ai/design the exact hex values rather than letting it
re-derive them.

### Step 3 — Request one page at a time

As the **third message**, paste one of the per-page prompts from
**Prompt 3 — Web companion pages**. For the marketing hero, the message
looks like:

```
You are designing the marketing hero page for Claude Orchestrator.
Generate one self-contained HTML file with embedded CSS (no JS).
Inter Tight + JetBrains Mono from Google Fonts. Honor every constraint
in the system foundation and web companion canon above.

Page content:
- Headline: "Parallel Claude Code, in isolated worktrees."
- Subhead (one short paragraph): explain that the tool lets you run many
  Claude Code sessions side by side, each in its own git worktree, all
  visible in one warm-toned TUI.
- Below the subhead: a literal-looking terminal screenshot mockup (HTML
  + CSS only, no image) showing the main shell wireframe from screen #1
  in the design prompt.
- Three feature blocks underneath, each a short heading + one-paragraph
  body. Suggested: "Isolated by git worktree", "Status at a glance",
  "Keyboard-first".
- Install block: a code block with `pipx install claude-orchestrator`.
- Footer: one line, muted, with a GitHub link placeholder.

Generate the full file. No placeholders, no lorem ipsum.
```

claude.ai/design will return a previewable HTML file. **Do not iterate
yet.** Save the file as `design/output/marketing-hero-v1.html` so you
have a baseline.

### Step 4 — Iterate (one constraint per turn)

Iteration is where designs drift. The discipline is **one constraint per
turn**, framed positively, with a reference back to the design system.

Good iteration prompts:

- `The hero terminal screenshot has rounded corners. Per the system,
  default radius is 0px and only marketing chrome may use 4px. Make the
  terminal frame 0px radius.`
- `The install code block has a drop shadow. Per "Forbidden on web", no
  drop shadows on cards. Remove it.`
- `The "Trusted by" strip violates the forbidden list. Remove the
  section entirely.`
- `The headline is Inter (non-Tight). Per typography, display is Inter
  Tight only. Swap.`

Bad iteration prompts (avoid):

- `Make it pop more.` (Vague; will produce drift.)
- `Add some visual interest.` (Will violate the anti-decoration stance.)
- `Make the buttons rounder and add some shadows.` (Stacks constraint
  violations; design will drift away from the system.)

After each iteration, **save a new version** (`marketing-hero-v2.html`)
so you can diff and revert.

### Step 5 — Lock the page

When a page is right:

1. Save the final file under `design/output/`.
2. In the conversation, ask Claude:
   `Lock this version. Summarize, in three bullets, the system rules you
   relied on for this page so a future reviewer can audit them.`
3. Paste that audit into a comment at the top of the saved HTML file.

### Step 6 — Move to the next page

For each subsequent page (docs shell, quickstart):

- Start a **new claude.ai/design conversation** (don't pile pages onto
  one conversation — context bleed produces inconsistency).
- Repeat steps 1, 2, 3 with the next page's prompt.
- Resist the urge to ask claude.ai/design to "match the previous page" —
  re-priming with the tokens is more reliable.

### Step 7 — Cross-page audit

Once all pages exist, open them all in browser tabs. Audit:

- Same Inter Tight weight for H1 across pages?
- Same spacing scale used?
- Code blocks identical in border / padding / font?
- Same warm palette — no drift toward saturated `primary`?
- All forbidden items absent (no shadows, no gradients, no carousels)?

Any drift found: open the affected page's HTML file directly and fix it
by hand. Do not re-prompt claude.ai/design for cross-page consistency —
hand-fixes are faster and less likely to regress.

### Step 8 — Hand off to engineering

The HTML files in `design/output/` are the spec. To implement:

- Extract `:root` custom properties into a real CSS file
  (`web/styles/tokens.css`) — they should already match
  `design.tokens.json`.
- Port the HTML structure into the chosen web framework (Next.js, Astro,
  whatever the docs site lands on).
- Keep the saved `.html` files in the repo as the **visual contract** —
  any pull request that changes the docs UI must be reviewed against
  these files.

### Common failure modes & fixes

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Output looks like a generic dark dashboard | System prompt wasn't pasted, or was paraphrased | Restart conversation, paste Foundation verbatim |
| Colors are *close* but slightly off | Tokens not injected as second message | Paste `design.tokens.json` and request a re-render |
| Rounded corners keep appearing | Default model bias | One-shot fix: `Set all border-radius to 0 except marketing chrome which may be 4px.` |
| Drop shadows keep appearing | Same | One-shot fix: paste the "Forbidden on web" list again and ask Claude to remove every match. |
| Inter (non-Tight) shows up | Google Fonts default fallback | `Replace every Inter reference with Inter Tight from Google Fonts.` |
| Page becomes a "modern SaaS" layout (gradients, glass, 3-column) | Conversation has drifted | Save current state, start a new conversation, re-prime |
| Terminal mockup uses emoji or box-drawing nerd fonts | Foundation glyph section ignored | `Replace emoji/glyphs with ASCII-only: ~ > || + !` |

### When **not** to use claude.ai/design

- Designing the running TUI. Use a regular Claude coding session with
  the per-screen briefs.
- Designing icons or illustrations. We don't ship those — the product
  *is* the imagery.
- Doing logo work. Out of scope for this design system.

---

## Mood words (canonical)

calm · warm · workbench · deliberate · craftsmanly · legible · serious ·
unhurried · low-chrome · monastic · earned · long-session
