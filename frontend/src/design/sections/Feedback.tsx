import { FileUp, Inbox, Package, Upload } from "lucide-react";
import { Button } from "../../components/Button/Button";
import { EmptyState } from "../../components/EmptyState/EmptyState";
import { ErrorState } from "../../components/ErrorState/ErrorState";
import { Skeleton } from "../../components/Skeleton/Skeleton";
import { Group, Section, State } from "../parts";

export function Feedback() {
  return (
    <Section
      id="feedback"
      title="Loading, empty and error"
      lede="Skeletons are sized like the content they replace, so nothing moves when data arrives. Empty states point to next steps; error states show the real error and a retry."
    >
      <Group title="Skeleton" wide>
        <State label="text lines">
          <div style={{ display: "grid", gap: "var(--space-2)", width: "100%" }}>
            <Skeleton shape="text" width="60%" />
            <Skeleton shape="text" width="90%" />
            <Skeleton shape="text" width="75%" />
          </div>
        </State>
        <State label="card">
          <Skeleton height="var(--space-20)" />
        </State>
        <State label="avatar + line">
          <div
            style={{ display: "flex", gap: "var(--space-3)", alignItems: "center", width: "100%" }}
          >
            <Skeleton shape="circle" width="var(--space-8)" height="var(--space-8)" />
            <Skeleton shape="text" width="50%" />
          </div>
        </State>
      </Group>
      <Group title="EmptyState" wide>
        <State label="with action and “You may need”">
          <div style={{ width: "100%" }}>
            <EmptyState
              icon={<Inbox />}
              title="No shipments yet"
              text="A shipment groups the documents of one consignment. Create one, then upload its PDFs or images."
              action={<Button icon={<Upload />}>Create shipment</Button>}
              needs={[
                {
                  icon: <Package />,
                  label: "Create a shipment",
                  text: "Name it after the consignment",
                  to: "/design",
                },
                {
                  icon: <FileUp />,
                  label: "Upload documents",
                  text: "PDF, PNG or JPEG",
                  to: "/design",
                },
              ]}
            />
          </div>
        </State>
      </Group>
      <Group title="ErrorState" wide>
        <State label="with code and retry">
          <div style={{ width: "100%" }}>
            <ErrorState
              title="Documents could not be loaded"
              text="The API is unreachable. Nothing was changed."
              code="HTTP 503 · service_unavailable"
              onRetry={() => undefined}
            />
          </div>
        </State>
        <State label="retrying (loading)">
          <div style={{ width: "100%" }}>
            <ErrorState
              title="Documents could not be loaded"
              text="The API is unreachable. Nothing was changed."
              code="HTTP 503 · service_unavailable"
              onRetry={() => undefined}
              retrying
            />
          </div>
        </State>
      </Group>
    </Section>
  );
}
