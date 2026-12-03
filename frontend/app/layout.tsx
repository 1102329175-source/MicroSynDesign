import type { Metadata } from "next";
import "katex/dist/katex.min.css";
import "./globals.css";
import "./workbench.css";

export const metadata: Metadata = {
  title: "菌合万象 · MicroSynDesign",
  description: "下一代益生菌与功能型微生物群落智能设计平台",
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="zh-CN"><body>{children}</body></html>;
}
