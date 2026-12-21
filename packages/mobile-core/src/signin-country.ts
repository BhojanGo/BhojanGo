// Spec 03 section 4: the country on the sign-in screens (the phone number's country, and with it the server).
// The list is config/markets.json's for this build, not the Markets API (each server only knows its own country).
// Before sign-in the country is the stored one, else the detected one (the IP hint or the phone's region), else the first.
import { useCallback, useEffect, useMemo, useState } from "react";

import { chooseDeployment, type Deployment } from "./deployment";
import { regionOf } from "./locale";
import { useLocaleStore } from "./i18n";
import { deployments, useSession } from "./session";

/** A country on the sign-in screen (PhoneCountryButton). */
export type SignInCountry = Pick<Deployment, "code" | "name" | "phone_code">;

// R58 (P3): the person's pick outlives the screen. A system font-size change recreates the activity and remounts the
// sign-in screen, which used to drop the pick back to the detected country; kept here it survives that (not a restart).
let pickedCode: string | null = null;

export function useSignInCountry(): { country: SignInCountry; countries: SignInCountry[]; pick: (c: SignInCountry) => void } {
  const active = useSession((s) => s.deployment);
  const stored = useSession((s) => s.deploymentStored);
  const ip = useLocaleStore((s) => s.ipCountry);
  const device = useLocaleStore((s) => s.device);
  const [picked, setPicked] = useState<string | null>(pickedCode);
  const code = chooseDeployment(deployments, { stored: picked ?? (stored ? active : null), detected: ip ?? regionOf(device) }).code;
  // The session's servers are the shown country's from now on (a signed-in person's stay put).
  useEffect(() => {
    useSession.getState().chooseCountry(code);
  }, [code]);
  const pick = useCallback((c: SignInCountry) => { pickedCode = c.code; setPicked(c.code); }, []);
  const countries = useMemo<SignInCountry[]>(() => deployments.map(({ code: c, name, phone_code }) => ({ code: c, name, phone_code })), []);
  return { country: countries.find((c) => c.code === code) ?? countries[0]!, countries, pick };
}
