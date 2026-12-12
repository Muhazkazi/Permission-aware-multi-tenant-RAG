import { useCallback, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  ChevronRight,
  Files,
  FileText,
  Search,
  Upload,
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
  Skeleton,
  Table,
  Toast,
} from "../components/ui";
import { type Schema } from "../lib/session";
import {
  dateLabel,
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
      <div className="hidden @[800px]:block bg-surface border rounded-card overflow-hidden">
        <Table className="table-fixed">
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
                        ? "w-[28%]"
                        : key === "owner"
                          ? "w-[23%]"
                          : undefined
                    }
                  >
                    <button
                      className="flex gap-1 items-center text-xs hover:text-ink"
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
                className="last:border-b-0 hover:bg-bg"
              >
                <td className="py-4">
                  <button
                    className="flex items-center gap-2 font-medium text-left hover:text-primary hover:underline w-full"
                    onClick={() => open(item)}
                    title={item.name}
                  >
                    <FileText className="text-muted" />
                    <span className="truncate">{item.name}</span>
                  </button>
                  {!item.can_read && item.status === "ready" && (
                    <span className="text-xs ml-6 text-muted">
                      Metadata only
                    </span>
                  )}
                </td>
                <td>
                  <Badge level={labels[item.classification]} />
                </td>
                <td className="truncate" title={item.owner}>
                  {item.owner}
                </td>
                <td>
                  <Status status={item.status} />
                </td>
                <td className="text-muted">{dateLabel(item.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </Table>
      </div>
      <div className="@[800px]:hidden grid gap-3 @[540px]:grid-cols-2">
        {items.map((item) => (
          <button
            key={item.document_id}
            className="bg-surface border rounded-card p-4 text-left grid gap-3 min-w-0 hover:border-control"
            onClick={() => open(item)}
          >
            <span className="flex items-center font-medium gap-2 wrap-anywhere">
              <FileText className="text-muted" />
              {item.name}
              <ChevronRight className="ml-auto text-muted" />
            </span>
            <span className="flex items-center justify-between gap-2 flex-wrap">
              <Badge level={labels[item.classification]} />
              <Status status={item.status} />
            </span>
            <span className="text-muted text-xs wrap-anywhere">
              Owned by {item.owner}
              <br />
              Updated {dateLabel(item.updated_at)}
              {!item.can_read && item.status === "ready" && " · Metadata only"}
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
      <PageHeader
        title="Documents"
        description="Find documents and manage access for Ask."
        action={
          data?.can_upload && (
            <Button onClick={() => setUpload(true)}>
              <Upload />
              Upload document
            </Button>
          )
        }
      />
      <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto_auto] mb-5">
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
            className="pl-10"
            onChange={(event) => {
              setSearch(event.target.value);
              change({});
            }}
          />
        </div>
        <div className="grid grid-cols-[1.2fr_1fr] gap-3 sm:contents">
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
          <Select
            aria-label="Filter by status"
            value={filters.status ?? ""}
            onChange={(e) =>
              change({ status: (e.target.value as Options["status"]) || null })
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
        </div>
        <div className="flex gap-3 min-[1104px]:hidden sm:col-span-3">
          <Select
            aria-label="Sort by"
            value={sort}
            onChange={(e) => order(e.target.value as Options["sort"])}
          >
            {columns.map((key) => (
              <option key={key} value={key}>
                Sort by{" "}
                {key === "updated" ? "last update" : fields[key].toLowerCase()}
              </option>
            ))}
          </Select>
          <Button
            variant="outline"
            size="icon"
            aria-label={
              direction === "asc" ? "Sort descending" : "Sort ascending"
            }
            onClick={() => order(sort)}
          >
            {direction === "asc" ? <ArrowUp /> : <ArrowDown />}
          </Button>
        </div>
      </div>
      {result.isError ? (
        <ErrorState
          message="We couldn’t load your documents."
          retry={() => result.refetch()}
        />
      ) : !data ? (
        <Skeleton label="Loading documents" />
      ) : !data.total ? (
        <div className="py-8">
          <EmptyState
            title={filtered ? "No matching documents" : "No documents yet"}
            icon={Files}
          >
            {filtered ? (
              <Button variant="outline" onClick={reset}>
                Clear search and filters
              </Button>
            ) : (
              <p className="text-muted">
                {data.can_upload
                  ? "Upload a PDF or text file to get started."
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
