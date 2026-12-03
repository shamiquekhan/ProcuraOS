import SearchClient from "./search-client";

export default function SearchPage({
  searchParams,
}: {
  searchParams: { q?: string };
}) {
  return <SearchClient initialQuery={searchParams.q ?? ""} />;
}
