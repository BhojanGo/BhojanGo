// bhojango-native/no-raw-size (R66): widths and heights come from the size tokens, never numeric literals, so every box
// grows with the screen (src/ui/responsive.ts: size.icon, size.thumb, size.pane, touch.min, space[n]).
//
//   width: 48 / minHeight: 56 / maxWidth: 640 / flexBasis: 300      error   (touch.min, touch.primary, size.form, size.card)
//   <Icon size={20} />  <PlateArt size={96} />  <Svg width={28} />     error   (size.icon, size.art, size.iconLg)
//   width: size.icon, minHeight: touch.min, width: "100%"           ok
//   width: 0, height: 1, width: StyleSheet.hairlineWidth             ok (nothing, a hairline)
//   <Rect width={10} /> inside an <Svg viewBox=…>                    ok (a drawing's own coordinates, scaled by its Svg)
//   height: h - 8                                                   ok (computed from a variable: only bare literals)
// The size token file (src/ui/responsive.ts) is the one place such a number may be written.
"use strict";

const KEYS = /^(?:width|height|minWidth|maxWidth|minHeight|maxHeight|flexBasis)$/;
const ATTRS = new Set(["size", "width", "height"]);
// SVG primitives draw in their Svg's viewBox: their numbers are coordinates, not layout.
const SVG_PRIMS = new Set(["Rect", "Circle", "Ellipse", "Line", "Path", "Polygon", "Polyline", "G", "Text", "TSpan", "Defs", "Stop", "LinearGradient", "RadialGradient", "ClipPath", "Mask", "Use", "Symbol"]);

function keyName(prop) {
  if (prop.computed) return prop.key.type === "Literal" ? String(prop.key.value) : null;
  return prop.key.type === "Identifier" ? prop.key.name : prop.key.type === "Literal" ? String(prop.key.value) : null;
}

function literals(v, out = []) {
  if (!v) return out;
  if (v.type === "Literal" && typeof v.value === "number") out.push(v);
  else if (v.type === "UnaryExpression" && v.operator === "-" && v.argument.type === "Literal" && typeof v.argument.value === "number") out.push(v);
  else if (v.type === "ConditionalExpression") { literals(v.consequent, out); literals(v.alternate, out); }
  else if (v.type === "LogicalExpression") literals(v.right, out);
  else if (v.type === "TSAsExpression") literals(v.expression, out);
  else if (v.type === "JSXExpressionContainer") literals(v.expression, out);
  return out;
}

function value(lit) {
  return lit.type === "Literal" ? lit.value : -lit.argument.value;
}

module.exports = {
  meta: {
    type: "problem",
    docs: { description: "Widths and heights in the Expo apps come from the size tokens (size.*, touch.*, space[n]), not numeric literals." },
    schema: [],
    messages: {
      raw: "Raw {{key}} {{value}}: use a size token (size.icon, size.thumb, size.pane, size.form…, touch.min/primary/rider, space[n]) so it grows with the screen. 0 and 1 are fine.",
    },
  },
  create(context) {
    function report(lits, key) {
      for (const lit of lits) {
        const n = value(lit);
        if (n === 0 || n === 1) continue;
        context.report({ node: lit, messageId: "raw", data: { key, value: String(n) } });
      }
    }
    return {
      Property(node) {
        if (node.kind !== "init") return;
        const k = keyName(node);
        if (k && KEYS.test(k)) report(literals(node.value), k);
      },
      JSXAttribute(node) {
        const name = node.name && node.name.type === "JSXIdentifier" ? node.name.name : null;
        if (!name || !ATTRS.has(name) || !node.value) return;
        const el = node.parent && node.parent.name;
        const tag = el && (el.type === "JSXIdentifier" ? el.name : el.type === "JSXMemberExpression" ? el.property.name : null);
        if (tag && SVG_PRIMS.has(tag)) return;
        report(literals(node.value), name);
      },
    };
  },
};
