// R75: backend/shared/design_tokens.py from tokens.js, so the emails and the PDFs read the same colours, sizes and
// radii as the website and the apps. `node packages/ui/scripts/emit-python.js` writes it; `--print` prints it
// (test/design-tokens-python.test.js compares the two, so the file never drifts).
const { color, radius, email, pdf, font } = require("../tokens");

function render() {
  const lines = [
    '"""Design tokens for emails and PDFs. GENERATED from packages/ui/tokens.js (node packages/ui/scripts/emit-python.js): do not edit.',
    "",
    "Emails use CSS px (mail clients have no clamp()); PDFs use points. The website, admin and apps read the same file's fluid scale.",
    '"""',
    "# ruff: noqa",
    "",
    `COLOR = ${JSON.stringify(color, null, 4).replace(/\n/g, "\n")}`,
    `RADIUS = ${JSON.stringify(radius)}`,
    `FONT_FAMILY = ${JSON.stringify(font.text)}`,
    `EMAIL = ${JSON.stringify(email)}`,
    `PDF = ${JSON.stringify(pdf)}`,
    "",
  ];
  return lines.join("\n");
}

if (require.main === module) {
  if (process.argv.includes("--print")) process.stdout.write(render());
  else require("node:fs").writeFileSync(require("node:path").join(__dirname, "../../../backend/shared/design_tokens.py"), render());
}
module.exports = { render };
