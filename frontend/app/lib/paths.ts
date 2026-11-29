// Addresses of the pages, in one place.

export const MAP_PATH = "/";
export const MARKET_PATH = "/market";
export const ACCOUNT_PATH = "/account";
export const IMPRINT_PATH = "/impressum";
export const PRIVACY_PATH = "/privacy";

// Organisation ids contain slashes and colons, so they travel as a query parameter.
/** One NGO's page in the market: what we know about it, its rate and its quotes. */
export const ngoPath = (id: string) =>
  `/market/ngo?id=${encodeURIComponent(id)}`;

/** The map limited to one organisation's activity, zoomed to where it works. */
export const orgMapPath = (id: string, name: string) =>
  `/?${new URLSearchParams({ org: id, name })}`;

/** The map with one analysed site selected. */
export const sitePath = (siteId: string) =>
  `/?site=${encodeURIComponent(siteId)}`;
