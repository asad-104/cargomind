# Accessibility

What is checked automatically, what was fixed in Phase 5c-2, and a short VoiceOver checklist to run by hand on the review screens. Target: WCAG 2.2 AA.

## Checked automatically (every `make frontend-visual` / `make test-all`)

| Check | Where | What it proves |
|---|---|---|
| **axe-core** (WCAG 2.0, 2.1, 2.2 A and AA, plus axe best practices) | `frontend/tests/visual/a11y.spec.ts` | Every screen and overlay state, in light and dark, has no violation: Home, Shipments, the four shipment tabs, the exception inspector, Inspection with and without the field inspector, Exceptions, Documents, Review queue, Activity, Usage, Settings, the New shipment sheet, the Approve dialog, the Export menu and the ⌘K palette (38 checks). No rule is switched off. |
| **Keyboard-only main flow** | `frontend/tests/visual/keyboard-flow.spec.ts` | See below. |
| **Accessibility-tree snapshots** | `a11y.spec.ts`, baselines in `frontend/visual-baseline/a11y-tree-*.txt` | Roles, names and states of Inspection (with the field inspector), the shipment Exceptions tab (with the exception inspector) and the Review queue. Any change to a role, name or state fails the test until the new tree is reviewed. Times are replaced by `<time>` and `<date>`. |
| **Contrast from tokens** | `frontend/src/tokens/contrast.test.ts` | Text 4.5:1, large text and UI borders 3:1, for every token pair in both themes. axe also measures the rendered pages. |
| **Recorded demo** | `frontend/tests/recorded/demo.spec.ts` | The "Recorded demo" label on every screen, and write actions disabled with an explanation. |
| **Reduced motion and CLS** | `motion.spec.ts` and the screen specs | Movement becomes instant or a fade under `prefers-reduced-motion`. No layout shift. |

### The keyboard-only flow

No mouse event is sent. Every step is Tab, Shift+Tab, the arrow keys, Enter, Escape or a documented shortcut (⌘K, C, E, S, R). At every Tab stop, the test requires a visible focus indicator.

1. **Skip link.** "Skip to content" is the first Tab stop on every screen. Enter moves focus into the main content.
2. **Reviewer name.** Typed in Settings and saved with Enter.
3. **Create a shipment.** ⌘K opens Shipments.
   - "New shipment" opens the sheet, with focus in "Shipment name".
   - Escape closes the sheet and returns focus to the button.
   - Enter in the form creates the shipment.
4. **Upload.** "Choose files…" opens the file chooser with Enter. The upload is confirmed.
5. **Open Inspection.**
   - Grid rows have one Tab stop each (roving), so arrows and Enter open the dev-16 shipment.
   - The same keys open its document in Inspection.
6. **Confirm and correct.**
   - Arrows move through the field list, and C confirms a field.
   - E opens the correction with focus in the value input. Tab reaches Save, and Enter saves.
   - Focus returns to the field's row.
7. **Exceptions.**
   - The tab list is driven by arrows and Enter.
   - S starts review on the focused row. R opens the resolve note with focus in it, and Enter resolves.
8. **Approve while blocked.** The dialog explains why. Escape returns focus to Approve.
9. **Approve when allowed** (dev-01).
   - The dialog's "Approve shipment" approves.
   - The Approve button then disappears, so focus moves to the line saying who approved.
10. **Export.** Enter opens the menu with focus on its first item. Enter downloads, and focus returns to Export.

On the way, the test checks that each screen has one `main`, one `banner`, the `navigation` "Main" and exactly one `h1`.

## Fixed in Phase 5c-2 (found by these tests)

- **Focus lost on save.** A loading button was `disabled`, and browsers drop focus from a focused control that becomes disabled. A loading button is now `aria-disabled`: clicks are ignored, and focus stays.
- **Focus lost when a control disappears:**
  - after saving or cancelling a correction, focus returns to the field's row;
  - after approving, focus moves to the approval line;
  - after choosing a menu item, focus returns to the menu button.
- **The Export button** was disabled while busy, which dropped focus. It now ignores a second request instead.
- **E opened the correction without focusing its input.**
- **R or E right after selecting a row left focus on the row.** The inspector panel is still hidden for a frame after a row is selected, and focusing inside a hidden panel does nothing. The note and correction inputs now take focus as soon as the panel can accept it (`src/lib/focus.ts`). Found with a focus trace of an intermittent keyboard-flow failure.
- **Returning focus to the row after an action could take it from the inspector** when the next key came within the same frame. Fixed.
- **S, then R, acted on a stale status.** The exception list now takes the saved status from the API's answer at once, and cancels a list poll already in flight so it cannot put the old status back.
- **There was no skip link.** It was added.
- **Inspection had no `h1`.** The document's name is now the `h1`, and the field groups became `h2`.
- **Accessible names didn't contain the visible text** (WCAG 2.5.3):
  - the toolbar Search button;
  - the "Inspect" links, now "Inspect doc1.pdf";
  - the field list's raw/normalised toggles, now named per field.
- **Kbd** put an `aria-label` on a plain `span`. It now uses visually hidden text.
- **The thumbnail column headers were empty.** They now say "Page preview" to screen readers.
- **Contrast below 4.5:1:**
  - secondary text on the selected field row (85% opacity);
  - the sidebar count on the selected item.
- **Line-item headers** were shown in lower case ("gross weight"). They are now in sentence case.

## Manual check with VoiceOver (macOS, Safari), about 15 minutes

Start VoiceOver with ⌘F5. VO means Control+Option. Use the seeded app (`make dev` on a seeded database) or the recorded demo.

**Inspection** (open a document from a shipment):
1. **Landmarks.** Open the rotor (VO+U), then press ← or → to reach Landmarks. You should hear "Sidebar", "Main", the document pages region and "Extracted fields".
2. **Headings.** In the rotor's Headings list, the document name is heading level 1, and the groups (Document, Parties, …) are level 2.
3. **Field list.** Tab into the list and press ↓. Each field reads as its label, kind, value and status, for example "Invoice number, Validated, INV-2026-5197, Matches, button".
4. **Field inspector.** Enter on a field opens it. Check that "Field, heading level 2" can be reached. Press E: VoiceOver announces the correction field and its hint.
5. **A 422.** Type "1,250" in a weight and press Enter on "Save correction". The error is announced: it is `role="alert"`. Focus stays on "Save correction".

**Exceptions** (shipment, Exceptions tab):
1. **Filters.** The status filter is announced as a radio group with counts ("Active 14, selected"). Severity is announced as a pop-up button.
2. **Rows.** Press ↓ through the rows. Each row reads severity, field, documents, status and age.
3. **Start and resolve.** S starts review: the toast "Exception in review" is announced. R moves focus to "Note (optional)". Enter resolves, and "Exception resolved" is announced.

**Review queue:**
1. **Kind filter.** The summary line "N items need a person" is read, and the kind filter is a radio group with counts.
2. **Opening an item.** Enter on a row opens Inspection at that field or page. VoiceOver lands on the document heading.

**Everywhere:**
- **Skip link.** The first Tab stop is "Skip to content", and VO+Space on it moves into the content.
- **Shortcuts.** ⌘K opens "Search and go to". The keycaps in the toolbar are not read as symbols.
- **Status.** Statuses are always read as words ("Needs review", "Human-confirmed"), never only as colours.

Write down anything that is announced unclearly, in the wrong order, or not at all, with the screen and step. Those findings go into the next phase.

## Not covered automatically

- **Screen readers.** The VoiceOver pass above is manual. NVDA and JAWS on Windows have not been tested.
- **Zoom and text size.** 200% browser zoom and large system text were not tested systematically.
- **Touch and mobile.** The app is designed for desktop.
- **axe's limits.** axe finds about a third to a half of WCAG issues. A passing run doesn't mean the app is accessible; the keyboard test and the manual pass cover more.
