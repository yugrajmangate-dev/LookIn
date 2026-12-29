import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

const config = [
  { ignores: [".next/**", "next-env.d.ts"] },
  ...nextVitals,
  ...nextTypescript,
  // Pages here load their data when they open, which this rule does not allow.
  { rules: { "react-hooks/set-state-in-effect": "off" } },
];

export default config;
