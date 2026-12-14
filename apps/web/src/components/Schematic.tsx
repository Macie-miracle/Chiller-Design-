import { useCallback, useEffect, useMemo, useState, type DragEvent } from "react";
import {
  ReactFlow, Background, Controls, MiniMap, Handle, Position, ConnectionMode, MarkerType,
  useNodesState, useReactFlow, ReactFlowProvider, type Node, type Edge, type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useApp } from "../store";
import { convert, fmt } from "../units";
import { Inspector } from "./Inspector";

type EqData = { tag: string; label: string; kind: string; standby?: boolean; sub?: string; width?: number; loop?: string };

const COLORS: Record<string, string> = { chws: "#2f7de1", chwr: "#7a5cd6", cws: "#1f9e6e", cwr: "#e07b26", header: "#888", bypass: "#999" };

function Symbol({ kind }: { kind: string }) {
  const s = { stroke: "currentColor", fill: "none", strokeWidth: 1.6 } as const;
  switch (kind) {
    case "chiller":
      return <svg width="56" height="34" viewBox="0 0 56 34"><rect x="2" y="2" width="52" height="30" rx="4" {...s} /><path d="M8 11h40M8 23h40" {...s} /><circle cx="28" cy="17" r="5" {...s} /></svg>;
    case "pump":
      return <svg width="34" height="34" viewBox="0 0 34 34"><circle cx="17" cy="17" r="14" {...s} /><path d="M10 10l14 7-14 7z" {...s} /></svg>;
    case "tower_bank":
      return <svg width="60" height="38" viewBox="0 0 60 38"><path d="M6 36L12 4h36l6 32z" {...s} /><path d="M18 4v-2h24v2M14 20h32" {...s} /></svg>;
    case "valve":
      return <svg width="34" height="22" viewBox="0 0 34 22"><path d="M2 2l15 9L2 20zM32 2L17 11l15 9z" {...s} /></svg>;
    case "load":
      return <svg width="50" height="34" viewBox="0 0 50 34"><rect x="2" y="2" width="46" height="30" rx="3" {...s} /><path d="M8 8l6 18 6-18 6 18 6-18 6 18" {...s} /></svg>;
    case "ahu":
      return <svg width="56" height="34" viewBox="0 0 56 34"><rect x="2" y="2" width="52" height="30" rx="3" {...s} /><path d="M14 4v26M20 4v26M26 4v26M32 4v26M38 4v26" {...s} strokeWidth={1} /><path d="M44 17h8" {...s} /></svg>;
    case "mcc":
      return <svg width="40" height="30" viewBox="0 0 40 30"><rect x="2" y="2" width="36" height="26" rx="2" {...s} /><path d="M22 6l-6 10h8l-6 10" {...s} /></svg>;
    case "bms":
      return <svg width="40" height="30" viewBox="0 0 40 30"><rect x="2" y="2" width="36" height="26" rx="2" {...s} /><path d="M8 20l6-8 6 5 6-9 6 6" {...s} /></svg>;
    case "decoupler":
      return <svg width="34" height="22" viewBox="0 0 34 22"><path d="M2 11h30M8 5v12M26 5v12" {...s} /></svg>;
    default:
      return null;
  }
}

const H = () => (
  <>
    <Handle id="t" type="source" position={Position.Top} />
    <Handle id="b" type="source" position={Position.Bottom} />
    <Handle id="l" type="source" position={Position.Left} />
    <Handle id="r" type="source" position={Position.Right} />
  </>
);

function EquipNode({ data, selected }: NodeProps<Node<EqData>>) {
  return (
    <div className={`eq ${data.kind} ${data.standby ? "standby" : ""} ${selected ? "sel" : ""}`}>
      <H />
      <Symbol kind={data.kind} />
      <div className="eq-tag">{data.tag}</div>
      {data.sub && <div className="eq-sub">{data.sub}</div>}
    </div>
  );
}

function JunctionNode({ data }: NodeProps<Node<EqData>>) {
  return <div className="junction" title={data.label}><H /></div>;
}

function HeaderNode({ data }: NodeProps<Node<EqData>>) {
  return (
    <div className={`hdr ${data.loop}`} style={{ width: data.width }}>
      <H />
      <span>{data.label}</span>
    </div>
  );
}

const nodeTypes = { equip: EquipNode, header: HeaderNode, junction: JunctionNode };

function layout(comps: any[], plant: any): Record<string, { x: number; y: number }> {
  const chs = comps.filter((c) => c.type === "chiller");
  const n = chs.length;
  const dx = 190;
  const W = Math.max(n * dx, 380);
  const x = (i: number) => 40 + (i - 1) * dx;
  const water = plant.cooling === "water";
  const ps = plant.topology === "primary_secondary";
  const y0 = water ? 0 : -300;
  const pos: Record<string, { x: number; y: number }> = {
    CT: { x: W / 2 - 40, y: y0 }, "HDR-CWR": { x: 0, y: y0 + 100 }, "HDR-CWS": { x: 0, y: y0 + 150 },
    BYP: { x: W + 40, y: 600 }, DEC: { x: W + 40, y: 640 },
    MCC: { x: W + 470, y: 180 }, BMS: { x: W + 470, y: 330 },
  };
  const ahus = comps.filter((c) => c.type === "ahu");
  const yb = ps ? 520 : 470;
  ahus.forEach((a, k) => {
    const y = yb + k * 120;
    pos[`J-S${k + 1}`] = { x: W + 140, y: y + 14 };
    pos[`J-R${k + 1}`] = { x: W + 190, y: y + 64 };
    pos[a.id] = { x: W + 260, y };
  });
  for (let i = 1; i <= n; i++) {
    pos[`CWP-${i}`] = { x: x(i) + 6, y: y0 + 210 };
    pos[`CH-${i}`] = { x: x(i) - 6, y: 330 };
    if (ps) {
      pos[`PCHWP-${i}`] = { x: x(i) + 70, y: 430 };
      pos[`SCHWP-${i}`] = { x: x(i) + 6, y: 600 };
    } else {
      pos[`CHWP-${i}`] = { x: x(i) + 6, y: 620 };
    }
  }
  if (ps) {
    Object.assign(pos, { "HDR-PSUP": { x: 0, y: 520 }, "HDR-SD": { x: 0, y: 720 }, "HDR-PR": { x: 0, y: 780 } });
  } else {
    Object.assign(pos, { "HDR-CHWS": { x: 0, y: 470 }, "HDR-PD": { x: 0, y: 540 }, "HDR-PS": { x: 0, y: 740 } });
  }
  return pos;
}

const k_on = (id: string) => Number(id.split("-")[1] || 0);

function handles(a: { x: number; y: number }, b: { x: number; y: number }): [string, string] {
  const dy = b.y - a.y;
  const dxx = b.x - a.x;
  if (Math.abs(dy) >= 30) return dy > 0 ? ["b", "t"] : ["t", "b"];
  return dxx > 0 ? ["r", "l"] : ["l", "r"];
}

function Flow() {
  const { state, prefs, explain, update, updateMany, runs, select, layers, toggleLayer, simT } = useApp();
  const [animate, setAnimate] = useState(true);
  const [colorBy, setColorBy] = useState<"service" | "velocity">("service");
  const [allLabels, setAllLabels] = useState(false);
  const rf = useReactFlow();
  const data = state?.results.data;
  const model = state?.model;

  const built = useMemo(() => {
    if (!data?.topology?.components) return { nodes: [] as Node[], edges: [] as Edge[] };
    const comps = data.topology.components;
    const pos = { ...layout(comps, model.plant), ...(model.layout?.positions || {}) };
    const n = comps.filter((c: any) => c.type === "chiller").length;
    const width = Math.max(n * 190, 380);
    const pumpBy: Record<string, any> = {};
    for (const p of data.pumps?.list || []) pumpBy[p.tag] = p;
    const hyd = runs.hydraulic?.results;
    const dp = runs.design_point?.results;
    const dyn = runs.dynamic?.results;
    const pipeFlow: Record<string, number> = {};
    const pumpOp: Record<string, any> = {};
    for (const net of [hyd?.chw, hyd?.cw]) {
      if (!net) continue;
      for (const b of net.branches) for (const e of b.elements) if (e.kind === "pipe") pipeFlow[e.id] = b.flow_m3s;
      for (const p of net.pumps) pumpOp[p.tag] = p;
    }
    const coilBy: Record<string, any> = {};
    for (const c of hyd?.chw?.coils || []) coilBy[c.id] = c;
    const op = dp?.operating_point;
    const heat = layers.has("heat"), elec = layers.has("electrical"), ctrl = layers.has("control");
    const nodes: Node[] = comps.map((c: any) => {
      let sub = "";
      if (c.type === "chiller" && data.chillers?.capacity_each_kw) {
        const v = convert(data.chillers.capacity_each_kw, "kW", prefs);
        sub = `${fmt(v.value, 0)} ${v.unit}`;
      }
      if (c.type === "pump" && pumpBy[c.tag]) {
        const h = convert(pumpBy[c.tag].head_m, "m", prefs);
        sub = `${fmt(h.value, 1)} ${h.unit} · ${pumpBy[c.tag].motor_kw} kW`;
      }
      if (c.type === "tower_bank" && data.tower?.q_rej_kw_each) sub = `${data.tower.cells} × ${fmt(data.tower.q_rej_kw_each, 0)} kW`;
      if (c.type === "ahu") {
        const q = (dp?.per_ahu_kw?.[c.id]) ?? data.loads.peak_kw * (c.share || 0);
        const v = convert(q, "kW", prefs);
        sub = `${fmt(v.value, 0)} ${v.unit}`;
        if (coilBy[c.id]) sub += ` · ${fmt(coilBy[c.id].flow_m3s * 1000, 1)} L/s · valve ${fmt(coilBy[c.id].valve_position * 100, 0)} %`;
        if (dyn) {
          const i = Math.min(simT, dyn.trend.t_min.length - 1);
          sub = `valve ${fmt((dyn.trend[`valve_${c.id}`]?.[i] ?? 0) * 100, 0)} % · SA ${fmt(dyn.trend[`sat_${c.id}`]?.[i] ?? 0, 1)} °C`;
        }
      }
      if (c.type === "chiller" && dyn) {
        const i = Math.min(simT, dyn.trend.t_min.length - 1);
        const k = Number(c.id.split("-")[1]);
        sub = k <= dyn.trend.chillers_running[i] ? `running · CHWS ${fmt(dyn.trend.t_supply_c[i], 1)} °C` : "off";
      }
      if (heat && op) {
        if (c.type === "chiller" && k_on(c.id) <= op.n_on) sub += ` · Qe ${fmt(op.delivered_kw / op.n_on, 0)} kW · Qc ${fmt(op.q_rej_kw / op.n_on, 0)} kW`;
        if (c.type === "tower_bank") sub = `rejects ${fmt(op.q_rej_kw, 0)} kW · ${fmt(op.t_cw_out_c ?? 0, 1)}→${fmt(op.t_cw_in_c ?? 0, 1)} °C`;
      }
      if (elec) {
        if (c.type === "chiller" && op) sub += ` · ⚡${fmt(k_on(c.id) <= op.n_on ? op.chiller_kw / op.n_on : 0, 0)} kW`;
        if (c.type === "pump") sub += ` · ⚡${fmt(pumpOp[c.tag]?.elec_kw ?? pumpBy[c.tag]?.elec_kw ?? 0, 1)} kW`;
        if (c.type === "tower_bank" && op) sub += ` · fans ⚡${fmt(op.fan_kw, 1)} kW`;
      }
      if (c.type === "pump" && pumpOp[c.tag]) {
        const pp = pumpOp[c.tag];
        sub = `${fmt(pp.flow_m3s * 1000, 1)} L/s · ${fmt(pp.head_m, 1)} m · ${fmt(pp.speed * 100, 0)} %` + (elec ? ` · ⚡${fmt(pp.elec_kw, 1)} kW` : "");
      }
      return {
        id: c.id, type: c.type === "header" ? "header" : c.type === "junction" ? "junction" : "equip", position: pos[c.id] || { x: 0, y: 0 },
        data: { tag: c.tag, label: c.label, kind: c.type, standby: c.standby, sub, width, loop: c.loop },
        deletable: c.type === "chiller",
      } as Node;
    });
    const vmaxFor = (dn: number) => (dn <= 50 ? 1.2 : dn <= 150 ? 2.0 : dn <= 300 ? 2.7 : 3.0);
    const edges: Edge[] = data.topology.pipes
      .filter((p: any) => p.from !== p.to)
      .map((p: any) => {
        const r = data.pipes[p.id];
        const v = convert(r.velocity, "m/s", prefs);
        let color = COLORS[p.service] || "#888";
        if (colorBy === "velocity") {
          const ratio = Math.min(r.velocity / vmaxFor(r.dn), 1.2);
          color = ratio > 1 ? "#d63a3a" : ratio > 0.8 ? "#e0a326" : "#2ea36b";
        }
        const q = pipeFlow[p.id];
        const rev = q != null && q < -1e-7;
        const src = rev ? p.to : p.from, dst = rev ? p.from : p.to;
        const [sh, th] = handles(pos[src] || { x: 0, y: 0 }, pos[dst] || { x: 0, y: 0 });
        const still = q != null && Math.abs(q) < 1e-7;
        let label = allLabels || /MAIN|BYP|DEC/.test(p.id) ? `DN${r.dn} · ${fmt(v.value, 1)} ${v.unit}` : undefined;
        if (q != null && (allLabels || /MAIN|DEC|AHU/.test(p.id))) label = `${fmt(Math.abs(q) * 1000, 1)} L/s${rev ? " (reversed)" : ""}`;
        if (!layers.has("fluid")) label = undefined;
        return {
          id: p.id, source: src, target: dst, sourceHandle: sh, targetHandle: th, type: "smoothstep",
          animated: animate && !still, hidden: !layers.has("fluid") && !heat,
          label,
          style: { stroke: still ? "#bbb" : color, strokeWidth: 1.5 + Math.min(r.dn / 100, 4), strokeDasharray: still ? "4 4" : undefined },
          labelStyle: { fontSize: 10 }, labelBgPadding: [3, 1] as [number, number],
          markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14 },
        } as Edge;
      });
    const extra: Edge[] = [];
    if (elec) {
      nodes.push({ id: "MCC", type: "equip", position: pos.MCC, data: { tag: "MCC", label: "Motor control centre", kind: "mcc", sub: op ? `plant ⚡${fmt(op.plant_kw, 0)} kW` : "" } } as Node);
      for (const c of comps) if (["chiller", "pump", "tower_bank"].includes(c.type))
        extra.push({ id: `E-${c.id}`, source: "MCC", target: c.id, type: "straight", style: { stroke: "var(--s4)", strokeDasharray: "2 4", strokeWidth: 1.2 } });
    }
    if (ctrl) {
      nodes.push({ id: "BMS", type: "equip", position: pos.BMS, data: { tag: "BMS", label: "Plant controller", kind: "bms", sub: "setpoints + staging" } } as Node);
      const sig: Record<string, string> = { chiller: "CHWS setpoint / enable", pump: "speed (DP)", tower_bank: "fan speed (CW temp)", ahu: "valve (supply-air temp)", valve: "bypass (min flow)" };
      for (const c of comps) if (sig[c.type] && !(c.type === "pump" && c.role === "condenser"))
        extra.push({ id: `C-${c.id}`, source: "BMS", target: c.id, type: "straight", label: allLabels ? sig[c.type] : undefined,
          style: { stroke: "var(--s7)", strokeDasharray: "6 3", strokeWidth: 1 }, labelStyle: { fontSize: 9 } });
    }
    return { nodes, edges: edges.concat(extra) };
  }, [data, model, prefs, animate, colorBy, allLabels, runs, layers, simT]);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  useEffect(() => setNodes(built.nodes), [built.nodes, setNodes]);

  const onNodeClick = useCallback((_: unknown, node: Node) => {
    const t = state?.results.traces || {};
    const kind = (node.data as EqData).kind;
    const pick = (keys: string[]) => keys.find((k) => t[k]);
    let key: string | undefined;
    if (kind === "chiller") key = "chillers.selection";
    if (kind === "pump") {
      const role = state?.results.data.pumps.list.find((p: any) => p.tag === node.id)?.role;
      const first = state?.results.data.pumps.list.find((p: any) => p.role === role)?.tag;
      key = pick([`pumps.${node.id}.shaft_kw`, `pumps.${first}.shaft_kw`]);
    }
    if (kind === "tower_bank") key = "tower.heat_rejection_kw";
    if (kind === "valve") key = "valves.CV-BYP.kv";
    if (node.type === "header") key = `P-${node.id}.size`;
    if (node.id === "MCC" || node.id === "BMS") return;
    select({ kind: "component", id: node.id });
    void key;
  }, [state, select]);

  const onDrop = useCallback((e: DragEvent) => {
    e.preventDefault();
    const what = e.dataTransfer.getData("application/x-chillerdesign");
    if (!model || !what) return;
    if (what === "chiller" && model.plant.n_duty < 8) updateMany([{ path: "plant.n_duty", value: model.plant.n_duty + 1 }], "Added a duty chiller on the schematic");
    if (what === "standby") updateMany([{ path: "plant.redundancy", value: "N+1" }], "Added a standby chiller on the schematic");
  }, [model, updateMany]);

  const onBeforeDelete = useCallback(async ({ nodes: del }: { nodes: Node[] }) => {
    const chillers = del.filter((d) => (d.data as EqData).kind === "chiller");
    if (chillers.length && model) {
      const standby = chillers.some((c) => (c.data as EqData).standby);
      const duty = chillers.length - (standby ? 1 : 0);
      const patches: { path: string; value: unknown }[] = [];
      if (standby) patches.push({ path: "plant.redundancy", value: "N" });
      if (duty) patches.push({ path: "plant.n_duty", value: Math.max(1, model.plant.n_duty - duty) });
      updateMany(patches, "Removed chiller(s) on the schematic");
    }
    return false; // the model, not the canvas, owns the topology
  }, [model, updateMany]);

  return (
    <div className="canvas" onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
      <div className="canvas-tools">
        <div className="palette">
          <span className="muted small">Drag onto the canvas:</span>
          <span className="chip" draggable onDragStart={(e) => e.dataTransfer.setData("application/x-chillerdesign", "chiller")}>+ Duty chiller</span>
          <span className="chip" draggable onDragStart={(e) => e.dataTransfer.setData("application/x-chillerdesign", "standby")}>+ Standby chiller</span>
          <span className="muted small">Select a chiller and press Delete to remove it. Pumps and tower cells follow the chillers.</span>
        </div>
        <div className="palette">
          <label className="small"><input type="checkbox" checked={animate} onChange={(e) => setAnimate(e.target.checked)} /> Animate flow</label>
          <label className="small"><input type="checkbox" checked={allLabels} onChange={(e) => setAllLabels(e.target.checked)} /> All pipe sizes</label>
          <span className="seg small">
            <button className={colorBy === "service" ? "on" : ""} onClick={() => setColorBy("service")}>Colour by temperature</button>
            <button className={colorBy === "velocity" ? "on" : ""} onClick={() => setColorBy("velocity")}>by velocity</button>
          </span>
          <span className="seg small" aria-label="Layers">
            {[["fluid", "Fluid flow"], ["heat", "Heat"], ["electrical", "Electrical"], ["control", "Control"]].map(([k, l]) => (
              <button key={k} className={layers.has(k) ? "on" : ""} aria-pressed={layers.has(k)} onClick={() => toggleLayer(k)}>{l}</button>
            ))}
          </span>
          <button className="small" onClick={() => { update("layout.positions", {}); setTimeout(() => rf.fitView(), 300); }}>Reset layout</button>
        </div>
      </div>
      <ReactFlow
        nodes={nodes} edges={built.edges} nodeTypes={nodeTypes} onNodesChange={onNodesChange}
        connectionMode={ConnectionMode.Loose} nodesConnectable={false} fitView minZoom={0.2}
        onNodeClick={onNodeClick} onEdgeClick={(_, e) => !/^[EC]-/.test(e.id) && select({ kind: "pipe", id: e.id })}
        onNodeDragStop={(_, n) => update(`layout.positions.${n.id}`, { x: Math.round(n.position.x), y: Math.round(n.position.y) })}
        onBeforeDelete={onBeforeDelete} deleteKeyCode={["Delete", "Backspace"]}
        proOptions={{ hideAttribution: false }}
      >
        <Background gap={20} />
        <Controls />
        <MiniMap pannable zoomable />
      </ReactFlow>
      <div className="legend small">
        {colorBy === "service" ? (
          <>
            <span><i style={{ background: COLORS.chws }} /> CHW supply</span>
            <span><i style={{ background: COLORS.chwr }} /> CHW return</span>
            <span><i style={{ background: COLORS.cws }} /> CW supply</span>
            <span><i style={{ background: COLORS.cwr }} /> CW return</span>
          </>
        ) : (
          <>
            <span><i style={{ background: "#2ea36b" }} /> under 80 % of limit</span>
            <span><i style={{ background: "#e0a326" }} /> 80-100 %</span>
            <span><i style={{ background: "#d63a3a" }} /> over limit</span>
          </>
        )}
        {runs.hydraulic && <span>Arrows follow the calculated flow direction (hydraulic run).</span>}
        <span className="muted">Click any pipe or item to inspect it.</span>
      </div>
    </div>
  );
}

export function Schematic() {
  return <ReactFlowProvider><Flow /><Inspector /></ReactFlowProvider>;
}
