"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  type Edge,
  MiniMap,
  type Node,
  type NodeMouseHandler,
  Panel,
  ReactFlow,
  useEdgesState,
  useNodesState,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import dagre from "dagre";

import type { SubscriptionTopology, TopologyAttribution, TopologyResource } from "@/lib/api";

import InsightPanel from "./InsightPanel";
import WasteFilterBar from "./WasteFilterBar";
import RegionNode from "./nodes/RegionNode";
import ResourceGroupNode from "./nodes/ResourceGroupNode";
import ResourceNode from "./nodes/ResourceNode";
import SubscriptionNode from "./nodes/SubscriptionNode";
import UserNode from "./nodes/UserNode";
import { friendlyType } from "./resourceVisuals";

type WasteFilter = "all" | "high" | "medium" | "healthy";
type GroupBy = "resourceGroup" | "resourceType" | "environment";

const GROUP_BY_OPTIONS: { value: GroupBy; label: string }[] = [
  { value: "resourceGroup", label: "Resource group" },
  { value: "resourceType", label: "Resource type" },
  { value: "environment", label: "Environment" },
];

// Max resource nodes drawn per expanded group. Keeps layout/render fast even
// for groups with thousands of resources; the rest are summarised on the group.
const RESOURCE_CAP_PER_GROUP = 60;

const NODE_WIDTH = {
  subscription: 260,
  region: 220,
  resourceGroup: 210,
  resource: 230,
  user: 190,
};

const NODE_HEIGHT = {
  subscription: 90,
  region: 84,
  resourceGroup: 72,
  resource: 118,
  user: 74,
};

const nodeTypes = {
  subscription: SubscriptionNode,
  region: RegionNode,
  resourceGroup: ResourceGroupNode,
  resource: ResourceNode,
  user: UserNode,
};

// Friendly display names for common Azure region codes. Anything not listed
// falls back to a title-cased version of the raw code.
const AZURE_REGIONS: Record<string, string> = {
  eastus: "East US",
  eastus2: "East US 2",
  centralus: "Central US",
  northcentralus: "North Central US",
  southcentralus: "South Central US",
  westcentralus: "West Central US",
  westus: "West US",
  westus2: "West US 2",
  westus3: "West US 3",
  canadacentral: "Canada Central",
  canadaeast: "Canada East",
  brazilsouth: "Brazil South",
  northeurope: "North Europe",
  westeurope: "West Europe",
  uksouth: "UK South",
  ukwest: "UK West",
  francecentral: "France Central",
  germanywestcentral: "Germany West Central",
  switzerlandnorth: "Switzerland North",
  norwayeast: "Norway East",
  swedencentral: "Sweden Central",
  uaenorth: "UAE North",
  qatarcentral: "Qatar Central",
  southafricanorth: "South Africa North",
  centralindia: "Central India",
  southindia: "South India",
  westindia: "West India",
  eastasia: "East Asia",
  southeastasia: "Southeast Asia",
  japaneast: "Japan East",
  japanwest: "Japan West",
  koreacentral: "Korea Central",
  australiaeast: "Australia East",
  australiasoutheast: "Australia Southeast",
  global: "Global",
};

function regionLabel(location: string | null | undefined): { key: string; label: string } {
  const raw = (location || "").trim().toLowerCase().replace(/\s+/g, "");
  if (!raw) return { key: "__none__", label: "No region / global" };
  if (AZURE_REGIONS[raw]) return { key: raw, label: AZURE_REGIONS[raw] };
  const pretty = raw.charAt(0).toUpperCase() + raw.slice(1);
  return { key: raw, label: pretty };
}

// Second-level classification keys. Resource type derives from the ARM type;
// environment reads the common env/environment tag (case-insensitive).
function typeBucketOf(resource: TopologyResource): { key: string; label: string } {
  return { key: (resource.resource_type || "other").toLowerCase(), label: friendlyType(resource.resource_type) };
}

function envBucketOf(resource: TopologyResource): { key: string; label: string } {
  const tags = resource.tags || {};
  const raw = tags.env ?? tags.environment ?? tags.Env ?? tags.Environment ?? tags.ENV ?? tags.ENVIRONMENT ?? "";
  const val = String(raw || "").trim();
  if (!val) return { key: "__untagged__", label: "Untagged" };
  return { key: val.toLowerCase(), label: val };
}

function resourceMatchesFilter(resource: TopologyResource, filter: WasteFilter) {
  if (filter === "all") return true;
  if (filter === "high") return resource.waste_severity === "high";
  if (filter === "medium") return resource.waste_severity === "medium";
  return !resource.waste_signal;
}

function buildGraph(
  topology: SubscriptionTopology,
  wasteFilter: WasteFilter,
  expandedGroups: Set<string>,
  collapsedRegions: Set<string>,
  groupBy: GroupBy,
) {
  const nodes: Node[] = [];
  const edges: Edge[] = [];
  // When a waste filter is active we surface the (typically few) flagged
  // resources directly, even inside collapsed groups, so nothing actionable is
  // hidden. Otherwise resources are only drawn for groups the user expands -
  // this keeps the rendered node count tiny instead of laying out ~10k nodes.
  const filterActive = wasteFilter === "high" || wasteFilter === "medium";

  nodes.push({
    id: topology.subscription_id,
    type: "subscription",
    position: { x: 0, y: 0 },
    data: {
      label: topology.subscription_name,
      cost_mtd: topology.cost_mtd,
      cost_forecast_eom: topology.cost_forecast_eom,
      group_count: topology.resource_groups.length,
    },
  });

  // Draw one resource (plus any owner nodes) beneath a parent bucket node.
  const renderResource = (parentId: string, resource: TopologyResource) => {
    const matches = resourceMatchesFilter(resource, wasteFilter);
    const resourceNodeId = `resource:${resource.id}`;
    const edgeStroke = resource.waste_severity === "high" ? "#fb7185" : resource.waste_severity === "medium" ? "#fbbf24" : "#334155";

    nodes.push({
      id: resourceNodeId,
      type: "resource",
      position: { x: 0, y: 0 },
      data: { resource },
      style: { opacity: matches ? 1 : 0.22 },
    });
    edges.push({
      id: `${parentId}-${resourceNodeId}`,
      source: parentId,
      target: resourceNodeId,
      style: { stroke: edgeStroke, strokeWidth: resource.waste_signal ? 2.4 : 1.4 },
      animated: Boolean(resource.waste_signal && matches),
    });

    const seen = new Set<string>();
    resource.attribution.forEach((attribution, index) => {
      const ownerKey = attribution.user_upn || `${resource.id}:unknown:${index}`;
      if (seen.has(ownerKey)) return;
      seen.add(ownerKey);
      const userNodeId = `user:${resource.id}:${ownerKey}`;
      nodes.push({
        id: userNodeId,
        type: "user",
        position: { x: 0, y: 0 },
        data: { attribution },
        style: { opacity: matches ? 1 : 0.18 },
      });
      edges.push({
        id: `${resourceNodeId}-${userNodeId}`,
        source: resourceNodeId,
        target: userNodeId,
        style: { stroke: "#475569", strokeWidth: 1.1, strokeDasharray: "4 4" },
      });
    });

    if (resource.attribution.length === 0 && resource.waste_signal) {
      const userNodeId = `user:${resource.id}:unassigned`;
      nodes.push({
        id: userNodeId,
        type: "user",
        position: { x: 0, y: 0 },
        data: { attribution: null },
        style: { opacity: matches ? 0.82 : 0.15 },
      });
      edges.push({
        id: `${resourceNodeId}-${userNodeId}`,
        source: resourceNodeId,
        target: userNodeId,
        style: { stroke: "#fb7185", strokeWidth: 1.2, strokeDasharray: "4 4" },
      });
    }
  };

  // Draw a second-level grouping bucket (a resource group, a resource type, or
  // an environment) and the capped, waste-prioritised resources beneath it.
  const renderBucket = (
    regionNodeId: string,
    bucketId: string,
    label: string,
    subtitle: string | null,
    cost: number | null,
    resources: TopologyResource[],
  ) => {
    const expanded = expandedGroups.has(bucketId);
    const candidates =
      !expanded && filterActive
        ? resources.filter((resource) => resourceMatchesFilter(resource, wasteFilter))
        : !expanded
          ? []
          : resources;
    const sorted = [...candidates].sort((a, b) => {
      const aw = a.waste_signal ? 1 : 0;
      const bw = b.waste_signal ? 1 : 0;
      if (aw !== bw) return bw - aw;
      return Number(b.cost_mtd || 0) - Number(a.cost_mtd || 0);
    });
    const shown = sorted.slice(0, RESOURCE_CAP_PER_GROUP);
    const hiddenCount = sorted.length - shown.length;
    const bucketCost = Number(cost || 0);

    nodes.push({
      id: bucketId,
      type: "resourceGroup",
      position: { x: 0, y: 0 },
      data: {
        label,
        location: subtitle,
        cost_mtd: cost,
        resource_count: resources.length,
        expanded,
        hidden_count: hiddenCount,
      },
    });
    edges.push({
      id: `${regionNodeId}-${bucketId}`,
      source: regionNodeId,
      target: bucketId,
      style: { stroke: bucketCost > 0 ? "#8bd80b" : "#2b3444", strokeWidth: bucketCost > 0 ? 2.5 : 1.5 },
    });

    shown.forEach((resource) => renderResource(bucketId, resource));
  };

  // First level of classification: segregate resource groups by Azure region so
  // the map reads geographically before drilling into groups and resources.
  const regionOrder: string[] = [];
  const regionMap = new Map<
    string,
    { key: string; label: string; groups: SubscriptionTopology["resource_groups"]; cost: number; resourceCount: number }
  >();
  topology.resource_groups.forEach((group) => {
    const { key, label } = regionLabel(group.location);
    let bucket = regionMap.get(key);
    if (!bucket) {
      bucket = { key, label, groups: [], cost: 0, resourceCount: 0 };
      regionMap.set(key, bucket);
      regionOrder.push(key);
    }
    bucket.groups.push(group);
    bucket.cost += Number(group.cost_mtd || 0);
    bucket.resourceCount += group.resources.length;
  });
  // Highest-spend regions first.
  regionOrder.sort((a, b) => (regionMap.get(b)?.cost || 0) - (regionMap.get(a)?.cost || 0));

  regionOrder.forEach((regionKey) => {
    const region = regionMap.get(regionKey)!;
    const regionNodeId = `region:${regionKey}`;
    // A waste filter must never hide actionable resources behind a collapsed
    // region, so force-expand every region while a filter is active.
    const regionExpanded = filterActive || !collapsedRegions.has(regionKey);

    nodes.push({
      id: regionNodeId,
      type: "region",
      position: { x: 0, y: 0 },
      data: {
        label: region.label,
        cost_mtd: region.cost,
        group_count: region.groups.length,
        resource_count: region.resourceCount,
        collapsed: !regionExpanded,
      },
    });
    edges.push({
      id: `${topology.subscription_id}-${regionNodeId}`,
      source: topology.subscription_id,
      target: regionNodeId,
      style: { stroke: region.cost > 0 ? "#a78bfa" : "#2b3444", strokeWidth: region.cost > 0 ? 2.5 : 1.5 },
    });

    if (!regionExpanded) return;

    if (groupBy === "resourceGroup") {
      // Native Azure resource groups, one bucket each.
      region.groups.forEach((group) =>
        renderBucket(regionNodeId, group.id, group.name, group.location, group.cost_mtd, group.resources),
      );
      return;
    }

    // Re-bucket the region's resources by the selected classification.
    const allResources = region.groups.flatMap((group) => group.resources);
    const buckets = new Map<string, { key: string; label: string; resources: TopologyResource[]; cost: number }>();
    const order: string[] = [];
    allResources.forEach((resource) => {
      const { key, label } = groupBy === "resourceType" ? typeBucketOf(resource) : envBucketOf(resource);
      let bucket = buckets.get(key);
      if (!bucket) {
        bucket = { key, label, resources: [], cost: 0 };
        buckets.set(key, bucket);
        order.push(key);
      }
      bucket.resources.push(resource);
      bucket.cost += Number(resource.cost_mtd || 0);
    });
    order.sort((a, b) => (buckets.get(b)?.cost || 0) - (buckets.get(a)?.cost || 0));
    const subtitle = groupBy === "resourceType" ? "Resource type" : "Environment";
    order.forEach((bucketKey) => {
      const bucket = buckets.get(bucketKey)!;
      renderBucket(
        regionNodeId,
        `region:${regionKey}:${groupBy}:${bucketKey}`,
        bucket.label,
        subtitle,
        bucket.cost,
        bucket.resources,
      );
    });
  });

  return { nodes, edges };
}

function layoutGraph(nodes: Node[], edges: Edge[]) {
  const graph = new dagre.graphlib.Graph();
  graph.setDefaultEdgeLabel(() => ({}));
  graph.setGraph({ rankdir: "TB", ranksep: 90, nodesep: 46, marginx: 48, marginy: 48 });

  nodes.forEach((node) => {
    const type = (node.type || "resource") as keyof typeof NODE_WIDTH;
    graph.setNode(node.id, {
      width: NODE_WIDTH[type] || 220,
      height: NODE_HEIGHT[type] || 100,
    });
  });
  edges.forEach((edge) => graph.setEdge(edge.source, edge.target));
  dagre.layout(graph);

  return nodes.map((node) => {
    const type = (node.type || "resource") as keyof typeof NODE_WIDTH;
    const position = graph.node(node.id);
    return {
      ...node,
      position: {
        x: position.x - (NODE_WIDTH[type] || 220) / 2,
        y: position.y - (NODE_HEIGHT[type] || 100) / 2,
      },
    };
  });
}

export default function TopologyCanvas({ topology, syncing }: { topology: SubscriptionTopology; syncing?: boolean }) {
  const [wasteFilter, setWasteFilter] = useState<WasteFilter>("all");
  const [groupBy, setGroupBy] = useState<GroupBy>("resourceGroup");
  const [expandedGroups, setExpandedGroups] = useState<Set<string>>(() => new Set());
  const [collapsedRegions, setCollapsedRegions] = useState<Set<string>>(() => new Set());

  // Bucket ids differ per grouping, so any prior expansions are stale once the
  // pivot changes — clear them for a clean drill-down.
  const changeGroupBy = useCallback((next: GroupBy) => {
    setGroupBy(next);
    setExpandedGroups(new Set());
  }, []);
  const [selectedResource, setSelectedResource] = useState<TopologyResource | null>(null);
  const [selectedAttribution, setSelectedAttribution] = useState<TopologyAttribution | null>(null);

  const counts = useMemo(() => {
    let high = 0;
    let medium = 0;
    let healthy = 0;
    let total = 0;
    const regions = new Set<string>();
    topology.resource_groups.forEach((group) => {
      regions.add(regionLabel(group.location).key);
      group.resources.forEach((resource) => {
        total += 1;
        if (resource.waste_severity === "high") high += 1;
        else if (resource.waste_severity === "medium") medium += 1;
        else healthy += 1;
      });
    });
    return { high, medium, healthy, total, regions: regions.size };
  }, [topology]);

  const graph = useMemo(() => {
    const raw = buildGraph(topology, wasteFilter, expandedGroups, collapsedRegions, groupBy);
    return { nodes: layoutGraph(raw.nodes, raw.edges), edges: raw.edges };
  }, [topology, wasteFilter, expandedGroups, collapsedRegions, groupBy]);

  const [nodes, setNodes, onNodesChange] = useNodesState(graph.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(graph.edges);

  useEffect(() => {
    setNodes(graph.nodes);
    setEdges(graph.edges);
  }, [graph, setEdges, setNodes]);

  const handleNodeClick = useCallback<NodeMouseHandler>((_, node) => {
    if (node.type === "resource") {
      setSelectedResource((node.data as { resource: TopologyResource }).resource);
      setSelectedAttribution(null);
    } else if (node.type === "user") {
      setSelectedAttribution((node.data as { attribution: TopologyAttribution | null }).attribution);
      setSelectedResource(null);
    } else if (node.type === "resourceGroup") {
      setExpandedGroups((prev) => {
        const next = new Set(prev);
        if (next.has(node.id)) next.delete(node.id);
        else next.add(node.id);
        return next;
      });
      setSelectedResource(null);
      setSelectedAttribution(null);
    } else if (node.type === "region") {
      const regionKey = node.id.replace(/^region:/, "");
      setCollapsedRegions((prev) => {
        const next = new Set(prev);
        if (next.has(regionKey)) next.delete(regionKey);
        else next.add(regionKey);
        return next;
      });
      setSelectedResource(null);
      setSelectedAttribution(null);
    } else {
      setSelectedResource(null);
      setSelectedAttribution(null);
    }
  }, []);

  return (
    <div className="relative h-full w-full bg-[#07080c]">
      <ReactFlow
        colorMode="dark"
        edges={edges}
        fitView
        fitViewOptions={{ padding: 0.18 }}
        maxZoom={1.65}
        minZoom={0.15}
        nodes={nodes}
        nodeTypes={nodeTypes}
        onEdgesChange={onEdgesChange}
        onNodeClick={handleNodeClick}
        onNodesChange={onNodesChange}
        onPaneClick={() => {
          setSelectedResource(null);
          setSelectedAttribution(null);
        }}
        proOptions={{ hideAttribution: true }}
      >
        <Background color="#1e293b" gap={22} size={1.2} variant={BackgroundVariant.Dots} />
        <Controls className="!rounded-2xl !border !border-white/10 !bg-[#11131a]/90 !shadow-2xl [&_button]:!border-white/10 [&_button]:!bg-transparent [&_button]:!text-slate-200 [&_button:hover]:!bg-white/10" showInteractive={false} />
        <MiniMap
          className="!rounded-2xl !border !border-white/10 !bg-[#11131a]/90 !shadow-2xl"
          maskColor="rgba(7,8,12,0.72)"
          nodeColor={(node) => {
            if (node.type === "subscription") return "#8bd80b";
            if (node.type === "region") return "#a78bfa";
            if (node.type === "resourceGroup") return "#22d3ee";
            if (node.type === "user") return "#94a3b8";
            const resource = (node.data as { resource?: TopologyResource }).resource;
            if (resource?.waste_severity === "high") return "#fb7185";
            if (resource?.waste_severity === "medium") return "#fbbf24";
            return "#34d399";
          }}
          pannable
          zoomable
        />
        <Panel position="top-left">
          <div className="flex flex-col gap-2">
            <WasteFilterBar active={wasteFilter} counts={counts} onChange={setWasteFilter} />
            <div className="flex items-center gap-1 rounded-2xl border border-white/10 bg-[#11131a]/90 p-1 shadow-2xl backdrop-blur">
              <span className="px-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">Group by</span>
              {GROUP_BY_OPTIONS.map((option) => {
                const active = groupBy === option.value;
                return (
                  <button
                    className={`rounded-xl px-2.5 py-1 text-[11px] font-semibold transition ${
                      active
                        ? "bg-violet-500/20 text-violet-100 ring-1 ring-violet-300/40"
                        : "text-slate-300 hover:bg-white/[0.06]"
                    }`}
                    key={option.value}
                    onClick={() => changeGroupBy(option.value)}
                    type="button"
                  >
                    {option.label}
                  </button>
                );
              })}
            </div>
          </div>
        </Panel>
        <Panel position="top-right">
          <div className="rounded-2xl border border-white/10 bg-[#11131a]/90 px-4 py-3 text-xs text-slate-400 shadow-2xl backdrop-blur">
            <p className="font-semibold uppercase tracking-[0.18em] text-slate-500">Graph scope</p>
            <p className="mt-1 text-slate-200">
              {counts.regions} region{counts.regions === 1 ? "" : "s"} · {topology.resource_groups.length} resource groups
            </p>
            <p>{counts.total} resources mapped</p>
            <p className="mt-2 max-w-[190px] text-[#8bd80b]/90">Grouped by region. Click a region to collapse it, or a group to expand its resources.</p>
            {expandedGroups.size > 0 || collapsedRegions.size > 0 ? (
              <button
                className="mt-2 rounded-lg border border-white/10 bg-white/[0.05] px-2.5 py-1 text-[11px] font-semibold text-slate-200 transition hover:bg-white/10"
                onClick={() => {
                  setExpandedGroups(new Set());
                  setCollapsedRegions(new Set());
                }}
                type="button"
              >
                Reset view
              </button>
            ) : null}
            {syncing ? <p className="mt-2 text-[#8bd80b]">Sync running in background</p> : null}
          </div>
        </Panel>
      </ReactFlow>

      <InsightPanel
        attribution={selectedAttribution}
        onClose={() => {
          setSelectedResource(null);
          setSelectedAttribution(null);
        }}
        resource={selectedResource}
      />
    </div>
  );
}
