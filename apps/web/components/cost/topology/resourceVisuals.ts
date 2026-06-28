import {
  Box,
  Boxes,
  Camera,
  Container,
  Cpu,
  Database,
  Globe,
  HardDrive,
  KeyRound,
  Network,
  Scale,
  Server,
  Ship,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export type ResourceVisual = {
  icon: LucideIcon;
  label: string;
};

// Ordered list of substring matchers against the lowercased Azure resource
// type, e.g. "microsoft.compute/virtualmachines". First match wins.
const MATCHERS: Array<{ test: (type: string) => boolean; visual: ResourceVisual }> = [
  { test: (t) => t.includes("virtualmachinescalesets"), visual: { icon: Boxes, label: "VM Scale Set" } },
  { test: (t) => t.includes("virtualmachines"), visual: { icon: Server, label: "Virtual Machine" } },
  { test: (t) => t.includes("snapshots"), visual: { icon: Camera, label: "Snapshot" } },
  { test: (t) => t.includes("disks"), visual: { icon: HardDrive, label: "Managed Disk" } },
  { test: (t) => t.includes("publicipaddresses"), visual: { icon: Globe, label: "Public IP" } },
  { test: (t) => t.includes("loadbalancers"), visual: { icon: Scale, label: "Load Balancer" } },
  { test: (t) => t.includes("managedclusters") || t.includes("kubernetes"), visual: { icon: Ship, label: "Kubernetes" } },
  { test: (t) => t.includes("registries"), visual: { icon: Container, label: "Container Registry" } },
  { test: (t) => t.includes("vaults"), visual: { icon: KeyRound, label: "Key Vault" } },
  { test: (t) => t.includes("storageaccounts"), visual: { icon: Database, label: "Storage Account" } },
  { test: (t) => t.includes("sql") || t.includes("documentdb") || t.includes("database"), visual: { icon: Database, label: "Database" } },
  { test: (t) => t.includes("sites") || t.includes("serverfarms") || t.includes("web"), visual: { icon: Workflow, label: "App Service" } },
  { test: (t) => t.includes("networkinterfaces") || t.includes("virtualnetworks") || t.includes("network"), visual: { icon: Network, label: "Networking" } },
  { test: (t) => t.includes("microsoft.compute"), visual: { icon: Cpu, label: "Compute" } },
];

export function resourceVisual(resourceType: string | null | undefined): ResourceVisual {
  const type = (resourceType || "").toLowerCase();
  for (const matcher of MATCHERS) {
    if (matcher.test(type)) return matcher.visual;
  }
  return { icon: Box, label: friendlyType(resourceType) };
}

export function friendlyType(resourceType: string | null | undefined): string {
  if (!resourceType) return "Resource";
  return resourceType.split("/").pop()?.replace(/([A-Z])/g, " $1").trim() || resourceType;
}
