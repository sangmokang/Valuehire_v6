import { NextRequest, NextResponse } from "next/server";

import { isSearchResponse, parseSearchRequest } from "../../../lib/search-contract";

const ENGINE_URL = process.env.ENGINE_SEARCH_URL || "http://127.0.0.1:8752";

export async function POST(request: NextRequest) {
  let payload: unknown;
  try {
    payload = await request.json();
  } catch {
    return NextResponse.json({ detail: "INVALID_BODY" }, { status: 422 });
  }
  const parsed = parseSearchRequest(payload);
  if (!parsed.ok) {
    return NextResponse.json({ detail: parsed.code }, { status: 422 });
  }
  let upstream: Response;
  try {
    upstream = await fetch(`${ENGINE_URL}/api/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(parsed.value),
      cache: "no-store",
      signal: AbortSignal.timeout(70000),
    });
  } catch {
    return NextResponse.json({ detail: "ENGINE_UNREACHABLE" }, { status: 502 });
  }
  const text = await upstream.text();
  if (upstream.status !== 200) {
    return new NextResponse(text, {
      status: upstream.status,
      headers: { "Content-Type": "application/json" },
    });
  }
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    return NextResponse.json({ detail: "ENGINE_INVALID_RESPONSE" }, { status: 502 });
  }
  if (!isSearchResponse(body)) {
    return NextResponse.json({ detail: "ENGINE_INVALID_RESPONSE" }, { status: 502 });
  }
  return NextResponse.json(body);
}
