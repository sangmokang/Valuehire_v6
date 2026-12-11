import { describe, expect, it } from "vitest";

import {
  MAX_QUERY_CHARS,
  PAGE_SIZES,
  POOL_LIMIT,
  isSearchResponse,
  parseSearchRequest,
} from "../lib/search-contract";

describe("parseSearchRequest", () => {
  it("defaults to page size 50 and offset 0", () => {
    const parsed = parseSearchRequest({ query: "Kubernetes" });
    expect(parsed).toEqual({ ok: true, value: { query: "Kubernetes", page_size: 50, offset: 0 } });
  });

  it("accepts every allowed page size", () => {
    for (const size of PAGE_SIZES) {
      const parsed = parseSearchRequest({ query: "q", page_size: size });
      expect(parsed.ok).toBe(true);
      if (parsed.ok) expect(parsed.value.page_size).toBe(size);
    }
  });

  it("preserves the query literally, including wildcards and whitespace", () => {
    const query = "%_'\"Kubernetes\nBackend  ";
    const parsed = parseSearchRequest({ query });
    expect(parsed.ok).toBe(true);
    if (parsed.ok) expect(parsed.value.query).toBe(query);
  });

  it("accepts the offset pool boundary", () => {
    const parsed = parseSearchRequest({ query: "q", offset: POOL_LIMIT - 50 });
    expect(parsed.ok).toBe(true);
  });

  const invalid: Array<[unknown, string]> = [
    [null, "INVALID_BODY"],
    [[], "INVALID_BODY"],
    ["query", "INVALID_BODY"],
    [{}, "INVALID_QUERY"],
    [{ query: "" }, "INVALID_QUERY"],
    [{ query: "x".repeat(MAX_QUERY_CHARS + 1) }, "INVALID_QUERY"],
    [{ query: 5 }, "INVALID_QUERY"],
    [{ query: "q", page_size: 30 }, "INVALID_PAGE_SIZE"],
    [{ query: "q", page_size: "50" }, "INVALID_PAGE_SIZE"],
    [{ query: "q", page_size: true }, "INVALID_PAGE_SIZE"],
    [{ query: "q", offset: -1 }, "INVALID_OFFSET"],
    [{ query: "q", offset: 0.5 }, "INVALID_OFFSET"],
    [{ query: "q", offset: true }, "INVALID_OFFSET"],
    [{ query: "q", offset: 151 }, "OFFSET_BEYOND_POOL"],
    [{ query: "q", page_size: 100, offset: 101 }, "OFFSET_BEYOND_POOL"],
  ];

  it.each(invalid)("rejects %j with %s", (payload, code) => {
    expect(parseSearchRequest(payload)).toEqual({ ok: false, code });
  });
});

describe("isSearchResponse", () => {
  const valid = {
    status: "ok",
    query: "Kubernetes",
    page: { size: 50, offset: 0, pool_limit: POOL_LIMIT },
    total_matched: 1,
    items: [
      {
        candidate_id: "f6d2a2b5-b3cd-478f-b1e0-b515d2ef90be",
        profile_version_id: "495d5312-1c29-4d7d-9ef7-42dfcb0430f0",
        score: 0.0295,
        vector_rank: 16,
        keyword_rank: 1,
      },
    ],
    engine: {
      model_digest: "a".repeat(64),
      preprocess_version: "synthetic-text-v1",
      retrieval: "exact-hybrid-v1",
    },
    retrieved_at: "2026-12-12T00:00:00+00:00",
  };

  it("accepts a well-formed engine response", () => {
    expect(isSearchResponse(valid)).toBe(true);
  });

  it("accepts null ranks and empty items", () => {
    expect(
      isSearchResponse({
        ...valid,
        total_matched: 0,
        items: [],
      })
    ).toBe(true);
    expect(
      isSearchResponse({
        ...valid,
        items: [{ ...valid.items[0], vector_rank: null, keyword_rank: null }],
      })
    ).toBe(true);
  });

  const invalid: Array<unknown> = [
    null,
    {},
    { ...valid, status: "error" },
    { ...valid, items: "none" },
    { ...valid, total_matched: -1 },
    { ...valid, page: { size: 30, offset: 0, pool_limit: POOL_LIMIT } },
    { ...valid, items: [{ ...valid.items[0], score: Number.NaN }] },
    { ...valid, items: [{ ...valid.items[0], candidate_id: "" }] },
    { ...valid, items: [{ ...valid.items[0], vector_rank: 0 }] },
    { ...valid, engine: { model_digest: 5 } },
  ];

  it.each(invalid)("rejects malformed response %j", (payload) => {
    expect(isSearchResponse(payload)).toBe(false);
  });
});
