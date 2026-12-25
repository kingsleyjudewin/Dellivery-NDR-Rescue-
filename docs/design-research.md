# Design research

**Method and its limits.** On 25 December 2026 a headless Chrome opened each site's public home page at 1440×900,
took a picture of the first screen and read the computed styles of the page. That is all that was inspected. Not
inspected: any signed-in product screen (so Linear's and Stripe's application UI was not seen), scrolling,
hover and keyboard behaviour, and phone layouts. Aesop, Bottega Veneta, The Row and Aman showed a region or cookie
dialog over the page. Font names, colours, sizes and durations below are measured; judgements are mine.

## Apple (apple.com)
| Question | Finding |
|---|---|
| Why it feels premium | One idea per screen, very large type, nothing decorative around it |
| Dominant / supporting | #FFFFFF and #F5F5F7 / #1D1D1F, #6E6E73, one blue for actions |
| Gradients | Only dark scrims over imagery |
| Type | SF Pro; 56 and 40px display, 17px body, 12px navigation; 600 and 400 |
| Whitespace | Centred, wide vertical bands |
| Borders | Almost none; bands of tone separate sections |
| Interaction | Pill buttons; transitions 0.18–0.32s |
| Adapted | Near-black text on a near-white ground; tone, not boxes, to separate |
| Not copied | Display-size headings, centred layout, pill buttons, blue |

## Linear (linear.app)
| Question | Finding |
|---|---|
| Why it feels premium | Dense but calm: small type, exact alignment, quiet greys |
| Dominant / supporting | #08090A (the page is dark) / #F7F8F8, #8A8F98 |
| Gradients | Very faint dark-to-clear over the product shot |
| Type | Inter Variable 13/15px with weights 400, 510, 590; Berkeley Mono |
| Whitespace | Tight inside the product, generous around it |
| Borders | 1px at 8% white |
| Interaction | 0.1–0.2s; the active sidebar row is a soft fill |
| Adapted | Sidebar groups, 13px body, in-between weights, soft active row, breadcrumb bar |
| Not copied | The dark theme (the brief asks for light), rounded tab pills |

## Aesop (aesop.com)
| Question | Finding |
|---|---|
| Why it feels premium | Warm paper colours and unhurried type |
| Dominant / supporting | #FFFEF2 and #F6F5E8 / #333333, #666666, a brown #945C26 |
| Gradients | A dark scrim over imagery |
| Type | Suisse Int'l, mostly regular weight; a serif for emphasis |
| Whitespace | Centred, very open |
| Borders | 1px at 20% ink; corners nearly square (1–2px) |
| Interaction | 0.2–0.5s |
| Adapted | A warm rather than blue-grey neutral ground; hairlines |
| Not copied | The serif and its exact cream; slow motion |

## Bottega Veneta (bottegaveneta.com)
| Question | Finding |
|---|---|
| Why it feels premium | Full-bleed photography; navigation almost disappears |
| Dominant / supporting | White and black; imagery carries the colour |
| Gradients | Scrims only |
| Type | Its own face at 10–14px |
| Whitespace | The picture is the space |
| Borders | 1px, 2px corners |
| Interaction | 0.2–0.5s |
| Adapted | Restraint: black for the one primary action |
| Not copied | Tiny low-contrast text, image-led layout (there is no imagery here) |

## Vercel (vercel.com)
| Question | Finding |
|---|---|
| Why it feels premium | Monochrome, large tight headline, precise buttons |
| Dominant / supporting | #FAFAFA / #171717, #4D4D4D, #8F8F8F |
| Gradients | Faint fades and line grids |
| Type | Geist and Geist Mono; -3.8px tracking at 64px |
| Whitespace | Three loose columns |
| Borders | Very light, 6px corners |
| Interaction | 0.1–0.15s |
| Adapted | Black primary, white secondary with a hairline; mono for identifiers; short transitions |
| Not copied | Cold grey, marketing composition |

## Stripe (stripe.com)
| Question | Finding |
|---|---|
| Why it feels premium | Light weights, strong grid lines, two-tone headlines |
| Dominant / supporting | White / navy #061B31, slate #50617A, violet #533AFD |
| Gradients | A large saturated ribbon: the opposite of this brief |
| Type | Söhne at weight 300; 48px with -0.96px tracking |
| Whitespace | A visible column grid |
| Borders | 1px #E5EDF5, 4–6px corners |
| Interaction | 0.15–0.4s |
| Adapted | Figures joined in one ruled grid instead of separate cards |
| Not copied | The gradient, violet, thin type at small sizes |

## The Row (therow.com)
| Question | Finding |
|---|---|
| Why it feels premium | Black, white, one grotesque at 13px; nothing added |
| Dominant / supporting | #FFFFFF / #000000, #6A6A6A |
| Gradients | None |
| Type | Basic Commercial, 11–14px; letter-spaced wordmark |
| Whitespace | Navigation spread wide, content centred |
| Borders | 1px black, 2px corners |
| Interaction | 0.2–0.5s |
| Adapted | A letter-spaced wordmark; no ornament |
| Not copied | Hard black outlines in a data tool |

## Aman (aman.com)
| Question | Finding |
|---|---|
| Why it feels premium | Stone and ivory around calm photography |
| Dominant / supporting | #F3EEE7, #FDF9F5 / #313131, #585858 |
| Gradients | None seen |
| Type | Whitney with Lyon serif; 31px at weight 400 |
| Whitespace | A framed image with wide margins |
| Borders | 2.5px corners, soft stone |
| Interaction | 0.2–0.6s |
| Adapted | Ivory to stone for the one decorative surface (sign-in) |
| Not copied | Photography, serif |

## The direction taken
Warm porcelain ground, white working surfaces, ink for text and the primary action, one olive reserved for focus
and "booked" data, Inter, hairlines instead of shadows, motion of 150–180ms. See `design-system.md`.
