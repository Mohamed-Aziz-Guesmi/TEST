import { useEffect, useMemo, useState } from "react";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  Ban,
  CheckCircle2,
  ChevronDown,
  Download,
  Loader2,
  Play,
  RotateCcw,
} from "lucide-react";
import {
  ApiValidationError,
  postCalculateVariant,
  postResetVariant,
  triggerZipExport,
} from "../api";
import type { AppStatePayload, RawData, ValidationErrorItem } from "../types";

interface CompareViewProps {
  state: AppStatePayload;
  onStateUpdated: (next: AppStatePayload) => void;
  onGoToPlanning: () => void;
}

type PreciseTab = "maintenance" | "periods" | "workloads";
type ChartMetric = "power" | "cost";

function cloneData(d: RawData): RawData {
  return {
    period_duration_hours: d.period_duration_hours || 1,
    servers: d.servers.map((r) => ({ ...r })),
    periods: d.periods.map((r) => ({ ...r })),
    workloads: d.workloads.map((r) => ({ ...r })),
    allocation_preferences: d.allocation_preferences.map((r) => ({ ...r })),
  };
}

function validateVariantClient(v: RawData): ValidationErrorItem[] {
  const errs: ValidationErrorItem[] = [];
  v.servers.forEach((s, idx) => {
    if (!Number.isFinite(s.maintenance_periods) || s.maintenance_periods < 0 || !Number.isInteger(s.maintenance_periods)) {
      errs.push({
        file: "",
        table: "Maintenance des serveurs",
        row: idx + 1,
        row_id: s.server_id,
        field: "Durée de maintenance (périodes)",
        message: "Doit être un entier supérieur ou égal à 0.",
      });
    }
  });
  v.periods.forEach((p, idx) => {
    if (!Number.isFinite(p.electricity_price_dt_kwh) || p.electricity_price_dt_kwh < 0) {
      errs.push({
        file: "",
        table: "Périodes",
        row: idx + 1,
        row_id: p.period_id,
        field: "Tarif (DT/kWh)",
        message: "Doit être un nombre supérieur ou égal à 0.",
      });
    }
    if (
      !Number.isFinite(p.max_parallel_maintenance) ||
      p.max_parallel_maintenance < 0 ||
      !Number.isInteger(p.max_parallel_maintenance)
    ) {
      errs.push({
        file: "",
        table: "Périodes",
        row: idx + 1,
        row_id: p.period_id,
        field: "Max. maintenances simultanées",
        message: "Doit être un entier supérieur ou égal à 0.",
      });
    }
  });
  v.workloads.forEach((w, idx) => {
    if (!Number.isFinite(w.cpu_demand) || w.cpu_demand < 0) {
      errs.push({
        file: "",
        table: "Demandes CPU",
        row: idx + 1,
        row_id: `${w.workload_id} / ${w.period_id}`,
        field: "Demande CPU (cœurs)",
        message: "Doit être un nombre supérieur ou égal à 0.",
      });
    }
  });
  return errs;
}

function formatAxisCost(val: number): string {
  return `${val.toFixed(3).replace(".", ",")} DT`;
}

export function CompareView({
  state,
  onStateUpdated,
  onGoToPlanning,
}: CompareViewProps) {
  const cmp = state.comparison;
  const refData = state.rawData;

  const [variantDraft, setVariantDraft] = useState<RawData>(() => cloneData(refData));
  const [preciseTab, setPreciseTab] = useState<PreciseTab>("maintenance");
  const [demandPct, setDemandPct] = useState<number>(0);
  const [pricePct, setPricePct] = useState<number>(0);
  const [globalMaxPar, setGlobalMaxPar] = useState<string>("");

  const [chartMetric, setChartMetric] = useState<ChartMetric>("power");
  const [focusedPeriodIdx, setFocusedPeriodIdx] = useState<number | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);

  const [busy, setBusy] = useState(false);
  const [apiError, setApiError] = useState("");
  const [serverErrors, setServerErrors] = useState<ValidationErrorItem[]>([]);

  // Réinitialiser la copie de variante quand le scénario de référence change
  const refSignature = JSON.stringify(refData);
  useEffect(() => {
    setVariantDraft(cloneData(refData));
    setDemandPct(0);
    setPricePct(0);
    setGlobalMaxPar("");
    setApiError("");
    setServerErrors([]);
  }, [refSignature]);

  const clientErrors = useMemo(() => validateVariantClient(variantDraft), [variantDraft]);
  const allErrors = serverErrors.length > 0 ? serverErrors : clientErrors;

  const periodIds = useMemo(() => refData.periods.map((p) => p.period_id), [refData.periods]);
  const workloadIds = useMemo(() => {
    const out: string[] = [];
    const seen = new Set<string>();
    for (const w of refData.workloads) {
      if (!seen.has(w.workload_id)) {
        seen.add(w.workload_id);
        out.push(w.workload_id);
      }
    }
    return out;
  }, [refData.workloads]);

  // Index rapide des valeurs de référence pour signaler toute valeur modifiée
  const refMaintMap = useMemo(
    () => new Map(refData.servers.map((s) => [s.server_id, s.maintenance_periods])),
    [refData.servers]
  );
  const refPeriodMap = useMemo(
    () => new Map(refData.periods.map((p) => [p.period_id, p])),
    [refData.periods]
  );
  const refDemandMap = useMemo(
    () => new Map(refData.workloads.map((w) => [`${w.workload_id}__${w.period_id}`, w.cpu_demand])),
    [refData.workloads]
  );

  const modifiedCount = useMemo(() => {
    let count = 0;
    for (const s of variantDraft.servers) {
      if (s.maintenance_periods !== refMaintMap.get(s.server_id)) count++;
    }
    for (const p of variantDraft.periods) {
      const rp = refPeriodMap.get(p.period_id);
      if (!rp) continue;
      if (Math.abs(p.electricity_price_dt_kwh - rp.electricity_price_dt_kwh) > 1e-9) count++;
      if (p.max_parallel_maintenance !== rp.max_parallel_maintenance) count++;
    }
    for (const w of variantDraft.workloads) {
      const rd = refDemandMap.get(`${w.workload_id}__${w.period_id}`);
      if (rd !== undefined && Math.abs(w.cpu_demand - rd) > 1e-9) count++;
    }
    return count;
  }, [variantDraft, refMaintMap, refPeriodMap, refDemandMap]);

  const mutateVariant = (updater: (prev: RawData) => RawData) => {
    setVariantDraft((prev) => updater(prev));
    setApiError("");
    setServerErrors([]);
  };

  const applyDemandPercent = () => {
    if (!Number.isFinite(demandPct)) return;
    const factor = 1 + demandPct / 100;
    if (factor < 0) {
      setApiError("Une baisse supérieure à 100 % donnerait des demandes négatives.");
      return;
    }
    mutateVariant((v) => ({
      ...v,
      workloads: v.workloads.map((w) => ({
        ...w,
        cpu_demand: Number((w.cpu_demand * factor).toFixed(3)),
      })),
    }));
  };

  const applyPricePercent = () => {
    if (!Number.isFinite(pricePct)) return;
    const factor = 1 + pricePct / 100;
    if (factor < 0) {
      setApiError("Une baisse supérieure à 100 % donnerait des tarifs négatifs.");
      return;
    }
    mutateVariant((v) => ({
      ...v,
      periods: v.periods.map((p) => ({
        ...p,
        electricity_price_dt_kwh: Number((p.electricity_price_dt_kwh * factor).toFixed(4)),
      })),
    }));
  };

  const applyGlobalCap = () => {
    if (globalMaxPar.trim() === "") return;
    const num = Number(globalMaxPar);
    if (!Number.isInteger(num) || num < 0) {
      setApiError("Le plafond global d’arrêts simultanés doit être un entier supérieur ou égal à 0.");
      return;
    }
    mutateVariant((v) => ({
      ...v,
      periods: v.periods.map((p) => ({ ...p, max_parallel_maintenance: num })),
    }));
  };

  const handleResetVariant = async () => {
    setVariantDraft(cloneData(refData));
    setDemandPct(0);
    setPricePct(0);
    setGlobalMaxPar("");
    setApiError("");
    setServerErrors([]);
    try {
      const next = await postResetVariant();
      onStateUpdated(next);
    } catch {
      // ignore
    }
  };

  const handleCompare = async () => {
    if (busy || clientErrors.length > 0) return;
    setBusy(true);
    setApiError("");
    setServerErrors([]);
    try {
      const next = await postCalculateVariant(variantDraft);
      onStateUpdated(next);
    } catch (err) {
      if (err instanceof ApiValidationError) {
        setApiError(err.message);
        setServerErrors(err.errors);
      } else {
        setApiError(err instanceof Error ? err.message : "Erreur lors du calcul de la variante.");
      }
    } finally {
      setBusy(false);
    }
  };

  // Garde avant premier calcul de la référence (une référence infaisable reste utilisable)
  if (!cmp.has_reference_results) {
    return (
      <div className="flex flex-col gap-6">
        <div className="border-b border-[#DDE4EE] pb-5">
          <h1 className="text-[clamp(1.75rem,2.6vw,2.25rem)] font-semibold tracking-[-0.035em] leading-[1.08] text-[#0B1220]">
            Comparer les scénarios
          </h1>
        </div>
        <div className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-2xl px-6 py-14 flex flex-col items-center text-center gap-4">
          <p className="text-[18px] font-semibold text-[#0B1220] max-w-[48ch]">
            Calculez d’abord votre planning de référence pour créer une variante
          </p>
          <p className="text-[15px] text-[#475569] max-w-[54ch]">
            Une fois le premier calcul exécuté (même si la référence est infaisable), vous pourrez modifier une copie indépendante et comparer les résultats.
          </p>
          <button
            type="button"
            onClick={onGoToPlanning}
            className="focus-ring mt-2 inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-[15px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer"
          >
            <span>Ouvrir Mon planning</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    );
  }

  const periodBars = cmp.period_bars ?? [];
  const maxScale =
    chartMetric === "power" ? cmp.max_bar_power || 400 : cmp.max_bar_cost || 0.1;
  const chartMinWidth = Math.max(540, periodBars.length * 124);

  return (
    <div className="flex flex-col gap-6">
      {/* En-tête */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-3 border-b border-[#DDE4EE] pb-5">
        <div className="max-w-[68ch]">
          <h1 className="text-[clamp(1.75rem,2.6vw,2.25rem)] font-semibold tracking-[-0.035em] leading-[1.08] text-[#0B1220]">
            Comparer les scénarios
          </h1>
          <p className="mt-1.5 text-[15px] text-[#475569]">
            Référence active : <strong className="font-semibold text-[#0B1220]">{state.scenarioName}</strong> ({state.originLabel}). La référence reste intacte pendant vos essais.
          </p>
        </div>
        <button
          type="button"
          onClick={handleResetVariant}
          className="focus-ring inline-flex items-center gap-1.5 text-[14px] font-medium text-[#475569] hover:text-[#0B1220] transition-colors duration-150 cursor-pointer self-start md:self-auto"
        >
          <RotateCcw className="w-4 h-4" />
          <span>Réinitialiser la variante</span>
        </button>
      </div>

      {/* Directement sous le titre : « Créer une variante » en 2 sections verticales */}
      <section className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-2xl p-5 sm:p-6 flex flex-col gap-6">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-[#0B1220]">
            Créer une variante
          </h2>
          <span className="text-[13px] text-[#475569] tabular-nums">
            {modifiedCount === 0
              ? "Aucune valeur modifiée par rapport à la référence"
              : `${modifiedCount} valeur${modifiedCount > 1 ? "s" : ""} modifiée${modifiedCount > 1 ? "s" : ""} par rapport à la référence`}
          </span>
        </div>

        {/* Section 1 : Modifier des valeurs précises (3 onglets dans l'ordre validé) */}
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-[16px] font-semibold text-[#0B1220]">
              1. Modifier des valeurs précises
            </h3>
            <div
              role="tablist"
              aria-label="Valeurs précises de la variante"
              className="inline-flex flex-wrap rounded-lg bg-[#F1F5F9] p-1 border border-[#DDE4EE] gap-0.5"
            >
              {(
                [
                  ["maintenance", "Maintenance des serveurs"],
                  ["periods", "Périodes"],
                  ["workloads", "Demandes CPU"],
                ] as [PreciseTab, string][]
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={preciseTab === id}
                  onClick={() => setPreciseTab(id)}
                  className={`focus-ring px-3 py-1.5 rounded-md text-[13px] font-medium transition-colors duration-150 cursor-pointer ${
                    preciseTab === id
                      ? "bg-[#FFFFFF] text-[#0B1220] shadow-xs"
                      : "text-[#475569] hover:text-[#0B1220]"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Onglet 1 : Maintenance des serveurs (2 colonnes) */}
          {preciseTab === "maintenance" && (
            <div className="overflow-x-auto border border-[#DDE4EE] rounded-lg">
              <table className="w-full text-[14px] text-left">
                <thead className="bg-[#F8FAFC] text-[13px] text-[#475569] border-b border-[#DDE4EE]">
                  <tr>
                    <th className="py-2.5 px-4 font-medium">Serveur</th>
                    <th className="py-2.5 px-4 font-medium text-right">
                      Durée de maintenance (périodes)
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF1F7]">
                  {variantDraft.servers.map((srv, idx) => {
                    const refVal = refMaintMap.get(srv.server_id);
                    const changed = refVal !== undefined && srv.maintenance_periods !== refVal;
                    return (
                      <tr key={srv.server_id} className={changed ? "bg-[#EAF2FA]/60" : ""}>
                        <td className="py-2.5 px-4 font-semibold text-[#0B1220]">
                          {srv.server_id}
                        </td>
                        <td className="py-2.5 px-4 text-right">
                          <div className="inline-flex items-center gap-3 justify-end">
                            {changed && (
                              <span className="text-[13px] text-[#0E4D92] tabular-nums">
                                Réf. : {refVal}
                              </span>
                            )}
                            <input
                              type="number"
                              min={0}
                              step={1}
                              aria-label={`Durée de maintenance ${srv.server_id}`}
                              value={srv.maintenance_periods}
                              onChange={(e) => {
                                const val = Number(e.target.value);
                                mutateVariant((v) => ({
                                  ...v,
                                  servers: v.servers.map((s, i) =>
                                    i === idx ? { ...s, maintenance_periods: val } : s
                                  ),
                                }));
                              }}
                              className={`focus-ring w-24 text-right tabular-nums rounded-md px-2.5 py-1 text-[14px] border ${
                                changed
                                  ? "border-[#0E4D92] bg-[#FFFFFF] font-semibold text-[#0A3666]"
                                  : "border-[#CBD5E1] bg-[#FFFFFF]"
                              }`}
                            />
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* Onglet 2 : Périodes (tarif DT/kWh + max maintenances simultanées) */}
          {preciseTab === "periods" && (
            <div className="overflow-x-auto border border-[#DDE4EE] rounded-lg">
              <table className="w-full text-[14px] text-left">
                <thead className="bg-[#F8FAFC] text-[13px] text-[#475569] border-b border-[#DDE4EE]">
                  <tr>
                    <th className="py-2.5 px-4 font-medium">Période</th>
                    <th className="py-2.5 px-4 font-medium text-right">Tarif (DT/kWh)</th>
                    <th className="py-2.5 px-4 font-medium text-right">
                      Max. maintenances simultanées
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF1F7]">
                  {variantDraft.periods.map((per, idx) => {
                    const rp = refPeriodMap.get(per.period_id);
                    const priceChanged =
                      rp !== undefined &&
                      Math.abs(per.electricity_price_dt_kwh - rp.electricity_price_dt_kwh) > 1e-9;
                    const capChanged =
                      rp !== undefined &&
                      per.max_parallel_maintenance !== rp.max_parallel_maintenance;
                    return (
                      <tr
                        key={per.period_id}
                        className={priceChanged || capChanged ? "bg-[#EAF2FA]/50" : ""}
                      >
                        <td className="py-2.5 px-4 font-semibold text-[#0B1220]">
                          {per.period_id}
                        </td>
                        <td className="py-2.5 px-4 text-right">
                          <div className="inline-flex items-center gap-2.5 justify-end">
                            {priceChanged && rp && (
                              <span className="text-[13px] text-[#0E4D92] tabular-nums">
                                Réf. : {rp.electricity_price_dt_kwh}
                              </span>
                            )}
                            <input
                              type="number"
                              min={0}
                              step={0.01}
                              aria-label={`Tarif ${per.period_id}`}
                              value={per.electricity_price_dt_kwh}
                              onChange={(e) => {
                                const val = Number(e.target.value);
                                mutateVariant((v) => ({
                                  ...v,
                                  periods: v.periods.map((p, i) =>
                                    i === idx ? { ...p, electricity_price_dt_kwh: val } : p
                                  ),
                                }));
                              }}
                              className={`focus-ring w-28 text-right tabular-nums rounded-md px-2.5 py-1 text-[14px] border ${
                                priceChanged
                                  ? "border-[#0E4D92] bg-[#FFFFFF] font-semibold text-[#0A3666]"
                                  : "border-[#CBD5E1] bg-[#FFFFFF]"
                              }`}
                            />
                          </div>
                        </td>
                        <td className="py-2.5 px-4 text-right">
                          <div className="inline-flex items-center gap-2.5 justify-end">
                            {capChanged && rp && (
                              <span className="text-[13px] text-[#0E4D92] tabular-nums">
                                Réf. : {rp.max_parallel_maintenance}
                              </span>
                            )}
                            <input
                              type="number"
                              min={0}
                              step={1}
                              aria-label={`Max. maintenances simultanées ${per.period_id}`}
                              value={per.max_parallel_maintenance}
                              onChange={(e) => {
                                const val = Number(e.target.value);
                                mutateVariant((v) => ({
                                  ...v,
                                  periods: v.periods.map((p, i) =>
                                    i === idx ? { ...p, max_parallel_maintenance: val } : p
                                  ),
                                }));
                              }}
                              className={`focus-ring w-24 text-right tabular-nums rounded-md px-2.5 py-1 text-[14px] border ${
                                capChanged
                                  ? "border-[#0E4D92] bg-[#FFFFFF] font-semibold text-[#0A3666]"
                                  : "border-[#CBD5E1] bg-[#FFFFFF]"
                              }`}
                            />
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* Onglet 3 : Demandes CPU (matrice tâche × période, cellules modifiées visibles) */}
          {preciseTab === "workloads" && (
            <div className="overflow-x-auto border border-[#DDE4EE] rounded-lg">
              <table className="w-full text-[14px] text-left">
                <thead className="bg-[#F8FAFC] text-[13px] text-[#475569] border-b border-[#DDE4EE]">
                  <tr>
                    <th className="py-2.5 px-4 font-medium">Tâche (cœurs)</th>
                    {periodIds.map((pid) => (
                      <th key={pid} className="py-2.5 px-3 font-medium text-right">
                        {pid}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF1F7]">
                  {workloadIds.map((wid) => (
                    <tr key={wid}>
                      <td className="py-2.5 px-4 font-semibold text-[#0B1220] whitespace-nowrap">
                        {wid}
                      </td>
                      {periodIds.map((pid) => {
                        const row = variantDraft.workloads.find(
                          (w) => w.workload_id === wid && w.period_id === pid
                        );
                        const val = row ? row.cpu_demand : 0;
                        const refVal = refDemandMap.get(`${wid}__${pid}`);
                        const changed = refVal !== undefined && Math.abs(val - refVal) > 1e-9;
                        return (
                          <td
                            key={pid}
                            className={`py-2 px-3 text-right align-top ${
                              changed ? "bg-[#EAF2FA]" : ""
                            }`}
                          >
                            <div className="flex flex-col items-end gap-0.5">
                              <input
                                type="number"
                                min={0}
                                step={1}
                                aria-label={`Demande ${wid} en ${pid}`}
                                value={val}
                                onChange={(e) => {
                                  const nextVal = Number(e.target.value);
                                  mutateVariant((v) => ({
                                    ...v,
                                    workloads: v.workloads.map((w) =>
                                      w.workload_id === wid && w.period_id === pid
                                        ? { ...w, cpu_demand: nextVal }
                                        : w
                                    ),
                                  }));
                                }}
                                className={`focus-ring w-20 text-right tabular-nums rounded-md px-2 py-1 text-[14px] border ${
                                  changed
                                    ? "border-[#0E4D92] bg-[#FFFFFF] font-semibold text-[#0A3666]"
                                    : "border-[#CBD5E1] bg-[#FFFFFF]"
                                }`}
                              />
                              {changed && refVal !== undefined && (
                                <span className="text-[13px] text-[#0E4D92] tabular-nums">
                                  Réf. : {refVal}
                                </span>
                              )}
                            </div>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Section 2 : Appliquer un changement global */}
        <div className="border-t border-[#EDF1F7] pt-5 flex flex-col gap-4">
          <h3 className="text-[16px] font-semibold text-[#0B1220]">
            2. Appliquer un changement global
          </h3>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div className="bg-[#F8FAFC] border border-[#DDE4EE] rounded-xl p-4 flex flex-col gap-2.5">
              <label className="text-[13px] font-medium text-[#0B1220]" htmlFor="global-demand-pct">
                Variation des demandes CPU (%)
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="global-demand-pct"
                  type="number"
                  step={5}
                  value={demandPct}
                  onChange={(e) => setDemandPct(Number(e.target.value))}
                  placeholder="+20 ou -10"
                  className="focus-ring flex-1 min-w-0 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-lg px-3 py-1.5 text-[14px]"
                />
                <span className="text-[14px] text-[#475569]">%</span>
                <button
                  type="button"
                  onClick={applyDemandPercent}
                  className="focus-ring px-3 py-1.5 rounded-lg text-[13px] font-semibold bg-[#FFFFFF] border border-[#CBD5E1] text-[#0B1220] hover:border-[#0E4D92] hover:text-[#0E4D92] transition-colors duration-150 cursor-pointer"
                >
                  Appliquer
                </button>
              </div>
              <span className="text-[13px] text-[#475569]">
                Valeur positive pour une hausse, négative pour une baisse.
              </span>
            </div>

            <div className="bg-[#F8FAFC] border border-[#DDE4EE] rounded-xl p-4 flex flex-col gap-2.5">
              <label className="text-[13px] font-medium text-[#0B1220]" htmlFor="global-price-pct">
                Variation des tarifs électriques (%)
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="global-price-pct"
                  type="number"
                  step={5}
                  value={pricePct}
                  onChange={(e) => setPricePct(Number(e.target.value))}
                  placeholder="+50 ou -15"
                  className="focus-ring flex-1 min-w-0 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-lg px-3 py-1.5 text-[14px]"
                />
                <span className="text-[14px] text-[#475569]">%</span>
                <button
                  type="button"
                  onClick={applyPricePercent}
                  className="focus-ring px-3 py-1.5 rounded-lg text-[13px] font-semibold bg-[#FFFFFF] border border-[#CBD5E1] text-[#0B1220] hover:border-[#0E4D92] hover:text-[#0E4D92] transition-colors duration-150 cursor-pointer"
                >
                  Appliquer
                </button>
              </div>
              <span className="text-[13px] text-[#475569]">
                Appliqué à tous les tarifs de la copie variante.
              </span>
            </div>

            <div className="bg-[#F8FAFC] border border-[#DDE4EE] rounded-xl p-4 flex flex-col gap-2.5">
              <label className="text-[13px] font-medium text-[#0B1220]" htmlFor="global-max-par">
                Plafond unique d’arrêts simultanés
              </label>
              <div className="flex items-center gap-2">
                <input
                  id="global-max-par"
                  type="number"
                  min={0}
                  step={1}
                  value={globalMaxPar}
                  onChange={(e) => setGlobalMaxPar(e.target.value)}
                  placeholder="Ex. 1 ou 2"
                  className="focus-ring flex-1 min-w-0 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-lg px-3 py-1.5 text-[14px]"
                />
                <button
                  type="button"
                  onClick={applyGlobalCap}
                  className="focus-ring px-3 py-1.5 rounded-lg text-[13px] font-semibold bg-[#FFFFFF] border border-[#CBD5E1] text-[#0B1220] hover:border-[#0E4D92] hover:text-[#0E4D92] transition-colors duration-150 cursor-pointer"
                >
                  Appliquer
                </button>
              </div>
              <span className="text-[13px] text-[#475569]">
                Fixe le même plafond entier sur toutes les périodes.
              </span>
            </div>
          </div>
        </div>

        {/* Erreurs de validation de la variante */}
        {(apiError || allErrors.length > 0) && (
          <div
            role="alert"
            className="rounded-r-xl border-l-4 border-[#B91C1C] bg-[#FEF2F2] px-4 py-3 text-[14px] text-[#7F1D1D] flex flex-col gap-2"
          >
            <div className="flex items-center gap-2 font-semibold">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{apiError || "Corrigez les valeurs de la variante avant de comparer."}</span>
            </div>
            {allErrors.length > 0 && (
              <ul className="list-disc pl-5 text-[13px] space-y-0.5">
                {allErrors.map((err, i) => (
                  <li key={i}>
                    {err.table}
                    {err.row_id ? ` (${err.row_id})` : ""} · {err.field} : {err.message}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Bouton principal « Comparer » placé directement sous les deux sections */}
        <div className="border-t border-[#EDF1F7] pt-4 flex flex-wrap items-center justify-between gap-3">
          <span className="text-[13px] text-[#475569]">
            Vous pouvez tester une demande supérieure à la capacité : Ordo expliquera pourquoi le planning est impossible.
          </span>
          <button
            type="button"
            disabled={busy || clientErrors.length > 0}
            onClick={handleCompare}
            className="focus-ring inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-[15px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer disabled:opacity-50"
          >
            {busy ? (
              <Loader2 className="w-4 h-4 animate-spin" />
            ) : (
              <Play className="w-4 h-4 fill-current" />
            )}
            <span>{busy ? "Comparaison en cours..." : "Comparer"}</span>
          </button>
        </div>
      </section>

      {/* Présentation des résultats de comparaison */}
      {cmp.has_variant && cmp.has_variant_results && (
        <div className="flex flex-col gap-6">
          {/* 1. Verdict en langage courant + changement concret */}
          <section
            aria-label="Synthèse de la comparaison"
            className={`rounded-r-xl border-l-4 px-5 py-4 flex flex-col lg:flex-row lg:items-start justify-between gap-4 ${
              cmp.banner_kind === "ok"
                ? "bg-[#ECFDF5] border-[#046C4E] text-[#064E3B]"
                : cmp.banner_kind === "infeasible" || cmp.banner_kind === "ref_warn" || cmp.banner_kind === "not_optimal"
                ? "bg-[#FEF5E4] border-[#9A4A06] text-[#5C2B02]"
                : "bg-[#FEF2F2] border-[#B91C1C] text-[#7F1D1D]"
            }`}
          >
            <div className="flex items-start gap-3 min-w-0">
              {cmp.banner_kind === "ok" ? (
                <CheckCircle2 className="w-5 h-5 text-[#046C4E] shrink-0 mt-0.5" />
              ) : cmp.banner_kind === "infeasible" ? (
                <Ban className="w-5 h-5 text-[#9A4A06] shrink-0 mt-0.5" />
              ) : (
                <AlertTriangle className="w-5 h-5 text-[#9A4A06] shrink-0 mt-0.5" />
              )}
              <div className="space-y-1.5">
                <p className="text-[16px] font-semibold">{cmp.banner_title}</p>
                <p className="text-[14px] leading-relaxed">{cmp.banner_message}</p>
                {cmp.concrete_changes && cmp.concrete_changes.length > 0 && (
                  <p className="text-[13px] opacity-90">
                    Changements testés : {cmp.concrete_changes.join(" · ")}
                  </p>
                )}
                {cmp.action_text && (
                  <p className="text-[13px] font-medium opacity-90">{cmp.action_text}</p>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-4 shrink-0 text-[13px] font-semibold">
              <button
                type="button"
                onClick={() => triggerZipExport("reference")}
                className="focus-ring inline-flex items-center gap-1.5 text-[#0B1220] hover:text-[#0E4D92] transition-colors duration-150 cursor-pointer"
              >
                <Download className="w-4 h-4" />
                <span>ZIP référence</span>
              </button>
              <button
                type="button"
                onClick={() => triggerZipExport("variante")}
                className="focus-ring inline-flex items-center gap-1.5 text-[#0E4D92] hover:text-[#0B3D75] transition-colors duration-150 cursor-pointer"
              >
                <Download className="w-4 h-4" />
                <span>ZIP variante</span>
              </button>
            </div>
          </section>

          {/* 2. Graphique par période : Puissance (W) ou Coût (DT) */}
          <section className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3">
                <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-[#0B1220]">
                  {chartMetric === "power"
                    ? "Puissance comparée par période (W)"
                    : "Coût comparé par période (DT)"}
                </h2>
                <div
                  role="tablist"
                  aria-label="Grandeur affichée sur le graphique"
                  className="inline-flex rounded-lg bg-[#F1F5F9] p-1 border border-[#DDE4EE]"
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={chartMetric === "power"}
                    onClick={() => setChartMetric("power")}
                    className={`focus-ring px-3 py-1 rounded-md text-[13px] font-medium cursor-pointer transition-colors duration-150 ${
                      chartMetric === "power"
                        ? "bg-[#FFFFFF] text-[#0B1220] shadow-xs"
                        : "text-[#475569] hover:text-[#0B1220]"
                    }`}
                  >
                    Puissance (W)
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={chartMetric === "cost"}
                    onClick={() => setChartMetric("cost")}
                    className={`focus-ring px-3 py-1 rounded-md text-[13px] font-medium cursor-pointer transition-colors duration-150 ${
                      chartMetric === "cost"
                        ? "bg-[#FFFFFF] text-[#0B1220] shadow-xs"
                        : "text-[#475569] hover:text-[#0B1220]"
                    }`}
                  >
                    Coût (DT)
                  </button>
                </div>
              </div>

              <div className="flex items-center gap-5 text-[13px] text-[#475569]">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-3 h-3 rounded-[2px] bg-[#64748B]" />
                  1. Référence
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-3 h-3 rounded-[2px] bg-[#0E4D92]" />
                  2. Variante
                </span>
              </div>
            </div>

            <div className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl px-4 sm:px-6 py-5 overflow-x-auto">
              {!cmp.any_chart_data ? (
                <p className="py-6 text-center text-[15px] text-[#475569]">
                  Données par période indisponibles : aucun des deux scénarios n’a complété l’étape d’activation des serveurs.
                </p>
              ) : (
                <div
                  style={{ minWidth: `${chartMinWidth}px` }}
                  className="relative h-[220px] flex items-end gap-4 pl-20 pr-3 pt-10 pb-9"
                >
                  {[1, 0.5, 0].map((ratio) => (
                    <div
                      key={ratio}
                      style={{ bottom: `${36 + ratio * 124}px` }}
                      className="pointer-events-none absolute left-0 right-2 flex items-center"
                    >
                      <span className="w-18 shrink-0 text-right pr-2.5 text-[13px] text-[#475569] tabular-nums whitespace-nowrap">
                        {chartMetric === "power"
                          ? `${Math.round(maxScale * ratio)} W`
                          : formatAxisCost(maxScale * ratio)}
                      </span>
                      <div
                        className={`flex-1 h-px ${
                          ratio === 0 ? "bg-[#94A3B8]" : "bg-[#E2E8F0]"
                        }`}
                      />
                    </div>
                  ))}

                  {periodBars.map((bar, idx) => {
                    const refVal = chartMetric === "power" ? bar.ref_power_w : bar.ref_cost_dt;
                    const varVal = chartMetric === "power" ? bar.var_power_w : bar.var_cost_dt;
                    const refLabel =
                      chartMetric === "power" ? bar.ref_power_text : bar.ref_cost_text;
                    const varLabel =
                      chartMetric === "power" ? bar.var_power_text : bar.var_cost_text;

                    const refH =
                      refVal !== null && maxScale > 0
                        ? refVal > 0
                          ? Math.max(8, (refVal / maxScale) * 124)
                          : 0
                        : 0;
                    const varH =
                      varVal !== null && maxScale > 0
                        ? varVal > 0
                          ? Math.max(8, (varVal / maxScale) * 124)
                          : 0
                        : 0;

                    const isHighlighted = focusedPeriodIdx === idx;

                    return (
                      <button
                        key={bar.id}
                        type="button"
                        onMouseEnter={() => setFocusedPeriodIdx(idx)}
                        onMouseLeave={() => setFocusedPeriodIdx(null)}
                        onFocus={() => setFocusedPeriodIdx(idx)}
                        onBlur={() => setFocusedPeriodIdx(null)}
                        aria-label={`Période ${bar.id} : Référence ${refLabel}, Variante ${varLabel}`}
                        className="focus-ring relative flex-1 h-full flex flex-col items-center justify-end rounded-lg cursor-default"
                      >
                        {isHighlighted && (
                          <div
                            role="tooltip"
                            className="pointer-events-none absolute -top-9 z-30 px-2.5 py-1 rounded-md bg-[#0B1220] text-white text-[13px] tabular-nums whitespace-nowrap shadow-sm"
                          >
                            {bar.id} · Réf. : {refLabel} · Var. : {varLabel}
                          </div>
                        )}

                        <div className="relative z-10 flex items-end gap-2 sm:gap-3 h-[124px]">
                          {/* Barre 1 : Référence */}
                          <div className="flex flex-col items-center justify-end h-full">
                            {refVal === null ? (
                              <span className="text-[13px] text-[#64748B] px-1 py-1">Indisp.</span>
                            ) : (
                              <>
                                <span className="text-[13px] text-[#475569] tabular-nums mb-1 whitespace-nowrap">
                                  {refLabel}
                                </span>
                                <motion.div
                                  initial={{ height: 0 }}
                                  animate={{ height: refH }}
                                  transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                                  className="w-8 sm:w-10 rounded-t-[3px] bg-[#64748B]"
                                />
                              </>
                            )}
                          </div>

                          {/* Barre 2 : Variante */}
                          <div className="flex flex-col items-center justify-end h-full">
                            {varVal === null ? (
                              <span className="text-[13px] text-[#64748B] px-1 py-1">Indisp.</span>
                            ) : (
                              <>
                                <span className="text-[13px] font-semibold text-[#0E4D92] tabular-nums mb-1 whitespace-nowrap">
                                  {varLabel}
                                </span>
                                <motion.div
                                  initial={{ height: 0 }}
                                  animate={{ height: varH }}
                                  transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                                  className="w-8 sm:w-10 rounded-t-[3px] bg-[#0E4D92]"
                                />
                              </>
                            )}
                          </div>
                        </div>

                        <span className="absolute -bottom-7 text-[13px] font-semibold text-[#0B1220] tabular-nums">
                          {bar.id}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </section>

          {/* 3. Tableau des totaux (énergie et coût) */}
          <section className="flex flex-col gap-3">
            <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-[#0B1220]">
              Totaux du planning
            </h2>
            <div className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl overflow-x-auto">
              <table className="w-full text-[15px] text-left">
                <thead className="border-b border-[#DDE4EE] text-[13px] text-[#475569] bg-[#F8FAFC]">
                  <tr>
                    <th className="py-2.5 px-4 font-medium">Indicateur</th>
                    <th className="py-2.5 px-4 font-medium text-right">Référence</th>
                    <th className="py-2.5 px-4 font-medium text-right">Variante</th>
                    <th className="py-2.5 px-4 font-medium text-right">Écart</th>
                    <th className="py-2.5 px-4 font-medium text-right">Variation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF1F7]">
                  {(cmp.metrics || []).map((m) => (
                    <tr key={m.key}>
                      <td className="py-3 px-4 font-medium text-[#0B1220]">{m.label}</td>
                      <td className="py-3 px-4 text-right tabular-nums text-[#475569]">
                        {m.ref_text}
                      </td>
                      <td className="py-3 px-4 text-right tabular-nums font-semibold text-[#0B1220]">
                        {m.var_text}
                      </td>
                      <td
                        className={`py-3 px-4 text-right tabular-nums font-semibold ${
                          m.sign === "up"
                            ? "text-[#9A4A06]"
                            : m.sign === "down"
                            ? "text-[#046C4E]"
                            : "text-[#475569]"
                        }`}
                      >
                        {m.delta_text}
                      </td>
                      <td className="py-3 px-4 text-right tabular-nums text-[#475569]">
                        {m.rel_text}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {/* 4. « Détails du calcul » replié par défaut */}
          <section className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl overflow-hidden">
            <button
              type="button"
              aria-expanded={detailsOpen}
              onClick={() => setDetailsOpen((o) => !o)}
              className="focus-ring w-full px-5 py-3.5 flex items-center justify-between text-left hover:bg-[#F8FAFC] transition-colors duration-150 cursor-pointer"
            >
              <span className="text-[15px] font-semibold text-[#0B1220]">
                Détails du calcul
              </span>
              <ChevronDown
                className={`w-4 h-4 text-[#475569] transition-transform duration-150 ${
                  detailsOpen ? "rotate-180" : ""
                }`}
              />
            </button>

            {detailsOpen && (
              <div className="border-t border-[#DDE4EE] overflow-x-auto">
                <table className="w-full text-[14px] text-left">
                  <thead className="bg-[#F8FAFC] text-[13px] text-[#475569] border-b border-[#DDE4EE]">
                    <tr>
                      <th className="py-2.5 px-4 font-medium">Étape</th>
                      <th className="py-2.5 px-4 font-medium">Référence</th>
                      <th className="py-2.5 px-4 font-medium">Variante</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EDF1F7]">
                    {(cmp.statuses || []).map((row) => (
                      <tr key={row.key}>
                        <td className="py-2.5 px-4 font-medium text-[#0B1220]">{row.label}</td>
                        <td className="py-2.5 px-4">
                          <span
                            className={`font-medium ${
                              row.ref_status === "optimal"
                                ? "text-[#046C4E]"
                                : row.ref_status === "infeasible" || row.ref_status === "not_optimal"
                                ? "text-[#9A4A06]"
                                : row.ref_status === "error"
                                ? "text-[#B91C1C]"
                                : "text-[#475569]"
                            }`}
                          >
                            {row.ref_label}
                          </span>
                        </td>
                        <td className="py-2.5 px-4">
                          <span
                            className={`font-medium ${
                              row.var_status === "optimal"
                                ? "text-[#046C4E]"
                                : row.var_status === "infeasible" || row.var_status === "not_optimal"
                                ? "text-[#9A4A06]"
                                : row.var_status === "error"
                                ? "text-[#B91C1C]"
                                : "text-[#475569]"
                            }`}
                          >
                            {row.var_label}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
