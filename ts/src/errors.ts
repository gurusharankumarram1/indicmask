// Errors thrown by indicmask. Messages describe the problem without quoting the
// input text, so an error can be logged safely.

/** Base class of all indicmask errors. */
export class IndicMaskError extends Error {
  constructor(message: string) {
    super(message);
    this.name = new.target.name;
  }
}

/** The input is longer than the configured maximum. Nothing is truncated. */
export class InputTooLargeError extends IndicMaskError {}

/** An option is invalid. */
export class ConfigurationError extends IndicMaskError {}

/** The shipped rule spec is malformed. */
export class SpecValidationError extends IndicMaskError {}
