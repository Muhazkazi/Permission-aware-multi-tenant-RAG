import { Link, Navigate } from "react-router-dom";
import {
  ArrowRight,
  Files,
  MessageSquareText,
  ShieldAlert,
  Users,
} from "lucide-react";
import { PageHeader } from "../components/layout";
import type { Schema } from "../lib/session";
import { Feedback } from "./feedback";
import { People, Roles } from "./directory";
import {
  ActivityList,
  AdminActivity,
  DocumentActivity,
  Security,
} from "./activity";
import { Results, useReport } from "./shared";

function Overview() {
  const report = useReport<Schema["Overview"]>("/admin/overview");
  const recent = useReport<Schema["ActivityPage"]>("/admin/activity?limit=5");
  return (
    <>
      <PageHeader
        title="Overview"
        description="Track company access, usage and security."
      />
      <Results query={report}>
        {(data) => (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-8">
            {(
              [
                ["Active users", data.users, Users, "people"],
                ["Documents", data.documents, Files, "document-activity"],
                [
                  "Queries this week",
                  data.queries,
                  MessageSquareText,
                  "document-activity",
                ],
                ["Alerts · 30 days", data.alerts, ShieldAlert, "security"],
              ] as const
            ).map(([label, value, Icon, page]) => (
              <Link
                key={label}
                to={"/administration/" + page}
                className="p-4 sm:p-5 flex flex-col justify-between gap-3 border rounded-card bg-surface text-ink hover:no-underline hover:border-control"
              >
                <span className="flex gap-2 items-center text-muted text-xs sm:text-sm">
                  <Icon className="text-primary" />
                  {label}
                </span>
                <span className="text-title font-semibold tabular-nums">
                  {value.toLocaleString()}
                </span>
              </Link>
            ))}
          </div>
        )}
      </Results>
      <div className="flex justify-between gap-3 items-center flex-wrap mb-4">
        <h2>Recent activity</h2>
        <Link
          className="flex items-center gap-2"
          to="/administration/admin-activity"
        >
          View all activity
          <ArrowRight />
        </Link>
      </div>
      <Results query={recent}>
        {(data) => <ActivityList items={data.items} />}
      </Results>
    </>
  );
}

export default function Admin({
  page,
  user,
}: {
  page: string;
  user: Schema["IdentityResponse"];
}) {
  switch (page) {
    case "overview":
      return <Overview />;
    case "people":
      return <People me={user.user_id} />;
    case "roles":
      return <Roles />;
    case "document-activity":
      return <DocumentActivity />;
    case "admin-activity":
      return <AdminActivity />;
    case "feedback":
      return <Feedback />;
    case "security":
      return <Security />;
    default:
      return <Navigate replace to="/not-found" />;
  }
}
