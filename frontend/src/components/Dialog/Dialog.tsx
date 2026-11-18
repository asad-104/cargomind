import type { ComponentProps } from "react";
import { Overlay } from "../Overlay/Overlay";

export function Dialog(props: Omit<ComponentProps<typeof Overlay>, "kind">) {
  return <Overlay kind="dialog" {...props} />;
}
