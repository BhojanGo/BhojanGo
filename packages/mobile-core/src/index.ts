// Shared by the Expo apps (customer, rider; partner from P19).

// Design system (P16): tokens, fonts and components; same tokens as @bhojango/ui on the web.
export * from "./ui/components";
export { addressLine, formatAddress } from "./address";
export { useStickyBar } from "./ui/sticky-bar";
export { fontScale, loadScriptFonts, useBrandFonts } from "./ui/fonts";
// R62: the cold start's [boot] log and the one splash rule of the three apps.
export { BOOT_WAIT_MS, bootLog, FONT_WAIT_MS } from "./boot";
export { useBootSplash } from "./ui/boot-splash";
export { MapPins } from "./ui/map-pins";
export { MAP_CREDIT, MAP_CREDIT_URL, MapCredit } from "./ui/map-credit";
export { color, dark, displayFont, elevation, radius, size, space, textFont, touch } from "./ui/theme";
export { columnsFor, SIZE_RANGE, SPACE_RANGE, TOUCH_RANGE, WINDOW_CLASS, windowClassFor } from "./ui/responsive";
export type { SizeName, WindowClass } from "./ui/responsive";
export { Content, Grid, measure, Panes, useScreenLayout, useUsableHeight, useWindowClass } from "./ui/layout";
export { lockFor, PHONE_MAX_DP, useOrientationLock } from "./ui/orientation";
// Round 8: the fluid type scale (the only font sizes), language-aware faces, tabular figures, the dev font audit.
export { BODY_FONT_SCALE, capForSize, CONTROL_FONT_SCALE, DENSE_FONT_SCALE, HEADING_FONT_SCALE, face, field, FLUID, fontAuditEnabled, MIN_READABLE, num, scriptFor, setAuditRoute, setTypeHeight, setTypeWidth, kitchenRoom, KITCHEN_ROOM, sizeAt,
  KITCHEN_FLOOR, kitchenStyleFor, kitchenStyles, textStyles, type, TYPE_RANGES, TYPE_ROLES, TYPE_SCALE, typeScript, typeStyleFor, typeWidth, isTablet, fluid, fluidT } from "./ui/type";
export type { Script, TypeRole } from "./ui/type";
export { Text } from "./ui/text";
export { FontAudit } from "./ui/font-audit";
export { billTotal, receiptRefunds } from "@bhojango/ui/bill";
export { cancelNote, cancelReasonKey, customerStatusKey, laterOrder, nextLiveStatus, shownStatus, trackingSteps } from "@bhojango/ui/order-status"; // R44: an order's status never goes backwards
export { reorderToBag } from "@bhojango/ui/reorder";
// R24: what a kitchen statement below zero says (this week; still from earlier weeks), shared with admin.
export { belowZeroLines, type BelowZeroLine } from "@bhojango/ui/statement";
// Round 5: the floating tab bar's geometry and the room every tab screen leaves for it.
export { aboveTabBar, sceneEndSpace, TAB_BAR_BREATHING, TAB_BAR_GAP, TAB_BAR_HEIGHT, TAB_BAR_INSET_GAP, TAB_BAR_LIFT, tabBarBottom, tabBarClearance,
  tabBarZone, navZone, usesNavRail } from "./tabbar";
// R67: the road route between two points (OSRM-compatible server from EXPO_PUBLIC_ROUTING_URL), the rider and customer maps
export { parseMinutes, parseRoute, roadMinutes, roadRoute, routeUrl, routingBase, type Pt as RoadPt } from "./roads";
// R67: fitting the route to a map, and the map's report of what it drew (the screen pipeline's map check)
export { allInside, boundsAround, fitCamera, fitPadding, fitPoints, kmBetween, mapShowsId, okPoint, pinPoint, uncovered, type LatLng, type LngLatBounds, type Padding } from "./mapfit";

// P17: generated API client, session and bag.
export { activeCountry, AdminAccountError, api, beforeSignOut, deployments, emailAuth, liveSocket, onDeploymentChange, sessionDeployment, urls, useSession, wsHeaders, wsUrl } from "./session";
export { setSignInPositionProvider, setSignInSimProvider, useSignInCountry, type SignInCountry } from "./signin-country";
export { chooseDeployment, deploymentsFor, marketsKey, withCountryRetry, wrongCountryTarget, type Deployment } from "./deployment";
// R19: push notifications (Expo push tokens registered with core_api after sign-in, removed on sign-out).
export { registerPush, unregisterPush, usePushRegistration, type PushChannel, type PushModule } from "./push";
export { easProjectId, pushPlatform } from "./push-config";
// Round 8 (D5): Phone and Email as equal ways in; email + password, email codes, forgot password.
export { authErrorText, codeSendErrorText, EmailSignIn, SignInWays, waitText } from "./ui/signin";
export type { Way as SignInWay } from "./ui/signin";
export type { User } from "./session";
// R9: every GET gives up after 8 s; screens show LoadError (title, why, Retry) when their load fails.
export { AUTO_RETRY_DELAYS_MS, createAutoRetry, worthRetrying, createFirstLoad, FIRST_LOAD_TIMEOUT_MS, loadFailure, RequestTimeoutError, timeoutFetch } from "./load";
export type { LoadFailure, LoadState } from "./load";
// R27: a session refresh never hangs (the kitchen board's silent stall).
export { REFRESH_TIMEOUT_MS, RefreshTimeoutError, singleFlight } from "./refresh";
export { LoadError, loadErrorText, UnreachableScreen, useFirstLoad } from "./ui/load-error";
export { useKeyboardOpen, WithKeyboardInset } from "./ui/keyboard-inset";
export { keyboardOverlap } from "./ui/keyboard-overlap";
export { useScrollToAnchorOnKeyboard, useScrollToEndOnKeyboard } from "./ui/scroll-to-end-on-keyboard";
export type { KeyboardAnchor } from "./ui/scroll-to-end-on-keyboard";
export type { LoadErrorProps } from "./ui/load-error";
export { cartItems, defaultPicks, priceChanges, useBag } from "./bag";
export { priceRule, type PriceRuleProblem } from "./price-rule";
// B2: quick messages between the customer and the rider during an order.
export { QuickChat, useQuickMessages } from "./chat";
// R19: Account -> Legal and Delete account in the Kitchen and Delivery apps.
export { DeleteAccount, LegalLinks, legalUrl, SignInLegal } from "./account";
export { deleteAccountProblem, legalPageUrl } from "./account-text";
export type { AccountTone } from "./account";
export type { BagLine, BagRestaurant, OptionGroup, Pick, PriceChange } from "./bag";
export { ACTIVE_STATUSES, ApiError, errorMessage, quoteRefusal, secondsUntil, serverNow, serverSkew, unwrap, type QuoteRefusal } from "@bhojango/api-client";
export type { CoreSchemas, OrderStatus } from "@bhojango/api-client";

// Round 4: languages, the current country (Markets), formatting by the country's
// locale, and the test-site banner. See src/i18n.tsx for how a screen uses them.
export { I18nProvider, LANGUAGES, useCountry, useI18n, useKnownCountry, useLocaleStore, type LocaleRule } from "./i18n";
export type { CountryContext, I18n, Language, Translate } from "./i18n";
export { convertDistance, countryForCurrency, deviceLocale, e164, findCity, formatDate, formatMoney, formatNumber, formatTime, halfUpWhole, localeForCurrency, wholeForCustomers,
  cityRegionCode, filterCities, hourIn, inZone, liveCityNames, partnerCountry, partnerLanguage, regionOf, resolveCountry } from "./locale";
export type { CountrySource, MarketCountry } from "./locale";
export { appEnv, isTestEnvironment, resolveAppEnv } from "./env";
export type { AppEnv } from "./env";
// Round 6: the header's language pill (globe + "EN"); no country selector. The pure
// helpers are @bhojango/i18n's, shared with the website.
export { ALLERGENS, allergenName, apiErrorText, billLineLabel, dishFacts, chooseLanguage, countryName, cuisineName, detectCountry, formatPhone, formatPhoneUnbroken, languageList } from "@bhojango/i18n";
// R38: phone numbers by country (libphonenumber-js): validate, E.164, placeholders and examples
export { isValidPhone, phoneExample, phonePlaceholder, reformatPhone, toE164, typePhone } from "@bhojango/i18n";
export { LanguagePicker, LanguagePill, PhoneCountryButton, TestBanner, usePhoneRowStyle, WithTestBanner } from "./ui/locale";
export { useOffline, WithOfflineBar } from "./ui/offline-bar"; // R55: "You're offline — showing saved info"
export { useQaLink, qaLinkPath, type QaLinkOptions } from "./qa-link"; // R60: QA test links (qa and local builds only)
export { reachFetch, unreachable, useReach, watchReach } from "./reach";
export type { Tone } from "./ui/locale";
// R8: the screens' SafeAreaView (follows the test banner's insets; the native one padded the status bar twice).
export { SafeAreaView, type SafeAreaEdge } from "./ui/safe-area";
export { Screen, type ScreenProps } from "./ui/screen";
// R84: a header's chips in one row, the rest behind More (the kitchen board on a short window)
export { fitChips } from "./ui/chip-fit";
// R10: payout set-up (Stripe Connect Express and the rest): the Payouts screens' words and button.
export { payoutCopy, providerName, repayDay, STATEMENT_NOTES, STATEMENT_STATUSES, weekLabel, weekStatus, type WeekStatus } from "./payouts";
export type { PayoutAccount, PayoutCopy, PayoutSetup, PayoutState } from "./payouts";
// R48: file uploads (multipart through XMLHttpRequest: Expo's fetch refuses React Native file parts)
export { postForm, uploadExt, uploadFile, type Uploaded, type UploadPurpose } from "./upload";
