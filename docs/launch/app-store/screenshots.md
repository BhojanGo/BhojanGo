# App Store screenshots

Apple sizes (current as checked in `tools/mobile/store_shots.sh:212` and
[../store/screenshots.md](../store/screenshots.md); re-confirm on App Store Connect
before upload, Apple changes this list):

| Slot | Pixels (portrait) | Which apps | Pipeline device |
|---|---|---|---|
| iPhone 6.9" (required) | 1320 x 2868 (or 1290 x 2796) | all three | iPhone 16 Pro Max |
| iPhone 6.5" | 1284 x 2778 | only if no 6.9" set is uploaded | not needed |
| iPhone 6.1" | native | optional, not uploaded to Apple | iPhone 16 |
| iPad 13" (required for iPad apps) | 2064 x 2752 (or 2048 x 2732) | partner only (`supportsTablet: true`) | iPad (13") |

Source: every full run of the screen pipeline (`.github/workflows/screen-pipeline.yml`) puts them in its
`screens-r60` artifact, folder `app-store/` (made by `tools/mobile/store_pick.py`): `app-store/<app>/iphone-6.9/` from the
iPhone 16 Pro Max legs (1320 x 2868) and, for the restaurant app, `ipad-13/` and `ipad-13-landscape/` from the 13" iPad
(2064 x 2752). Default text size, US market, English. `app-store/README.md` lists each picture and whether its screen had
findings. These come from the QA build, which shows a test banner: take the uploaded set from a production build with the
same screens (same tool, a production-config simulator build), and no real account data.

## Screens per app (names from `apps/*/app`)

- **BhojanGo (customer):** home `(tabs)/home`, restaurant menu `restaurant/[id]`, bag/cart
  `bag`, order tracking `order/[id]`, optional orders `(tabs)/orders`.
- **BhojanGo Delivery:** offers and online state `(tabs)/drive`, active job `delivery/[id]`,
  earnings `(tabs)/earnings`. Do not show the background-location prompt.
- **BhojanGo Restaurant:** orders board `(kitchen)/orders`, menu `(kitchen)/menu` (iPhone and iPad);
  optional payouts `(kitchen)/payouts`.

Existing flow names for each screen are listed in [../store/screenshots.md](../store/screenshots.md).
Icon: 1024 x 1024 opaque PNG (`apps/*/assets/icon.png`).
