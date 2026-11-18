import { useState } from "react";
import { errorCode } from "../../api/client";
import { useCreateShipment } from "../../api/queries";
import { Button } from "../../components/Button/Button";
import { Dialog } from "../../components/Dialog/Dialog";
import { TextField } from "../../components/TextField/TextField";
import { useToast } from "../../components/Toast/Toast";

/** Creates a real shipment through POST /api/v1/shipments. */
export function NewShipmentDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const create = useCreateShipment();
  const toast = useToast();
  const [name, setName] = useState("");
  const [reference, setReference] = useState("");
  const [touched, setTouched] = useState(false);
  const nameError = touched && !name.trim() ? "Enter a name for the shipment" : undefined;

  const close = () => {
    setName("");
    setReference("");
    setTouched(false);
    create.reset();
    onClose();
  };
  const submit = () => {
    setTouched(true);
    if (!name.trim()) return;
    create.mutate(
      { name: name.trim(), ...(reference.trim() ? { reference: reference.trim() } : {}) },
      {
        onSuccess: (shipment) => {
          toast.show({ tone: "success", title: "Shipment created", text: shipment.name });
          close();
        },
      },
    );
  };

  return (
    <Dialog
      open={open}
      onClose={close}
      title="New shipment"
      description="A shipment groups the documents of one consignment."
      footer={
        <>
          <Button variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button type="submit" form="new-shipment" loading={create.isPending}>
            Create shipment
          </Button>
        </>
      }
    >
      <form
        id="new-shipment"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
        style={{ display: "grid", gap: "var(--space-2)" }}
      >
        <TextField
          label="Name"
          data-autofocus
          value={name}
          maxLength={200}
          placeholder="e.g. Spring ceramics, Rotterdam"
          onChange={(e) => {
            setName(e.target.value);
          }}
          {...(nameError ? { error: nameError } : {})}
        />
        <TextField
          label="Reference (optional)"
          value={reference}
          maxLength={100}
          placeholder="PO, booking or file number"
          onChange={(e) => {
            setReference(e.target.value);
          }}
          {...(create.isError
            ? {
                error: `Could not create the shipment (${errorCode(create.error) ?? "unknown error"})`,
              }
            : {})}
        />
      </form>
    </Dialog>
  );
}
