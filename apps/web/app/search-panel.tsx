"use client";

import { useState } from "react";
import type { FormEvent } from "react";

import { PAGE_SIZES } from "../lib/search-contract";
import type { SearchResponse } from "../lib/search-contract";

export function SearchPanel() {
  const [query, setQuery] = useState("");
  const [pageSize, setPageSize] = useState<number>(50);
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const response = await fetch("/api/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query, page_size: pageSize, offset: 0 }),
      });
      const body = await response.json();
      if (!response.ok) {
        setResult(null);
        setError(typeof body.detail === "string" ? body.detail : "SEARCH_FAILED");
      } else {
        setResult(body);
      }
    } catch {
      setResult(null);
      setError("NETWORK_ERROR");
    }
    setBusy(false);
  }

  return (
    <section>
      <form onSubmit={submit}>
        <label htmlFor="query">검색어</label>
        <input
          id="query"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="예: Kubernetes"
          maxLength={4096}
          required
        />
        <label htmlFor="page-size">페이지 크기</label>
        <select
          id="page-size"
          value={pageSize}
          onChange={(event) => setPageSize(Number(event.target.value))}
        >
          {PAGE_SIZES.map((size) => (
            <option key={size} value={size}>
              {size}
            </option>
          ))}
        </select>
        <button type="submit" disabled={busy}>
          {busy ? "검색 중…" : "검색"}
        </button>
      </form>
      {error !== null && <p role="alert">오류: {error}</p>}
      {result !== null && (
        <div>
          <p>
            총 {result.total_matched}건 · 페이지 {result.page.size}건 · 검색 시각{" "}
            {result.retrieved_at}
          </p>
          <table>
            <thead>
              <tr>
                <th>합성 후보 ID</th>
                <th>점수(RRF)</th>
                <th>벡터 순위</th>
                <th>키워드 순위</th>
              </tr>
            </thead>
            <tbody>
              {result.items.map((item) => (
                <tr key={item.candidate_id}>
                  <td>{item.candidate_id}</td>
                  <td>{item.score.toFixed(6)}</td>
                  <td>{item.vector_rank === null ? "—" : item.vector_rank}</td>
                  <td>{item.keyword_rank === null ? "—" : item.keyword_rank}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
