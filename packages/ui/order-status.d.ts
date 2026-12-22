export declare const STATUS_STEPS: string[];
export declare function statusStep(status: string | null | undefined): number;
export declare function shownStatus(orderStatus: string | null | undefined, liveStatus: string | null | undefined): string;
export declare function laterOrder<T extends { status?: string | null }>(current: T | null | undefined, incoming: T | null | undefined): T | null;
export declare function nextLiveStatus(current: string | null | undefined, incoming: string | null | undefined): string | null;
/** R54: the i18n key of a customer's words for an order's state (never a restaurant-side status on a delivery). */
export declare function customerStatusKey(status: string | null | undefined, fulfillment?: string | null): string;
export interface TrackingStep { key: string; label: string; state: "done" | "current" | "todo"; at: string | null }
/** R55: the tracking step list (website and app): the current step is the order's real status. */
export declare function trackingSteps(status: string | null | undefined, fulfillment?: string | null,
  history?: readonly { status?: unknown; at?: unknown }[] | null, assigned?: boolean): TrackingStep[];
/** R55: [i18n key, values] for the cancel note; `until` stays an ISO time for the caller to format. */
export declare function cancelNote(cancel: { until?: string | null } | null | undefined): [string, { until?: string }?] | null;
/** R55: the i18n key for why an order was cancelled. */
export declare function cancelReasonKey(reason: string | null | undefined): string;
