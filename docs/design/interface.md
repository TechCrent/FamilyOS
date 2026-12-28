# Interface guide

How the console and the apps look and behave. The colours live in `apps/console/src/design/tokens.ts` and
`apps/family/design/tokens.ts`, which must stay identical: a test checks them and the console's CSS.

## Feel

Calm, clear and trustworthy. This is a family's private office, not a sales dashboard. The areas share one style, but a
calendar, a ledger and a vault are different tools: let the work decide the layout.

## Colour

- Black, white and gray, with one green accent (`#52B788`) for the main thing on a screen.
- Green on a light background is for fills and marks, not small text.
- Red means danger, amber means warning. Never use colour alone: add a word or an icon.
- Use the tokens. Don't write colour codes in a component.

There are four appearances: System (the default), Light, Dark and Gray. Check a new screen in all of them. A person's choice
is kept on their device and never shown to the next person who signs in.

## Type and icons

- Fraunces for the product name and page titles, Source Sans 3 for everything else. FamilyAI also uses Outfit.
- Lucide icons. No emoji as icons.

## Words

- Short and plain. Lead with what the person can do.
- Say what happened and what to do next when something fails.
- Don't explain how the system works, and don't tell someone what they aren't allowed to see.

## Notices, sounds and emails

- A phone notice says what kind of news it is, never a title, a name in a record or an amount (`notifications/hints.py`).
- Each kind of notice has its own sound, all from one bell (`tools/notice-kit.py`).
- Every email uses the one design in `notifications/email_design.py`, with the same words in its plain version.
- Ask for a phone permission once, in the place where it matters, and say what it is for.

## Behaviour

- Every button works, and every list has a loading, an empty and an error state.
- Show only real data. No sample figures in a real screen.
- Ask before anything that can't be undone, and say what will happen.
- Animation is brief and has a purpose. Respect the reduced-motion setting.
- Aim for full keyboard use in the console and screen reader support everywhere, with visible focus and enough contrast.

To use your own colours or name, change the tokens, `apps/*/app.json` and the pictures made by `tools/make-logos.cjs`.
