// indicmask: find and mask Indian personal data in text, in the browser and Node.js.

/** Package version. Kept equal to package.json by a test. */
export const VERSION = "0.1.0";

export { Analyzer, type AnalyzerOptions } from "./analyzer.js";
export {
  ConfigurationError,
  IndicMaskError,
  InputTooLargeError,
  SpecValidationError,
} from "./errors.js";
export { Finding, type FindingData } from "./findings.js";
export { Masker, type MaskerOptions, type MaskResult, type Strategy } from "./masking.js";
export type { Profile } from "./normalize.js";
export {
  PLACEHOLDER_INSTRUCTION,
  PrivacyProxy,
  ProxyResult,
  type LlmFn,
  type LlmStreamFn,
} from "./proxy.js";
export { Session, type SessionOptions } from "./session.js";
export type { TranscriptMode } from "./transcript.js";
