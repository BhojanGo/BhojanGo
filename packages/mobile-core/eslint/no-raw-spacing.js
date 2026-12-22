// bhojango-native/no-raw-spacing: margins, paddings, gaps and corner radii come from the
// spacing tokens (space[1..12] = 4 8 12 16 20 24 32 48; radius.chip/card/sheet/pill), not literals.
//
//   padding: 12                       error  (--fix: space[3])
//   marginTop: 6                      error  (--fix: nearest token, space[2]; ties go up)
//   borderRadius: 16                  error  (--fix: radius.card)
//   gap: space[2]                     ok
//   paddingBottom: bottom + 8         ok (computed from a variable: only bare literals are flagged)
//   margin: 0, borderWidth: 1         ok (0 and 1 are not spacing: no gap, hairline)
//   width: "50%", marginTop: "auto"   ok (strings)
//
// --fix only rewrites a literal to a token within 2 dp of it; anything further (28, 36, 40, negatives,
// anything over 48) stays an error for a person to decide: a new token, or a layout fix.
"use strict";

const SPACE = { 1: 4, 2: 8, 3: 12, 4: 16, 5: 20, 6: 24, 8: 32, 12: 48 };
const RADIUS = { chip: 8, card: 16, sheet: 24, pill: 999 };
const MARGIN_PADDING = /^(?:margin|padding)(?:Top|Bottom|Left|Right|Horizontal|Vertical|Start|End)?$/;
const GAP = /^(?:gap|rowGap|columnGap)$/;
const RADIUS_KEY = /^border(?:(?:Top|Bottom)(?:Left|Right|Start|End)|Start(?:Start|End)|End(?:Start|End))?Radius$/;

function keyName(prop) {
  if (prop.computed) return prop.key.type === "Literal" ? String(prop.key.value) : null;
  return prop.key.type === "Identifier" ? prop.key.name : prop.key.type === "Literal" ? String(prop.key.value) : null;
}

/** The token for a number: exact first, else the nearest (ties up). null when more than 2 away. */
function nearest(n, isRadius, tokens) {
  if (n < 0) return null;
  if (isRadius) for (const [name, v] of Object.entries(RADIUS)) if (v === n) return { code: `${tokens.radius}.${name}`, diff: 0 };
  let best = null;
  for (const [k, v] of Object.entries(SPACE)) {
    const d = Math.abs(v - n);
    if (!best || d < best.diff || (d === best.diff && v > best.v)) best = { code: `${tokens.space}[${k}]`, diff: d, v };
  }
  return best && best.diff <= 2 ? best : null;
}

module.exports = {
  meta: {
    type: "problem",
    fixable: "code",
    docs: { description: "Margins, paddings, gaps and radii in the Expo apps come from the spacing tokens, not numeric literals." },
    schema: [{ type: "object", properties: { space: { type: "string" }, radius: { type: "string" } }, additionalProperties: false }],
    messages: {
      raw: "Raw {{key}} {{value}}: use a spacing token (space[1..12] = 4 8 12 16 20 24 32 48; radius.chip/card/sheet/pill). 0 and 1 are fine.",
    },
  },
  create(context) {
    const opt = context.options[0] || {};
    const tokens = { space: opt.space || "space", radius: opt.radius || "radius" };

    function literals(v, out = []) {
      if (!v) return out;
      if (v.type === "Literal" && typeof v.value === "number") out.push(v);
      else if (v.type === "UnaryExpression" && v.operator === "-" && v.argument.type === "Literal" && typeof v.argument.value === "number") out.push(v);
      else if (v.type === "ConditionalExpression") { literals(v.consequent, out); literals(v.alternate, out); }
      else if (v.type === "LogicalExpression") { literals(v.right, out); }
      else if (v.type === "TSAsExpression") literals(v.expression, out);
      return out;
    }

    return {
      Property(node) {
        if (node.kind !== "init") return;
        const k = keyName(node);
        if (!k) return;
        const isRadius = RADIUS_KEY.test(k);
        if (!isRadius && !MARGIN_PADDING.test(k) && !GAP.test(k)) return;
        for (const lit of literals(node.value)) {
          const n = lit.type === "Literal" ? lit.value : -lit.argument.value;
          if (n === 0 || n === 1) continue;
          const t = lit.type === "Literal" ? nearest(n, isRadius, tokens) : null;
          context.report({
            node: lit, messageId: "raw", data: { key: k, value: String(n) },
            fix: t ? (f) => f.replaceText(lit, t.code) : null,
          });
        }
      },
    };
  },
};
