# UI quality audit

25 December 2026, against the local app with the 30 seeded test conversations. Not yet checked on the live link.

## Redesigned
| Screen | Before | Now |
|---|---|---|
| Command Center (`/desk`) | did not exist | Six figures, needs-you list, latest activity, seven-day chart, breakdowns |
| Shipments (`/desk?view=…`) | the inbox | Tabs, filters, sortable table, cards below 1280px |
| Case | two columns of boxes, fixed bar | Conversation with takeover controls under it, timeline, recovery, shipment, TMS write-back |
| Analytics | three tables | Figures and three bar breakdowns |
| Sign-in, customer chat | plain forms | Same behaviour, new system |

Influences: Linear (shell, density), Vercel and The Row (monochrome, black primary), Aesop and Aman (warm neutrals),
Stripe (ruled figure grid). Details: `design-research.md`. Colour and type: `design-system.md`.

## Preserved
Every earlier action and filter. No API, database or endpoint was changed. Added packages: `lucide-react` (icons)
and `@fontsource-variable/inter` (the font, self-hosted). Old links such as `/desk?view=needs_you` still work.

## Checked
- Screenshots of eight views at 1440, 1280, 1024, 768 and 390px: no sideways scrolling, no console errors.
- Clicked in Chrome, all passing: column sort, language filter, "/" shortcut, AWB search, take over with its toast,
  manual reply, return confirmation and cancel, hand back, close with a note, phone menu.
- TypeScript compiles; the production build and the Python tests pass.
- Two refinement passes. Fixed: figures wrapping at 1440px, a stretched empty card, filters wrapping, chart labels on
  phones, raw values (`day_after_tomorrow`, ISO dates), and a closed case that still said "You have this case".

## Left out on purpose
| Asked for | Why it is not there |
|---|---|
| Brand Configuration, Integrations, Settings, Conversations, Recovery Insights | Nothing in the backend would sit behind them; a case page is the conversation |
| Customer column in the table | The list API does not send names; only a case does |
| Separate "Escalate" and "Pause automation" | Take over does both |
| Sign out | There is no logout endpoint; a button could not clear the signed cookie |
| Notification centre | The "Needs you" count is the only real notification |
| Marketing page and photography | There is no marketing page |

## Limits
- Not tested with a screen reader, in Safari or Firefox, or on a real phone.
- "Latest activity" is built from the first page of the needs-you, waiting and rescued lists, not an activity feed.
- The seven-day chart makes seven metrics requests once a minute. Fine at pilot size.
- Sorting covers the rows loaded (50 at a time).
- Booking and address changes from the desk were not clicked in this pass (they write to the sandbox); their API
  is unchanged and covered by tests.
