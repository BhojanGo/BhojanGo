# iOS permission texts

Source: `apps/*/app.json` (plugin options and `ios.infoPlist`), cross-checked with the
calls in code. The Expo plugins write the `Info.plist` keys at prebuild; every plugin
option below is set explicitly so Expo's generic text is never used. Microphone is
off everywhere (`microphonePermission: false`); no app records audio or video.
Not verified here: the generated `Info.plist` itself (needs `expo prebuild` on a Mac or
EAS; run `npx expo config --type introspect` per app to see the merged keys).

## BhojanGo (customer)

| Permission | Exact text | When asked | Code |
|---|---|---|---|
| Location, when in use (`NSLocationWhenInUseUsageDescription`) | BhojanGo uses your location only while you use the app, to find restaurants near you and set your delivery address. | Tapping "use my location" when choosing the delivery place | `lib/where.ts:56`, `lib/account.ts:208` |
| Camera (`NSCameraUsageDescription`) | BhojanGo uses the camera for a photo when you report a problem with an order. | Choosing "take photo" in Report a problem | `app/report/[id].tsx:37` |
| Photos (`NSPhotoLibraryUsageDescription`) | BhojanGo lets you choose a photo when you report a problem with an order. | Choosing "choose photo" in Report a problem | `app/report/[id].tsx:40` |
| Push notifications | (system prompt, no Info.plist text) | After sign-in, when push is registered | `packages/mobile-core/src/push.ts:72` |

"Always" location keys are switched off in the plugin (`false`). Apple Pay: not enabled
(no merchant id in the Stripe plugin; see needs-srini.md).

## BhojanGo Delivery (rider)

| Permission | Exact text | When asked | Code |
|---|---|---|---|
| Location, when in use | BhojanGo Delivery uses your location while you are online, to offer you nearby deliveries and show customers where their order is. | Going online | `lib/location.ts:128` |
| Location, always (`NSLocationAlwaysAndWhenInUseUsageDescription`, and `NSLocationAlwaysUsageDescription`) | BhojanGo Delivery uses your location while you are online, even when the app is closed or not in use, to offer you nearby deliveries and show customers where their order is. Going offline stops it. | After an in-app disclosure, from the Drive tab banner; only while online | `lib/location.ts:146`, `lib/disclosure.tsx` |
| Background mode | `UIBackgroundModes: ["location"]` (no text) | Same, runs only while online | `app.json` `ios.infoPlist`, `lib/location.ts:189` |
| Camera | BhojanGo Delivery uses the camera for photos at the door and of your documents. | Proof-of-delivery photo; licence/insurance photo | `app/delivery/[id].tsx:155`, `app/document.tsx:23` |
| Photos | BhojanGo Delivery lets you choose a photo of your documents. | Choosing a document photo | `app/document.tsx:23` |
| Motion (`NSMotionUsageDescription`) | BhojanGo Delivery uses motion activity with your location while you are online, to keep delivery tracking accurate. | Not asked by the app itself; set because a native location library declares the key (its stock text "Allow BhojanGoDelivery to detect your current motion activity" would be rejected as generic). Found by the iOS pipeline's permission-text check, R64. | `app.json` `ios.infoPlist` |
| Push notifications | (system prompt) | Going online / after sign-in | `lib/location.ts:63`, `push.ts` |

## BhojanGo Restaurant (partner)

| Permission | Exact text | When asked | Code |
|---|---|---|---|
| Camera | BhojanGo Restaurant uses the camera to take photos of your dishes for your menu. | "Take photo" on a dish | `app/(kitchen)/menu.tsx:390` |
| Photos | BhojanGo Restaurant lets you choose photos of your dishes for your menu. | "Choose photo" on a dish | `app/(kitchen)/menu.tsx:390` |
| Push notifications | (system prompt) | After sign-in, for new-order alerts | `push.ts` |
| Background modes | none (`enableBackgroundPlayback: false`) | - | `app.json`, `test/store-config.test.ts` |

The partner app also uses `expo-document-picker` (no permission needed on iOS) and
`expo-keep-awake` (none).
