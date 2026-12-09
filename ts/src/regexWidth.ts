// The longest text a pattern can match, in characters. Streaming needs it to
// size the overlap between zones. Covers the subset the spec uses: escapes,
// classes, groups, lookarounds (zero width), alternation and bounded quantifiers.

interface Cursor {
  pattern: string;
  i: number;
}

function skipClass(c: Cursor): void {
  c.i += 1; // "["
  while (c.i < c.pattern.length && c.pattern[c.i] !== "]") {
    c.i += c.pattern[c.i] === "\\" ? 2 : 1;
  }
  c.i += 1; // "]"
}

function skipEscape(c: Cursor): void {
  c.i += 2;
  if (c.pattern[c.i - 1] === "u" && c.pattern[c.i] === "{") {
    c.i = c.pattern.indexOf("}", c.i) + 1;
  } else if (c.pattern[c.i - 1] === "u") {
    c.i += 4;
  }
}

/** Width of one atom; the cursor moves past it. */
function atom(c: Cursor): number {
  const ch = c.pattern[c.i];
  if (ch === "[") {
    skipClass(c);
    return 1;
  }
  if (ch === "\\") {
    skipEscape(c);
    return 1;
  }
  if (ch === "(") {
    c.i += 1;
    const look = /^\?(?:=|!|<=|<!)/u.exec(c.pattern.slice(c.i))?.[0];
    if (look !== undefined) c.i += look.length;
    else if (c.pattern.startsWith("?:", c.i)) c.i += 2;
    const inner = alternatives(c);
    c.i += 1; // ")"
    return look === undefined ? inner : 0;
  }
  c.i += 1;
  return 1;
}

function times(c: Cursor): number {
  const rest = c.pattern.slice(c.i);
  const bounded = /^\{([0-9]+)(?:,([0-9]+))?\}\??/u.exec(rest);
  if (bounded) {
    c.i += bounded[0].length;
    return Number(bounded[2] ?? bounded[1]);
  }
  const simple = /^([?*+])\??/u.exec(rest);
  if (simple) {
    c.i += simple[0].length;
    return simple[1] === "?" ? 1 : Infinity;
  }
  return 1;
}

function sequence(c: Cursor): number {
  let total = 0;
  while (c.i < c.pattern.length && c.pattern[c.i] !== "|" && c.pattern[c.i] !== ")") {
    const width = atom(c);
    total += width * times(c);
  }
  return total;
}

function alternatives(c: Cursor): number {
  let widest = sequence(c);
  while (c.pattern[c.i] === "|") {
    c.i += 1;
    widest = Math.max(widest, sequence(c));
  }
  return widest;
}

/** Maximum number of characters `pattern` can match. */
export function maxWidth(pattern: string): number {
  return alternatives({ pattern, i: 0 });
}
