import { Link, useSearchParams } from "react-router";

import { Page } from "~/components/layout/AppHeader";
import { DistrictsCard } from "~/components/organisation/DistrictsCard";
import { EstimateList } from "~/components/organisation/EstimateList";
import { ProjectsCard } from "~/components/organisation/ProjectsCard";
import { Badge } from "~/components/ui/Badge";
import { ArrowLeftIcon } from "~/components/ui/icons";
import { Notice, Skeleton } from "~/components/ui/Notice";
import { Stat } from "~/components/ui/Stat";
import { fetchOrganisation, type OrganisationProfile } from "~/lib/api";
import { formatNumber, formatUsd } from "~/lib/format";
import { countryLabel, orgTypeLabel } from "~/lib/labels";
import { ORGANISATIONS_PATH, organisationPath } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";
import { useAsync } from "~/lib/useAsync";

export function meta() {
  return [{ title: `Organisation · ${APP_NAME}` }];
}

const MAX_COUNTRIES = 6;

/** One organisation: what it does, and what the data says about it. */
export default function OrganisationPage() {
  const [params] = useSearchParams();
  const id = params.get("id") ?? "";
  const state = useAsync(() => fetchOrganisation(id), [id]);

  return (
    <Page>
      <Link
        to={ORGANISATIONS_PATH}
        className="inline-flex items-center gap-1 text-sm font-medium text-muted hover:text-ink"
      >
        <ArrowLeftIcon /> Organisations
      </Link>
      <div className="mt-4">
        {state.status === "loading" && <Skeleton lines={8} />}
        {state.status === "error" && (
          <Notice>This organisation could not be loaded.</Notice>
        )}
        {state.status === "ready" && <Profile profile={state.data} />}
      </div>
    </Page>
  );
}

function Profile({ profile }: { profile: OrganisationProfile }) {
  const {
    organisation: org,
    summary,
    estimates,
    projects,
    districts,
  } = profile;
  const hasEstimate = estimates.some((e) => e.level !== "output");
  const years = summary.first_year
    ? `${summary.first_year}–${Math.min(summary.last_year!, new Date().getFullYear())}`
    : null;

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">{org.name}</h1>
        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <Badge tone={org.org_type ? "accent" : "outline"}>
            {org.org_type ? orgTypeLabel(org.org_type) : "Type not reported"}
          </Badge>
          {summary.countries.slice(0, MAX_COUNTRIES).map((c) => (
            <Badge key={c}>{countryLabel(c)}</Badge>
          ))}
          {summary.countries.length > MAX_COUNTRIES && (
            <Badge>+{summary.countries.length - MAX_COUNTRIES} countries</Badge>
          )}
          {years && <Badge tone="outline">{years}</Badge>}
        </div>
        {org.same_name.length > 0 && (
          <p className="mt-3 text-xs text-muted">
            Also listed separately as{" "}
            {org.same_name.map((other, i) => (
              <span key={other.id}>
                {i > 0 && ", "}
                <Link
                  to={organisationPath(other.id)}
                  className="text-accent hover:underline"
                >
                  {other.name} ({other.id})
                </Link>
              </span>
            ))}
            . Their records are not merged into this page.
          </p>
        )}
      </header>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Activities and projects"
          value={formatNumber(summary.activities)}
        />
        <Stat label="Water points" value={formatNumber(summary.water_points)} />
        <Stat
          label="Districts with a located activity"
          value={formatNumber(summary.districts)}
        />
        <Stat
          label="Budget of its activities"
          value={summary.budget_usd ? formatUsd(summary.budget_usd) : "–"}
          note={
            summary.budget_usd
              ? `${summary.activities_with_budget} of ${summary.activities} report one; shared with partners`
              : "none reported"
          }
        />
      </div>

      <section>
        <h2 className="text-xl font-semibold tracking-tight">
          What the data says
        </h2>
        <p className="mb-4 mt-2 max-w-3xl text-sm text-muted">
          Counts come from registries. Estimates compare an organisation's water
          points with other points nearby, or satellite measurements before and
          after a start date with a comparison area. They are observational:
          "evidence found" means the numbers differ in the right direction
          beyond chance, not that the organisation is proven to have caused it.
        </p>
        {!hasEstimate && (
          <div className="mb-4">
            <Notice>
              No estimate is possible for this organisation yet. That needs
              water points with a known status and age in a district where
              others have them too, a site with a known start date and a
              comparison ring, or located activities in forest or energy.
            </Notice>
          </div>
        )}
        <EstimateList estimates={estimates} />
      </section>

      <ProjectsCard
        projects={projects}
        total={summary.activities}
        waterPoints={summary.water_points}
      />
      {districts.length > 0 && <DistrictsCard districts={districts} />}
    </div>
  );
}
