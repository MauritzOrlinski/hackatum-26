import { LegalPage, Section } from "~/components/legal/LegalPage";
import { OPERATOR } from "~/lib/legal";
import { APP_NAME } from "~/lib/theme";

export function meta() {
  return [{ title: `Impressum · ${APP_NAME}` }];
}

/** Who runs the site (§ 5 DDG, the German duty to name the provider). */
export default function ImprintPage() {
  return (
    <LegalPage title="Impressum">
      <Section title="Provider (§ 5 DDG)">
        <p>
          {OPERATOR.name}
          <br />
          {OPERATOR.street}
          <br />
          {OPERATOR.city}
          <br />
          {OPERATOR.country}
        </p>
      </Section>
      <Section title="Contact">
        <p>E-mail: {OPERATOR.email}</p>
      </Section>
      <Section title="Responsible for the content (§ 18 (2) MStV)">
        <p>{OPERATOR.name}, address as above.</p>
      </Section>
      <Section title="What this site is">
        <p>
          {APP_NAME} is a student project built at a hackathon. It is not a
          financial service. Rates, ratings and scores are estimates from open
          data under stated assumptions and are not investment advice. No money
          is taken, lent or invested through this site: amounts entered are
          statements of interest only.
        </p>
      </Section>
      <Section title="Data and map">
        <p>
          Figures come from open sources named in the project's documentation,
          among them the IATI registry, the Water Point Data Exchange and
          satellite data. The map is drawn with MapLibre from OpenFreeMap tiles,
          © OpenMapTiles, data from OpenStreetMap contributors.
        </p>
      </Section>
    </LegalPage>
  );
}
