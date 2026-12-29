"""Design tokens for emails and PDFs. GENERATED from packages/ui/tokens.js (node packages/ui/scripts/emit-python.js): do not edit.

Emails use CSS px (mail clients have no clamp()); PDFs use points. The website, admin and apps read the same file's fluid scale.
"""
# ruff: noqa

COLOR = {
    "peacock": "#0B5D66",
    "peacockDeep": "#083F46",
    "peacockTint": "#DDEBEC",
    "peacockMist": "#EFF6F6",
    "kohl": "#111418",
    "kesar": "#D4932A",
    "kesarBright": "#E8A93C",
    "porcelain": "#F4F6F6",
    "white": "#FFFFFF",
    "line": "#E2E7E8",
    "lineStrong": "#C9D3D4",
    "fieldBorder": "#7A878A",
    "divider": "#EEF1F1",
    "muted": "#3D4A4E",
    "faint": "#7A878A",
    "chili": "#B3261E",
    "plate": "#F6E7CC",
    "mapGround": "#E9EEEE",
    "scrim": "rgba(17, 20, 24, 0.4)",
    "chiliDeep": "#8C1D18",
    "chiliTint": "#F8E6E4",
    "kesarTint": "#FBF1DC",
    "kesarInk": "#5C4100",
    "veg": "#2E7D32",
    "onPeacock": "#CFE3E5"
}
RADIUS = {"chip":8,"field":12,"card":16,"panel":20,"sheet":24,"hero":32,"pill":999}
FONT_FAMILY = "Inter"
EMAIL = {"width":520,"padding":28,"gutter":12,"radius":16,"space":{"sm":8,"md":12,"lg":16,"xl":24},"size":{"brand":20,"title":24,"body":16,"small":14,"caption":14},"lineHeight":1.5}
PDF = {"size":{"brand":18,"title":14,"total":12,"body":10,"small":9},"line":{"brand":9,"title":8,"body":5,"row":6},"margin":15,"amountColumn":45}
