import { Link } from "react-router";

import { IMPRINT_PATH, PRIVACY_PATH } from "~/lib/paths";

/** The two links German law wants within reach on every page. */
export function LegalLinks({ className = "" }: { className?: string }) {
  return (
    <nav aria-label="Legal" className={`flex gap-3 text-xs ${className}`}>
      <Link to={IMPRINT_PATH} className="hover:underline">
        Impressum
      </Link>
      <Link to={PRIVACY_PATH} className="hover:underline">
        Privacy
      </Link>
    </nav>
  );
}
