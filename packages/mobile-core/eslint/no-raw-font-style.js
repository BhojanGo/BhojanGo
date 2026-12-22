// bhojango-native/no-raw-font-style: one font family and one type scale from the theme.
// fontFamily, fontWeight and a numeric lineHeight come only from the type tokens
// (type.*, field.*, face(), textFont(), displayFont(), textStyles()); fontSize has its own rule.
//
//   fontFamily: "Inter_400Regular"    error
//   fontWeight: "700"                 error (Android ignores it for custom faces: use face("700"))
//   lineHeight: 22                    error (the role's line height comes with type.*)
//   lineHeight: undefined             ok (field.* strips it)
//   ...face("700")                    ok
//
// type.ts (the token file) is exempt through the config's `ignores`.
"use strict";

const KEYS = new Set(["fontFamily", "fontWeight", "lineHeight"]);

function keyName(prop) {
  if (prop.computed) return prop.key.type === "Literal" ? String(prop.key.value) : null;
  return prop.key.type === "Identifier" ? prop.key.name : prop.key.type === "Literal" ? String(prop.key.value) : null;
}

function isLiteralish(v) {
  if (!v) return false;
  if (v.type === "Literal") return true;
  if (v.type === "TemplateLiteral") return v.expressions.length === 0;
  if (v.type === "UnaryExpression") return isLiteralish(v.argument);
  if (v.type === "ConditionalExpression") return isLiteralish(v.consequent) || isLiteralish(v.alternate);
  if (v.type === "TSAsExpression") return isLiteralish(v.expression);
  return false;
}

module.exports = {
  meta: {
    type: "problem",
    docs: { description: "fontFamily, fontWeight and lineHeight in the Expo apps come only from the type tokens." },
    schema: [],
    messages: {
      raw: "Raw {{key}}: take the family, weight and line height from the type tokens (type.*, face(\"700\"), textFont()), not a literal.",
    },
  },
  create(context) {
    function check(key, value, node) {
      if (KEYS.has(key) && isLiteralish(value)) context.report({ node, messageId: "raw", data: { key } });
    }
    return {
      Property(node) {
        if (node.kind !== "init") return;
        const k = keyName(node);
        if (k) check(k, node.value, node);
      },
      JSXAttribute(node) {
        if (node.name.type !== "JSXIdentifier" || !node.value) return;
        const v = node.value.type === "JSXExpressionContainer" ? node.value.expression : node.value;
        check(node.name.name, v, node);
      },
    };
  },
};
