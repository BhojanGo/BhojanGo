// R60: screen id -> route for the QA test link (qa/open). Generated from tools/mobile/screens.json (link_screen);
// packages/mobile-core/test/qa-routes.test.ts keeps the two the same. "{id}" is the link's id.
export const QA_ROUTES: Record<string, string> = {
  "signin": "/sign-in",
  "signin-form": "/sign-in",
  "code": "/code",
  "onboarding": "/drive",
  "onboarding-account": "/account",
  "documents": "/documents",
  "document-insurance": "/document?kind=insurance",
  "payouts": "/payouts",
  "drive": "/drive",
  "earnings": "/earnings",
  "account": "/account",
  "sos": "/sos",
  "drive-error-offline": "/earnings",
  "onboarding-step-1": "/drive",
  "onboarding-step-2": "/drive",
  "onboarding-step-3": "/drive",
  "onboarding-step-4": "/drive",
  "onboarding-step-5": "/drive",
  "drive-offer": "/drive",
  "drive-on-delivery": "/delivery/{id}",
};
