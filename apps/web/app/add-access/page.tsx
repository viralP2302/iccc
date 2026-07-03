"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";

import { AddAccessForm } from "@/components/access/add-access-form";
import { RemoveAccessForm } from "@/components/access/remove-access-form";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

function AccessContent() {
  const searchParams = useSearchParams();
  const initialTab = searchParams.get("tab") === "remove" ? "remove" : "add";

  return (
    <Tabs defaultValue={initialTab} className="space-y-6">
      <TabsList>
        <TabsTrigger value="add">Add Access</TabsTrigger>
        <TabsTrigger value="remove">Remove Access</TabsTrigger>
      </TabsList>

      <TabsContent value="add">
        <AddAccessForm />
      </TabsContent>

      <TabsContent value="remove">
        <RemoveAccessForm />
      </TabsContent>
    </Tabs>
  );
}

export default function AccessPage() {
  return (
    <Suspense fallback={<section className="p-6 text-sm text-slate-500">Loading access form...</section>}>
      <AccessContent />
    </Suspense>
  );
}
