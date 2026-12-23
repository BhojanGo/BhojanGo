import { qaLinkPath } from "@bhojango/mobile-core";

// R60: a QA test link (scheme://qa/open?...) is not a screen: open the app's start route. In qa and local builds the
// link handler (useQaLink, root layout) then reads the link and navigates; in production nothing else happens.
export function redirectSystemPath({ path }: { path: string; initial: boolean }): string {
  return qaLinkPath(path) ?? path;
}
