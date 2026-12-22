// bhojango-native/no-native-text: every Text comes from @bhojango/mobile-core (src/ui/text.tsx), which applies
// the type scale's cap on the Android text-size setting; and a Text that is not nested in another Text carries a
// `style` (a role: style={type.body}, textStyles(...)), so no text is left without a size from the scale.
"use strict";

module.exports = {
  meta: {
    type: "problem",
    docs: { description: "Text comes from @bhojango/mobile-core and has a role style." },
    schema: [],
    messages: {
      native: "Import Text from @bhojango/mobile-core, not react-native: it applies the type scale's font-setting cap (headings 1.3, body 2.0, controls 1.5).",
      noRole: "A Text needs a style from the type scale (style={type.body} or textStyles(...)); only emphasis nested inside a sized Text may go without.",
    },
  },
  create(context) {
    return {
      ImportDeclaration(node) {
        if (node.source.value !== "react-native") return;
        for (const s of node.specifiers) {
          if (s.type === "ImportSpecifier" && s.imported.name === "Text") context.report({ node: s, messageId: "native" });
        }
      },
      JSXOpeningElement(node) {
        if (node.name.type !== "JSXIdentifier" || node.name.name !== "Text") return;
        if (node.attributes.some((a) => a.type === "JSXSpreadAttribute" || (a.type === "JSXAttribute" && a.name.name === "style"))) return;
        for (let p = node.parent && node.parent.parent; p; p = p.parent) {
          if (p.type === "JSXElement" && p.openingElement.name.type === "JSXIdentifier" && ["Text", "Txt", "T"].includes(p.openingElement.name.name)) return; // nested emphasis
        }
        context.report({ node, messageId: "noRole" });
      },
    };
  },
};
