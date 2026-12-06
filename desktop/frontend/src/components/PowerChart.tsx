import { useState } from "react";
import { motion } from "framer-motion";
import type { PlanningViewModel } from "../types";

interface PowerChartProps {
  vm: PlanningViewModel;
  selectedPeriod: number;
  onSelectPeriod: (periodIdx: number) => void;
}

export function PowerChart({ vm, selectedPeriod, onSelectPeriod }: PowerChartProps) {
  const [activePeriod, setActivePeriod] = useState<number | null>(null);
  const periods = vm.periods;
  const servers = vm.servers;
  const maxPower = vm.chart_max_power || 400;
  const hasPower = vm.has_energy;

  // Largeur minimale dynamique pour garder des axes et libellés lisibles même avec 8+ périodes
  const innerMinWidth = Math.max(520, periods.length * 108);

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-[#0B1220]">
            Puissance par période (W)
          </h2>
          <span className="text-[13px] text-[#475569]">
            Sélectionnez une période pour la mettre en évidence dans le calendrier
          </span>
        </div>

        {hasPower && (
          <div className="flex flex-wrap items-center gap-4 text-[13px] text-[#475569]">
            {servers.map((srv) => (
              <span key={srv.id} className="inline-flex items-center gap-1.5">
                <span
                  className="w-3 h-3 rounded-[2px] shrink-0"
                  style={{ backgroundColor: srv.chart_color }}
                />
                {srv.id}
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl px-4 sm:px-6 py-5 overflow-x-auto">
        {!hasPower ? (
          <div className="py-6 text-center text-[15px] text-[#475569]">
            {vm.has_results
              ? "Puissance par période indisponible : l’étape « Choisir les serveurs à allumer » n’a pas abouti."
              : "Lancez le calcul pour afficher la puissance appelée par période."}
          </div>
        ) : (
          <div
            style={{ minWidth: `${innerMinWidth}px` }}
            className="relative h-[204px] flex items-end gap-3 sm:gap-5 pl-16 pr-3 pt-10 pb-10"
          >
            {[1, 0.5, 0].map((ratio) => (
              <div
                key={ratio}
                style={{ bottom: `${40 + ratio * 116}px` }}
                className="pointer-events-none absolute left-0 right-2 flex items-center"
              >
                <span className="w-14 shrink-0 text-right pr-2.5 text-[13px] text-[#475569] tabular-nums whitespace-nowrap">
                  {Math.round(maxPower * ratio)} W
                </span>
                <div
                  className={`flex-1 h-px ${
                    ratio === 0 ? "bg-[#94A3B8]" : "bg-[#E2E8F0]"
                  }`}
                />
              </div>
            ))}

            {periods.map((period) => {
              const isSelected = selectedPeriod === period.index;
              const isFocusedOrHovered = activePeriod === period.index;
              const pw = period.total_power_w;
              const barHeightPx =
                pw !== null && maxPower > 0
                  ? pw > 0
                    ? Math.max(10, (pw / maxPower) * 116)
                    : 0
                  : 0;

              return (
                <button
                  key={period.id}
                  type="button"
                  onClick={() => onSelectPeriod(period.index)}
                  onMouseEnter={() => setActivePeriod(period.index)}
                  onMouseLeave={() => setActivePeriod(null)}
                  onFocus={() => setActivePeriod(period.index)}
                  onBlur={() => setActivePeriod(null)}
                  aria-label={`Période ${period.id}, puissance totale ${period.total_power_text}, coût ${period.total_cost_text}`}
                  className="focus-ring relative flex-1 h-full flex flex-col items-center justify-end cursor-pointer rounded-lg"
                >
                  {isSelected && (
                    <motion.span
                      layoutId="chart-period-highlight"
                      transition={{ type: "spring", stiffness: 400, damping: 32 }}
                      className="pointer-events-none absolute -inset-x-1 -top-6 -bottom-8 rounded-lg bg-[#EAF2FA]/80 border border-[#0E4D92]/50"
                    />
                  )}

                  {isFocusedOrHovered && (
                    <div
                      role="tooltip"
                      className="pointer-events-none absolute -top-9 z-30 px-2.5 py-1 rounded-md bg-[#0B1220] text-white text-[13px] tabular-nums whitespace-nowrap shadow-sm"
                    >
                      {period.segments.length > 0
                        ? `${period.id} : ${period.segments.map((s) => `${s.server_id} ${s.power_text}`).join(" · ")} (${period.total_cost_text})`
                        : `${period.id} : ${period.total_power_text}`}
                    </div>
                  )}

                  <span
                    className={`relative z-10 mb-1.5 text-[13px] font-semibold tabular-nums whitespace-nowrap transition-colors duration-150 ${
                      isSelected ? "text-[#0E4D92]" : "text-[#0B1220]"
                    }`}
                  >
                    {period.total_power_text}
                  </span>

                  <div
                    className="relative z-10 w-[58%] max-w-[84px] flex flex-col justify-end gap-[2px]"
                    style={{ height: `${barHeightPx}px` }}
                  >
                    {period.segments.map((seg) => {
                      const segH =
                        pw && pw > 0
                          ? Math.max(5, (seg.power_w / pw) * barHeightPx)
                          : 0;
                      return (
                        <motion.div
                          key={`${period.id}-${seg.server_id}`}
                          initial={{ height: 0, opacity: 0.6 }}
                          animate={{ height: segH, opacity: 1 }}
                          transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                          className="w-full rounded-[3px]"
                          style={{
                            backgroundColor: isSelected ? "#0E4D92" : seg.color,
                          }}
                        />
                      );
                    })}
                  </div>

                  <div className="absolute -bottom-8 flex flex-col items-center z-10 whitespace-nowrap leading-tight">
                    <span
                      className={`text-[13px] font-semibold tabular-nums ${
                        isSelected ? "text-[#0E4D92]" : "text-[#0B1220]"
                      }`}
                    >
                      {period.id}
                    </span>
                    <span className="text-[13px] text-[#475569] tabular-nums">
                      {period.total_cost_text}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
