# Proposal: `chat`: a messaging-app conversation, bubbles, names, times and ticks

Status: **built** (see *As built* at the end); owner answers folded in 2026-12-07. Owner request
(2026-12-06). Size **M**: the layout is a column, the work is in the bubble outlines, the
metadata placed inside them, and the handful of non-message rows.

A sibling of `balloons`: it reuses its text layout (`wrap(..., italic=True)`, the three
`size`s, spans), but the shapes and the reading order are those of a phone, not a comic.

## Is it worth it?

Yes, probably more than comic balloons. A chat mockup is a figure people make often and
make badly, from a screenshot (real names and numbers to blur, the wrong language, the
wrong theme) or by hand in Figma:

* **Chatbot and support flows.** "User asks, bot answers with three buttons, user picks
  one": the figure in every bot design doc, help-centre article and LLM product page.
* **UX specs and onboarding.** What the customer sees after ordering: the confirmation
  message, the delivery note, the "Rate us" reply.
* **Docs and slides.** A notification as it lands, an incident told as the team channel
  saw it, a phishing message in a security-awareness course.
* **Teaching.** A language lesson as a text exchange; netiquette; a dialogue in a novel
  written as messages.
* **A transcript as text.** The text form is the conversation as an export
  (`[10:02] Ana: …`), which is also how one is pasted into a ticket.

What it is not: a screenshot generator for a real app. No app logos, no app names as
styles, no status bar with a real carrier, no pixel-exact copy of any one app. Two
looks (`bubbles` and `flat`) cover the family, with tails and colours as settings.

## What the apps share (research)

Surveyed: WhatsApp, iMessage, Telegram, Signal, Messenger, Google Messages (SMS/RCS),
Slack, Discord, Teams, and chatbot widgets (Intercom-style, design-system chat components:
MUI X Chat, Telerik, Salesforce SLDS, Visa, SAP). Sources at the end.

| Element | How it is usually drawn | In |
|---|---|---|
| Sides | My messages on the right in the accent colour; others on the left, neutral | every phone app; bots |
| Grouping | Consecutive messages from one sender form a group: small gap inside it, a larger one between groups | all |
| Group corners | Inside a group the corners facing the sender's side get small (4 px vs 18 px), so the group reads as one column | Messenger, iMessage, Telegram |
| Tail | On the **first** bubble of a group (WhatsApp), on the **last** (iMessage, Telegram), or **none** (WhatsApp 2026, Signal, Messenger) | phone apps |
| Name | Above the first bubble of a group, others only, in group chats; coloured per person (WhatsApp) | group chats |
| Avatar | A circle beside the **last** bubble of an incoming group (Messenger, Telegram) or the first (Slack, Discord, Teams) | groups, flat |
| Time | Inside the bubble, bottom-right, small and grey (WhatsApp, Telegram); under the group (iMessage, Messenger); in the group header (Slack, Discord) | all |
| Status | ✓ sent, ✓✓ delivered, ✓✓ in the accent colour read (WhatsApp, Telegram, Signal); "Delivered"/"Read" under the last bubble (iMessage); a small avatar "seen" (Messenger) | phone apps |
| Date separator | A centred pill: "Today", "Yesterday", "Tue 3 Dec" | all |
| System note | A centred grey line or pill: "Ana joined", "Messages are end-to-end encrypted" | all |
| Reply / quote | A small block inside the top of the bubble: a coloured bar, the quoted name and one line of the quoted text | WhatsApp, Telegram, Signal, Slack, Discord |
| Reactions | Emoji pills hanging off the bubble's bottom edge (phone) or a row under the message (flat), with a count | all |
| Emoji-only | One to three emoji alone are drawn large, without a bubble | WhatsApp, iMessage, Telegram, Signal |
| Typing | A bubble with three dots | all |
| Unread divider | A full-width line "3 unread messages" | WhatsApp, Slack, Discord |
| Quick replies | Buttons or chips under a bot's message | bots, Telegram, RCS |
| Edited / forwarded / deleted | "edited" beside the time; "Forwarded" in italic above the text; "This message was deleted" in italic grey | WhatsApp, Telegram, Slack |
| Header | Avatar, name, a subtitle ("online", "typing…", "3 members") | phone apps |
| Composer | An input box with a placeholder at the bottom | all |
| Layout, flat | No bubbles, everything on the left: avatar, bold name, time on the group's first line, then the messages | Slack, Discord, Teams |

## Use cases

### 1. A support bot

```json
{
  "version": 1,
  "kind": "chat",
  "title": "Returns bot",
  "people": [{"id": "me", "name": "Me"}, {"id": "bot", "name": "Helpy", "bot": true}],
  "header": {"name": "Helpy", "subtitle": "online"},
  "messages": [
    {"from": "bot", "time": "10:02", "text": "Hi! What can I help you with?",
     "buttons": ["Track an order", "Return an item", "Talk to a person"]},
    {"from": "me", "time": "10:03", "text": "Return an item", "status": "read"},
    {"from": "bot", "time": "10:03", "text": "Sure. What's the **order number**?"},
    {"typing": "me"}
  ]
}
```

A phone-shaped column: the header bar, the bot's bubble on the left with its three
buttons under it, my bubble on the right in the accent colour with `10:03 ✓✓`, the bot's
answer, then three dots on my side.

### 2. A family group

Four people, a `{"date": "Yesterday"}` pill, `{"note": "Ana added Leo"}`, names in colour
over each incoming group, a reply quoting an earlier message, a 🎉 reaction with a count
of 3, and a message of two emoji drawn large without a bubble.

### 3. The incident channel (`style: flat`)

`#incidents` as a team chat: avatars with initials, bold names, times in the group's
header line, a `code` span, a ✅ reaction, an `{"unread": 2}` divider.

### 4. A phishing SMS (`tails: none`, `status` off)

One incoming bubble from "+34 600 000 000" with a link, a date pill: the figure for a
security-awareness slide.

## Fields

| Field | Where | Required | Decision |
|---|---|---|---|
| `people` | root | **yes** | 1–8: `id`, `name`, optional `initials` (default from `name`), `bot` (a small "bot" badge after the name). |
| `me` | root | no | The `id` whose messages go on the right. Default: the person with id `me`, else nobody (every message on the left, as in a channel). |
| `style` | root | no | `bubbles` (default: the phone look) or `flat` (the team-chat look: no bubbles, avatar and name per group, all on the left; `me` only bolds my name). Two looks only (owner, 2026-12-07). |
| `colors` | root | no | `color` (default) or `mono`. See *Colour and B&W*. |
| `scheme` | root | no | With `colors: color`: `theme` (default: the theme's accent), `green`, `blue`, `violet`, `grey`. Sets my bubble colour, the ticks' read colour and the background tint. |
| `tails` | root | no | `none` (default: all corners round, the group's inner corners small), `first` (a small hooked tail on the group's first bubble, at its top corner, the WhatsApp classic) or `last` (a tail at the bottom corner of the group's last bubble, iMessage). `bubbles` only. |
| `names` | root | no | `auto` (default: shown over incoming groups when there are three people or more), `always` or `never`. |
| `avatars` | root | no | `auto` (default: on with three people or more, and always in `flat`), `always`, `never`. An avatar is a circle with the initials, filled with the person's colour. No pictures. |
| `header` | root | no | `name`, optional `subtitle`: a bar across the top with an avatar circle. Off when missing. |
| `composer` | root | no | A placeholder string ("Message"), or `{"draft": "Sounds great, see y"}`: half-typed text in black with a caret after it, and the send button in the scheme colour. An input bar across the bottom, inset from the frame by its own height's half so its rounded ends sit concentric with the frame's corners (frame radius = bar radius + inset). Off when missing. |
| `frame` | root | no | `phone` (default for `bubbles`: a rounded rectangle, narrow, about 360 px of content) or `none` (bubbles on the page). `flat` has no frame. |
| `width` | root | no | `narrow` (default, a phone), `wide` (a desktop window). Sets the column width; bubbles are at most 75 % of it. |
| `messages` | root | **yes** | 1–30 rows, in order. A row is a message or one of the rows below. |
| `message.from` | message | **yes** | A person's `id`. |
| `message.text` | message | **yes** | Up to 60 words; the `balloons` spans (`code`, **bold**, *italic*), newlines kept. Emoji are text. One to three emoji alone are drawn at three times the size without a bubble. |
| `message.time` | message | no | A string as written (`"10:02"`, `"9:41 AM"`). Placed by `style`: inside the bubble bottom-right (`bubbles`), in the group header (`flat`). Not computed, not checked. |
| `message.status` | message | no | `sent` ✓, `delivered` ✓✓, `read` ✓✓ in the accent colour, `failed` (a red "!" beside the bubble). On my messages only. |
| `message.reply` | message | no | The index (from 1) of an earlier message: a quote block at the top of the bubble, with a bar in the quoted person's colour, their name and the first line of their text, cut with "…". |
| `message.reactions` | message | no | Up to 4 strings, each an emoji with an optional count (`"🎉 3"`): pills on the bubble's bottom edge, or a row under it in `flat`. |
| `message.buttons` | message | no | Up to 4 labels: outlined chips under the bubble, one per line when long. On incoming messages only (a bot's quick replies). |
| `message.edited` | message | no | `true`: "edited" before the time. |
| `message.forwarded` | message | no | `true`: "Forwarded" in small italic above the text. |
| `message.deleted` | message | no | `true`: "This message was deleted" in italic grey instead of the text; `text` not needed. |
| `{"date": "…"}` | row | | A centred pill, any text ("Today", "Tue 3 Dec"). Starts a new group. |
| `{"note": "…"}` | row | | A centred grey system line ("Ana joined", "Messages are end-to-end encrypted"). Up to 20 words. |
| `{"typing": "<id>"}` | row | | A small bubble with three dots on that person's side. Last row only. The header's `subtitle` can say it too ("Leo is typing…"). |
| `{"unread": n}` | row | | A full-width band "n unread messages". |

## Rules the layout follows

* **One column, top to bottom.** Nothing is placed sideways except by side: mine right,
  others left. The height is the content; the frame grows with it (no scrolling, no
  cutting the first messages off).
* **Groups**: consecutive messages from the same person with no row between them. 2 px
  between bubbles of a group, 8 px between groups (in type sizes, like `balloons`).
* **Corners**: the radius is about 1.2 type sizes; inside a group the corners on the
  sender's side that face a neighbour drop to 0.3 (Messenger's 18 / 4), and the tail
  corner, where there is a tail, is square with the tail hooked out of it.
* **A bubble hugs its text**: wrapped at 75 % of the column, then shrunk to the longest
  line. The time and ticks sit on the last line when they fit beside it (WhatsApp's
  trick), else on a line of their own, right-aligned.
* **The frame's corners and what sits in them are concentric**: anything near a rounded
  corner (the header, the composer) is inset so its own radius is the frame's radius
  less the inset, never a tight pill against a wide curve.
* **Reactions overlap the bubble's bottom edge** by half their height, on the side away
  from the sender, and push the next group down so they never touch it.

## Colour and B&W

* **`colors: color`** (default): my bubbles in the scheme colour at a light tint (dark
  text), theirs the paper colour with a hairline, the background a faint tint of the
  scheme; read ticks, links and quick-reply chips in the scheme's strong colour; names
  and avatars cycle the theme's categorical palette in `people` order. No per-message
  colours.
* **`colors: mono`**: black on white for print and e-ink. Emoji drawn from the monochrome emoji font, never in colour. Their bubbles outlined, mine
  filled with a light grey (or outlined with a heavier stroke under the `blueprint`-like
  line themes); read ticks told from delivered by shape alone (✓✓ filled vs ✓✓ hollow is
  too subtle, so read adds a small "Read" under the last bubble); names in bold, avatars
  as outlined circles with the initials. Emoji stay as they are (see *Output*).
* **`scheme`** is a short named list, not free colours: `theme`, `green` (the classic
  green chat), `blue`, `violet`, `grey`. A theme can add its own `[chat]` scheme keys.
* **Dark** is the `.dark.svg` that `drawspec build` already writes, from the theme.

## Refused, and why

| Refused | Why |
|---|---|
| App names as styles (`whatsapp`, `imessage`), logos, a status bar with carrier and battery | Not a screenshot generator for someone else's product; two looks cover the family. |
| Pictures, stickers, voice notes, files, link previews, maps | No images in drawspec. A later `attachment` chip could stand for them (see *Later*). |
| `x`, `y`, a bubble width | Placement follows the order and the side. |
| Colours per message or per bubble; fonts; sizes in points | As `balloons`: one font from the theme, the three sizes. |
| `reply` to a later message, `status` on someone else's message, `buttons` on mine, `typing` before the last row | A conversation has an order; these break it. |
| Threads (Slack's "3 replies" panel), polls, calls | Each is its own screen; a `note` can name them. |
| More than 30 rows, 8 people, 60 words a message | Readability budget: past that it is a transcript, and the text form is the better figure. |

## Output

* **SVG**: each message is an interactive item `message:<n>`, each person `person:<id>`
  touching their messages; replies are an item's neighbours too.
* **Text form**: the transcript, one line per message, `[10:03] Me: Return an item ✓✓`,
  dates as `--- Yesterday ---`, notes as `* Ana joined`, buttons as `[Track an order]`,
  reactions after the text in parentheses, a reply as `> Ana: first line…` above it.
* **PNG and emoji**: the rasteriser (resvg) reads only drawspec's bundled fonts, so the
  same PNG comes out everywhere; they have no emoji, so today a PNG with one is refused
  (`export._refuse_uncovered_text`) while the SVG shows it from the browser's emoji font.
  Fix in this kind's PR: bundle an emoji font subset, a few hundred common emoji, OFL.
  Colour (a COLR subset of Noto Color Emoji) if resvg-py draws it, else monochrome Noto
  Emoji; measured and decided while building. Uncovered emoji keep today's refusal.

## Later, not in this proposal

* `attachment`: a grey chip with an icon and a file name ("photo.jpg", "0:14 voice
  note") standing for media.
* A `panels` or `side-by-side` option: the same chat on two phones (sender and receiver).
* `dark`: already covered by the `.dark.svg` output of `drawspec build`.

## Decisions for the owner

Decided 2026-12-07: two looks (`bubbles`, `flat`); tails `none` by default, `first` and
`last` allowed; the phone frame on by default; the person `me` on the right by default;
emoji in PNG through a bundled font subset (not in this pull request, see *As built*). The scheme names and `fill: tint | solid` were approved as proposed ("go on", 2026-12-07). No questions remain open.

## Sources

* Ahmad Shadeed, *Building the Messenger chat component*:
  <https://ishadeed.com/article/facebook-messenger-chat-component/> (corners 18/4 px,
  avatar on the last bubble, reactions as pills, reply blocks, seen avatar).
* 9to5Google, *WhatsApp embraces rounded chat bubbles* (2026-03-09):
  <https://9to5google.com/2026/03/09/whatsapp-embraces-rounded-chat-bubbles/> (tails dropped).
* MUI X Chat, *Variants and density*: <https://mui.com/x/react-chat/basics/variants-and-density/>
  (bubble and compact variants, grouping, header with name and time).
* Slack help, *Change how messages are displayed*:
  <https://slack.com/help/articles/213893898-Change-how-messages-are-displayed> (clean
  vs compact).
* Salesforce SLDS, *Messaging UI*: <https://lightningdesignsystem.com/guidelines/messaging-ui/message-entries>;
  Visa, *Chat pattern*: <https://design.visa.com/patterns/chat/usage/>; SAP, *AI chat
  bubble*: <https://www.sap.com/design-system/btp/patterns/generative-ai/ai-chat-bubble/usage>
  (bot bubbles, quick replies, typing indicator).
* Ticks: one grey sent, two grey delivered, two blue read (WhatsApp; Telegram and Signal alike).

## As built

Built as proposed, as its own kind (`kinds/chat.py`), with a text form. What changed or
was settled while building:

* **`screen`, not `width`.** `width` is every document's canvas width, so the column's
  `narrow` / `wide` is `screen`. **`draft` is its own field** (a string draws the input
  bar with the words, a caret and a send button); `composer` stays the placeholder.
* **The colours are the theme's `[chat]` section**: the four schemes (background, tint,
  strong, read ticks), eight people colours, ink, grey, paper, line and failed. The
  emitter only paints declared colours, so they had to live in the theme; a chat is
  painted on its own background, so they are exempt from a sheet's contrast check. There
  is no `theme` scheme: `blue` is the default. `mono` uses the page's ink only (outlines,
  a 10 % wash on my bubbles, ticks told by opacity), so it follows a dark page.
* **Colours go to the others first**, in `people` order; mine comes last.
* **`TextLine` gained `paint` and `opacity`** (as `TextRun` has), for dark words on the
  chat's own paper, white words on solid bubbles and grey times.
* **Tails** are spliced into the bubble's outline (one shape, one stroke in `mono`); the
  column keeps a tail's reach free on both sides when tails are on, so a hook never
  touches the frame. Reactions hang from the bubble's bottom-left on both sides.
* **`flat`** draws no ticks (team chats have none) and puts `edited` after the text.
* **The transcript in ASCII spells an emoji by its name** (`:party-popper:`), as chat
  apps' shortcodes do; Unicode keeps the emoji.
* **Emoji in PNG** (0.5.2): a PNG draws emoji from a bundled Noto Emoji, which is
  monochrome, in the text's colour; the SVG keeps the viewer's colour emoji. A colour
  emoji font is about ten times larger, so it is not bundled.
* **Interaction:** each message is item `message:<n>` (counted from 1), touching its
  sender `person:<id>` (the avatar) and the message it quotes.

References: `chat-family` (a group: dates, a note, names, avatars, a reply, a reaction,
big emoji, typing, a draft), `-support` (a bot with quick replies, `tails: last`,
`green`), `-incident` (`flat`, `wide`), `-phishing` (`mono`, `tails: first`, a failed
send) and `-solid` (`violet`, `fill: solid`, forwarded, deleted and edited).
