import { useApp } from "../store";
import { fmt } from "../units";

/** The four energy paths of one chiller train at the design point:
 *  building air -> chilled water -> refrigerant -> condenser water / outdoor air. */
export function ProcessView() {
  const { state, runs } = useApp();
  const dp = runs.design_point?.results;
  const rc = runs.refrigerant?.results;
  if (!state || !dp) return <p className="muted">Run the design point to draw the process paths with calculated values.</p>;
  const p = state.model.plant;
  const op = dp.operating_point;
  const air = dp.air_side?.[0];
  const n = Math.max(op.n_on, 1);
  const water = p.cooling === "water";
  const absorption = p.chiller_type === "absorption";
  const t = (v: number | null | undefined, d = 1) => (v == null ? "–" : fmt(v, d));
  const A = "var(--s1)", CHW = "#2f7de1", REF = "var(--s5)", CW = "var(--s2)", AIR = "var(--s3)";
  const arrow = (id: string, c: string) => (
    <marker id={id} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0 0L10 5L0 10z" fill={c} /></marker>
  );
  const ln = (d: string, c: string, m: string, dash?: string) => <path d={d} stroke={c} strokeWidth={2.2} fill="none" markerEnd={`url(#${m})`} strokeDasharray={dash} />;
  return (
    <figure className="process">
      <svg viewBox="0 0 980 330" role="img" aria-label="Process paths: building air, chilled water, refrigerant, heat rejection">
        <defs>{arrow("ma", A)}{arrow("mc", CHW)}{arrow("mr", REF)}{arrow("mw", CW)}{arrow("mx", AIR)}</defs>
        {/* building air */}
        <text x={10} y={18} className="ptitle">Building air ({air?.id})</text>
        <rect x={110} y={90} width={70} height={120} rx={4} className="pbox" />
        <text x={145} y={84} textAnchor="middle" className="plabel">Cooling coil</text>
        {ln("M20 70 H90 V110 H108", A, "ma")}
        <text x={20} y={62} className="pval">OA {t(air?.outdoor.db_c)}°C / WB {t(state.model.project.location.design_wb_c)}°C · {fmt((air?.oa_fraction ?? 0) * 100, 0)} %</text>
        {ln("M20 250 H90 V190 H108", A, "ma")}
        <text x={20} y={268} className="pval">RA {t(air?.return.db_c)}°C, {fmt((air?.return.rh ?? 0) * 100, 0)} % RH</text>
        <text x={112} y={224} className="pval">mixed {t(air?.mixed.db_c)}°C</text>
        {ln("M180 200 H270 V220", A, "ma")}
        <text x={186} y={194} className="pval">SA {t(air?.supply.db_c)}°C</text>
        <rect x={240} y={222} width={62} height={44} rx={4} className="pbox" /><text x={271} y={248} textAnchor="middle" className="plabel">Spaces</text>
        {ln("M271 266 V290 H20", A, "ma", "4 3")}
        <text x={115} y={305} className="pval">sensible {fmt(air?.q_sensible_kw ?? 0, 0)} kW · latent {fmt(air?.q_latent_kw ?? 0, 0)} kW · condensate {fmt(air?.moisture_removed_kg_h ?? 0, 1)} kg/h ({air?.wet_coil ? "wet coil, below dew point" : "dry coil"})</text>
        {/* chilled water */}
        <text x={350} y={18} className="ptitle">Chilled water</text>
        {ln(`M415 130 H182`, CHW, "mc")}
        {ln(`M182 170 H415`, CHW, "mc")}
        <text x={330} y={122} className="pval">CHWS {t(op.chws_c)}°C</text>
        <text x={330} y={188} className="pval">CHWR {t(op.chwr_c)}°C</text>
        <text x={330} y={204} className="pval">{fmt(op.chw_flow_m3s * 1000 / n, 1)} L/s per chiller</text>
        {/* refrigerant / absorption */}
        <rect x={418} y={100} width={60} height={100} rx={4} className="pbox" /><text x={448} y={94} textAnchor="middle" className="plabel">Evaporator</text>
        <rect x={628} y={100} width={60} height={100} rx={4} className="pbox" /><text x={658} y={94} textAnchor="middle" className="plabel">{absorption ? "Absorber + condenser" : "Condenser"}</text>
        <text x={500} y={18} className="ptitle">{absorption ? "Absorption cycle (LiBr / water)" : `Refrigerant${rc?.valid ? ` (${rc.fluid})` : ""}`}</text>
        {absorption ? (
          <>
            <rect x={520} y={30} width={86} height={40} rx={4} className="pbox" /><text x={563} y={55} textAnchor="middle" className="plabel">Generator</text>
            <text x={520} y={86} className="pval">heat in {fmt(op.q_gen_kw / n, 0)} kW</text>
            {ln("M478 120 H520 V70", REF, "mr")}{ln("M606 50 H658 V98", REF, "mr")}{ln("M628 180 H478", REF, "mr")}
            <text x={500} y={220} className="pval">solution pump {fmt(op.chiller_kw / n, 1)} kW · COP {fmt(op.cop_chiller, 2)} (thermal)</text>
          </>
        ) : (
          <>
            <circle cx={553} cy={60} r={22} className="pbox" /><text x={553} y={64} textAnchor="middle" className="plabel">Comp.</text>
            <path d="M543 222 l20 0 l-20 18 l20 0 z" className="pbox" /><text x={575} y={236} className="plabel">Exp. valve</text>
            {ln("M478 120 H531", REF, "mr")}{ln("M575 60 H676 V98", REF, "mr")}
            {ln("M658 200 V231 H565", REF, "mr")}{ln("M543 231 H448 V202", REF, "mr")}
            <text x={490} y={100} className="pval">{rc?.valid ? `${fmt(rc.p_evap_kpa, 0)} kPa, ${fmt(rc.t_evap_c, 1)}°C` : "evaporating"}</text>
            <text x={580} y={30} className="pval">{fmt(op.chiller_kw / n, 0)} kW in · COP {fmt(op.cop_chiller, 2)}</text>
            <text x={590} y={120} className="pval">{rc?.valid ? `${fmt(rc.p_cond_kpa, 0)} kPa, ${fmt(rc.t_cond_c, 1)}°C` : ""}</text>
          </>
        )}
        <text x={420} y={260} className="pval">Q evap {fmt(op.delivered_kw / n, 0)} kW → Q cond {fmt(op.q_rej_kw / n, 0)} kW (= Q evap + input{absorption ? " + generator heat" : ""})</text>
        {/* heat rejection */}
        {water ? (
          <>
            <text x={720} y={18} className="ptitle">Condenser water</text>
            <path d="M800 140 l20 -90 h80 l20 90 z" className="pbox" /><text x={860} y={100} textAnchor="middle" className="plabel">Tower</text>
            <rect x={800} y={150} width={120} height={24} rx={3} className="pbox" /><text x={860} y={166} textAnchor="middle" className="plabel">basin</text>
            {ln("M688 120 H760 V60 H818", CW, "mw")}
            {ln("M820 174 V200 H760 V180 H690", CW, "mw")}
            <circle cx={760} cy={200} r={9} className="pbox" />
            <text x={700} y={52} className="pval">{t(op.t_cw_out_c)}°C</text>
            <text x={694} y={218} className="pval">{t(op.t_cw_in_c)}°C · CW pump</text>
            <text x={760} y={240} className="pval">range {t(op.range_k, 2)} K · approach {t(op.approach_k, 2)} K to WB {t(dp.design_wb_c)}°C</text>
            <text x={760} y={256} className="pval">fans {fmt(op.fan_speed * 100, 0)} % · {fmt(op.fan_kw, 1)} kW</text>
            {ln("M930 140 V20", AIR, "mx", "3 3")}<text x={936} y={40} className="pval">moist air</text>
          </>
        ) : (
          <>
            <text x={720} y={18} className="ptitle">Dry air cooling</text>
            <rect x={800} y={80} width={120} height={90} rx={4} className="pbox" /><text x={860} y={128} textAnchor="middle" className="plabel">Condenser coil + fans</text>
            {ln("M960 200 H922", AIR, "mx")}<text x={850} y={216} className="pval">outdoor {t(op.condenser_air_in_c)}°C DB</text>
            {ln("M860 80 V22", AIR, "mx")}<text x={868} y={40} className="pval">exhaust</text>
            {ln("M688 150 H798", REF, "mr")}
            <text x={760} y={240} className="pval">condensing ~{t(op.condenser_air_out_c)}°C</text>
            <text x={760} y={256} className="pval">fan power {op.fan_kw > 0 ? `${fmt(op.fan_kw, 1)} kW (added)` : "inside the chiller power curve"}</text>
          </>
        )}
      </svg>
      <figcaption className="muted small">One chiller train at the design point. Values from the design-point run
        {rc?.valid ? " and the refrigerant-cycle study" : ""}; arrows show the direction of flow in each path.</figcaption>
    </figure>
  );
}
