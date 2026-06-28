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
    if (value.includes("localhost")) {
      return [value, value.replace("localhost", "api")];
    }
    if (value.includes("127.0.0.1")) {
      return [value, value.replace("127.0.0.1", "api")];
    }
    return [value];
  });

  return Array.from(new Set(expanded)).map((value) => value.replace(/\/$/, ""));
}

export async function POST(request: NextRequest) {
  const iamSecret = requireEnv("IAM_SKILL_SECRET");
  const body = await request.json();
  let lastError: { status?: number; message: string } | null = null;

  for (const base of candidateApiBases()) {
    try {
      const response = await fetch(`${base}/api/agent/message`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-IAM-Secret": iamSecret,
        },
        body: JSON.stringify(body),
        cache: "no-store",
      });

      if (!response.ok) {
        lastError = { status: response.status, message: await response.text() };
        continue;
      }

      return NextResponse.json(await response.json());
    } catch (error) {
      lastError = {
        message: error instanceof Error ? error.message : "Unknown proxy error",
      };
    }
  }

  return NextResponse.json(
    { detail: lastError?.message || "Unable to reach the IAM assistant backend." },
    { status: lastError?.status || 502 },
  );
}
