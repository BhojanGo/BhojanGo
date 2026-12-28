// /account/delete (R69b): how a customer, restaurant or delivery partner deletes their account and data,
// in each app or here on the web (Play's "delete account" URL). Public: no sign-in needed to read it.
import type { Metadata } from "next";

import { getContext } from "@/lib/prefs";
import { DeleteView } from "./DeleteView";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getContext();
  return { title: t("account.delete_page.meta_title") };
}

export default function DeleteAccountPage() {
  return <DeleteView />;
}
