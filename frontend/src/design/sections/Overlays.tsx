import { Info } from "lucide-react";
import { useState } from "react";
import { Package, FileText, AlertOctagon } from "lucide-react";
import { Button } from "../../components/Button/Button";
import { CommandPalette } from "../../components/CommandPalette/CommandPalette";
import { Dialog } from "../../components/Dialog/Dialog";
import { Drawer } from "../../components/Drawer/Drawer";
import { IconButton } from "../../components/IconButton/IconButton";
import { ToastItem, useToast } from "../../components/Toast/Toast";
import { Tooltip } from "../../components/Tooltip/Tooltip";
import { TextField } from "../../components/TextField/TextField";
import { Group, Section, State, galleryStyles } from "../parts";

const TARGETS = [
  { label: "Shipments", to: "/shipments", group: "Workspace", icon: <Package />, keys: ["G", "S"] },
  {
    label: "Documents",
    to: "/documents",
    group: "Workspace",
    icon: <FileText />,
    keys: ["G", "D"],
  },
  {
    label: "Exceptions",
    to: "/exceptions",
    group: "Workspace",
    icon: <AlertOctagon />,
    keys: ["G", "E"],
  },
];

export function Overlays() {
  const [dialog, setDialog] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const [palette, setPalette] = useState(false);
  const { show } = useToast();
  return (
    <Section
      id="overlays"
      title="Overlays"
      lede="Dialog and drawer trap focus, close on Escape or the scrim, and return focus to the opener. The drawer and toasts use the gentle-bounce spring and mirror out; reopening mid-exit reverses the transition. Open states are also shown statically below."
    >
      <div className={galleryStyles.row}>
        <Button
          onClick={() => {
            setDialog(true);
          }}
        >
          Open dialog
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            setDrawer(true);
          }}
        >
          Open drawer
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            show({ title: "Shipment saved", text: "3 documents queued", tone: "success" });
          }}
        >
          Show toast
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            setPalette(true);
          }}
        >
          Open command palette
        </Button>
      </div>
      <Dialog
        open={dialog}
        onClose={() => {
          setDialog(false);
        }}
        title="Dismiss exception?"
        description="The exception stays in the audit trail with your reason."
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setDialog(false);
              }}
            >
              Cancel
            </Button>
            <Button
              data-autofocus
              onClick={() => {
                setDialog(false);
              }}
            >
              Dismiss
            </Button>
          </>
        }
      >
        <TextField label="Reason" placeholder="Why is this not a discrepancy?" />
      </Dialog>
      <Drawer
        open={drawer}
        onClose={() => {
          setDrawer(false);
        }}
        title="Evidence"
        description="Gross weight · page 2"
        footer={
          <Button
            onClick={() => {
              setDrawer(false);
            }}
          >
            Done
          </Button>
        }
      >
        <p style={{ color: "var(--text-2)" }}>Source excerpt and validation results appear here.</p>
      </Drawer>
      <CommandPalette targets={TARGETS} open={palette} onOpenChange={setPalette} />

      <Group title="Open states (static previews)" wide>
        <State label="dialog">
          <div
            className={galleryStyles.stage}
            style={{ width: "100%", height: "var(--size-panel)" }}
          >
            <Dialog
              preview
              open
              onClose={() => undefined}
              title="Dismiss exception?"
              description="The exception stays in the audit trail with your reason."
              footer={
                <>
                  <Button variant="secondary">Cancel</Button>
                  <Button>Dismiss</Button>
                </>
              }
            />
          </div>
        </State>
        <State label="drawer">
          <div
            className={galleryStyles.stage}
            style={{ width: "100%", height: "var(--size-panel)" }}
          >
            <Drawer
              preview
              open
              onClose={() => undefined}
              title="Evidence"
              description="Gross weight · page 2"
              footer={<Button>Done</Button>}
            >
              <p style={{ color: "var(--text-2)" }}>Source excerpt and validation results.</p>
            </Drawer>
          </div>
        </State>
        <State label="command palette (first option active)">
          <div
            className={galleryStyles.stage}
            style={{ width: "100%", height: "var(--size-panel)", padding: "var(--space-6)" }}
          >
            <CommandPalette
              preview
              targets={TARGETS}
              open
              onOpenChange={() => undefined}
              initialQuery=""
            />
          </div>
        </State>
      </Group>
      <Group title="Toast" wide>
        <State label="info">
          <ToastItem
            toast={{
              id: 1,
              title: "Reprocessing started",
              text: "Cached pages are reused",
              tone: "info",
            }}
            onDismiss={() => undefined}
          />
        </State>
        <State label="success">
          <ToastItem
            toast={{ id: 2, title: "Shipment approved", tone: "success" }}
            onDismiss={() => undefined}
          />
        </State>
        <State label="error">
          <ToastItem
            toast={{
              id: 3,
              title: "Upload rejected",
              text: "PDF exceeds the page limit",
              tone: "error",
            }}
            onDismiss={() => undefined}
          />
        </State>
      </Group>
      <Group title="Tooltip">
        <State label="open (static)">
          <Tooltip content="Excerpt verified on page 2" staticOpen>
            <IconButton label="Evidence info" icon={<Info />} />
          </Tooltip>
        </State>
        <State label="hover or focus the button">
          <Tooltip content="Excerpt verified on page 2">
            <IconButton label="Evidence info" icon={<Info />} />
          </Tooltip>
        </State>
      </Group>
    </Section>
  );
}
