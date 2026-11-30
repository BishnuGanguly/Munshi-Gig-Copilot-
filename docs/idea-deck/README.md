# Munshi idea deck

`Munshi_Idea_Deck_v1.pdf` is the hackathon idea deck (12 slides, 16:9): title, problem, target users, solution,
what Munshi does (with two screenshots of the current app), how it works (with voice-first design and trust), our AI provider (Sarvam), addressable market,
downstream dependencies with cost and risks, the rollout plan (one hands-free, voice-first app), go-to-market, and
where we are and what we need, with sources.

To edit: change `deck.html` (plain HTML and CSS, one `<section class="slide">` per slide), then rebuild the PDF:

```bash
node docs/idea-deck/build_pdf.js
```

That needs Node with Playwright and its Chromium. Opening `deck.html` in a browser and printing to PDF
(landscape, no margins, background graphics on) also works.

Before submitting, fill in the placeholders on slide 12 (demo video link, team names), and check
the figures marked "to verify" on slides 9 and 12 against the live sources.
