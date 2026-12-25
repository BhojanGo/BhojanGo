# App Store readiness (iOS)

Checked against the code on 2026-12-24 (branch `r64/app-store`). These pages are the
Apple-specific hand-off for the three Expo apps. The older, wider review notes (both
stores, item-by-item review risks) are in [../store/README.md](../store/README.md).

| App | Folder | Bundle id | iPad |
|---|---|---|---|
| BhojanGo (customer) | `apps/customer` | `com.bhojango.app` | no |
| BhojanGo Delivery (rider) | `apps/rider` | `com.bhojango.rider` | no |
| BhojanGo Restaurant (partner) | `apps/partner` | `com.bhojango.partner` | yes (full screen) |

Pages:

- [permission-texts.md](permission-texts.md): every iOS permission, exact text, when asked.
- [privacy-labels.md](privacy-labels.md): answers for App Store Connect "App Privacy".
- [screenshots.md](screenshots.md): sizes, pipeline devices, screens per app.
- [review-accounts.md](review-accounts.md): demo logins for App Review.
- [needs-srini.md](needs-srini.md): what only Srini can do.

Code changes in this round: `ITSAppUsesNonExemptEncryption: false` added to
`ios.infoPlist` in all three `app.json` files (the apps use only standard HTTPS, no
own cryptography). Permission strings were already specific; they were checked, not
rewritten.
