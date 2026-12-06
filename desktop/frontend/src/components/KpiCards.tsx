import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  Info,
  Loader2,
  Play,
  SlidersHorizontal,
} from "lucide-react";
import type { PlanningViewModel } from "../types";

const scoreFormat = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 4 });

function formatScore(value: number): string {
  return scoreFormat.format(value);
}

interface KpiCardsProps {
  vm: PlanningViewModel;
  manualUnvalidated: boolean;
  busy: boolean;
  onCalculate: () => void;
  onOpenNeeds: () => void;
}

export function KpiCards({
  vm,
  manualUnvalidated,
  busy,
  onCalculate,
  onOpenNeeds,
}: KpiCardsProps) {
  const st = vm.planning_state;

  const bannerTheme = (() => {
    switch (st) {
      case "optimal":
        return {
          wrap: "bg-[#ECFDF5] border-[#046C4E] text-[#064E3B]",
          icon: CheckCircle2,
          iconColor: "text-[#046C4E]",
        };
      case "infeasible":
      case "not_optimal":
      case "dirty":
        return {
          wrap: "bg-[#FEF5E4] border-[#9A4A06] text-[#5C2B02]",
          icon: st === "infeasible" ? Ban : AlertTriangle,
          iconColor: "text-[#9A4A06]",
        };
      case "error":
        return {
          wrap: "bg-[#FEF2F2] border-[#B91C1C] text-[#7F1D1D]",
          icon: AlertTriangle,
          iconColor: "text-[#B91C1C]",
        };
      case "computing":
        return {
          wrap: "bg-[#EAF2FA] border-[#0E4D92] text-[#0A3666]",
          icon: Loader2,
          iconColor: "text-[#0E4D92] animate-spin",
        };
      default:
        return {
          wrap: "bg-[#F1F5F9] border-[#0E4D92] text-[#0B1220]",
          icon: Info,
          iconColor: "text-[#0E4D92]",
        };
    }
  })();

  const BannerIcon = bannerTheme.icon;

  const coverageTone = (() => {
    switch (vm.coverage_state) {
      case "ok":
        return { icon: CheckCircle2, color: "text-[#046C4E]" };
      case "infeasible":
      case "warn":
        return { icon: Ban, color: "text-[#9A4A06]" };
      case "error":
        return { icon: AlertTriangle, color: "text-[#B91C1C]" };
      default:
        return { icon: Clock, color: "text-[#475569]" };
    }
  })();

  const CoverageIcon = coverageTone.icon;

  const errorCategoryLabel =
    vm.error_category === "license"
      ? "Catégorie : erreur de licence solveur"
      : vm.error_category === "invalid_data"
      ? "Catégorie : données invalides"
      : vm.error_category === "technical"
      ? "Catégorie : incident technique"
      : "";

  return (
    <section aria-label="État et indicateurs du planning" className="flex flex-col gap-4">
      {/* Bandeau d'état clair : répond à « Que s'est-il passé ? Que puis-je faire ? » */}
      <div
        role={st === "error" || st === "infeasible" ? "alert" : "status"}
        className={`rounded-r-xl border-l-4 px-5 py-4 flex flex-col sm:flex-row sm:items-start justify-between gap-4 ${bannerTheme.wrap}`}
      >
        <div className="flex items-start gap-3 min-w-0">
          <BannerIcon className={`w-5 h-5 shrink-0 mt-0.5 ${bannerTheme.iconColor}`} />
          <div className="min-w-0 space-y-1">
            <p className="text-[15px] font-semibold leading-snug">
              {vm.status_headline}
              {vm.failure_step ? ` (${vm.failure_step})` : ""}
            </p>
            {vm.status_explanation && (
              <p className="text-[14px] leading-relaxed">{vm.status_explanation}</p>
            )}
            {vm.status_action && (
              <p className="text-[13px] font-medium opacity-90">{vm.status_action}</p>
            )}
            {errorCategoryLabel && (
              <p className="text-[13px] opacity-85">{errorCategoryLabel}</p>
            )}
            {vm.failure_detail && vm.failure_detail !== vm.status_explanation && (
              <p className="text-[13px] opacity-80">Détail : {vm.failure_detail}</p>
            )}

            {/* Signalement explicite des résultats partiels et étapes suivantes non exécutées */}
            {(vm.is_partial || vm.not_executed_steps.length > 0) && (
              <div className="pt-1.5 mt-1.5 border-t border-current/15 text-[13px] space-y-0.5">
                {vm.is_partial && (
                  <p className="font-semibold">
                    Résultat partiel : seuls les indicateurs des étapes réussies sont affichés.
                  </p>
                )}
                {vm.not_executed_steps.length > 0 && (
                  <p>
                    Étapes suivantes non exécutées : {vm.not_executed_steps.join(", ")}.
                  </p>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Action directe adaptée à l'état */}
        <div className="flex items-center gap-3 shrink-0 self-start">
          {(st === "ready" || (st === "dirty" && !manualUnvalidated)) && (
            <button
              type="button"
              disabled={busy}
              onClick={onCalculate}
              className="focus-ring inline-flex items-center gap-2 px-4 py-2 rounded-lg text-[14px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer disabled:opacity-60"
            >
              <Play className="w-3.5 h-3.5 fill-current" />
              <span>{st === "dirty" ? "Recalculer" : "Calculer"}</span>
            </button>
          )}

          {(manualUnvalidated ||
            vm.error_category === "invalid_data" ||
            st === "infeasible" ||
            st === "not_optimal") && (
            <button
              type="button"
              onClick={onOpenNeeds}
              className="focus-ring inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-[13px] font-semibold bg-[#FFFFFF] text-[#0B1220] border border-[#CBD5E1] hover:border-[#0E4D92] transition-colors duration-150 cursor-pointer"
            >
              <SlidersHorizontal className="w-3.5 h-3.5" />
              <span>Ouvrir Mes besoins</span>
            </button>
          )}
        </div>
      </div>

      {/* Bandeau d'indicateurs : visible dès qu'un calcul a produit au moins un résultat */}
      {vm.has_results && (
        <div className="bg-[#FFFFFF] border-y border-[#DDE4EE] grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-[#DDE4EE]">
          <div className="py-3 px-5 flex flex-col gap-0.5">
            <span className="text-[13px] font-medium text-[#475569]">
              Couverture de la demande
            </span>
            <AnimatePresence mode="wait">
              <motion.div
                key={vm.coverage_value}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.16 }}
                className={`flex items-center gap-2 text-[20px] font-semibold tracking-[-0.02em] tabular-nums ${coverageTone.color}`}
              >
                <CoverageIcon className="w-5 h-5 shrink-0" />
                <span>{vm.coverage_value}</span>
              </motion.div>
            </AnimatePresence>
            <span className="text-[13px] text-[#475569] tabular-nums">{vm.coverage_sub}</span>
          </div>

          <div className="py-3 px-5 flex flex-col gap-0.5">
            <span className="text-[13px] font-medium text-[#475569]">Énergie totale</span>
            <AnimatePresence mode="wait">
              <motion.div
                key={vm.has_energy ? vm.energy_value : "energy-na"}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.16 }}
                className={`text-[20px] font-semibold tracking-[-0.02em] tabular-nums ${
                  vm.has_energy ? "text-[#0B1220]" : "text-[#475569]"
                }`}
              >
                {vm.has_energy ? vm.energy_value : "Indisponible"}
              </motion.div>
            </AnimatePresence>
            <span className="text-[13px] text-[#475569] tabular-nums">{vm.energy_sub}</span>
          </div>

          <div className="py-3 px-5 flex flex-col gap-0.5">
            <span className="text-[13px] font-medium text-[#475569]">Coût électrique total</span>
            <AnimatePresence mode="wait">
              <motion.div
                key={vm.has_cost ? vm.cost_value : "cost-na"}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.16 }}
                className={`text-[20px] font-semibold tracking-[-0.02em] tabular-nums ${
                  vm.has_cost ? "text-[#0B1220]" : "text-[#475569]"
                }`}
              >
                {vm.has_cost ? vm.cost_value : "Indisponible"}
              </motion.div>
            </AnimatePresence>
            <span className="text-[13px] text-[#475569]">{vm.cost_sub}</span>
          </div>
        </div>
      )}

      {/* Objectifs des modules PLNE et PL (le coût du PLM est affiché ci-dessus) */}
      {vm.has_results && (vm.plne_score !== null || vm.pl_score !== null) && (
        <dl className="flex flex-wrap gap-x-8 gap-y-1 px-5 text-[13px] text-[#475569] tabular-nums">
          {vm.plne_score !== null && (
            <div className="flex gap-1.5">
              <dt>Impact des maintenances (PLNE) :</dt>
              <dd className="font-semibold text-[#0B1220]">
                {formatScore(vm.plne_score)}{" "}
                <span className="font-normal text-[#475569]">(plus c’est bas, mieux c’est)</span>
              </dd>
            </div>
          )}
          {vm.pl_score !== null && (
            <div className="flex gap-1.5">
              <dt>Écart aux serveurs préférés (PL) :</dt>
              <dd className="font-semibold text-[#0B1220]">
                {formatScore(vm.pl_score)}{" "}
                <span className="font-normal text-[#475569]">(0 = idéal)</span>
              </dd>
            </div>
          )}
        </dl>
      )}
    </section>
  );
}
