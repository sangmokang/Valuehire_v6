export const PAGE_SIZES = [25, 50, 100] as const;
export const POOL_LIMIT = 200;
export const MAX_QUERY_CHARS = 4096;

export type PageSize = (typeof PAGE_SIZES)[number];

export interface SearchRequest {
  query: string;
  page_size: PageSize;
  offset: number;
}

export interface SearchItem {
  candidate_id: string;
  profile_version_id: string;
  score: number;
  vector_rank: number | null;
  keyword_rank: number | null;
}

export interface SearchResponse {
  status: "ok";
  query: string;
  page: { size: PageSize; offset: number; pool_limit: number };
  total_matched: number;
  items: SearchItem[];
  engine: { model_digest: string; preprocess_version: string; retrieval: string };
  retrieved_at: string;
}

export type ContractErrorCode =
  | "INVALID_BODY"
  | "INVALID_QUERY"
  | "INVALID_PAGE_SIZE"
  | "INVALID_OFFSET"
  | "OFFSET_BEYOND_POOL";

export type ParseResult =
  | { ok: true; value: SearchRequest }
  | { ok: false; code: ContractErrorCode };

function isInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}

function isPageSize(value: unknown): value is PageSize {
  return isInteger(value) && (PAGE_SIZES as readonly number[]).includes(value);
}

export function parseSearchRequest(payload: unknown): ParseResult {
  if (typeof payload !== "object" || payload === null || Array.isArray(payload)) {
    return { ok: false, code: "INVALID_BODY" };
  }
  const record = payload as Record<string, unknown>;
  const query = record.query;
  if (typeof query !== "string" || query.length < 1 || query.length > MAX_QUERY_CHARS) {
    return { ok: false, code: "INVALID_QUERY" };
  }
  const pageSize = record.page_size === undefined ? 50 : record.page_size;
  if (!isPageSize(pageSize)) {
    return { ok: false, code: "INVALID_PAGE_SIZE" };
  }
  const offset = record.offset === undefined ? 0 : record.offset;
  if (!isInteger(offset) || offset < 0) {
    return { ok: false, code: "INVALID_OFFSET" };
  }
  if (offset + pageSize > POOL_LIMIT) {
    return { ok: false, code: "OFFSET_BEYOND_POOL" };
  }
  return { ok: true, value: { query, page_size: pageSize, offset } };
}

function isRank(value: unknown): boolean {
  return value === null || (isInteger(value) && value >= 1);
}

function isSearchItem(value: unknown): boolean {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const item = value as Record<string, unknown>;
  return (
    typeof item.candidate_id === "string" &&
    item.candidate_id.length > 0 &&
    typeof item.profile_version_id === "string" &&
    item.profile_version_id.length > 0 &&
    typeof item.score === "number" &&
    Number.isFinite(item.score) &&
    isRank(item.vector_rank) &&
    isRank(item.keyword_rank)
  );
}

export function isSearchResponse(value: unknown): value is SearchResponse {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const response = value as Record<string, unknown>;
  if (response.status !== "ok" || typeof response.query !== "string") {
    return false;
  }
  if (typeof response.retrieved_at !== "string" || response.retrieved_at.length === 0) {
    return false;
  }
  if (!isInteger(response.total_matched) || response.total_matched < 0) {
    return false;
  }
  const page = response.page as Record<string, unknown> | undefined;
  if (
    typeof page !== "object" ||
    page === null ||
    !isPageSize(page.size) ||
    !isInteger(page.offset) ||
    page.offset < 0 ||
    page.pool_limit !== POOL_LIMIT
  ) {
    return false;
  }
  const engine = response.engine as Record<string, unknown> | undefined;
  if (
    typeof engine !== "object" ||
    engine === null ||
    typeof engine.model_digest !== "string" ||
    typeof engine.preprocess_version !== "string" ||
    typeof engine.retrieval !== "string"
  ) {
    return false;
  }
  return Array.isArray(response.items) && response.items.every(isSearchItem);
}
