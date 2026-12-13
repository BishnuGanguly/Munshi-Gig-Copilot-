# Evaluation round 1 deck

- `../Munshi_Evaluation_Round1.pptx` (and `.pdf`) are built from `build_deck.js`; the text comes from
  `../EVALUATION_ROUND1_CONTENT.md`.
- Rebuild: install `pptxgenjs react react-dom react-icons sharp` with npm, then
  `NODE_PATH=$PWD/node_modules APPLY_THEME=<pptx skill>/scripts/apply_theme.js node build_deck.js ../Munshi_Evaluation_Round1.pptx`.
- `img/` holds the interface screenshots, taken by `shot.js` from the app running locally on port 8077
  (replies scripted, so the screenshot shows the real UI without needing API keys).
