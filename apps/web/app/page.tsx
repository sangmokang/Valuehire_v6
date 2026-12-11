import { SearchPanel } from "./search-panel";

export default function Home() {
  return (
    <main>
      <h1>ValueHire AI Search</h1>
      <p className="notice">
        합성 스테이징 검색입니다. 엔진이 승인한 합성 프로필만 검색하며 실제 후보자 데이터는
        처리하지 않습니다.
      </p>
      <SearchPanel />
    </main>
  );
}
