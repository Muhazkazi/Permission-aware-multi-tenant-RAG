import { Link, Navigate } from "react-router-dom";
import {
  ArrowRight,
  Files,
  MessageSquareText,
  ShieldAlert,
  Users,
} from "lucide-react";
import { BentoGrid, StatTile } from "../components/ui";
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
          <BentoGrid className="mb-8 lg:grid-cols-[1fr_1fr_1.25fr_1.15fr]">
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
              <StatTile
                key={label}
                label={label}
                value={value.toLocaleString()}
                icon={Icon}
                to={"/administration/" + page}
                attention={page === "security" && value > 0}
              />
            ))}
          </BentoGrid>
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
