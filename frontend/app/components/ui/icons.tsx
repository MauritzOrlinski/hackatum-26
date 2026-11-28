// Small line icons, drawn in the current text colour.

import type { ReactNode } from "react";

function Icon({ children, size = 16 }: { children: ReactNode; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className="shrink-0"
    >
      {children}
    </svg>
  );
}

export const CloseIcon = () => (
  <Icon>
    <path d="M4 4l8 8M12 4l-8 8" />
  </Icon>
);
export const SearchIcon = () => (
  <Icon>
    <circle cx="7" cy="7" r="4.2" />
    <path d="M10.2 10.2L13.5 13.5" />
  </Icon>
);
export const ArrowLeftIcon = () => (
  <Icon>
    <path d="M9.5 3.5L5 8l4.5 4.5" />
  </Icon>
);
export const ArrowRightIcon = () => (
  <Icon>
    <path d="M6.5 3.5L11 8l-4.5 4.5" />
  </Icon>
);
export const ChevronDownIcon = () => (
  <Icon>
    <path d="M3.5 6L8 10.5 12.5 6" />
  </Icon>
);
export const CheckIcon = () => (
  <Icon size={12}>
    <path d="M3 8.5l3.2 3L13 4.5" />
  </Icon>
);
export const TildeIcon = () => (
  <Icon size={12}>
    <path d="M2.5 9c1.5-3 3.5-3 5.5-1s4 2 5.5-1" />
  </Icon>
);
export const MinusIcon = () => (
  <Icon size={12}>
    <path d="M3.5 8h9" />
  </Icon>
);
export const MapPinIcon = () => (
  <Icon size={14}>
    <path d="M8 14s4.5-4 4.5-7.5a4.5 4.5 0 10-9 0C3.500 10 8 14 8 14z" />
    <circle cx="8" cy="6.5" r="1.5" />
  </Icon>
);
export const FilterIcon = () => (
  <Icon>
    <path d="M2.5 4.5h11M4.5 8h7M6.5 11.5h3" />
  </Icon>
);
