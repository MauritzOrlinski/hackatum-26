// Addresses of the pages, in one place.

export const MAP_PATH = "/";
export const ORGANISATIONS_PATH = "/organisations";

// Organisation ids contain slashes and colons, so they travel as a query parameter.
export const organisationPath = (id: string) =>
  `/organisation?id=${encodeURIComponent(id)}`;

/** The map with one analysed site selected. */
export const sitePath = (siteId: string) =>
  `/?site=${encodeURIComponent(siteId)}`;
