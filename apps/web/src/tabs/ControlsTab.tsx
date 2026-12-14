import { NumField, Section, Segmented, Select } from "../components/Fields";

/** Editable setpoints, staging thresholds and delays used by the annual and dynamic simulations. */
export function ControlsTab() {
  return (
    <>
      <Section title="Setpoints">
        <NumField path="controls.chws_setpoint_c" label="CHW supply setpoint (blank = design)" unit="degC" hint="Chillers control their leaving water to this value." />
        <NumField path="controls.cws_setpoint_c" label="Condenser water setpoint (blank = design)" unit="degC" hint="Tower fans modulate to hold it." />
        <NumField path="controls.min_ecwt_c" label="Minimum condenser water to chillers" unit="degC" hint="A tower bypass holds this when the tower would overcool." />
        <NumField path="controls.dp_setpoint_kpa" label="Index DP setpoint (blank = coil + valve + branch)" unit="kPa" hint="Variable-speed CHW pumps hold this across the last AHU." />
        <NumField path="controls.supply_air_c" label="AHU supply-air setpoint" unit="degC" hint="Coil valves modulate on supply-air temperature." />
      </Section>
      <Section title="Staging">
        <NumField path="controls.stage_up_plr" label="Stage up above" unit="%" scale={100} hint="Running chillers' part-load ratio (or supply 1 K above setpoint)" />
        <NumField path="controls.stage_down_plr" label="Stage down below" unit="%" scale={100} />
        <NumField path="controls.stage_up_delay_s" label="Stage-up delay" unit="s" />
        <NumField path="controls.stage_down_delay_s" label="Stage-down delay" unit="s" />
        <NumField path="controls.chiller_start_delay_s" label="Chiller start delay" unit="s" hint="Start command to compressor running (valves, pumps, pre-lube)." />
        <NumField path="controls.min_run_s" label="Minimum run time" unit="s" />
        <NumField path="controls.min_off_s" label="Minimum off time" unit="s" />
        <NumField path="controls.chiller_ramp_pct_per_min" label="Capacity ramp limit" unit="%/min" />
        <Segmented path="controls.use_standby" label="Standby chillers may run" options={[[false, "No"], [true, "Yes"]]} />
      </Section>
      <Section title="Loops and actuators">
        <NumField path="controls.pump_min_speed" label="Pump minimum speed" unit="%" scale={100} />
        <NumField path="controls.tower_fan_min_speed" label="Tower fan minimum speed" unit="%" scale={100} />
        <NumField path="controls.sensor_tau_s" label="Temperature sensor time constant" unit="s" />
        <NumField path="controls.valve_stroke_s" label="Valve stroke time" unit="s" />
        <Select path="controls.valve_characteristic" label="Coil valve characteristic" options={[["equal_percentage", "Equal percentage"], ["linear", "Linear"]]} />
      </Section>
      <p className="muted small">Control sequences (ASHRAE Guideline 36 style), the points list and alarms arrive in Phase 5 and will read these same values.</p>
    </>
  );
}
