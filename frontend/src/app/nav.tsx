import {
  AlertOctagon,
  BarChart3,
  ClipboardCheck,
  FileText,
  Package,
  Palette,
  Settings,
} from "lucide-react";
import type { ReactNode } from "react";

export type NavItem = {
  label: string;
  to: string;
  icon: ReactNode;
  keys?: string[];
  devOnly?: boolean;
};
export type NavSection = { title: string; items: NavItem[] };

export const NAV: NavSection[] = [
  {
    title: "Workspace",
    items: [
      { label: "Shipments", to: "/shipments", icon: <Package />, keys: ["G", "S"] },
      { label: "Documents", to: "/documents", icon: <FileText />, keys: ["G", "D"] },
      { label: "Exceptions", to: "/exceptions", icon: <AlertOctagon />, keys: ["G", "E"] },
      { label: "Review queue", to: "/review", icon: <ClipboardCheck />, keys: ["G", "R"] },
    ],
  },
  {
    title: "System",
    items: [
      { label: "Usage", to: "/usage", icon: <BarChart3 /> },
      { label: "Settings", to: "/settings", icon: <Settings /> },
      { label: "Design system", to: "/design", icon: <Palette />, devOnly: true },
    ],
  },
];

export function navSections(): NavSection[] {
  return NAV.map((s) => ({
    ...s,
    items: s.items.filter((i) => !i.devOnly || import.meta.env.DEV),
  }));
}
