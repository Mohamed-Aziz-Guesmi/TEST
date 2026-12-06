import type { KeyboardEvent } from "react";
import { motion } from "framer-motion";
import { Ban, Power, Wrench, Zap } from "lucide-react";
import type { CellItem, PlanningViewModel } from "../types";

interface ScheduleGridProps {
  vm: PlanningViewModel;
  needsCalculation: boolean;
  pipelineCalls: number;
  selectedServer: number;
  selectedPeriod: number;
  detailOpen: boolean;
  onSelectCell: (serverIdx: number, periodIdx: number) => void;
  onSelectPeriod: (periodIdx: number) => void;
  onNavigate: (dRow: number, dCol: number) => void;
}

export function ScheduleGrid({
  vm,
  needsCalculation,
  pipelineCalls,
  selectedServer,
  selectedPeriod,
  detailOpen,
  onSelectCell,
  onSelectPeriod,
  onNavigate,
}: ScheduleGridProps) {
  const periods = vm.periods;
  const servers = vm.servers;
  const cells = vm.cells;
  const colCount = Math.max(periods.length, 1);

  const handleCellKeyDown = (e: KeyboardEvent, sIdx: number, pIdx: number) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      onNavigate(0, 1);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      onNavigate(0, -1);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      onNavigate(1, 0);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      onNavigate(-1, 0);
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onSelectCell(sIdx, pIdx);
    }
  };

  return (
    <section className="w-full flex flex-col flex-1 min-w-0">
      {/* Section header starts directly with h2, plain typographic legend */}
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-2 mb-3">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1 min-w-0">
          <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-[#0B1220]">
            Calendrier d’exploitation
          </h2>
          <span className="text-[13px] text-[#475569]">
            {needsCalculation
              ? "En attente de calcul"
              : "Cliquez sur une case pour voir son détail"}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-[13px] text-[#475569]">
          <span className="inline-flex items-center gap-1.5">
            <Zap className="w-4 h-4 text-[#0E4D92]" />
            Allumé
          </span>
          <span className="inline-flex items-center gap-1.5">
            <Wrench className="w-4 h-4 text-[#9A4A06]" />
            En maintenance
          </span>
          <span className="inline-flex items-center gap-1.5">
            <Power className="w-4 h-4 text-[#475569]" />
            Disponible et éteint
          </span>
        </div>
      </div>

      {/* Horizontal scroll wrapper on narrow mobile screens or many periods so page never overflows */}
      <div className="w-full bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl overflow-x-auto">
        <div
          style={{ minWidth: `${Math.max(840, 160 + colCount * 172)}px` }}
          className="p-3.5 flex flex-col gap-2"
        >
          {/* Column headers (periods) */}
          <div
            className="grid gap-3 pb-2.5 border-b border-[#DDE4EE]"
            style={{ gridTemplateColumns: `140px repeat(${colCount}, minmax(0, 1fr))` }}
          >
            <div className="flex flex-col justify-end">
              <span className="text-[13px] font-semibold text-[#0B1220]">Serveurs</span>
              <span className="text-[13px] text-[#475569] tabular-nums">
                Parc : {vm.total_installed_text}
              </span>
            </div>

            {periods.map((period) => {
              const isPeriodSelected = selectedPeriod === period.index;
              return (
                <button
                  key={period.id}
                  type="button"
                  onClick={() => onSelectPeriod(period.index)}
                  className={`focus-ring rounded-lg px-3 py-2 text-left transition-colors duration-150 cursor-pointer border ${
                    isPeriodSelected
                      ? "bg-[#EAF2FA] border-[#0E4D92]"
                      : period.overloaded
                      ? "bg-[#FEF5E4] border-[#9A4A06]"
                      : "bg-transparent border-transparent hover:bg-[#F1F5F9]"
                  }`}
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <span
                      className={`text-[15px] font-semibold tabular-nums ${
                        isPeriodSelected
                          ? "text-[#0E4D92]"
                          : period.overloaded
                          ? "text-[#9A4A06]"
                          : "text-[#0B1220]"
                      }`}
                    >
                      {period.id}
                    </span>
                    <span className="text-[13px] text-[#475569] tabular-nums">
                      {period.price_text}
                    </span>
                  </div>
                  <div
                    className={`text-[13px] tabular-nums truncate ${
                      period.overloaded ? "text-[#9A4A06] font-semibold" : "text-[#475569]"
                    }`}
                  >
                    Demande : {period.demand_text}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Server rows */}
          <div className="flex flex-col divide-y divide-[#EDF1F7]">
            {servers.map((server, sIdx) => {
              const rowCells: CellItem[] = cells[sIdx] || [];
              const rowSelected = detailOpen && selectedServer === sIdx;

              return (
                <div
                  key={server.id}
                  className="grid gap-3 py-2 first:pt-1 last:pb-1 items-stretch"
                  style={{ gridTemplateColumns: `140px repeat(${colCount}, minmax(0, 1fr))` }}
                >
                  {/* Server row label (clean typographic block, no nested card border) */}
                  <div
                    className={`pr-2 flex flex-col justify-center border-l-2 pl-3 transition-colors duration-150 ${
                      rowSelected ? "border-[#0E4D92]" : "border-transparent"
                    }`}
                  >
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-[15px] font-semibold text-[#0B1220]">
                        {server.id}
                      </span>
                      <span className="text-[13px] text-[#475569] tabular-nums">
                        {server.capacity_text}
                      </span>
                    </div>
                    <div className="text-[13px] text-[#475569] tabular-nums">
                      {server.power_range_text}
                    </div>
                    {server.maintenance_periods > 0 && (
                      <div className="text-[13px] font-medium text-[#9A4A06] tabular-nums">
                        Maint. : {server.maintenance_periods} pér.
                      </div>
                    )}
                  </div>

                  {/* Period cells */}
                  {rowCells.map((cell, pIdx) => {
                    if (cell.state === "maintenance" && cell.maint_link_left) {
                      return null;
                    }

                    // Unified continuous maintenance ribbon across consecutive periods
                    if (cell.state === "maintenance" && cell.maint_span_length > 1) {
                      const spanLen = cell.maint_span_length;
                      const spanCells = rowCells.slice(pIdx, pIdx + spanLen);
                      const anySelected =
                        detailOpen &&
                        selectedServer === sIdx &&
                        selectedPeriod >= pIdx &&
                        selectedPeriod < pIdx + spanLen;

                      return (
                        <div
                          key={`${cell.server_id}-${cell.period_id}-span`}
                          style={{ gridColumn: `span ${spanLen}` }}
                          className={`rounded-lg bg-[#FEF5E4] border transition-colors duration-150 overflow-hidden ${
                            anySelected
                              ? "border-[#0E4D92] ring-2 ring-[#0E4D92]/25"
                              : "border-[#E6B86A]"
                          }`}
                        >
                          <div
                            className="grid h-full"
                            style={{ gridTemplateColumns: `repeat(${spanLen}, minmax(0, 1fr))` }}
                          >
                            {spanCells.map((subCell, offset) => {
                              const subIdx = pIdx + offset;
                              const subSelected =
                                detailOpen &&
                                selectedServer === sIdx &&
                                selectedPeriod === subIdx;
                              return (
                                <button
                                  key={subCell.period_id}
                                  type="button"
                                  onClick={() => onSelectCell(sIdx, subIdx)}
                                  onKeyDown={(e) => handleCellKeyDown(e, sIdx, subIdx)}
                                  aria-label={`${subCell.server_id} ${subCell.period_id}, En maintenance`}
                                  className={`focus-ring h-full px-3.5 py-3 text-left transition-colors duration-150 cursor-pointer flex flex-col justify-between gap-1.5 ${
                                    offset > 0 ? "border-l border-dashed border-[#D69E45]" : ""
                                  } ${
                                    subSelected ? "bg-[#FDE8BE]" : "hover:bg-[#FDEFC8]"
                                  }`}
                                >
                                  {offset === 0 ? (
                                    <>
                                      <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#7C3A05]">
                                        <Wrench className="w-4 h-4 shrink-0" />
                                        En maintenance
                                      </span>
                                      <span className="text-[15px] font-semibold text-[#5C2B02] tabular-nums">
                                        {cell.maint_window_label}
                                      </span>
                                      <span className="text-[13px] text-[#7C3A05]">
                                        Indisponible, 0 W
                                      </span>
                                    </>
                                  ) : (
                                    <>
                                      <span className="text-[13px] font-medium text-[#7C3A05]">
                                        Suite de la maintenance ({subCell.period_id})
                                      </span>
                                      <div className="h-1.5 rounded-full bg-[#E6B86A]/45 overflow-hidden">
                                        <div className="h-full w-full bg-[#B45309]/70 rounded-full" />
                                      </div>
                                      <span className="text-[13px] text-[#7C3A05]">
                                        0 cœur, indisponible
                                      </span>
                                    </>
                                  )}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      );
                    }

                    const isSelected =
                      detailOpen && selectedServer === sIdx && selectedPeriod === pIdx;
                    const isPeriodCol = !isSelected && selectedPeriod === pIdx;

                    const cellSurface = (() => {
                      switch (cell.state) {
                        case "active":
                          return "bg-[#EAF2FA] border-[#BDD6EE] hover:bg-[#DCEBFA]";
                        case "maintenance":
                          return "bg-[#FEF5E4] border-[#E6B86A] hover:bg-[#FDEFC8]";
                        case "off":
                          return "bg-[#F1F5F9] border-[#DDE4EE] hover:bg-[#E7EEF6]";
                        default:
                          return "bg-[#F8FAFC] border-[#DDE4EE] hover:bg-[#F1F5F9]";
                      }
                    })();

                    return (
                      <button
                        key={`${cell.server_id}-${cell.period_id}`}
                        type="button"
                        onClick={() => onSelectCell(sIdx, pIdx)}
                        onKeyDown={(e) => handleCellKeyDown(e, sIdx, pIdx)}
                        aria-label={`${cell.server_id} ${cell.period_id}, ${cell.state_label}, ${cell.cpu_short_text}`}
                        className={`focus-ring relative rounded-lg px-3.5 py-2.5 text-left border transition-colors duration-150 flex flex-col justify-between gap-1.5 cursor-pointer ${cellSurface} ${
                          isPeriodCol ? "ring-1 ring-[#0E4D92]/50" : ""
                        }`}
                      >
                        {isSelected && (
                          <motion.span
                            layoutId="selected-cell-ring"
                            transition={{ type: "spring", stiffness: 450, damping: 34 }}
                            className="pointer-events-none absolute -inset-[1px] rounded-lg border-2 border-[#0E4D92] ring-3 ring-[#0E4D92]/20"
                          />
                        )}

                        <div className="flex items-center justify-between gap-2 relative z-10">
                          <span
                            className={`inline-flex items-center gap-1.5 text-[13px] font-semibold truncate ${
                              cell.state === "active"
                                ? "text-[#0A3666]"
                                : cell.state === "maintenance"
                                ? "text-[#7C3A05]"
                                : cell.state === "blocked"
                                ? "text-[#9A4A06]"
                                : "text-[#475569]"
                            }`}
                          >
                            {cell.state === "active" && <Zap className="w-4 h-4 shrink-0" />}
                            {cell.state === "maintenance" && <Wrench className="w-4 h-4 shrink-0" />}
                            {cell.state === "off" && <Power className="w-4 h-4 shrink-0" />}
                            {cell.state === "blocked" && <Ban className="w-4 h-4 shrink-0" />}
                            <span className="truncate">{cell.state_label}</span>
                          </span>

                          {cell.state === "active" && (
                            <span className="text-[13px] font-medium text-[#0A3666] tabular-nums shrink-0">
                              {cell.power_text}
                            </span>
                          )}
                        </div>

                        <div className="flex items-baseline gap-1 relative z-10">
                          <span
                            className={`text-[15px] font-semibold tabular-nums ${
                              cell.state === "active" ? "text-[#0B1220]" : "text-[#475569]"
                            }`}
                          >
                            {cell.cpu_short_text}
                          </span>
                          {cell.state === "active" && (
                            <span className="text-[13px] text-[#475569] tabular-nums">
                              / {cell.capacity}
                            </span>
                          )}
                        </div>

                        <div className="relative z-10">
                          {cell.state === "active" ? (
                            <div className="h-1.5 rounded-full bg-[#CBE0F5] overflow-hidden">
                              <motion.div
                                initial={{ width: 0 }}
                                animate={{ width: `${Math.round(cell.load_ratio * 100)}%` }}
                                transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                                className="h-full rounded-full bg-[#0E4D92]"
                              />
                            </div>
                          ) : cell.state === "off" ? (
                            <span className="text-[13px] text-[#475569]">Veille, 0 W</span>
                          ) : cell.state === "maintenance" ? (
                            <span className="text-[13px] text-[#7C3A05]">Indisponible, 0 W</span>
                          ) : (
                            <span className="text-[13px] text-[#475569]">
                              {cell.state === "pending" ? "Cliquer sur Calculer" : "Aucune allocation"}
                            </span>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
