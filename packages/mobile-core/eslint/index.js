// Local ESLint plugin for the Expo apps and mobile-core (round 6: the type scale).
//
//   // apps/<app>/eslint.config.js
//   module.exports = [...require("@bhojango/config/eslint/expo"), require("@bhojango/mobile-core/eslint").recommended];
//
// The token file (src/ui/type.ts) is the one place a number may be a font size.
"use strict";

const noRawFontSize = require("./no-raw-font-size");
const noRawColor = require("./no-raw-color");
const noRawFontStyle = require("./no-raw-font-style");
const noRawSpacing = require("./no-raw-spacing");
const noShrinkText = require("./no-shrink-text");
const noNativeText = require("./no-native-text");
const noRawSize = require("./no-raw-size");

const plugin = {
  meta: { name: "bhojango-native" },
  rules: { "no-raw-font-size": noRawFontSize, "no-raw-color": noRawColor, "no-raw-font-style": noRawFontStyle, "no-raw-spacing": noRawSpacing, "no-shrink-text": noShrinkText, "no-native-text": noNativeText, "no-raw-size": noRawSize },
};

// Palette files: the one place a colour literal may be written (the theme itself).
const PALETTES = ["**/mobile-core/src/ui/theme.ts", "src/ui/theme.ts", "**/lib/theme.ts"];

/** Flat config: the design-token rules as errors everywhere but the token files (round 58: colour, spacing, font style join font size). */
plugin.recommended = {
  files: ["**/*.{js,jsx,ts,tsx}"],
  ignores: ["**/mobile-core/src/ui/type.ts", "src/ui/type.ts", "**/mobile-core/src/ui/text.tsx", "src/ui/text.tsx", "**/mobile-core/src/ui/responsive.ts", "src/ui/responsive.ts"],
  plugins: { "bhojango-native": plugin },
  rules: {
    "bhojango-native/no-raw-font-size": "error",
    "bhojango-native/no-raw-font-style": "error",
    "bhojango-native/no-raw-spacing": "error",
    "bhojango-native/no-raw-color": "error",
    "bhojango-native/no-shrink-text": "error",
    "bhojango-native/no-native-text": "error",
    // R66: widths and heights from the size tokens (src/ui/responsive.ts), so every box grows with the screen.
    "bhojango-native/no-raw-size": "error",
    // R8: the native SafeAreaView ignores the test banner's insets and pads the status bar twice.
    "no-restricted-imports": ["error", { paths: [{
      name: "react-native-safe-area-context", importNames: ["SafeAreaView"],
      message: "Use SafeAreaView from @bhojango/mobile-core: it follows the test banner's insets (the native one pads the status bar twice).",
    }] }],
  },
};

// The palette files may write colour literals (they ARE the theme); everything else still applies to them.
plugin.paletteFiles = { files: PALETTES, rules: { "bhojango-native/no-raw-color": "off" } };

/** What an app's eslint.config.js spreads: [...require("@bhojango/mobile-core/eslint").configs]. */
plugin.configs = [plugin.recommended, plugin.paletteFiles];

module.exports = plugin;
