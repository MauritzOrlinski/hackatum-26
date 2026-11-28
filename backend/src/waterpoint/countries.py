"""The countries the tool covers: all 54 African states.

ISO3 is the key everywhere in the database; IATI wants ISO2; the sector
sources spell country names their own way, hence the aliases.
"""

# ISO3 -> (ISO2, name)
AFRICA: dict[str, tuple[str, str]] = {
    "DZA": ("DZ", "Algeria"), "AGO": ("AO", "Angola"), "BEN": ("BJ", "Benin"), "BWA": ("BW", "Botswana"),
    "BFA": ("BF", "Burkina Faso"), "BDI": ("BI", "Burundi"), "CPV": ("CV", "Cabo Verde"),
    "CMR": ("CM", "Cameroon"), "CAF": ("CF", "Central African Republic"), "TCD": ("TD", "Chad"),
    "COM": ("KM", "Comoros"), "COG": ("CG", "Congo"), "COD": ("CD", "Democratic Republic of the Congo"),
    "CIV": ("CI", "Côte d'Ivoire"), "DJI": ("DJ", "Djibouti"), "EGY": ("EG", "Egypt"),
    "GNQ": ("GQ", "Equatorial Guinea"), "ERI": ("ER", "Eritrea"), "SWZ": ("SZ", "Eswatini"),
    "ETH": ("ET", "Ethiopia"), "GAB": ("GA", "Gabon"), "GMB": ("GM", "Gambia"), "GHA": ("GH", "Ghana"),
    "GIN": ("GN", "Guinea"), "GNB": ("GW", "Guinea-Bissau"), "KEN": ("KE", "Kenya"), "LSO": ("LS", "Lesotho"),
    "LBR": ("LR", "Liberia"), "LBY": ("LY", "Libya"), "MDG": ("MG", "Madagascar"), "MWI": ("MW", "Malawi"),
    "MLI": ("ML", "Mali"), "MRT": ("MR", "Mauritania"), "MUS": ("MU", "Mauritius"), "MAR": ("MA", "Morocco"),
    "MOZ": ("MZ", "Mozambique"), "NAM": ("NA", "Namibia"), "NER": ("NE", "Niger"), "NGA": ("NG", "Nigeria"),
    "RWA": ("RW", "Rwanda"), "STP": ("ST", "Sao Tome and Principe"), "SEN": ("SN", "Senegal"),
    "SYC": ("SC", "Seychelles"), "SLE": ("SL", "Sierra Leone"), "SOM": ("SO", "Somalia"),
    "ZAF": ("ZA", "South Africa"), "SSD": ("SS", "South Sudan"), "SDN": ("SD", "Sudan"),
    "TZA": ("TZ", "Tanzania"), "TGO": ("TG", "Togo"), "TUN": ("TN", "Tunisia"), "UGA": ("UG", "Uganda"),
    "ZMB": ("ZM", "Zambia"), "ZWE": ("ZW", "Zimbabwe"),
}  # fmt: skip

# Other spellings found in the sources, lower case.
ALIASES: dict[str, set[str]] = {
    "TZA": {"united republic of tanzania", "tanzania, united republic of"},
    "COD": {"congo, democratic republic of the", "congo, the democratic republic of the", "dr congo",
            "democratic republic of congo", "congo (kinshasa)", "congo - kinshasa", "drc"},
    "COG": {"republic of the congo", "republic of congo", "congo, republic of the", "congo (brazzaville)",
            "congo - brazzaville"},
    "CIV": {"cote d'ivoire", "ivory coast", "côte d’ivoire"},
    "SWZ": {"swaziland", "kingdom of eswatini"},
    "CPV": {"cape verde"},
    "GMB": {"the gambia", "gambia, the"},
    "STP": {"são tomé and príncipe", "sao tome & principe"},
}  # fmt: skip

ISO2 = {iso3: iso2 for iso3, (iso2, _) in AFRICA.items()}
NAME = {iso3: name for iso3, (_, name) in AFRICA.items()}


def names_of(iso3: str) -> set[str]:
    """Every known spelling of a country, lower case."""
    return {NAME[iso3].lower(), *ALIASES.get(iso3, set())}


_BY_NAME = {name: iso3 for iso3 in AFRICA for name in names_of(iso3)}


def iso3_of(name: str | None) -> str | None:
    """ISO3 for a country name as a source spells it, or None if it is not an African country we know."""
    return _BY_NAME.get((name or "").strip().lower())
