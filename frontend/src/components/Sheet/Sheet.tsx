import type { ComponentProps } from "react";
import { Overlay } from "../Overlay/Overlay";

/** A macOS-style sheet: attached under the toolbar, for short forms (create, edit). */
export function Sheet(props: Omit<ComponentProps<typeof Overlay>, "kind">) {
  return <Overlay kind="sheet" {...props} />;
}
