import { Page } from "~/components/layout/AppHeader";
import { Notice } from "~/components/ui/Notice";
import { OPERATOR_INCOMPLETE } from "~/lib/legal";

/** Frame of the Impressum and the privacy notice: a narrow column of plain text. */
export function LegalPage({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <Page>
      <article className="max-w-2xl">
        <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
        {OPERATOR_INCOMPLETE && (
          <div className="mt-4">
            <Notice>
              Not complete: the operator's details are still placeholders.
            </Notice>
          </div>
        )}
        <div className="mt-6 space-y-6 text-sm leading-relaxed">{children}</div>
      </article>
    </Page>
  );
}

/** One headed part of a legal text. */
export function Section({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section>
      <h2 className="text-base font-semibold tracking-tight">{title}</h2>
      <div className="mt-2 space-y-2 text-muted">{children}</div>
    </section>
  );
}
