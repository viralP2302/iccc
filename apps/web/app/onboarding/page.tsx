"use client";

import { Suspense } from "react";

import { WorkflowWorkspace } from "@/components/workflows/workflow-workspace";

export default function OnboardingPage() {
  return (
    <Suspense fallback={null}>
      <WorkflowWorkspace workflowType="onboarding" />
    </Suspense>
  );
}
