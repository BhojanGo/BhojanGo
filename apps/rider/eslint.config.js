// The Expo baseline plus the design-token rules (no raw font size, font style, colour or spacing): packages/mobile-core/eslint.
module.exports = [...require("@bhojango/config/eslint/expo"), ...require("@bhojango/mobile-core/eslint").configs];
