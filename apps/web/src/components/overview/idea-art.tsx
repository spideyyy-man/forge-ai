import React from "react";

const line = { fill: "none", stroke: "currentColor", strokeWidth: 2.5, strokeLinecap: "round", strokeLinejoin: "round" } as const;
const fill = "var(--color-ember)";

/** Small line drawings of what each starter makes. Decorative: the button names it. */
export const IDEA_ART: Record<string, React.ReactNode> = {
  "Landing page": (
    <g {...line}><rect x="6" y="6" width="68" height="44" rx="3" /><path d="M6 15h68M14 24h24M14 31h18" /><rect x="14" y="38" width="16" height="6" rx="1.5" fill={fill} /><path d="m46 44 9-13 6 8 4-5 5 10z" /></g>
  ),
  "Quiz game": (
    <g {...line}><rect x="14" y="5" width="52" height="46" rx="3" /><path d="M33 17c0-8 14-8 14 0 0 5-7 5-7 10M40 32v.1" /><rect x="20" y="38" width="18" height="7" rx="1.5" fill={fill} /><rect x="42" y="38" width="18" height="7" rx="1.5" /></g>
  ),
  "To-do app": (
    <g {...line}><rect x="16" y="5" width="48" height="46" rx="3" /><rect x="23" y="13" width="8" height="8" rx="1" fill={fill} /><path d="m25 17 2 2 4-5M37 17h19M23 27h8v8h-8zM37 31h14M23 41h8v5M37 43h17" /></g>
  ),
  "Drawing pad": (
    <g {...line}><rect x="8" y="6" width="56" height="44" rx="3" /><path d="M16 38c6-18 12 6 18-6s10-8 13-2" /><path d="m52 34 14-20 6 4-14 20-7 3z" fill={fill} /></g>
  ),
  "Budget tracker": (
    <g {...line}><rect x="10" y="6" width="60" height="44" rx="3" /><rect x="20" y="30" width="9" height="12" /><rect x="35" y="16" width="9" height="26" fill={fill} /><rect x="50" y="24" width="9" height="18" /></g>
  ),
  "Focus timer": (
    <g {...line}><circle cx="40" cy="31" r="20" /><path d="M40 31V11a20 20 0 0 1 17 30z" fill={fill} /><path d="M35 5h10M40 5v6" /></g>
  ),
};
