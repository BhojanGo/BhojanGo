// R60: the QA test link entry point. `<scheme>://qa/open?screen=<id>&token=..&refresh=..&net=offline|online[&country=US|IN]
// [&id=<uuid>][&restaurant=<uuid>&items=<id>,<id>]` stores that session, applies the offline state and opens the screen,
// so the screen-capture pipeline can reach every state directly.
//
// SECURITY: the handler (which accepts session tokens) is required only when the build's EXPO_PUBLIC_APP_ENV is qa or
// local. The comparison is written with the literal `process.env.EXPO_PUBLIC_APP_ENV` so Metro inlines it and the
// `require` below is dead code in a production bundle (test/qa-link.test.ts checks the source keeps this shape).
import type { QaLinkOptions } from "./qa-link-impl";

type Impl = { useQaLink: (opts: QaLinkOptions) => void };

/* eslint-disable @typescript-eslint/no-require-imports */
const impl: Impl | null =
  process.env.EXPO_PUBLIC_APP_ENV === "qa" || process.env.EXPO_PUBLIC_APP_ENV === "local" ? (require("./qa-link-impl") as Impl) : null;
/* eslint-enable @typescript-eslint/no-require-imports */

const none = (_opts: QaLinkOptions): void => undefined;

/** Call once in the root layout. A production build: does nothing (the link falls through to normal routing). */
export const useQaLink: (opts: QaLinkOptions) => void = impl ? impl.useQaLink : none;
export type { QaLinkOptions };
export { qaLinkPath } from "./qa-link-core";
