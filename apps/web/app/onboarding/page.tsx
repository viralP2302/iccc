"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";

import { WorkflowWorkspace } from "@/components/workflows/workflow-workspace";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

function LifecycleContent() {
  const searchParams = useSearchParams();
  const initialTab = searchParams.get("tab") === "offboarding" ? "offboarding" : "onboarding";

  return (
    <Tabs defaultValue={initialTab} className="space-y-6">
      <TabsList>
        <TabsTrigger value="onboarding">Onboarding</TabsTrigger>
        <TabsTrigger value="offboarding">Offboarding</TabsTrigger>
      </TabsList>

      <TabsContent value="onboarding">
        <WorkflowWorkspace workflowType="onboarding" />
      </TabsContent>

      <TabsContent value="offboarding">
        <WorkflowWorkspace workflowType="offboarding" />
      </TabsContent>
    </Tabs>
  );
}

export default function OnboardingPage() {
  return (
    <Suspense fallback={null}>
      <LifecycleContent />
    </Suspense>
  );
}
