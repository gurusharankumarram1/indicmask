# Demo

**[Open the demo](demo-app/index.html)**

The demo runs the built TypeScript package entirely in your browser. Type or
paste text, or choose a sample, and pick a masking strategy. The page shows
each finding with its entity, a partial preview and its score, and the masked
text.

- **Nothing leaves your browser.** The page makes no network requests after it
  has loaded: its Content-Security-Policy blocks connections, and it loads no
  third-party scripts, fonts or images.
- **Nothing is stored.** Your text is not written to cookies, local or session
  storage, or the page address.
- **`hash` and `fake`** use a random key created when the page opens and never
  stored, so their output changes when you reload the page.
- The samples use synthetic data. Please do not paste real personal data into
  any website, including this one, unless you trust it.

A test opens the demo in a headless browser, runs every sample and strategy,
and checks that the page made no requests other than loading its own files and
stored nothing.
