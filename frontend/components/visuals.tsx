"use client";

import { useEffect, useRef, useState } from "react";
import cytoscape, { type ElementDefinition, type StylesheetJson } from "cytoscape";
import { Network as NetworkIcon } from "lucide-react";
import { type Community, type Interaction, type Member, type Relation, memberColors, relations, relationColors } from "@/lib/api";

export function Simulation({ children = "Simulation" }: { children?: React.ReactNode }) {
  return <span className="tag simulation">{children}</span>;
}

export function Empty({ title, description }: { title: string; description: string }) {
  return <div className="empty"><NetworkIcon size={27} /><strong>{title}</strong><span>{description}</span></div>;
}

export function Composition({ members }: { members: Member[] }) {
  let start = 0;
  const segments = members.map((member, index) => {
    const end = start + member.weight * 100;
    const segment = memberColors[index % memberColors.length] + " " + start + "% " + end + "%";
    start = end;
    return segment;
  });
  return <div className="composition">
    <div className="donut" style={{ background: "conic-gradient(" + segments.join(",") + ")" }}>
      <div><strong>{members.length}</strong><span>模拟成员</span></div>
    </div>
    <ul>{members.map((member, index) => <li key={member.strain_id}>
      <i style={{ background: memberColors[index % memberColors.length] }} />
      <div><strong>{member.name}</strong><span>{member.strain_id} · {member.role}</span></div>
      <b>{Math.round(member.weight * 100)}%</b>
    </li>)}</ul>
  </div>;
}

type NetworkChoice = { member: Member } | { edge: Interaction };
const patterns: Record<Relation, "solid" | "dotted" | "dashed"> = {
  exchange: "solid", complement: "solid", competition: "dashed", antagonism: "dashed", unknown: "dotted",
};

export function Network({ plan, onMember }: { plan: Community; onMember: (id: string) => void }) {
  const canvas = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<"all" | "exchange">("all");
  const [selection, setSelection] = useState<NetworkChoice | null>(null);
  const [relation, setRelation] = useState<Relation | "">("");
  const edges = plan.interaction_network.filter((edge) =>
    (!relation || edge.interaction_type === relation) && (mode === "all" || edge.interaction_type === "exchange"));

  useEffect(() => {
    if (!canvas.current) return;
    const members = plan.members;
    const visibleEdges = plan.interaction_network.filter((edge) =>
      (!relation || edge.interaction_type === relation) && (mode === "all" || edge.interaction_type === "exchange"));
    const elements: ElementDefinition[] = [
      ...members.map((m, index) => {
        const angle = index * Math.PI * 2 / members.length - Math.PI / 2 - (members.length === 2 ? Math.PI / 2 : 0);
        return {
          data: { id: m.strain_id, label: m.name + " · " + m.strain_id, color: memberColors[index % memberColors.length] },
          position: { x: 155 * Math.cos(angle), y: 84 * Math.sin(angle) },
        };
      }),
      ...visibleEdges.map((edge, index) => ({
        data: { id: "edge-" + index, source: edge.source_strain, target: edge.target_strain,
          color: relationColors[edge.interaction_type], label: mode === "exchange" ? "接口 " + edge.metabolite : "" },
        classes: edge.interaction_type,
      })),
    ];
    const style: StylesheetJson = [
      { selector: "node", style: { "background-color": "data(color)", "border-width": 4, "border-color": "#fff",
        width: 38, height: 38, label: "data(label)", "font-size": 13, color: "#20314a",
        "font-weight": 600, "text-valign": "bottom", "text-margin-y": 5, "text-background-color": "#f7fafc",
        "text-background-opacity": 0.9, "text-background-padding": "2px" } },
      { selector: "edge", style: { width: 2.6, "curve-style": "bezier", "line-color": "data(color)",
        "target-arrow-color": "data(color)", label: "data(label)", "font-size": 12,
        "text-background-color": "#f7fafc", "text-background-opacity": 1, "text-background-padding": "4px" } },
      { selector: "edge.exchange", style: { "target-arrow-shape": "triangle", "arrow-scale": 1.2 } },
      ...Object.entries(patterns).map(([type, pattern]) => ({ selector: "edge." + type, style: { "line-style": pattern } })),
      { selector: ":selected", style: { "border-color": "#142644", "line-color": "#142644" } },
    ];
    const graph = cytoscape({ container: canvas.current, elements, style,
      layout: { name: "preset", fit: true, padding: 65 },
      minZoom: 0.35, maxZoom: 3,
    });
    graph.on("tap", "node", (event) => {
      const member = members.find((m) => m.strain_id === event.target.id());
      if (member) setSelection({ member });
    });
    graph.on("tap", "edge", (event) => {
      const edge = visibleEdges[Number(event.target.id().slice(5))];
      if (edge) setSelection({ edge });
    });
    graph.on("tap", (event) => { if (event.target === graph) setSelection(null); });
    const resize = new ResizeObserver(() => { graph.resize(); graph.fit(undefined, 65); });
    resize.observe(canvas.current);
    return () => { resize.disconnect(); graph.destroy(); };
  }, [plan, mode, relation]);

  return <div className="panel network-panel">
    <div className="panel-head"><div><h2>群落关系网络</h2><p>点击节点或边，查看角色、关系和计算依据。</p></div><Simulation /></div>
    <div className="network-options">
      <div className="segments" aria-label="网络视图">
        <button className={mode === "all" ? "selected" : ""} onClick={() => { setMode("all"); setRelation(""); setSelection(null); }}>互作网络</button>
        <button className={mode === "exchange" ? "selected" : ""} onClick={() => { setMode("exchange"); setRelation(""); setSelection(null); }}>接口交换图</button>
      </div>
      <span className="muted">{plan.members.length} 个节点 · {edges.length} 条边</span>
    </div>
    <div className="network-canvas" ref={canvas} aria-label="模拟群落关系图" />
    <div className="network-legend">
      {Object.entries(relations).map(([type, label]) => <button key={type} aria-pressed={relation === type}
        disabled={mode === "exchange" && type !== "exchange"}
        onClick={() => { setSelection(null); setRelation(relation === type ? "" : type as Relation); }}>
        <i style={{ borderTopColor: relationColors[type as Relation], borderTopStyle: patterns[type as Relation] }} />{label}
      </button>)}
    </div>
    <div className="graph-inspector">
      {selection && "member" in selection ? <>
        <strong>{selection.member.name} · {selection.member.strain_id}</strong>
        <span>{selection.member.role} · 模拟权重 {Math.round(selection.member.weight * 100)}%</span>
        <button className="text-button" onClick={() => onMember(selection.member.strain_id)}>查看完整档案</button>
      </> : selection && "edge" in selection ? <>
        <strong>{selection.edge.source_strain} {selection.edge.interaction_type === "exchange" ? "→" : "—"} {selection.edge.target_strain} · {relations[selection.edge.interaction_type]}</strong>
        <span>{selection.edge.metabolite ? "抽象接口 " + selection.edge.metabolite + "。": ""}{selection.edge.evidence}</span>
        <span className="muted">证据来源为内置模拟样本和规则。背景文献见任务报告。</span>
      </> : <span className="muted">点击图中的元素，或从下方选择节点与边。</span>}
      <details><summary>节点与边列表</summary><div className="graph-items">
        {plan.members.map((member) => <button key={member.strain_id} onClick={() => setSelection({ member })}>{member.name}</button>)}
        {edges.map((edge, index) => <button key={index} onClick={() => setSelection({ edge })}>
          {edge.source_strain} · {edge.target_strain} · {relations[edge.interaction_type]}
        </button>)}
      </div></details>
    </div>
  </div>;
}
