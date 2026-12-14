import { useCallback, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  CalendarDays,
  ChevronDown,
  ChevronRight,
  Files,
  Search,
  SearchX,
  Upload,
  UserRound,
} from "lucide-react";
import { PageHeader } from "../components/layout";
import {
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Input,
  Pagination,
  Select,
  Table,
  Toast,
} from "../components/ui";
import { type Schema } from "../lib/session";
import {
  dateLabel,
  DocumentIcon,
  labels,
  levels,
  post,
  type Row,
  Status,
  statuses,
  useDebounced,
} from "./controls";
import { DocumentDrawer } from "./details";
import { UploadDialog } from "./upload";
import "./documents.css";

type Options = Schema["BrowseDocuments"];
const initial: Options = {
  search: "",
  sort: "updated",
  direction: "desc",
  limit: 10,
  offset: 0,
};
const fields = {
  name: "Name",
  classification: "Classification",
  owner: "Owner",
  status: "Status",
  updated: "Updated",
};
const columns = Object.keys(fields) as Options["sort"][];

function DocumentSkeleton() {
  return (
    <div role="status" className="@container">
      <span className="sr-only">Loading documents</span>
      <div
        aria-hidden
        className="grid gap-4 @[540px]:grid-cols-2 @[800px]:block @[800px]:overflow-hidden @[800px]:rounded-card @[800px]:bg-surface @[800px]:border"
      >
        {Array.from({ length: 6 }, (_, i) => (
          <div
            key={i}
            className="grid gap-3 rounded-card border bg-surface p-4 @[800px]:grid-cols-[1.8fr_1fr_1.2fr_1fr_1fr] @[800px]:items-center @[800px]:rounded-none @[800px]:border-0 @[800px]:not-last:border-b @[800px]:py-2"
          >
            <span className="flex items-center gap-3">
              <span className="skeleton size-9 shrink-0" />
              <span className="skeleton h-4 w-3/5" />
            </span>
            <span className="skeleton h-3 w-3/4 @[800px]:order-2" />
            <span className="flex items-center justify-between border-t pt-3 @[800px]:contents">
              <span className="skeleton h-5 w-24 rounded-full" />
              <span className="skeleton h-3 w-16 @[800px]:order-3" />
            </span>
            <span className="skeleton hidden h-3 w-20 @[800px]:block @[800px]:order-4" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function DocumentList({
  items,
  options,
  sort,
  open,
}: {
  items: Row[];
  options: Options;
  sort: (field: Options["sort"]) => void;
  open: (row: Row) => void;
}) {
  return (
    <div className="@container">
      <div className="hidden @[800px]:block floating-card overflow-hidden">
        <Table aria-label="Documents" className="documents-table table-fixed">
          <thead>
            <tr>
              {columns.map((key) => {
                const active = key === options.sort;
                const Arrow =
                  options.direction === "desc" ? ArrowDown : ArrowUp;
                return (
                  <th
                    key={key}
                    scope="col"
                    aria-sort={
                      active
                        ? options.direction === "asc"
                          ? "ascending"
                          : "descending"
                        : undefined
                    }
                    className={
                      key === "name"
                        ? "w-[30%]"
                        : key === "owner"
                          ? "w-[22%]"
                          : undefined
                    }
                  >
                    <button
                      className="flex min-h-8 items-center gap-1 rounded-sm text-xs font-semibold hover:text-primary"
                      onClick={() => sort(key)}
                    >
                      {fields[key]}
                      {active && <Arrow aria-hidden />}
                    </button>
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr
                key={item.document_id}
                className="last:border-b-0 focus-within:bg-primary/5"
              >
                <td>
                  <button
                    className="flex w-full items-center gap-3 rounded-md text-left font-semibold hover:text-primary hover:underline underline-offset-4"
                    onClick={() => open(item)}
                    title={item.name}
                  >
                    <DocumentIcon />
                    <span className="truncate">{item.name}</span>
                  </button>
                  {!item.can_read && item.status === "ready" && (
                    <span className="block text-xs ml-12 text-warning">
                      Metadata only
                    </span>
                  )}
                </td>
                <td>
                  <Badge level={labels[item.classification]} />
                </td>
                <td className="truncate text-muted" title={item.owner}>
                  {item.owner}
                </td>
                <td>
                  <Status status={item.status} />
                </td>
                <td className="text-muted text-[13px]">
                  {dateLabel(item.updated_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      </div>
      <div className="@[800px]:hidden grid gap-4 @[540px]:grid-cols-2">
        {items.map((item) => (
          <button
            key={item.document_id}
            className="documents-card floating-card flex flex-col gap-3 p-4 text-left"
            onClick={() => open(item)}
          >
            <span className="flex w-full items-center gap-3">
              <DocumentIcon />
              <span className="min-w-0 wrap-anywhere font-semibold text-[15px]">
                {item.name}
              </span>
              <ChevronRight aria-hidden className="ml-auto text-muted" />
            </span>
            <span className="flex flex-wrap items-center gap-x-4 gap-y-1 text-muted text-xs">
              <span className="inline-flex min-w-0 items-center gap-1.5 wrap-anywhere">
                <UserRound aria-hidden className="size-3.5" />
                <span className="sr-only">Owned by </span>
                {item.owner}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <CalendarDays aria-hidden className="size-3.5" />
                <span className="sr-only">Updated </span>
                {dateLabel(item.updated_at)}
              </span>
            </span>
            {!item.can_read && item.status === "ready" && (
              <span className="text-xs font-medium text-warning">
                Metadata only
              </span>
            )}
            <span className="mt-auto flex w-full items-center justify-between gap-2 flex-wrap border-t pt-3">
              <Badge level={labels[item.classification]} />
              <Status status={item.status} />
            </span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function Documents() {
  const [search, setSearch] = useState("");
  const term = useDebounced(search);
  const [filters, setFilters] = useState(initial);
  const [selected, setSelected] = useState<string>();
  const [upload, setUpload] = useState(false);
  const [notice, setNotice] = useState("");
  const options = { ...filters, search: term };
  const result = useQuery({
    queryKey: ["documents", options],
    gcTime: 0,
    queryFn: ({ signal }) =>
      post<Schema["DocumentPage"]>("/documents/browse", options, signal),
    refetchInterval: (q) =>
      q.state.data?.items.some(
        ({ status }) => status === "queued" || status === "processing",
      )
        ? 2500
        : false,
  });
  const data = result.isError ? undefined : result.data;
  const refresh = result.refetch;
  const refreshList = useCallback(() => {
    void refresh();
  }, [refresh]);
  const row = data?.items.find((item) => item.document_id === selected);
  const { limit, offset, sort, direction } = filters;
  useEffect(() => {
    if (data && offset && offset >= data.total)
      setFilters((f) => ({
        ...f,
        offset: Math.max(0, Math.ceil(data.total / limit) - 1) * limit,
      }));
    if (selected && !row && data) setSelected(undefined);
  }, [offset, limit, data, selected, row]);

  function change(patch: Partial<Options>) {
    setFilters((old) => ({ ...old, offset: 0, ...patch }));
  }
  function order(key: Options["sort"]) {
    change({
      sort: key,
      direction: sort === key && direction === "asc" ? "desc" : "asc",
    });
  }
  const filtered = !!(search || filters.status || filters.classification);
  function reset() {
    setSearch("");
    setFilters(initial);
  }
  return (
    <>
      <div className="documents-heading">
        <PageHeader
          title="Documents"
          description="Select a document to review its details and access."
          action={
            data?.can_upload && (
              <Button
                className="min-h-11 max-sm:px-3"
                onClick={() => setUpload(true)}
              >
                <Upload />
                Upload document
              </Button>
            )
          }
        />
      </div>
      <div className="@container mb-4">
        <div className="grid gap-2.5 @[600px]:grid-cols-[minmax(0,1fr)_auto_auto]">
          <div className="relative">
            <Search
              className="absolute size-5 top-3 left-3 text-muted"
              aria-hidden
            />
            <Input
              type="search"
              aria-label="Search documents"
              placeholder="Search by name or owner"
              maxLength={255}
              value={search}
              className="pl-10 shadow-card"
              onChange={(event) => {
                setSearch(event.target.value);
                change({});
              }}
            />
          </div>
          <div className="grid grid-cols-1 @[310px]:grid-cols-[1.25fr_1fr] gap-2.5 @[600px]:contents">
            <div className="documents-filter">
              <Select
                aria-label="Filter by classification"
                value={filters.classification ?? ""}
                onChange={(e) =>
                  change({
                    classification:
                      (e.target.value as Options["classification"]) || null,
                  })
                }
              >
                <option value="">All classifications</option>
                {levels.map((key) => (
                  <option key={key} value={key}>
                    {labels[key]}
                  </option>
                ))}
              </Select>
              <ChevronDown aria-hidden />
            </div>
            <div className="documents-filter">
              <Select
                aria-label="Filter by status"
                value={filters.status ?? ""}
                onChange={(e) =>
                  change({
                    status: (e.target.value as Options["status"]) || null,
                  })
                }
              >
                <option value="">All statuses</option>
                {(["queued", "processing", "ready", "failed"] as const).map(
                  (key) => (
                    <option key={key} value={key}>
                      {statuses[key]}
                    </option>
                  ),
                )}
              </Select>
              <ChevronDown aria-hidden />
            </div>
          </div>
          <div className="flex gap-2.5 @[800px]:hidden @[600px]:col-span-3">
            <div className="documents-filter flex-1">
              <Select
                aria-label="Sort by"
                value={sort}
                onChange={(e) => order(e.target.value as Options["sort"])}
              >
                {columns.map((key) => (
                  <option key={key} value={key}>
                    Sort by{" "}
                    {key === "updated"
                      ? "last update"
                      : fields[key].toLowerCase()}
                  </option>
                ))}
              </Select>
              <ChevronDown aria-hidden />
            </div>
            <Button
              variant="outline"
              size="icon"
              className="size-11"
              aria-label={
                direction === "asc" ? "Sort descending" : "Sort ascending"
              }
              onClick={() => order(sort)}
            >
              {direction === "asc" ? <ArrowUp /> : <ArrowDown />}
            </Button>
          </div>
        </div>
      </div>
      {result.isError ? (
        <ErrorState
          message="We couldn’t load your documents."
          retry={() => result.refetch()}
        />
      ) : !data ? (
        <DocumentSkeleton />
      ) : !data.total ? (
        <div className="floating-card documents-empty py-16 px-5 text-center">
          <EmptyState
            title={filtered ? "No matching documents" : "No documents yet"}
            icon={filtered ? SearchX : Files}
          >
            {filtered ? (
              <>
                <p className="text-muted">
                  Try another name or owner, or clear your filters.
                </p>
                <Button variant="outline" className="mt-2" onClick={reset}>
                  Clear search and filters
                </Button>
              </>
            ) : (
              <p className="text-muted">
                {data.can_upload
                  ? "Upload a DOCX, PDF or TXT file to get started."
                  : "Documents shared with you will appear here."}
              </p>
            )}
          </EmptyState>
        </div>
      ) : (
        <>
          <DocumentList
            items={data.items}
            options={options}
            sort={order}
            open={(item) => {
              setNotice("");
              setSelected(item.document_id);
            }}
          />
          <div className="flex items-center flex-wrap justify-between mt-4 gap-3">
            <p className="text-muted tabular-nums text-xs" aria-live="polite">
              {offset + 1}–{offset + data.items.length} of {data.total}
            </p>
            <Pagination
              page={1 + offset / limit}
              pages={Math.ceil(data.total / limit)}
              onChange={(page) => change({ offset: (page - 1) * limit })}
            />
          </div>
        </>
      )}
      {upload && data?.can_upload && (
        <UploadDialog
          limit={data.max_upload_bytes}
          close={() => setUpload(false)}
          changed={refreshList}
        />
      )}
      {row && (
        <DocumentDrawer
          row={row}
          close={() => setSelected(undefined)}
          changed={(message) => {
            setNotice(message);
            void result.refetch();
          }}
        />
      )}
      {notice && !row && <Toast onClose={() => setNotice("")}>{notice}</Toast>}
    </>
  );
}
