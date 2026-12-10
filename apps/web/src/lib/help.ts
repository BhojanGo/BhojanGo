// The Help centre's data (round 8, F9): articles are written and published in
// the admin console (Content → Help), per country and language; core_api picks
// the visitor's version (their country in their language, then English, then
// the articles for every country). Nothing here is typed into a page.

import type { CoreSchemas } from "@bhojango/api-client";

export type HelpHome = CoreSchemas["HelpHome"];
export type HelpTopicPage = CoreSchemas["TopicPage"];
export type HelpArticle = CoreSchemas["Article"];
export type HelpCard = CoreSchemas["ArticleCard"];

/** The topics, in the order the Help centre shows them (their names are in the messages: helpcentre.topics.*). */
export const TOPICS = ["orders", "payments-refunds", "delivery", "account", "kitchen-partners", "delivery-partners"] as const;
export type HelpTopic = (typeof TOPICS)[number];
export const isTopic = (t: string): t is HelpTopic => (TOPICS as readonly string[]).includes(t);

export const articleHref = (a: { topic: string; slug: string }) => `/help/${a.topic}/${a.slug}`;
