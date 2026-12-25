# Design system

Source: `web/src/index.css` (tokens) and `web/src/ui.tsx`, `web/src/charts.tsx` (components). Tailwind's own
palette is switched off, so a page cannot use a colour that is not listed here.

## Colour
| Token | Value | Use |
|---|---|---|
| porcelain | #F7F6F2 | page ground |
| surface | #FFFFFF | cards, sidebar |
| wash | #F3F2ED | hover, the customer's bubble, the takeover bar |
| muted | #ECEAE3 | active navigation, chart track |
| line / line-strong | #E8E6DF / #D6D3C9 | hairlines / control borders |
| ink / graphite / stone | #171715 / #34332F / #6C6B64 | text, strongest to quietest; ink is the primary button |
| olive | #52604A | focus ring and "rescue booked" data, nothing else |
| good / warn / bad | #3F6148 / #8A6420 / #99433A | status dots and errors only |

**One change from the brief:** stone is #6C6B64, not #77766F, so that 12px text passes 4.5:1 on porcelain.
**Gradient:** one, ivory to stone, behind the sign-in form.

## Type
Inter Variable, served by the app (no font service is called). Page 26px/600, section 18px, card title 14px/600,
body 13px, supporting 12px, metadata 11px. Figures use tabular numerals. AWBs are monospace.

## Shape and motion
4px spacing steps. Corners: 7px controls, 10px cards, 14px dialogs. Shadow only on the dialog, toast and phone
menu. Transitions 150ms, entrances 180ms, one easing curve. Reduced-motion settings turn all of it off.

## Components
| Component | Where | Notes |
|---|---|---|
| Shell | ui.tsx | Sidebar (drawer below 1024px), top bar with search ("/"), health from `/healthz`, operator |
| PageHead, Card, Empty | ui.tsx | |
| Notice | ui.tsx | Loading skeleton, or the error with Retry and the age of the data on screen |
| Status | ui.tsx | A dot and words; colour never alone |
| Confirm | ui.tsx | Native `<dialog>`; used for return, stop-messages and close |
| Toast | ui.tsx | Announced to screen readers |
| `.btn`, `.btn-main`, `.field`, `.link` | index.css | |
| Bars, Columns, Legend | charts.tsx | One measure in one colour: booked out of contacted. Values printed or on hover and focus |
