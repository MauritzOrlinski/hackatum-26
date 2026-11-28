// Display names for the codes the API returns.

export const SECTOR_LABEL: Record<string, string> = {
  water: "Water",
  forest: "Forest and conservation",
  energy: "Energy",
  other: "Other sectors",
};
/** The fixed order in which sectors are listed everywhere. */
export const SECTOR_ORDER = ["water", "forest", "energy", "other"];

/** ISO3 -> name, sorted by name. Mirrors backend/src/waterpoint/countries.py. */
export const COUNTRY_LABEL: Record<string, string> = {
  DZA: "Algeria",
  AGO: "Angola",
  BEN: "Benin",
  BWA: "Botswana",
  BFA: "Burkina Faso",
  BDI: "Burundi",
  CPV: "Cabo Verde",
  CMR: "Cameroon",
  CAF: "Central African Republic",
  TCD: "Chad",
  COM: "Comoros",
  COG: "Congo",
  CIV: "Côte d'Ivoire",
  COD: "Democratic Republic of the Congo",
  DJI: "Djibouti",
  EGY: "Egypt",
  GNQ: "Equatorial Guinea",
  ERI: "Eritrea",
  SWZ: "Eswatini",
  ETH: "Ethiopia",
  GAB: "Gabon",
  GMB: "Gambia",
  GHA: "Ghana",
  GIN: "Guinea",
  GNB: "Guinea-Bissau",
  KEN: "Kenya",
  LSO: "Lesotho",
  LBR: "Liberia",
  LBY: "Libya",
  MDG: "Madagascar",
  MWI: "Malawi",
  MLI: "Mali",
  MRT: "Mauritania",
  MUS: "Mauritius",
  MAR: "Morocco",
  MOZ: "Mozambique",
  NAM: "Namibia",
  NER: "Niger",
  NGA: "Nigeria",
  RWA: "Rwanda",
  STP: "Sao Tome and Principe",
  SEN: "Senegal",
  SYC: "Seychelles",
  SLE: "Sierra Leone",
  SOM: "Somalia",
  ZAF: "South Africa",
  SSD: "South Sudan",
  SDN: "Sudan",
  TZA: "Tanzania",
  TGO: "Togo",
  TUN: "Tunisia",
  UGA: "Uganda",
  ZMB: "Zambia",
  ZWE: "Zimbabwe",
};

export const ORG_TYPE_LABEL: Record<string, string> = {
  ngo: "NGO",
  government: "Government",
  multilateral: "Multilateral",
  private: "Private",
  academic: "Academic",
  foundation: "Foundation",
  other: "Other",
};

export const sectorLabel = (id: string) => SECTOR_LABEL[id] ?? id;
export const countryLabel = (iso3: string) => COUNTRY_LABEL[iso3] ?? iso3;
export const orgTypeLabel = (id: string) => ORG_TYPE_LABEL[id] ?? id;

/** `ids` in the fixed display order of the sectors, each once. */
export const inSectorOrder = (ids: string[]) =>
  SECTOR_ORDER.filter((s) => ids.includes(s));
