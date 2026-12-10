import type { MetadataRoute } from "next";

import { robotsRules } from "@/lib/indexing";
import { siteUrl } from "@/lib/server";

// Outside production (QA, staging, local) robots.txt blocks everything (lib/indexing.ts).
export default async function robots(): Promise<MetadataRoute.Robots> {
  return robotsRules(process.env.APP_ENV, await siteUrl());
}
