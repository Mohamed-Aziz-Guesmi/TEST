import { AnimatePresence, motion } from "framer-motion";
import { Ban, Power, Wrench, X, Zap } from "lucide-react";
import type { CellItem } from "../types";

interface DetailDrawerProps {
  open: boolean;
  cell: CellItem | null;
  onClose: () => void;
}

export function DetailDrawer({ open, cell, onClose }: DetailDrawerProps) {
  return (
    <AnimatePresence initial={false}>
      {open && cell && (
        <motion.aside
          key="detail-drawer"
          initial={{ opacity: 0, x: 16 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: 16 }}
          transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
          className="w-full lg:w-[360px] shrink-0"
        >
          <div className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl p-5 flex flex-col gap-5">
            {/* Starts directly with h2: no pre-heading eyebrow kicker */}
            <div className="flex items-start justify-between gap-3 pb-4 border-b border-[#DDE4EE]">
              <div>
                <h2 className="text-[20px] font-semibold tracking-[-0.02em] text-[#0B1220]">
                  {cell.server_id}, période {cell.period_id}
                </h2>
                <p
                  className={`mt-1 inline-flex items-center gap-1.5 text-[15px] font-medium ${
                    cell.state === "active"
                      ? "text-[#0E4D92]"
                      : cell.state === "maintenance"
                      ? "text-[#9A4A06]"
                      : "text-[#475569]"
                  }`}
                >
                  {cell.state === "active" && <Zap className="w-4 h-4 shrink-0" />}
                  {cell.state === "maintenance" && <Wrench className="w-4 h-4 shrink-0" />}
                  {cell.state === "off" && <Power className="w-4 h-4 shrink-0" />}
                  {cell.state === "blocked" && <Ban className="w-4 h-4 shrink-0" />}
                  {cell.state_detail_label}
                </p>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Fermer le panneau de détail"
                className="focus-ring p-1.5 rounded-lg text-[#475569] hover:text-[#0B1220] hover:bg-[#F1F5F9] transition-colors duration-150 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <p className="text-[15px] text-[#475569] leading-relaxed">
              {cell.state_explanation}
            </p>

            {/* Allocated workloads grouped cleanly by divider, not nested card */}
            <div className="pt-4 border-t border-[#DDE4EE] flex flex-col gap-3">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-[15px] font-semibold text-[#0B1220]">
                  Tâches attribuées
                </h3>
                <span className="text-[13px] font-medium text-[#475569] tabular-nums">
                  {cell.cpu_text}
                </span>
              </div>

              {cell.has_tasks ? (
                <div className="flex flex-col gap-3">
                  {cell.tasks.map((task) => (
                    <div
                      key={`${cell.server_id}-${cell.period_id}-${task.workload_id}`}
                      className="flex flex-col gap-1.5"
                    >
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="text-[15px] font-semibold text-[#0B1220]">
                          {task.workload_id}
                          <span className="ml-2 text-[13px] font-normal text-[#475569]">
                            {task.demand_text}
                          </span>
                        </span>
                        <span className="text-[15px] font-semibold text-[#0E4D92] tabular-nums shrink-0">
                          {task.cpu_text}
                        </span>
                      </div>
                      <div className="h-1.5 rounded-full bg-[#E2E8F0] overflow-hidden">
                        <motion.div
                          initial={{ width: 0 }}
                          animate={{ width: `${Math.round(task.share_ratio * 100)}%` }}
                          transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
                          className="h-full rounded-full bg-[#0E4D92]"
                        />
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-[15px] text-[#475569]">
                  {cell.state === "maintenance"
                    ? "Aucune tâche : serveur indisponible pendant sa maintenance."
                    : cell.state === "off"
                    ? "Aucune tâche : serveur disponible mais maintenu éteint."
                    : "Aucune tâche attribuée sur cette case."}
                </p>
              )}
            </div>

            {/* Server consumption (clean hairline table, no boxed mini-cards) */}
            <div className="pt-4 border-t border-[#DDE4EE] flex flex-col gap-2.5">
              <h3 className="text-[15px] font-semibold text-[#0B1220]">
                Consommation de {cell.server_id} en {cell.period_id}
              </h3>
              <dl className="grid grid-cols-3 gap-3 tabular-nums">
                <div>
                  <dt className="text-[13px] text-[#475569]">Puissance</dt>
                  <dd className="text-[15px] font-semibold text-[#0B1220] mt-0.5">
                    {cell.power_text}
                  </dd>
                </div>
                <div>
                  <dt className="text-[13px] text-[#475569]">Énergie</dt>
                  <dd className="text-[15px] font-semibold text-[#0B1220] mt-0.5">
                    {cell.energy_text}
                  </dd>
                </div>
                <div>
                  <dt className="text-[13px] text-[#475569]">Coût</dt>
                  <dd className="text-[15px] font-semibold text-[#0E4D92] mt-0.5">
                    {cell.cost_text}
                  </dd>
                </div>
              </dl>
            </div>

            {/* Period totals */}
            <div className="pt-4 border-t border-[#DDE4EE] flex flex-col gap-2.5">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-[15px] font-semibold text-[#0B1220]">
                  Bilan de la période {cell.period_id}
                </h3>
                <span className="text-[13px] text-[#475569] tabular-nums">
                  {cell.period_price_text}
                </span>
              </div>
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 tabular-nums">
                <div>
                  <dt className="text-[13px] text-[#475569]">Demande totale</dt>
                  <dd className="text-[15px] font-semibold text-[#0B1220]">
                    {cell.period_demand_text}
                  </dd>
                </div>
                <div>
                  <dt className="text-[13px] text-[#475569]">Puissance totale</dt>
                  <dd className="text-[15px] font-semibold text-[#0B1220]">
                    {cell.period_power_text}
                  </dd>
                </div>
                <div>
                  <dt className="text-[13px] text-[#475569]">Énergie période</dt>
                  <dd className="text-[15px] font-semibold text-[#0B1220]">
                    {cell.period_energy_text}
                  </dd>
                </div>
                <div>
                  <dt className="text-[13px] text-[#475569]">Coût période</dt>
                  <dd className="text-[15px] font-semibold text-[#0E4D92]">
                    {cell.period_cost_text}
                  </dd>
                </div>
              </dl>
            </div>
          </div>
        </motion.aside>
      )}
    </AnimatePresence>
  );
}
