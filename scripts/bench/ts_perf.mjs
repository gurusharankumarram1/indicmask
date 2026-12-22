import { readFileSync } from "node:fs";
import { Analyzer } from "../../ts/dist/index.js";
const iterations = Number(process.argv[2]);
const warmup = Number(process.argv[3]);

function percentile(samples, pct) {
  const ordered = [...samples].sort((a, b) => a - b);
  const rank = ((ordered.length - 1) * pct) / 100;
  const low = Math.floor(rank);
  const high = Math.min(low + 1, ordered.length - 1);
  return ordered[low] + (ordered[high] - ordered[low]) * (rank - low);
}

function measure(fn) {
  for (let i = 0; i < warmup; i++) {
    fn();
  }
  const samples = [];
  for (let i = 0; i < iterations; i++) {
    const start = performance.now();
    fn();
    const middle = performance.now();
    samples.push(middle - start);
  }
  return {
    p50_ms: percentile(samples, 50),
    p95_ms: percentile(samples, 95),
  };
}

const texts = JSON.parse(readFileSync(0, "utf8"));
const analyzer = new Analyzer();
const results = {};
for (const [name, text] of Object.entries(texts)) {
  results[name] = measure(() => analyzer.analyze(text));
}
console.log(JSON.stringify(results));
