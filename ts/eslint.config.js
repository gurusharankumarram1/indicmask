// ESLint flat config. Type-aware rules for TypeScript, size and complexity limits
// for everything: files at most 400 lines, functions at most 50, complexity 10.
// Library source (src/) must also run in browsers, so Node.js modules and
// globals are banned there; tests and tooling may use them.
import tseslint from "typescript-eslint";
import browserSafeRules from "./eslint.browser-safe.json" with { type: "json" };

export default tseslint.config(
  { ignores: ["dist/", "coverage/", "node_modules/", "src/_spec/"] },
  {
    files: ["**/*.ts"],
    extends: [...tseslint.configs.strictTypeChecked, ...tseslint.configs.stylisticTypeChecked],
    languageOptions: {
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
  },
  {
    files: ["**/*.{ts,js}"],
    rules: {
      complexity: ["error", 10],
      "max-lines": ["error", { max: 400, skipBlankLines: false, skipComments: false }],
      "max-lines-per-function": ["error", { max: 50, skipBlankLines: false, skipComments: false }],
      "max-depth": ["error", 4],
      eqeqeq: ["error", "always"],
      "no-eval": "error",
      "no-implied-eval": "error",
      "no-new-func": "error",
      "no-console": ["error", { allow: ["error"] }],
    },
  },
  {
    // noUncheckedIndexedAccess types every index access as possibly undefined;
    // a non-null assertion marks an index that the code has already checked.
    files: ["**/*.ts"],
    rules: { "@typescript-eslint/no-non-null-assertion": "off" },
  },
  { files: ["src/**/*.ts"], rules: browserSafeRules },
);
