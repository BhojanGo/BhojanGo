// /signin/name (R54): "What should we call you?" after a new customer's sign-in code. Skippable once.
import type { Metadata } from "next";

import { getContext } from "@/lib/prefs";
import { safeNext } from "../next";
import { Shell } from "../Shell";
import { NameForm } from "./NameForm";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getContext();
  return { title: t("signin.name_title"), robots: { index: false, follow: false } };
}

export default async function NamePage({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  const { next } = await searchParams;
  return (
    <Shell>
      <NameForm next={safeNext(next)} />
    </Shell>
  );
}
