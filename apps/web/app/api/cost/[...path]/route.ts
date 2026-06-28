import { NextRequest, NextResponse } from "next/server";

function requireEnv(name: string) {
  const value = process.env[name];
  if (!value) {
    throw new Error(`${name} is required`);
  }
  return value;
}

function candidateApiBases() {
  const values = [
    process.env.INTERNAL_API_BASE_URL,
    process.env.API_BASE_URL,
    process.env.NEXT_PUBLIC_API_URL,
    "http://api:8000",
    "http://localhost:8000",
  ].filter(Boolean) as string[];

  const expanded = values.flatMap((value) => {
    if (value.includes("localhost")) return [value, value.replace("localhost", "api")];
    if (value.includes("127.0.0.1")) return [value, value.replace("127.0.0.1", "api")];
    return [value];
  });
  return Array.from(new Set(expanded)).map((value) => value.replace(/\/$/, ""));
}

async function proxyCostRequest(request: NextRequest, params: { path?: string[] }) {
  const iamSecret = requireEnv("IAM_SKILL_SECRET");
  const path = (params.path || []).map(encodeURIComponent).join("/");
  const suffix = `/api/cost/${path}${request.nextUrl.search}`;
  const body = request.method === "GET" || request.method === "HEAD" ? undefined : await request.text();
  let lastError: { status?: number; message: string } | null = null;

  for (const base of candidateApiBases()) {
    try {
      const response = await fetch(`${base}${suffix}`, {
        method: request.method,
        headers: {
          "Content-Type": request.headers.get("Content-Type") || "application/json",
          "X-IAM-Secret": iamSecret,
        },
        body,
        cache: "no-store",
      });
      const text = await response.text();
      if (!response.ok) {
        return new NextResponse(text, {
          status: response.status,
          headers: { "Content-Type": response.headers.get("Content-Type") || "application/json" },
        });
      }
      return new NextResponse(text, {
        status: response.status,
        headers: { "Content-Type": response.headers.get("Content-Type") || "application/json" },
      });
    } catch (error) {
      lastError = { message: error instanceof Error ? error.message : "Unknown proxy error" };
    }
  }

  return NextResponse.json(
    { detail: lastError?.message || "Unable to reach the cost backend." },
    { status: lastError?.status || 502 },
  );
}

export async function GET(request: NextRequest, context: { params: { path?: string[] } }) {
  return proxyCostRequest(request, context.params);
}

export async function PUT(request: NextRequest, context: { params: { path?: string[] } }) {
  return proxyCostRequest(request, context.params);
}

export async function POST(request: NextRequest, context: { params: { path?: string[] } }) {
  return proxyCostRequest(request, context.params);
}
