# Munshi idea deck

`Munshi_Idea_Deck_v1.pdf` is the hackathon idea deck (17 slides, 16:9): problem, target users, solution, how it
works, our AI provider (Sarvam), addressable market, downstream dependencies with cost and availability risks, unit cost, why a hands-free
mobile app rather than a WhatsApp bot, rollout plan, go-to-market, risks, the ask, and sources.

To edit: change `deck.html` (plain HTML and CSS, one `<section class="slide">` per slide), then rebuild the PDF:

```bash
node docs/idea-deck/build_pdf.js
```

That needs Node with Playwright and its Chromium. Opening `deck.html` in a browser and printing to PDF
(landscape, no margins, background graphics on) also works.

Before submitting, fill in the placeholders on slide 15 (live demo link, demo video link, team names), and check
the figures marked "to verify" on slides 9 and 16 against the live sources.
