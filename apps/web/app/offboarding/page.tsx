"use client";

import { Suspense } from "react";

import { WorkflowWorkspace } from "@/components/workflows/workflow-workspace";

export default function OffboardingPage() {
  return (
    <Suspense fallback={null}>
      <WorkflowWorkspace workflowType="offboarding" />
    </Suspense>
  );
}
