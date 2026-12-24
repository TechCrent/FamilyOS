"use client";

import { SharedList } from "../SharedList";

/**
 * Circle → Permissions: what wider-family people may do, kept apart from family permissions: access to
 * family businesses (from each workspace, or "Add to a business" in the directory) and to funds (from the
 * fund, or "Give fund access"). Funds allow summary, linked member or view only.
 */
export default function CirclePermissionsPage() {
  return (
    <SharedList
      kinds={["business", "fund"]}
      title="Permissions"
      intro="What wider-family people may do in the family's records: businesses they work in, and funds they can see or ask. Fund access is summary, linked member or view only."
    />
  );
}
