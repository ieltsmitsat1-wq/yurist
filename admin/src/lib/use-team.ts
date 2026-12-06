"use client";

import { useEffect, useState } from "react";
import { getSystemAccessList, type SystemAccessItem } from "@/lib/api";

/** Active lawyers and admins that leads/tasks can be assigned to. */
export function useTeam(): SystemAccessItem[] {
  const [team, setTeam] = useState<SystemAccessItem[]>([]);
  useEffect(() => {
    getSystemAccessList()
      .then((items) => setTeam(items.filter((i) => i.is_active && i.role !== "group")))
      .catch(() => setTeam([]));
  }, []);
  return team;
}
