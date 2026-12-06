export type ActiveTab = "needs" | "planning" | "compare";

export type PlanningState =
  | "empty"
  | "ready"
  | "dirty"
  | "computing"
  | "optimal"
  | "infeasible"
  | "not_optimal"
  | "error";

export interface ValidationErrorItem {
  file: string;
  table: string;
  table_key?: string;
  row: number | null;
  row_id: string;
  field: string;
  field_key?: string;
  message: string;
}

export interface ExampleOption {
  filename: string;
  label: string;
  relativePath: string;
}

export interface StepSummaryItem {
  key: "selection" | "scheduling" | "allocation";
  label: string;
  status: string | null;
  status_label: string;
  message: string;
  executed: boolean;
  waiting_previous: boolean;
}

export interface ServerItem {
  index: number;
  id: string;
  capacity: number;
  capacity_text: string;
  power_range_text: string;
  maintenance_periods: number;
  chart_color: string;
}

export interface PeriodSegment {
  server_id: string;
  power_w: number;
  power_text: string;
  cpu_text: string;
  color: string;
}

export interface PeriodItem {
  index: number;
  id: string;
  price_text: string;
  demand: number;
  demand_text: string;
  overloaded: boolean;
  has_power: boolean;
  total_power_w: number | null;
  total_power_text: string;
  total_energy_kwh: number | null;
  total_energy_text: string;
  total_cost_dt: number | null;
  total_cost_text: string;
  segments: PeriodSegment[];
}

export interface TaskAllocation {
  workload_id: string;
  allocated_cpu: number;
  cpu_text: string;
  demand_text: string;
  share_ratio: number;
}

export interface CellItem {
  server_index: number;
  period_index: number;
  server_id: string;
  period_id: string;
  state: "pending" | "blocked" | "maintenance" | "active" | "off";
  state_label: string;
  state_detail_label: string;
  state_explanation: string;
  provisioned_cpu: number;
  cpu_text: string;
  cpu_short_text: string;
  capacity: number;
  capacity_text: string;
  load_ratio: number;
  power_w: number | null;
  power_text: string;
  energy_kwh: number | null;
  energy_text: string;
  cost_dt: number | null;
  cost_text: string;
  period_demand_text: string;
  period_price_text: string;
  period_power_text: string;
  period_energy_text: string;
  period_cost_text: string;
  maint_link_left: boolean;
  maint_link_right: boolean;
  maint_span_start: boolean;
  maint_span_end: boolean;
  maint_span_length: number;
  maint_window_label: string;
  tasks: TaskAllocation[];
  has_tasks: boolean;
}

export interface PlanningViewModel {
  planning_state: PlanningState;
  status_headline: string;
  status_explanation: string;
  status_action: string;
  error_category: "" | "license" | "invalid_data" | "technical";
  is_partial: boolean;
  not_executed_steps: string[];
  steps_summary: StepSummaryItem[];
  has_results: boolean;
  all_optimal: boolean;
  has_energy: boolean;
  has_cost: boolean;
  coverage_value: string;
  coverage_sub: string;
  coverage_state: "idle" | "ok" | "warn" | "infeasible" | "error";
  energy_value: string;
  energy_sub: string;
  cost_value: string;
  cost_sub: string;
  plne_score: number | null;
  pl_score: number | null;
  failure_kind: "" | "infeasible" | "error" | "not_optimal";
  failure_title: string;
  failure_summary: string;
  failure_detail: string;
  failure_step: string;
  servers: ServerItem[];
  periods: PeriodItem[];
  cells: CellItem[][];
  chart_max_power: number;
  chart_max_cost: number;
  total_installed_text: string;
}

export interface RawServerRow {
  server_id: string;
  cpu_capacity: number;
  idle_power_w: number;
  max_power_w: number;
  maintenance_periods: number;
}

export interface RawPeriodRow {
  period_id: string;
  electricity_price_dt_kwh: number;
  max_parallel_maintenance: number;
}

export interface RawWorkloadRow {
  workload_id: string;
  period_id: string;
  cpu_demand: number;
}

export interface RawPreferenceRow {
  server_id: string;
  workload_id: string;
  penalty: number;
}

export interface RawData {
  period_duration_hours: number;
  servers: RawServerRow[];
  periods: RawPeriodRow[];
  workloads: RawWorkloadRow[];
  allocation_preferences: RawPreferenceRow[];
}

export interface ComparisonStatusRow {
  key: string;
  label: string;
  ref_status: string | null;
  ref_label: string;
  ref_message: string;
  var_status: string | null;
  var_label: string;
  var_message: string;
}

export interface ComparisonMetricRow {
  key: string;
  label: string;
  ref_text: string;
  var_text: string;
  delta_text: string;
  rel_text: string;
  sign: "up" | "down" | "neutral";
}

export interface ComparisonPeriodBar {
  id: string;
  ref_has_data: boolean;
  var_has_data: boolean;
  ref_power_w: number | null;
  var_power_w: number | null;
  ref_power_text: string;
  var_power_text: string;
  ref_cost_dt: number | null;
  var_cost_dt: number | null;
  ref_cost_text: string;
  var_cost_text: string;
}

export interface ComparisonModel {
  has_reference_results: boolean;
  has_variant: boolean;
  has_variant_results: boolean;
  ref_optimal: boolean;
  var_optimal: boolean;
  can_compare: boolean;
  any_chart_data?: boolean;
  summary?: string;
  concrete_changes?: string[];
  statuses?: ComparisonStatusRow[];
  metrics?: ComparisonMetricRow[];
  period_bars?: ComparisonPeriodBar[];
  max_bar_power?: number;
  max_bar_cost?: number;
  banner_kind?: string;
  banner_title?: string;
  banner_message?: string;
  action_text?: string;
  ref_vm?: PlanningViewModel;
  var_vm?: PlanningViewModel;
}

export interface AppStatePayload {
  examples: ExampleOption[];
  hasData: boolean;
  dataModified: boolean;
  manualUnvalidated: boolean;
  computing: boolean;
  computingStep: string;
  originKind: string;
  originLabel: string;
  scenarioName: string;
  needsCalculation: boolean;
  pipelineCalls: number;
  rawData: RawData;
  viewModel: PlanningViewModel;
  comparison: ComparisonModel;
}
