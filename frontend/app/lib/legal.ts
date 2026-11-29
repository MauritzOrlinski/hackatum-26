// Who runs this site. Shown in the Impressum and the privacy notice.
//
// FILL THESE IN BEFORE THE SITE IS PUBLIC. German law (§ 5 DDG) asks for the full name and
// a postal address at which the operator can be served (no P.O. box), and a way to reach
// them quickly, which includes an e-mail address. Values in square brackets are placeholders.
export const OPERATOR = {
  name: "[First and last name of the operator]",
  street: "[Street and number]",
  city: "[Postcode and city]",
  country: "Germany",
  email: "[E-mail address]",
  /** The company that runs the server, with its seat. */
  host: "[Hosting provider, city, country]",
  /** How long the web server keeps its access log. */
  logDays: "[number]",
};

/** True while a placeholder is still in OPERATOR. */
export const OPERATOR_INCOMPLETE = Object.values(OPERATOR).some((value) =>
  value.startsWith("["),
);

/** When the privacy notice was last changed. */
export const PRIVACY_AS_OF = "29 November 2026";
