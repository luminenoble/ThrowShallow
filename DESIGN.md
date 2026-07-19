# ReviewAgent Design System — Paper Graph

## 1. Visual Theme & Atmosphere

ReviewAgent is an AI-assisted learning workspace, not an enterprise admin dashboard. The interface should feel like a calm desk covered with well-organized study cards: warm paper surfaces, precise typography, quiet structure, and small moments of color that encode knowledge types.

The visual language combines three ideas:

- Notion-like content clarity: warm neutral surfaces, restrained borders, readable cards.
- Miro-like spatial exploration: an open whiteboard canvas, floating tools, colored knowledge objects.
- Mintlify-like reading density: clear side navigation, focused prose, compact source metadata.

Avoid large dark navigation bands, glossy gradients, heavy shadows, and saturated color on large surfaces. Depth comes primarily from surface contrast and hairline borders.

## 2. Color Palette & Roles

| Token             | Value     | Role                                                              |
| ----------------- | --------- | ----------------------------------------------------------------- |
| `canvas`          | `#fbfaf7` | Default application background; warm paper rather than pure white |
| `surface`         | `#ffffff` | Cards, drawers, menus, primary panels                             |
| `surface-soft`    | `#f6f4ef` | Sidebars, quiet sections, input rest states                       |
| `surface-muted`   | `#efede7` | Selected neutral controls and separators                          |
| `ink`             | `#202124` | Headlines and primary text                                        |
| `ink-soft`        | `#4d4b46` | Body text                                                         |
| `muted`           | `#77736b` | Captions and secondary metadata                                   |
| `hairline`        | `#e5e1d8` | Default border and divider                                        |
| `hairline-strong` | `#d4cec2` | Inputs and stronger boundaries                                    |
| `primary`         | `#5b55d6` | Primary actions, selection, AI state                              |
| `primary-pressed` | `#4740b8` | Pressed primary action                                            |
| `primary-soft`    | `#eeebff` | Selected navigation and quiet primary background                  |
| `reference`       | `#267a68` | Source links, citations, traceability                             |
| `reference-soft`  | `#dff3eb` | Source and citation background                                    |
| `exam`            | `#b77718` | Exam points and warnings                                          |
| `exam-soft`       | `#fff1c9` | Exam card background                                              |
| `error`           | `#c64242` | Destructive and invalid states                                    |

Knowledge type colors must remain semantic and scarce:

| Type    | Foreground | Soft surface |
| ------- | ---------- | ------------ |
| Chapter | `#5b55d6`  | `#eeebff`    |
| Concept | `#4876c7`  | `#e7effd`    |
| Example | `#267a68`  | `#dff3eb`    |
| Exam    | `#b77718`  | `#fff1c9`    |
| QA      | `#9857a8`  | `#f5e6f5`    |

## 3. Typography Rules

Use one dependable product type stack across dense interfaces:

```css
Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC",
"Microsoft YaHei", sans-serif
```

| Token           | Size / weight                         | Use                                |
| --------------- | ------------------------------------- | ---------------------------------- |
| `display`       | `44px / 650`                          | Authentication story headline only |
| `page-title`    | `32px / 650`                          | Knowledge library page title       |
| `section-title` | `20px / 600`                          | Major content sections             |
| `card-title`    | `16px / 600`                          | Knowledge cards and panel headings |
| `body`          | `14px / 400`, line-height `1.65`      | Default content                    |
| `label`         | `13px / 500`                          | Controls and navigation            |
| `micro`         | `11px / 650`, letter-spacing `0.08em` | Eyebrows and section identifiers   |

Use weight and whitespace before increasing font size. Do not use more than three text weights on one page.

## 4. Component Styling

### Buttons

- Primary buttons: purple background, white text, 8px radius, no gradient, no colored shadow.
- High-emphasis workspace actions may use an ink-black pill, inspired by physical label makers.
- Secondary buttons: white or transparent surface with a hairline border.
- Icon-only tools: 36px circular or 8px-rounded square with a visible accessible label.

### Cards

- Default cards: white surface, 1px hairline border, 12–14px radius.
- Default cards are flat. Add only a tiny shadow on hover or for modal-level elevation.
- Knowledge cards may use one soft semantic surface or a 3px semantic edge, never both at high saturation.
- Card padding uses 20px or 24px; dense list items use 12px or 16px.

### Navigation

- The application header is white/warm-white with a bottom hairline, never a full-width navy gradient.
- Selected navigation uses `primary-soft` plus primary text; no glowing underline.
- Current knowledge base is a compact quiet-surface chip, visually separate from product navigation.

### Inputs and Tabs

- Inputs are 40–44px tall, white, with a hairline-strong border and 8px radius.
- Focus uses a primary border and a subtle 3px primary-soft ring.
- Tabs should feel like section labels; use a restrained ink bar or a soft segmented surface.

### Citations

- Source links use `reference` text and `reference-soft` background.
- Always show a human-readable page label before the quote.
- Citations should look trustworthy and quiet, not like primary actions.

## 5. Layout Principles

- Base unit: 4px. Primary spacing steps: 8, 12, 16, 24, 32, 48, 64.
- Application header height: 60px.
- General content max width: 1120px with 24–32px gutters.
- Map workspace at 1280px and above: 240px chapter navigation, flexible canvas, 380px context panel.
- Below 1280px: canvas stays primary; chapter and context panels become drawers.
- Large empty areas are intentional. Do not fill the canvas or library page with decorative widgets.

## 6. Depth & Elevation

| Level | Treatment                            | Use                            |
| ----- | ------------------------------------ | ------------------------------ |
| 0     | Surface contrast only                | Page bands and side panels     |
| 1     | `1px` hairline border                | Cards, inputs, navigation      |
| 2     | `0 8px 24px rgba(50, 44, 35, 0.08)`  | Dropdowns and floating tools   |
| 3     | `0 24px 64px rgba(50, 44, 35, 0.14)` | Authentication card and modals |

Do not stack borders, dark backgrounds, and heavy shadows on the same element.

## 7. Do's and Don'ts

### Do

- Keep the warm paper canvas visible around white content surfaces.
- Use semantic pastel surfaces to explain knowledge type.
- Let the map canvas feel spatial and open.
- Keep source and citation interactions visually consistent across MAP and QA.
- Use the shared theme tokens and CSS variables; add a token before adding a one-off hex value.

### Don't

- Do not recreate generic Ant Design admin layouts.
- Do not use large navy/black bands except for small high-emphasis controls.
- Do not put gradients on ordinary buttons, cards, or navigation.
- Do not use every accent color in one component.
- Do not modify `MindMapCanvas`, `QaPanel`, or `DocumentsPanel` business behavior from the UI shell.

## 8. Responsive Behavior

| Breakpoint   | Behavior                                                                       |
| ------------ | ------------------------------------------------------------------------------ |
| `>= 1280px`  | Full three-column map workspace                                                |
| `960–1279px` | Desktop header, canvas-first workspace with drawers                            |
| `720–959px`  | Navigation moves to drawer; page gutters reduce                                |
| `< 720px`    | Hide secondary identity text; cards stack; controls keep 40px minimum height   |
| `< 480px`    | Single-column authentication and library layouts; modal width follows viewport |

Every page must avoid horizontal scrolling at 320px. Touch targets should be at least 40px high.

## 9. Agent Prompt Guide

When implementing ReviewAgent UI:

1. Start from the warm paper canvas and hairline structure.
2. Use purple only for the primary action or active selection.
3. Use pastel semantic colors for knowledge types and citations.
4. Prefer flat cards and surface contrast over shadows.
5. Preserve the 60px light application header and canvas-first workspace.
6. Reuse Ant Design components but override their visual language through shared tokens and named CSS classes.
7. Record every material UI change in `docs/develop/ui-development-log.md`.
