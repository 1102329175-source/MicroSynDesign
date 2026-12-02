import type { Metadata } from "next";
import "katex/dist/katex.min.css";
import "./globals.css";
import "./workbench.css";

export const metadata: Metadata = {
  title: "MicroSynDesign · 微群智设",
  description: "模拟微生物群落设计与多智能体科研工作台",
};

export default function Layout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="zh-CN"><body>{children}</body></html>;
}
