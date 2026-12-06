"use client";

import { useEffect, useState } from "react";
import { getLeadCard, updateCrmProfile } from "@/lib/api";
import { useTeam } from "@/lib/use-team";

/** "Mas'ul" select: which lawyer/admin is responsible for this lead. Saves on change. */
export default function LeadAssignee({ userId }: { userId: number }) {
  const team = useTeam();
  const [assignee, setAssignee] = useState<string>("");
  const [state, setState] = useState<"loading" | "idle" | "saving" | "saved" | "error">("loading");

  useEffect(() => {
    getLeadCard(userId)
      .then((card) => {
        setAssignee(card.profile.assigned_to_id ? String(card.profile.assigned_to_id) : "");
        setState("idle");
      })
      .catch(() => setState("idle"));
  }, [userId]);

  async function change(value: string) {
    const previous = assignee;
    setAssignee(value);
    setState("saving");
    try {
      await updateCrmProfile(userId, { assigned_to_id: value ? Number(value) : null });
      setState("saved");
    } catch (error) {
      console.error("Failed to assign lead:", error);
      setAssignee(previous);
      setState("error");
    }
  }

  return (
    <div>
      <span className="mb-1 flex items-center justify-between text-slate-400">
        Mas’ul yurist
        {state === "saving" && <span className="text-[10px]">Saqlanmoqda...</span>}
        {state === "saved" && <span className="text-[10px] text-emerald-600">Saqlandi</span>}
        {state === "error" && <span className="text-[10px] text-red-500">Xatolik</span>}
      </span>
      <select
        value={assignee}
        onChange={(event) => change(event.target.value)}
        disabled={state === "loading" || state === "saving"}
        className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 font-medium text-slate-800"
      >
        <option value="">— Biriktirilmagan —</option>
        {team.map((member) => (
          <option key={member.id} value={member.id}>
            {member.name} ({member.role === "admin" ? "Admin" : "Yurist"})
          </option>
        ))}
      </select>
    </div>
  );
}
