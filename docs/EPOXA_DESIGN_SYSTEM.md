# Epoxa Design System

Rebrand of SmartGEO -> **Epoxa**. Dark-black theme modelled on the galylio.com landing page
design language (tokens, easings, reveal animations, component grammar).

## 1. Brand

- Product name: **Epoxa** (replaces every "SmartGEO", "SmartGeo", "smartgeo", "SMARTGEO").
- Parent company stays **Galylio** (footer copyright, package author) - do NOT rename Galylio.
- Wordmark: `public/epoxa-wordmark.png` - the supplied brand artwork, alpha-keyed off its
  paper background and recoloured to solid white, so it drops onto `--c-body` with no halo.
  Angular chamfered epsilon for the E (note the thin diagonal notch at middle-left),
  geometric P, ring O, and a crossbar-less lambda for the final A. Do NOT re-trace it as
  SVG geometry - an earlier hand-drawn lunate-epsilon version was rejected as off-brand.
  Solid white, no accent colour, transparent background.
- Brand kit, all keyed from the same source art and all white-on-transparent:
  `epoxa-wordmark.png` (EPOXA only - header, sidebar, footer, auth, via `BrandLogo`),
  `epoxa-lockup.png` (EPOXA + "AI TECHNOLOGIES"), `epoxa-mark.png` (the E glyph alone),
  `icon.png` 512 + `icon-dark-32x32.png` (favicons), `apple-icon.png` 180 (opaque
  `#08090c` plate - iOS does not composite transparency).
- Every logo site goes through `components/brand-logo.tsx`; that is the only file naming
  an asset path. Swapping the artwork is a one-line change there.
- Tone of voice, all marketing copy, all dashboard copy, all labels: **UNCHANGED**.
  Only the literal brand token changes. Never rewrite a sentence.

### Identifier casing rules

| Old | New |
| --- | --- |
| `SmartGEO` / `SmartGeo` | `Epoxa` |
| `smartgeo` (snake/kebab/pkg) | `epoxa` |
| `SMARTGEO` (env vars, consts) | `EPOXA` |
| `smartgeo-frontend` | `epoxa-frontend` |
| `smartgeo-companion` | `epoxa-companion` |
| `@smartgeo.com` emails | `@epoxa.com` |

## 2. Color tokens (dark is the ONLY theme)

Defined as space-separated RGB triples so `rgb(var(--x) / <alpha>)` works.

```css
--c-body:      8 10 13;     /* #080A0D page background - near black */
--c-sunken:    5  6  9;     /* #050609 deepest wells */
--c-tint:     11 13 17;     /* #0B0D11 alternating section band */
--c-surface:  15 18 23;     /* #0F1217 */
--c-card:     18 21 27;     /* #12151B default card */
--c-raised:   23 27 34;     /* #171B22 hover / elevated card */
--c-raised-hi:30 35 44;     /* #1E232C highest elevation */
--c-fg:      255 255 255;   /* foreground */
--c-muted:   160 167 178;   /* secondary text */
--c-line:     38 43 52;     /* borders */
--c-accent:  187 241 10;    /* #BBF10A lime - DATA accent only, see below */
```

Derived:

```css
/* chrome - the monochrome UI voice. Buttons, nav, focus rings, active rails,
   progress fill, links: anything structural. Matches the wordmark. */
--c-chrome:  255 255 255;  --chrome: #FFFFFF;      --chrome-lo:  #D9DDE3;
--chrome-dim: #A8AEB8;     --chrome-ink: #08090C;  /* ink ON a chrome fill */

/* lime - reserved for DATA MEANING: live/running state, primary chart series.
   Never a button, never a focus ring, never an active nav item. */
--live:      #BBF10A;   --live-hi: #CBFF2E;   --live-lo: #9BCA08;
--live-ink:  rgb(var(--c-accent));
--ink-1: rgb(var(--c-fg));         /* headings */
--ink-2: rgb(var(--c-fg)/0.74);    /* body */
--ink-3: rgb(var(--c-fg)/0.52);    /* captions, kickers */
--ink-4: rgb(var(--c-fg)/0.34);    /* faint */
--ink-5: rgb(var(--c-fg)/0.14);    /* dividers on tint */
--hair:   rgb(var(--c-fg)/0.09);   /* default hairline */
--hair-2: rgb(var(--c-fg)/0.14);   /* hover hairline */
--hair-3: rgb(var(--c-fg)/0.22);   /* strong outline */
--s-card: rgb(var(--c-card)); --s-raised: rgb(var(--c-raised));
--s-sunken: rgb(var(--c-sunken)); --s-tint: rgb(var(--c-tint));
--r-1: 4px; --r-2: 8px; --r-3: 14px; --r-4: 24px;
```

Semantic status colors (dark-safe, replace all light-mode Tailwind palette usage):

```css
--ok:    #52E08A;  --ok-bg:   rgb(82 224 138 / 0.12);  --ok-line:   rgb(82 224 138 / 0.30);
--warn:  #F5C451;  --warn-bg: rgb(245 196 81 / 0.12);  --warn-line: rgb(245 196 81 / 0.30);
--bad:   #FF6B6B;  --bad-bg:  rgb(255 107 107 / 0.12); --bad-line:  rgb(255 107 107 / 0.30);
--info:  #5AA9FF;  --info-bg: rgb(90 169 255 / 0.12);  --info-line: rgb(90 169 255 / 0.30);
```

### shadcn/ui bridge (app/globals.css)

Every shadcn variable must be re-pointed at the tokens above, in BOTH `:root` and `.dark`
(identical values - the app is dark-only, this kills any flash-of-light):
`--background --foreground --card --card-foreground --popover --popover-foreground
--primary --primary-foreground --secondary --secondary-foreground --muted --muted-foreground
--accent --accent-foreground --destructive --destructive-foreground --border --input --ring
--chart-1..5 --sidebar*`.

- `--primary` = `var(--chrome)`, `--primary-foreground` = `var(--chrome-ink)`.
  `--ring` = `rgb(var(--c-chrome)/.72)`; `--sidebar-primary` = `var(--chrome)`.
- `--background` = body, `--card` = card, `--border` = hairline.
- Charts: `--chart-1` lime, `--chart-2` `#5AA9FF`, `--chart-3` `#52E08A`,
  `--chart-4` `#F5C451`, `--chart-5` `#B98CFF`.
- `--radius: 0.75rem`.
- Force dark: `<html lang="en" className="dark" data-theme="dark">` + `color-scheme: dark`.

## 3. Typography

- `--font-primary: "Rethink Sans"` loaded via `next/font/google` as `--font-rethink`;
  it becomes `--font-sans`. Keep Geist Mono / Fira Code for data.
- Modular scale ratio 1.2:
  `--text-h1: 2.98598rem; --text-h2: 2.48832rem; --text-h3: 2.0736rem;
   --text-h4: 1.728rem; --text-h5: 1.44rem; --text-h6: 1.2rem;`
- Headings: weight 600, `letter-spacing: -0.028em`, `line-height: 1.08`, `text-wrap: balance`.
- Body: `line-height: 1.7`, color `--ink-2`.
- Kickers: 0.6875rem, weight 700, `letter-spacing: .2em`, uppercase, `--ink-3`.
  The numeral in `.sec-num` is `--ink-1`. There is deliberately no pill-shaped eyebrow
  badge in the system - see constraint 9.

## 4. Motion

```css
--e-out-quart: cubic-bezier(0.25, 1, 0.5, 1);
--e-out-expo:  cubic-bezier(0.16, 1, 0.3, 1);
--e-out-back:  cubic-bezier(0.34, 1.4, 0.64, 1);
--t-hover: 240ms;  --t-tap: 110ms;  --t-reveal: 700ms;
```

Keyframes shipped: `hero-rise`, `hero-line`, `hero-rule`, `logo-char-in`, `live-beat`,
`breathe`, `glow-breathe`, `drift`, `caption-fade`, `marquee-left`, `shimmer`, plus the
existing `fade-in`, `shake`, `slide-in-right` (kept - the auth pages reference them).
`pulse` is not defined here; Tailwind's built-in `animate-pulse` covers it.

```css
@keyframes hero-rise  {0%{opacity:0;transform:translate3d(0,26px,0)} to{opacity:1;transform:none}}
@keyframes hero-line  {0%{transform:translate3d(0,110%,0)} to{transform:none}}
@keyframes hero-rule  {0%{transform:scaleX(0)} to{transform:none}}
@keyframes logo-char-in{0%{opacity:0;transform:translate3d(0,.75em,0)} to{opacity:1;transform:none}}
@keyframes live-beat  {0%{transform:scale(1);opacity:.5} 65%,to{transform:scale(3);opacity:0}}
@keyframes breathe    {0%,to{background-position:0 50%} 50%{background-position:100% 50%}}
@keyframes drift      {0%{transform:scale(1.06)} to{transform:scale(1.14) translate3d(-1.5%,-1.5%,0)}}
@keyframes caption-fade{0%{opacity:0;transform:translateY(8px)} to{opacity:1;transform:none}}
```

### Scroll reveal

`components/reveal.tsx` - a client component using `IntersectionObserver`
(threshold 0.18, `rootMargin: "0px 0px -8%"`) that adds `.is-in` once and unobserves.
Utilities it drives:

```css
.line-mask{display:block;overflow:hidden;padding-block:.08em;margin-block:-.08em}
.line-mask>span{display:block;transform:translate3d(0,110%,0);
  transition:transform .9s var(--e-out-expo);transition-delay:calc(var(--i,0)*90ms)}
.line-mask.is-in>span{transform:none}

.reveal{opacity:0;transform:translate3d(0,22px,0);
  transition:opacity var(--t-reveal) var(--e-out-expo),transform var(--t-reveal) var(--e-out-expo);
  transition-delay:calc(var(--i,0)*80ms)}
.reveal.is-in{opacity:1;transform:none}

.sec-kicker-rule{flex:1 1 auto;height:1px;background:var(--hair-2);
  transform:scaleX(0);transform-origin:left center;
  transition:transform .9s var(--e-out-expo) .12s}
.sec-kicker-rule.is-in{transform:scaleX(1)}
```

**Mandatory** `prefers-reduced-motion: reduce` block that neutralises every transform,
sets opacity 1, and disables animations.

## 5. Component grammar (add to globals.css)

```css
.section-shell{padding-block:5.5rem;scroll-margin-top:6rem;position:relative}
@media (min-width:1024px){.section-shell{padding-block:8rem}}
.section-tint{background-color:var(--s-tint)}
.section-seam{position:relative}
.section-seam::before{content:"";position:absolute;inset-inline:0;top:0;height:1px;
  background:var(--hair);pointer-events:none}

.sec-head{display:grid;gap:1.75rem;align-items:start}
@media (min-width:1024px){.sec-head{grid-template-columns:minmax(0,1.15fr) minmax(0,.85fr);
  gap:1.75rem 4rem;align-items:end}}
.sec-kicker{display:flex;align-items:baseline;gap:.875rem;font-size:.6875rem;font-weight:700;
  letter-spacing:.2em;text-transform:uppercase;color:var(--ink-3)}
.sec-num{font-variant-numeric:tabular-nums;font-weight:700;letter-spacing:.04em;color:var(--ink-1)}
.sec-title{font-size:clamp(1.9rem,1.15rem + 2.4vw,3.1rem);line-height:1.08;
  letter-spacing:-.028em;font-weight:600;color:var(--ink-1);text-wrap:balance}
.sec-lede{color:var(--ink-2);line-height:1.7;max-width:46ch}

.hero-link{position:relative;display:inline-flex;align-items:center;align-self:flex-start;
  gap:.5rem;padding-block:.5rem;font-size:.9375rem;font-weight:600;line-height:1;
  white-space:nowrap;color:var(--ink-2);transition:color var(--t-hover) var(--e-out-quart)}
.hero-link::after,.hero-link::before{content:"";position:absolute;inset-inline:0;bottom:0;
  height:1px;pointer-events:none}
.hero-link::after{background:var(--hair-3)}
.hero-link::before{background:var(--chrome);transform:scaleX(0);transform-origin:left center;
  transition:transform .45s var(--e-out-expo)}
.hero-link:hover{color:var(--ink-1)}
.hero-link:hover::before{transform:scaleX(1)}

.surface{position:relative;border-radius:var(--r-3);background-color:var(--s-card);
  border:1px solid var(--hair);transition:border-color var(--t-hover) var(--e-out-quart),
  background-color var(--t-hover) var(--e-out-quart),transform var(--t-hover) var(--e-out-quart)}
.surface::before{content:"";position:absolute;inset-inline:0;top:0;height:1px;border-radius:inherit;
  background:linear-gradient(90deg,transparent,rgb(var(--c-fg)/.18),transparent);
  opacity:0;transition:opacity var(--t-hover) var(--e-out-quart);pointer-events:none}
.surface:hover{background-color:var(--s-raised);border-color:var(--hair-2);transform:translateY(-2px)}
.surface:hover::before{opacity:1}

.panel{position:relative;border-radius:var(--r-4);background-color:var(--s-card);
  border:1px solid var(--hair);overflow:hidden}
.glass-card{position:relative;border-radius:var(--r-3);background-color:rgb(var(--c-card)/.72);
  backdrop-filter:blur(14px);border:1px solid var(--hair);
  transition:border-color var(--t-hover) var(--e-out-quart),background-color var(--t-hover) var(--e-out-quart)}
.glass-card:hover{background-color:rgb(var(--c-raised)/.8);border-color:var(--hair-2)}
```

### Buttons - port verbatim from the reference

```css
.btn-solid{position:relative;isolation:isolate;overflow:hidden;display:inline-flex;
  align-items:center;justify-content:center;gap:.5rem;padding:.875rem 1.5rem;border-radius:999px;
  font-size:.9375rem;font-weight:600;line-height:1;white-space:nowrap;
  color:var(--chrome-ink);background-color:var(--chrome);
  background-image:linear-gradient(180deg,#fff 0%,var(--chrome-lo) 100%);
  box-shadow:inset 0 1px 0 rgb(255 255 255/.9),0 10px 26px -14px rgb(255 255 255/.42);
  transition:transform var(--t-hover) var(--e-out-quart),
             box-shadow var(--t-hover) var(--e-out-quart),
             background-image var(--t-hover) linear}
.btn-solid::after{content:"";position:absolute;inset:-1px;z-index:-1;
  background:linear-gradient(105deg,transparent 30%,rgb(255 255 255/.6) 50%,transparent 70%);
  transform:translate3d(-130%,0,0);transition:transform .7s var(--e-out-quart);pointer-events:none}
.btn-solid:hover{background-image:linear-gradient(180deg,#fff 0%,#fff 100%);transform:translateY(-2px);
  box-shadow:inset 0 1px 0 rgb(255 255 255/1),0 18px 36px -16px rgb(255 255 255/.55)}
/* the base :focus-visible ring is overridden by the button's own box-shadow,
   so it is re-declared with the elevation shadow composited back in */
.btn-solid:focus-visible{box-shadow:inset 0 1px 0 rgb(255 255 255/.9),
  0 10px 26px -14px rgb(255 255 255/.42),0 0 0 3px rgb(var(--c-body)),
  0 0 0 6px rgb(var(--c-chrome)/.7)}
.btn-solid:hover::after{transform:translate3d(130%,0,0)}
.btn-solid:active{transform:translateY(0) scale(.985);transition-duration:var(--t-tap)}

.btn-ghost{position:relative;isolation:isolate;overflow:hidden;display:inline-flex;
  align-items:center;justify-content:center;gap:.5rem;padding:.875rem 1.5rem;border-radius:999px;
  font-size:.9375rem;font-weight:600;line-height:1;
  color:var(--ink-1);border:1px solid var(--hair-3);background-color:transparent;
  transition:color var(--t-hover) var(--e-out-quart),border-color var(--t-hover) var(--e-out-quart),
             transform var(--t-hover) var(--e-out-quart)}
.btn-ghost::before{content:"";position:absolute;inset:0;z-index:-1;background-color:var(--ink-1);
  transform:scaleX(0);transform-origin:left center;
  transition:transform .38s var(--e-out-expo);pointer-events:none}
.btn-ghost:hover{color:rgb(var(--c-body));border-color:var(--ink-1)}
.btn-ghost:hover::before{transform:scaleX(1)}
.btn-ghost:active{transform:scale(.985);transition-duration:var(--t-tap)}
.btn-compact{padding:.625rem 1.25rem;font-size:.875rem}
.btn-arrow{transition:transform .32s var(--e-out-back)}
.btn-solid:hover .btn-arrow,.btn-ghost:hover .btn-arrow,.group:hover .btn-arrow{transform:translateX(4px)}
```

### Live dot

```css
.live-dot{position:relative;width:6px;height:6px;border-radius:999px;
  background-color:var(--live);flex:none}
.live-dot::after{content:"";position:absolute;inset:0;border-radius:inherit;
  background-color:var(--live);animation:live-beat 2.4s var(--e-out-quart) infinite}
```

### Ambient background (hero + page)

- Base `--c-body`.
- White key-light glow (`.ambient-glow--key`, `rgb(var(--c-chrome)/.08)`) top-left,
  `filter: blur(120px)`, `animation: glow-breathe 14s ease-in-out infinite`.
- Cool blue radial glow right at ~6%.
- 1px grid overlay: `linear-gradient` 64px cells at `rgb(var(--c-fg)/.028)`, masked with a
  radial `mask-image` so it fades at the edges.
- Optional fine noise via inline SVG `feTurbulence` at 2-3% opacity.
- NO light gradients. Never `from-indigo-50`, `via-background to-white`, `bg-amber-200`.

## 6. Landing page

Sections keep their EXACT order, content and components:
Header, HeroSection, SearchEverywhereSection, ProofSection, HowItWorksSection,
DashboardMockup, AISection, IntegrationsSection, PricingSection, FAQSection, Footer.

Per-section requirements:

- Wrap each in `.section-shell`, alternate `.section-tint`, add `.section-seam` between.
- Give each a numbered `.sec-kicker` (`01`..`08`) + `.sec-kicker-rule` + `.sec-title` + `.sec-lede`
  built from the EXISTING copy strings - never invent new copy.
- The hero is `00`, the head of the same numbered sequence: raw `.sec-kicker` markup with a
  `.hero-rule` (CSS-animated, not observer-driven - it is above the fold), then a 12-column
  grid split 7 / 5. Type left, the `copy.hero.flow` steps right as a numbered index hanging
  off `lg:border-l lg:pl-14`. The grid must NOT set `items-start`: the stretched `<ol>` is
  what makes that border read as a full-height column rule instead of a list edge.
- Hero H1 is two `.hero-mask > span` blocks with staggered `--i`. Emphasis is TONAL, not
  decorative: `copy.hero.title` sits at `--ink-3`, `copy.hero.highlight` at `--ink-1`. This
  is the same device `SearchEverywhereSection` uses, so the two heads rhyme. No underline.
- `StatBanner` repeats the hero's 7 / 5 split and its `lg:pl-14` gutter, so its divider lands
  on the exact vertical hairline above it. Keep both numbers in sync if either changes.
- Cards become `.surface`; feature/pricing grids get `.reveal` with incremental `--i`.
- Header: `bg-[rgb(var(--c-body)/.72)] backdrop-blur-xl`, hairline bottom border that only
  appears after scrolling >8px, nav links `--ink-3` -> `--ink-1` on hover with a chrome
  (`var(--chrome)`) underline that scales in from the left (`.nav-link::after`).
- Primary CTAs use `.btn-solid`, secondary use `.btn-ghost` - except in the hero, where the
  secondary is a `.hero-link` ruled text link. Two centred pills side by side is the exact
  silhouette this redesign exists to avoid.
- Footer: `--c-sunken` background, hairline top, `--ink-1` hover on links.

## 7. Dashboard

- Same layout, same tabs, same copy, same data flow. Theme only.
- Sidebar: `--c-sunken` bg, hairline right border; active item = chrome left rail (2px,
  `var(--chrome)`) + `rgb(var(--c-fg)/.06)` fill + `--ink-1` label; hover = `rgb(var(--c-fg)/.04)`.
- Cards/tables: `.surface` / `.panel`. Table headers `--ink-3` uppercase 0.6875rem tracked.
  Row hover `rgb(var(--c-fg)/.03)`, hairline row separators.
- Inputs/selects: `--c-raised` bg, `--hair-2` border, chrome focus ring
  (`box-shadow: 0 0 0 3px rgb(var(--c-chrome)/.32)`, set globally on `:focus-visible`).
- Charts (recharts): grid `rgb(var(--c-fg)/.07)`, axis text `--ink-3`,
  tooltip `--c-raised-hi` + hairline + radius `--r-2`, series use `--chart-1..5`.
- **All 42 files with hardcoded light Tailwind colors must be converted** to the semantic
  status tokens. Mapping:

  | Old | New |
  | --- | --- |
  | `bg-amber-50`, `bg-amber-950/*` | `bg-[var(--warn-bg)]` |
  | `border-amber-200`, `border-amber-*` | `border-[var(--warn-line)]` |
  | `text-amber-600/700/800/900` | `text-[var(--warn)]` |
  | `bg-green-50`, `bg-emerald-50`, `bg-green-500/10` | `bg-[var(--ok-bg)]` |
  | `border-green-*`, `border-emerald-*` | `border-[var(--ok-line)]` |
  | `text-green-*`, `text-emerald-*` | `text-[var(--ok)]` |
  | `bg-red-50`, `bg-rose-*` | `bg-[var(--bad-bg)]` |
  | `border-red-*` | `border-[var(--bad-line)]` |
  | `text-red-*`, `text-rose-*` | `text-[var(--bad)]` |
  | `bg-blue-50`, `bg-blue-500/10` | `bg-[var(--info-bg)]` |
  | `border-blue-*` | `border-[var(--info-line)]` |
  | `text-blue-*` | `text-[var(--info)]` |
  | `bg-white` | `bg-card` |
  | `text-white` on a chrome fill | `text-[var(--chrome-ink)]` |
  | `text-slate-950`, `text-slate-700` | `text-foreground` / `text-muted-foreground` |
  | `bg-slate-50`, `border-slate-200` | `bg-muted` / `border-border` |

  Keep `text-white` only where the surface underneath is genuinely dark.

## 8. Hard constraints

1. **Zero copy changes.** Only the brand token changes. Every headline, paragraph, label,
   FAQ answer, pricing tier, error string, and email body keeps its exact wording (EN and FR).
2. Do not add, remove, reorder, or merge sections, routes, props, or components.
3. Do not change business logic, API calls, auth, state, or types.
4. Existing tests must keep passing; update a test ONLY where it asserts the literal
   old brand string.
5. TypeScript must compile and `next build` must succeed.
6. Accessibility: body text >= 4.5:1, non-text >= 3:1, against the REAL composited
   background. `--ink-4` (34% alpha, ~2.9:1) is decorative only - never prose.
   Never put white text on a chrome fill; always `var(--chrome-ink)`.
7. All interactive elements keep a visible focus ring
   (chrome, 3px, `rgb(var(--c-chrome)/.32)`).
8. Lime is DATA, not chrome. It is correct only for `.live-dot`, a live/running status
   tone, and `--chart-1`. A lime button, focus ring, active nav item or link is a bug.
   Note `--ink-1` and `--chrome` are both pure white, so a `--ink-1` -> `--chrome` hover
   is a no-op: build emphasis from luminance steps (`--ink-3` -> `--ink-1`) instead.
9. **No centred stacks.** The page's grammar is asymmetric and left-aligned: numbered
   kicker + hairline, then a title/lede split. A section built as a centred column -
   pill badge, centred heading, centred lede, centred pair of pills - is the one shape
   that reads as machine-generated, and it is what the hero and `TrustedBrandsGrid` were
   rebuilt to remove. The `.eyebrow` pill has been deleted from `globals.css`; do not
   reintroduce it. `SectionKicker` takes an optional `num` so interstitials that sit
   outside the `00`-`08` sequence can still carry a label + rule.
10. One underline device per page, maximum. `StatBanner` owns it (`hoursHighlight`).
   Everywhere else, emphasis is a luminance step. Three separate underlined phrases on
   one screen is what the first pass shipped and it read as a text-decoration accident.
