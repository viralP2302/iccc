"use client";

import Link from "next/link";
import { Activity, BarChart3, DatabaseZap, ShieldCheck } from "lucide-react";

import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export default function AccessIntelligencePage() {
  return (
    <section className="space-y-6">
      <Card className="border-slate-200 bg-white">
        <CardHeader>
          <CardTitle>Access Intelligence</CardTitle>
        </CardHeader>
        <CardContent className="max-w-3xl space-y-4">
          <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-6">
            <h2 className="text-lg font-semibold text-slate-950">Access Intelligence will populate after entitlement snapshots are persisted.</h2>
            <p className="mt-2 text-sm leading-6 text-slate-600">
              Production risk and unused-access tables are intentionally hidden until they are backed by stored Graph entitlement snapshots,
              usage evidence, and approved cost mappings. Use the live tools below for verified data today.
            </p>
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <ActionCard
              icon={Activity}
              title="Graph Diagnostics"
              description="Check which Microsoft Graph endpoints and permissions are working."
              href={`${API_BASE}/api/graph/diagnostics`}
              external
            />
            <ActionCard
              icon={DatabaseZap}
              title="Graph Sync Preview"
              description="Run the backend sync preview before enabling persisted intelligence."
              href={`${API_BASE}/api/admin/graph-sync/status`}
              external
            />
            <ActionCard
              icon={BarChart3}
              title="Cost Optimization"
              description="Review user-level app and license cost evidence from live Graph data."
              href="/cost-optimization"
            />
            <ActionCard
              icon={ShieldCheck}
              title="Application Review"
              description="Certify who can reach each enterprise app, and review their access."
              href="/app-review"
            />
          </div>
        </CardContent>
      </Card>
    </section>
  );
}

function ActionCard({
  icon: Icon,
  title,
  description,
  href,
  external = false,
}: {
  icon: typeof Activity;
  title: string;
  description: string;
  href: string;
  external?: boolean;
}) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#effad8] text-[#5f9200]">
          <Icon className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <h3 className="font-semibold text-slate-950">{title}</h3>
          <p className="mt-1 text-sm leading-5 text-slate-500">{description}</p>
          <Link
            className={buttonVariants({ className: "mt-4", size: "sm", variant: "outline" })}
            href={href}
            rel={external ? "noreferrer" : undefined}
            target={external ? "_blank" : undefined}
          >
            Open
          </Link>
        </div>
      </div>
    </div>
  );
}
