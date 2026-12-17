export interface Market {
  name: string;
  phone_code: string;
  currency: string;
  web: string;
  admin: string;
  api: string;
  realtime: string;
}
export type Markets = Record<string, Record<string, Market>>;
export interface OtherSite {
  code: string;
  name: string;
  /** "USA", "India": "BhojanGo " + label */
  label: string;
  web: string;
  admin: string;
}
export interface Site extends Market {
  env: "production" | "qa" | "local";
  code: string;
  label: string;
  others: OtherSite[];
}
/** config/markets.json (a copy in this package; a test keeps them equal). */
export declare const markets: Markets;
export declare function marketsKey(appEnv: string | null | undefined): "production" | "qa" | "local";
export declare function countryLabel(code: string, name: string): string;
export declare function cleanHost(value: string | null | undefined): string;
export declare function siteFor(markets: Markets, appEnv: string | null | undefined, host: string | null | undefined, which?: "web" | "admin", override?: { core?: string; realtime?: string }): Site | null;
export declare function connectFor(site: Pick<Site, "api" | "realtime">): string[];
export declare function internalCoreUrl(code: string, env: Record<string, string | undefined>, publicApi: string): string;
