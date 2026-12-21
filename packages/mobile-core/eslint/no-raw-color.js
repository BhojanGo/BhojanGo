// bhojango-native/no-raw-color: in the Expo apps a colour comes only from the theme
// (color.*, dark.*, an app's own palette file). No colour literals in styles, props or consts.
//
//   backgroundColor: "#FBF1DC"        error: hex
//   scrim: "rgba(17,20,24,0.4)"       error: rgb()/rgba()/hsl()
//   <Path stroke="#fff" />            error: hex in a colour prop
//   { color: "white" }                error: a named colour in a colour prop
//   color: color.peacock              ok (a token)
//   `${color.white}D9`                ok (a token with alpha; computed)
//   "transparent"                     ok
//
// The palette files themselves (mobile-core/src/ui/theme.ts and an app's lib/theme.ts) are exempt
// through the config's `paletteFiles`, not here.
"use strict";

const HEX = /^#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})$/i;
const FUNC = /^\s*(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(/i;
const NAMED = new Set(("white black red green blue gray grey yellow orange purple pink brown cyan magenta silver gold navy teal maroon lime olive aqua fuchsia " +
  "crimson coral salmon tomato ivory beige khaki indigo violet turquoise lavender").split(" "));
/** Props and style keys whose value is a colour. */
const COLOR_KEY = /(?:colou?r|^fill$|^stroke$|^stopColor$|^background$|^tint)/i;

function keyName(prop) {
  if (prop.computed) return prop.key.type === "Literal" ? String(prop.key.value) : null;
  return prop.key.type === "Identifier" ? prop.key.name : prop.key.type === "Literal" ? String(prop.key.value) : null;
}

module.exports = {
  meta: {
    type: "problem",
    docs: { description: "Colours in the Expo apps come only from the theme tokens (color.*, dark.*, the app's palette); no hex, rgb() or named colours." },
    schema: [],
    messages: {
      raw: "Raw colour {{value}}: use a theme token (color.* / dark.* / the app's palette). A repeated shade without a token goes into packages/ui/tokens.js.",
    },
  },
  create(context) {
    function report(node, value) { context.report({ node, messageId: "raw", data: { value: JSON.stringify(value) } }); }

    return {
      Literal(node) {
        if (typeof node.value !== "string") return;
        const v = node.value.trim();
        const parent = node.parent;
        // Hex and rgb()/hsl() strings are colours wherever they are written (a const, an array, a prop).
        if (HEX.test(v) && v.length >= 4 && (v.length !== 4 || /^#[0-9a-f]{3}$/i.test(v))) {
          // "#123" style ids in copy are not colours: only 6/8-digit hex everywhere, 3/4-digit in a colour key or prop.
          const long = v.length === 7 || v.length === 9;
          if (long || inColorSlot(parent, node)) report(node, v);
        } else if (FUNC.test(v)) report(node, v);
        else if (NAMED.has(v.toLowerCase()) && inColorSlot(parent, node)) report(node, v);
      },
    };

    function inColorSlot(parent, node) {
      if (!parent) return false;
      if (parent.type === "Property" && parent.value === node) { const k = keyName(parent); return k != null && COLOR_KEY.test(k); }
      if (parent.type === "JSXExpressionContainer") parent = parent.parent;
      if (parent && parent.type === "JSXAttribute") return parent.name.type === "JSXIdentifier" && COLOR_KEY.test(parent.name.name);
      if (parent && parent.type === "ConditionalExpression") return inColorSlot(parent.parent, parent);
      if (parent && parent.type === "LogicalExpression") return inColorSlot(parent.parent, parent);
      if (parent && (parent.type === "TSAsExpression")) return inColorSlot(parent.parent, parent);
      return false;
    }
  },
};
