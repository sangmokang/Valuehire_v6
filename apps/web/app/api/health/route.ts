import { NextResponse } from "next/server";

const ENGINE_URL = process.env.ENGINE_SEARCH_URL || "http://127.0.0.1:8752";

export async function GET() {
  let engine: { status: "up" | "down"; model_digest?: string };
  try {
    const response = await fetch(`${ENGINE_URL}/health`, {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    const body = await response.json();
    if (response.ok && body.status === "ok") {
      engine = { status: "up", model_digest: body.model_digest };
    } else {
      engine = { status: "down" };
    }
  } catch {
    engine = { status: "down" };
  }
  return NextResponse.json({ status: "ok", service: "valuehire-web", engine });
}
