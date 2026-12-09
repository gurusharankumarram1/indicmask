// A Finding records where personal data was found and why, never the data
// itself. The value is read from the analyzed text on request, so printing,
// logging, serializing or comparing a Finding cannot leak it.
import { ConfigurationError } from "./errors.js";

/** Plain data of a finding, as `toJSON()` and `toDict()` return it. */
export interface FindingData {
  entity: string;
  start: number;
  end: number;
  score: number;
  reasons: string[];
  recognizerId: string;
  value?: string;
}

/** One piece of personal data: entity type, span (UTF-16 indices), score and reasons. */
export class Finding {
  readonly entity: string;
  readonly start: number;
  readonly end: number;
  readonly score: number;
  readonly reasons: readonly string[];
  readonly recognizerId: string;

  constructor(
    entity: string,
    start: number,
    end: number,
    score: number,
    reasons: readonly string[],
    recognizerId: string,
  ) {
    this.entity = entity;
    this.start = start;
    this.end = end;
    this.score = score;
    this.reasons = Object.freeze([...reasons]);
    this.recognizerId = recognizerId;
    Object.freeze(this);
  }

  /** The matched value, read from the text that was analyzed. */
  valueIn(text: string): string {
    if (typeof text !== "string" || text.length < this.end) {
      throw new ConfigurationError("text is shorter than the finding; pass the analyzed text");
    }
    return text.slice(this.start, this.end);
  }

  /** Plain data for JSON output. The value is added only on explicit request. */
  toDict(options: { includeValue?: boolean; text?: string } = {}): FindingData {
    const data: FindingData = {
      entity: this.entity,
      start: this.start,
      end: this.end,
      score: this.score,
      reasons: [...this.reasons],
      recognizerId: this.recognizerId,
    };
    if (options.includeValue === true) {
      if (options.text === undefined) {
        throw new ConfigurationError("includeValue: true needs the analyzed text: pass text");
      }
      data.value = this.valueIn(options.text);
    }
    return data;
  }

  /** What JSON.stringify writes: never the value. */
  toJSON(): FindingData {
    return this.toDict();
  }
}
