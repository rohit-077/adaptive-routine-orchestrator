import { Pill } from "../ui/Pill";
import type { Domain, PlanToday } from "../../lib/types";

// Surface domains with streak ≥ 2 — scoring_system.md §7 / api_contract.md §4.
export function PressureBanner({ pressure }: { pressure: PlanToday["weekly_pressure"] }) {
  const entries = (Object.entries(pressure) as Array<[Domain, { streak: number; extra_penalty: number }]>)
    .filter(([, v]) => v && v.streak >= 2);
  if (entries.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {entries.map(([d, v]) => (
        <Pill key={d} tone="warn" className="tabular">
          {labelFor(d)} streak: {v.streak} · pressure +{v.extra_penalty.toFixed(1)}
        </Pill>
      ))}
    </div>
  );
}

function labelFor(d: Domain): string {
  return ({
    fitness: "Fitness", diet: "Diet", learning: "Learning",
    sleep: "Sleep", career: "Career", mental: "Mental",
  } as Record<Domain, string>)[d];
}
