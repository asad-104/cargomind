import { useState } from "react";
import { ApiError, errorCode } from "../../api/client";
import { useCreateShipment, useUpdateShipment } from "../../api/queries";
import type { Shipment } from "../../api/types";
import { Button } from "../../components/Button/Button";
import { Sheet } from "../../components/Sheet/Sheet";
import { TextField } from "../../components/TextField/TextField";
import { useToast } from "../../components/Toast/Toast";
import { setReviewer, useReviewer } from "../reviewer";
import { RECORDED } from "../../recorded/mode";
import { ReadOnlyNote } from "../../recorded/ReadOnlyNote";
import styles from "./Shipments.module.css";

type Props = {
  open: boolean;
  onClose: () => void;
  /** Edit this shipment; omitted = create a new one. */
  shipment?: Shipment | undefined;
  onCreated?: (shipment: Shipment) => void;
};

const LIMITS = { name: 200, reference: 100, notes: 5000 } as const;

/**
 * Create or edit a shipment (POST / PATCH /api/v1/shipments) in a sheet. Also holds the
 * reviewer name, stored in this browser and required later for review actions.
 */
export function ShipmentSheet({ open, onClose, shipment, onCreated }: Props) {
  const toast = useToast();
  const reviewer = useReviewer();
  const create = useCreateShipment();
  const update = useUpdateShipment(shipment?.id ?? "");
  const mutation = shipment ? update : create;
  const [name, setName] = useState(shipment?.name ?? "");
  const [reference, setReference] = useState(shipment?.reference ?? "");
  const [notes, setNotes] = useState(shipment?.notes ?? "");
  const [who, setWho] = useState(reviewer);
  const [touched, setTouched] = useState(false);

  const nameError = touched && !name.trim() ? "Enter a name for the shipment" : undefined;
  const serverError =
    mutation.error instanceof ApiError && mutation.error.status === 422
      ? `The API did not accept these values: ${mutation.error.message}`
      : mutation.error
        ? `Could not save the shipment (${errorCode(mutation.error) ?? "unknown error"})`
        : undefined;

  const close = () => {
    setTouched(false);
    create.reset();
    update.reset();
    onClose();
  };
  const submit = () => {
    if (RECORDED) return; // read-only demo: never sends a write
    setTouched(true);
    if (!name.trim()) return;
    if (who.trim() !== reviewer) setReviewer(who);
    const body = {
      name: name.trim(),
      reference: reference.trim() || null,
      notes: notes.trim() || null,
    };
    if (shipment) {
      update.mutate(body, {
        onSuccess: (saved) => {
          toast.show({ tone: "success", title: "Shipment saved", text: saved.name });
          close();
        },
        onError: (error) => {
          toast.show({
            tone: "error",
            title: "Shipment not saved",
            text: errorCode(error) ?? "Unknown error",
          });
        },
      });
      return;
    }
    create.mutate(
      {
        name: body.name,
        ...(body.reference ? { reference: body.reference } : {}),
        ...(body.notes ? { notes: body.notes } : {}),
      },
      {
        onSuccess: (saved) => {
          toast.show({ tone: "success", title: "Shipment created", text: saved.name });
          close();
          onCreated?.(saved);
        },
        onError: (error) => {
          toast.show({
            tone: "error",
            title: "Shipment not created",
            text: errorCode(error) ?? "Unknown error",
          });
        },
      },
    );
  };

  return (
    <Sheet
      open={open}
      onClose={close}
      title={shipment ? "Edit shipment" : "New shipment"}
      description="A shipment groups the documents of one consignment."
      footer={
        <>
          <Button variant="secondary" onClick={close}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="shipment-sheet"
            loading={mutation.isPending}
            disabled={RECORDED}
          >
            {shipment ? "Save" : "Create shipment"}
          </Button>
        </>
      }
    >
      {RECORDED ? <ReadOnlyNote /> : null}
      <form
        id="shipment-sheet"
        className={styles.form}
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <TextField
          label="Shipment name"
          data-autofocus
          value={name}
          maxLength={LIMITS.name}
          placeholder="e.g. Spring ceramics, Rotterdam"
          onChange={(e) => {
            setName(e.target.value);
          }}
          {...(nameError ? { error: nameError } : {})}
        />
        <TextField
          label="Reference (optional)"
          value={reference}
          maxLength={LIMITS.reference}
          placeholder="PO, booking or file number"
          onChange={(e) => {
            setReference(e.target.value);
          }}
        />
        <label className={styles.notes}>
          <span className={styles.notesLabel}>Notes (optional)</span>
          <textarea
            className={styles.textarea}
            value={notes}
            maxLength={LIMITS.notes}
            rows={3}
            onChange={(e) => {
              setNotes(e.target.value);
            }}
          />
        </label>
        <TextField
          label="Your name (reviewer)"
          value={who}
          maxLength={100}
          autoComplete="name"
          hint="Kept in this browser. Recorded with your review actions; it is not verified."
          onChange={(e) => {
            setWho(e.target.value);
          }}
        />
        <p className={styles.formError} role="alert">
          {serverError ?? ""}
        </p>
      </form>
    </Sheet>
  );
}
