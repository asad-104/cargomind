import type { ComponentProps } from "react";
import { Overlay } from "../Overlay/Overlay";

export function Drawer(props: Omit<ComponentProps<typeof Overlay>, "kind">) {
  return <Overlay kind="drawer" {...props} />;
}
