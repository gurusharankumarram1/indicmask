// The rule spec, compiled into the package at build time: recognizers, word
// lists of the approved languages, validator data and masking data. These are
// generated copies of the repository's shared spec (kept identical by the
// sync check); the Python loader and the JSON schemas check their structure.
import recognizersJson from "./_spec/recognizers.json" with { type: "json" };
import validatorsJson from "./_spec/validators.json" with { type: "json" };
import maskingJson from "./_spec/masking.json" with { type: "json" };
import en from "./_spec/lexicon/en.json" with { type: "json" };
import hi from "./_spec/lexicon/hi.json" with { type: "json" };
import hinglish from "./_spec/lexicon/hinglish.json" with { type: "json" };
import enNumbers from "./_spec/numbers/en.json" with { type: "json" };
import hiNumbers from "./_spec/numbers/hi.json" with { type: "json" };
import hinglishNumbers from "./_spec/numbers/hinglish.json" with { type: "json" };

export interface Defaults {
  threshold: number;
  context_boost: number;
  context_before: number;
  context_after: number;
}

export interface RecognizerSpec {
  id: string;
  entity: string;
  pattern: string;
  flags: string[];
  group: number;
  trigger: string;
  base_score: number;
  validator: string | null;
  context_key: string | null;
  max_len: number;
  requires_context: boolean;
}

export interface NameCue {
  id: string;
  cue: "honorifics" | "self_intro" | "form_fields";
  case_sensitive: boolean;
  capital_first: boolean;
  separator: string;
  latin: "capitalized" | "any_case";
  base_score: number;
}

export interface NameRules {
  max_words: number;
  word_separator: string;
  end: string;
  words: Record<"capitalized" | "any_case" | "devanagari", string>;
  cues: NameCue[];
}

export interface TranscriptTarget {
  id: string;
  entity: string;
  digits: string;
  validator: string | null;
  base_score: number;
  context_key: string | null;
  requires_context: boolean;
}

export interface TranscriptRules {
  min_tokens_auto: number;
  ambiguous_min_tokens: number;
  max_tokens: number;
  digit_group: string;
  filler_marks: string;
  targets: TranscriptTarget[];
}

export interface Lexicon {
  language: string;
  review: string;
  context: Record<string, string[]>;
  honorifics: string[];
  name_cues: { self_intro: string[]; form_fields: string[] };
  stopwords: string[];
  non_names: string[];
  business_words: string[];
  place_words?: string[];
  place_suffixes?: string[];
}

export interface NumberWords {
  language: string;
  review: string;
  digits: Record<string, string[]>;
  multipliers: Record<string, string[]>;
  ambiguous: string[];
  fillers: string[];
}

export interface ValidatorData {
  pan_holder_types: string;
  gstin_state_codes: number[];
  region_codes: string[];
  licence_min_year: number;
  bharat_series_min_year: number;
  birth_min_year: number;
  months: Record<string, number>;
}

interface YearRange {
  min: number;
  max: number;
}

export interface MaskingData {
  placeholder_instruction: string;
  redact_label: string;
  hash_hex_chars: number;
  fake: {
    local_prefix: string;
    local_digits: number;
    email_domain: string;
    upi_provider: string;
    birth_years: YearRange;
    licence_years: YearRange;
    bharat_years: YearRange;
    names: Record<"latin" | "devanagari", { first: string[]; last: string[] }>;
  };
}

interface RecognizersFile {
  defaults: Defaults;
  recognizers: RecognizerSpec[];
  names: NameRules;
  transcript: TranscriptRules;
}

const file = recognizersJson as unknown as RecognizersFile;

/** Approved word lists only, in file-name order as in Python. */
function approved<T extends { review: string }>(items: T[]): T[] {
  return items.filter((item) => item.review === "approved");
}

export const DEFAULTS: Defaults = file.defaults;
export const RECOGNIZERS: readonly RecognizerSpec[] = file.recognizers;
export const NAME_RULES: NameRules = file.names;
export const TRANSCRIPT_RULES: TranscriptRules = file.transcript;
export const LEXICONS: readonly Lexicon[] = approved([en, hi, hinglish] as Lexicon[]);
export const NUMBERS: readonly NumberWords[] = approved([
  enNumbers,
  hiNumbers,
  hinglishNumbers,
] as NumberWords[]);
export const VALIDATOR_DATA: ValidatorData = (validatorsJson as unknown as { data: ValidatorData })
  .data;
export const MASKING_DATA: MaskingData = maskingJson;
