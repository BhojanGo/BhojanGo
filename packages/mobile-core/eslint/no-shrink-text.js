// bhojango-native/no-shrink-text: the font rule (round 59): text is never shrunk to fit.
//
//   <Text adjustsFontSizeToFit>            error
//   <Text minimumFontScale={0.7}>          error
//   { adjustsFontSizeToFit: true }         error (props objects)
//   <Text allowFontScaling={false}>        error (the phone's font setting always applies)
//
// Layouts wrap instead. maxFontSizeMultiplier stays allowed, but only for dense UI that cannot
// wrap (DENSE_FONT_SCALE: tab bars, rails).
"use strict";

const BANNED = new Set(["adjustsFontSizeToFit", "minimumFontScale", "minimumFontSize"]);

module.exports = {
  meta: {
    type: "problem",
    docs: { description: "Text is never shrunk to fit and always follows the Android font setting." },
    schema: [],
    messages: {
      shrink: "{{name}} shrinks text to fit: body text is one fixed size, so let the layout wrap (see the font rule in docs/qa/mobile-validation.md).",
      noScale: "allowFontScaling={false} ignores the Android font setting: text always follows it (cap dense UI with maxFontSizeMultiplier={DENSE_FONT_SCALE}).",
    },
  },
  create(context) {
    function check(node, name, value) {
      if (BANNED.has(name)) context.report({ node, messageId: "shrink", data: { name } });
      else if (name === "allowFontScaling" && value && ((value.type === "Literal" && value.value === false)
        || (value.type === "JSXExpressionContainer" && value.expression.type === "Literal" && value.expression.value === false))) {
        context.report({ node, messageId: "noScale" });
      }
    }
    return {
      JSXAttribute(node) { check(node, node.name && node.name.name, node.value); },
      Property(node) {
        const key = node.key && (node.key.name || node.key.value);
        if (typeof key === "string") check(node, key, node.value);
      },
    };
  },
};
