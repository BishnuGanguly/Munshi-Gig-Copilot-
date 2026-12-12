# Munshi deck

`Munshi_Finale_Deck_v2.pdf` is the deck for the hackathon finale (15 slides, 16:9):

1. Title
2. The problem
3. Who we serve: the four kinds of rider
4. The solution: one conversation
5. Key features 1: money by voice, in 10 languages
6. Key features 2 (new since round 1): free questions on your own data, changing older entries, where to work,
   schemes and rights with sources, conversation memory
7. How it works: the pipeline, and the three fenced ways the AI reaches the rider's data
8. Robustness
9. Proof: tests and live-model results
10. Our AI provider (Sarvam)
11. Addressable market
12. Dependencies, cost and risks
13. Rollout plan
14. Go-to-market
15. Where we are and what we need, with sources

The round-1 deck (v1, 12 slides) is on the `idea-deck` branch.

To edit: change `deck.html` (plain HTML and CSS, one `<section class="slide">` per slide), then rebuild the PDF:

```bash
node docs/idea-deck/build_pdf.js
```

That needs Node with Playwright and its Chromium. Opening `deck.html` in a browser and printing to PDF
(landscape, no margins, background graphics on) also works.

Before presenting, check these against the latest run:
- the figures on slide 9: test count, live-eval results and the source check;
- the figures marked "to verify" on slide 12.

How to present it, and the demo to give, are in [`docs/demo/FINALE_GUIDE.md`](../demo/FINALE_GUIDE.md).
