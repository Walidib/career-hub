# Design and accessibility

The site is built to **WCAG 2.2 level AA**. This note records the design
decisions, the design tokens, and how accessibility is checked.

## Direction

Developer-modern, kept calm: a crisp layout, one confident accent colour, and
monospace touches for figures, dates and technology tags. The engineering
shows through quality rather than decoration: fast pages, contrast proven by
tests, dark mode, keyboard support and a clean printed CV.

## Typography

- **Text:** IBM Plex Sans, falling back to the system interface font
  (`system-ui`, San Francisco, Segoe UI, Roboto).
- **Figures, dates, tags and labels:** IBM Plex Mono, falling back to the
  system monospace font (SF Mono, Menlo, Consolas).
- The font files aren't bundled yet, so most visitors see the system fonts;
  the layout is designed to work with either. Self-hosting IBM Plex (about
  100 KB of `woff2`, SIL Open Font License) would only need `@font-face`
  rules and the files in `static/fonts/`; the CSP already allows fonts from
  the site itself.
- Body text is 17px with a 1.65 line height; headings scale with the screen
  width using `clamp()`, within fixed limits.

## Colour tokens

All colours are CSS custom properties on `:root` in `static/css/main.css`.
Dark mode (`prefers-color-scheme: dark`) only redefines the tokens, so
components never need their own dark-mode rules.

| Token | Light | Dark | Used for |
| --- | --- | --- | --- |
| `--bg` | `#f6f7f9` | `#0e1014` | The page |
| `--surface` | `#ffffff` | `#161a20` | Header, footer, cards, inputs |
| `--subtle` | `#eef1f5` | `#1d222a` | Tags, code, quiet panels |
| `--text` | `#14171c` | `#e8eaef` | Body text (over 7:1, AAA) |
| `--muted` | `#4b5361` | `#a6adba` | Supporting text (over 6.8:1) |
| `--control` | `#767e8c` | `#737b8a` | Form field borders (over 3:1) |
| `--accent` | `#2350c8` | `#8eaefc` | Links, buttons, focus, highlights |
| `--danger` | `#b42318` | `#f08a80` | Destructive buttons |

## Accessibility

### Built in

- **Contrast:** every text colour has at least 4.5:1 against every
  background it's used on; form-field borders at least 3:1 (WCAG 1.4.3,
  1.4.11). Body text is above 7:1.
- **Not colour alone:** links are underlined; the current page in the
  navigation is bold with an underline bar; invalid fields get a thicker
  border and a written error; flash messages have an icon and a side bar
  (WCAG 1.4.1).
- **Focus:** one thick 3px focus ring for every focusable element, shown for
  keyboard use (`:focus-visible`). The whole project card is outlined when
  its link has focus (WCAG 2.4.7).
- **Target size:** buttons, booking choices and form fields are at least
  44px tall; navigation links have padding well over the 24px minimum
  (WCAG 2.5.8).
- **Reflow:** every page works at 320px wide without sideways scrolling;
  calendar days shrink on narrow phones so a full week still fits
  (WCAG 1.4.10).
- **Motion:** transitions are short and switched off when the visitor asks
  their system for reduced motion.
- **Structure:** one `<h1>` per page (on the home page it holds the name and
  the statement), headings in order, a skip link, labelled fields, landmarks
  (`header`, `nav`, `main`, `footer`), and `aria-current` for the current
  page, the chosen length and the chosen day.
- **Stretched links:** a project card is clickable as a whole, but it has one
  link (its heading), so screen readers and keyboard users meet it once.

### Checked automatically

`tests/test_accessibility.py` runs with the rest of the tests:

- **Contrast:** it reads the tokens from `main.css` and checks every colour
  pair the stylesheet uses, in both themes. Changing a colour so it fails
  AA fails the build.
- **Structure:** it parses every public page (and the owner's pages) and
  checks the language, one `<h1>`, heading order, unique ids, labels on form
  fields, names on links and buttons, alt text on images, and that the skip
  link's target exists.
- Each structure check is also tested on a broken page, to prove it can fail.

This found one real problem: each form's hidden CSRF token had
`id="csrf_token"`, so pages with several forms repeated the id. Tokens are
now rendered without an id (`SecureForm.Meta.render_field`).

### Checked by hand

Before each release that changes a page:

1. **Keyboard:** Tab through the page. The skip link appears first, focus is
   always visible, the order follows the page, and everything works with
   Enter and Space.
2. **320px wide** (browser device mode): no sideways scrolling.
3. **Zoom to 200%:** nothing is cut off or overlaps.
4. **Dark mode** (system setting): everything readable.
5. **Screen reader** (VoiceOver: Cmd+F5 on a Mac): the headings list
   (VO+U) makes sense, and form errors are announced.
6. **Print preview** of the CV: header, footer and buttons are hidden, and
   the text is black on white.

An axe or Lighthouse audit in Chrome DevTools is a useful extra check before
launch.
