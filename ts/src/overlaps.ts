// Choose among overlapping candidates. Candidates are ranked by score, then span
// length, then start, then recognizer order. Taking them in that order, a
// candidate is kept unless it overlaps one already kept. Kept spans are held
// sorted, so each check is a binary search.

export interface Ranked {
  start: number;
  end: number;
  score: number;
  order: number;
}

function priority(a: Ranked, b: Ranked): number {
  return (
    b.score - a.score ||
    a.start - a.end - (b.start - b.end) ||
    a.start - b.start ||
    a.order - b.order
  );
}

/** Non-overlapping winners, sorted by start. */
export function resolveOverlaps<T extends Ranked>(candidates: readonly T[]): T[] {
  const kept: T[] = [];
  for (const cand of [...candidates].sort(priority)) {
    let lo = 0;
    let hi = kept.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (kept[mid]!.start <= cand.start) lo = mid + 1;
      else hi = mid;
    }
    if (lo > 0 && kept[lo - 1]!.end > cand.start) continue;
    if (lo < kept.length && kept[lo]!.start < cand.end) continue;
    kept.splice(lo, 0, cand);
  }
  return kept;
}
