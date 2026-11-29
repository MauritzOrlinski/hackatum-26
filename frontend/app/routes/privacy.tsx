import { Link } from "react-router";

import { LegalPage, Section } from "~/components/legal/LegalPage";
import { OPERATOR, PRIVACY_AS_OF } from "~/lib/legal";
import { ACCOUNT_PATH } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";

export function meta() {
  return [{ title: `Privacy · ${APP_NAME}` }];
}

/** What personal data the site handles and why (Art. 13 GDPR). */
export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy notice">
      <Section title="Who is responsible">
        <p>
          {OPERATOR.name}, {OPERATOR.street}, {OPERATOR.city},{" "}
          {OPERATOR.country}. E-mail: {OPERATOR.email}.
        </p>
      </Section>

      <Section title="Visiting the site">
        <p>
          When your browser loads a page, our server receives your IP address,
          the time and the address requested, and keeps them in a log for{" "}
          {OPERATOR.logDays} days to keep the site running and to spot misuse.
          Legal basis: our legitimate interest in a working and secure site
          (Art. 6 (1) (f) GDPR). The server is run for us by {OPERATOR.host}.
        </p>
        <p>
          The map's background is loaded by your browser from OpenFreeMap
          (tiles.openfreemap.org), which thereby receives your IP address. Legal
          basis: our legitimate interest in showing a map (Art. 6 (1) (f) GDPR).
          Fonts and scripts come from our own server. We use no analytics, no
          advertising and no tracking.
        </p>
      </Section>

      <Section title="An account">
        <p>
          An account is optional. If you create one we store the name you
          choose, your password as a salted hash (we cannot read it), and the
          time. We ask for no e-mail address, so we cannot reset a forgotten
          password. Pick a name that does not identify you if you prefer.
        </p>
        <p>
          With an account we also store what you do with it: the positions you
          buy (organisation, rate, amount, confidence, time) and the
          organisations you track. Your rate, amount and time appear in an
          organisation's list of quotes without your name. Legal basis:
          providing the account you asked for (Art. 6 (1) (b) GDPR).
        </p>
        <p>
          We keep this until you delete your account. You can do that yourself
          on your{" "}
          <Link to={ACCOUNT_PATH} className="text-accent hover:underline">
            account page
          </Link>
          ; it erases the account, its positions and trackers at once.
        </p>
      </Section>

      <Section title="Cookies">
        <p>
          We set one cookie, and only when you sign in: "ngeo_session", which
          keeps you signed in for up to 30 days and is removed when you sign
          out. It is necessary for the account to work, so it needs no consent
          (§ 25 (2) no. 2 TDDDG).
        </p>
      </Section>

      <Section title="Who receives data">
        <p>
          The hosting provider named above, which processes the data on our
          behalf, and OpenFreeMap for the map tiles. We do not sell or pass on
          data to anyone else.
        </p>
      </Section>

      <Section title="Your rights">
        <p>
          You can ask us what we store about you, have it corrected or erased,
          have its use restricted, receive it in a portable form, and object to
          processing that rests on our legitimate interest (Art. 15 to 21 GDPR).
          Write to the e-mail address above. You can also complain to a data
          protection authority, for example the one where you live.
        </p>
      </Section>

      <p className="text-xs text-subtle">As of {PRIVACY_AS_OF}.</p>
    </LegalPage>
  );
}
