import js from "@eslint/js";
import ts from "typescript-eslint";
import { defineConfig } from "eslint/config";

export default defineConfig(
  js.configs.recommended,
  {
    files: ["*.mts"],
    extends: [ts.configs.strict],
  },
  {
    files: ["*.test.mjs"],
    languageOptions: { globals: { File: "readonly" } },
  },
);
