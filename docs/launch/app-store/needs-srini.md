# What only Srini can do

- [ ] Apple Developer Program enrolment as an organisation (DeepTrics LLC); needs a D-U-N-S number.
- [ ] App Store Connect: create three app records (bundle ids `com.bhojango.app`, `.rider`, `.partner`; names BhojanGo, BhojanGo Delivery, BhojanGo Restaurant).
- [ ] Signing: let EAS manage certificates and profiles (log in with the Apple account), or provide them. Replace `your-eas-project-id` in each `app.json` (`extra.eas.projectId`); without it iOS push stays off.
- [ ] APNs key (.p8) uploaded to EAS/Expo for iOS push (push is sent through Expo for iOS).
- [ ] Apple Pay: only if wanted. Create a merchant id, add it to the Stripe plugin and Stripe dashboard (certificate); it is not enabled in code today.
- [ ] Agreements, tax and banking in App Store Connect (needed even for free apps with real-world goods: Paid Apps agreement is not required for them, confirm).
- [ ] Confirm the privacy policy and terms URLs are live and match [privacy-labels.md](privacy-labels.md); add the account-deletion info.
- [ ] Age rating questionnaire per app (food delivery, no user-generated public content; chat is between customer and rider only).
- [ ] Export compliance: confirm "standard HTTPS only, exempt" (already declared as `ITSAppUsesNonExemptEncryption=false`).
- [ ] Run `review_accounts.py` in production and save the passwords; switch `REVIEW_SIM` on during review ([review-accounts.md](review-accounts.md)).
