import { useCallback, useEffect, useState } from "react";
import { MotionConfig } from "framer-motion";
import { ArrowRight, Download, Loader2, Play } from "lucide-react";
import {
  ApiValidationError,
  fetchState,
  postCalculate,
  postMarkDirty,
  triggerZipExport,
} from "./api";
import { CompareView } from "./components/CompareView";
import { DetailDrawer } from "./components/DetailDrawer";
import { KpiCards } from "./components/KpiCards";
import { NeedsView } from "./components/NeedsView";
import { PowerChart } from "./components/PowerChart";
import { ScheduleGrid } from "./components/ScheduleGrid";
import { TopBar } from "./components/TopBar";
import { WelcomeScreen } from "./components/WelcomeScreen";
import type { ActiveTab, AppStatePayload, CellItem } from "./types";

export default function App() {
  const [showWelcome, setShowWelcome] = useState(true);
  const [activeTab, setActiveTab] = useState<ActiveTab>("needs");
  const [state, setState] = useState<AppStatePayload | null>(null);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [calcError, setCalcError] = useState("");
  const [selectedServer, setSelectedServer] = useState<number>(-1);
  const [selectedPeriod, setSelectedPeriod] = useState<number>(-1);
  const [detailOpen, setDetailOpen] = useState(false);

  useEffect(() => {
    fetchState()
      .then((payload) => setState(payload))
      .catch((err: unknown) =>
        setLoadError(
          err instanceof Error ? err.message : "Impossible de joindre le service local."
        )
      );
  }, []);

  const handleStateUpdated = useCallback((next: AppStatePayload) => {
    setState(next);
    setCalcError("");
    setSelectedServer(-1);
    setSelectedPeriod(-1);
    setDetailOpen(false);
  }, []);

  const handleMarkDirty = useCallback(async () => {
    try {
      const next = await postMarkDirty();
      setState(next);
      setSelectedServer(-1);
      setSelectedPeriod(-1);
      setDetailOpen(false);
    } catch {
      // Silencieux si la session est déjà vide
    }
  }, []);

  const handleCalculate = useCallback(async () => {
    if (busy || !state?.hasData || state.manualUnvalidated) return;
    setBusy(true);
    setCalcError("");
    try {
      const next = await postCalculate();
      setState(next);
      setSelectedServer(-1);
      setSelectedPeriod(-1);
      setDetailOpen(false);
    } catch (err) {
      if (err instanceof ApiValidationError) {
        setCalcError(err.message);
      } else {
        setCalcError(err instanceof Error ? err.message : "Erreur lors du calcul.");
      }
    } finally {
      setBusy(false);
    }
  }, [busy, state?.hasData, state?.manualUnvalidated]);

  const handleSelectCell = useCallback((sIdx: number, pIdx: number) => {
    setSelectedServer(sIdx);
    setSelectedPeriod(pIdx);
    setDetailOpen(true);
  }, []);

  const handleSelectPeriod = useCallback((pIdx: number) => {
    setSelectedPeriod(pIdx);
  }, []);

  const handleCloseDetail = useCallback(() => {
    setDetailOpen(false);
    setSelectedServer(-1);
  }, []);

  const handleNavigate = useCallback(
    (dRow: number, dCol: number) => {
      if (!state) return;
      const sCount = state.viewModel.servers.length;
      const pCount = state.viewModel.periods.length;
      if (!sCount || !pCount) return;
      const curRow = selectedServer >= 0 ? selectedServer : 0;
      const curCol = selectedPeriod >= 0 ? selectedPeriod : 0;
      const nextRow = Math.max(0, Math.min(sCount - 1, curRow + dRow));
      const nextCol = Math.max(0, Math.min(pCount - 1, curCol + dCol));
      setSelectedServer(nextRow);
      setSelectedPeriod(nextCol);
      setDetailOpen(true);
    },
    [state, selectedServer, selectedPeriod]
  );

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        handleCloseDetail();
      } else if (
        e.key === "Enter" &&
        (e.ctrlKey || e.metaKey) &&
        !showWelcome &&
        activeTab === "planning"
      ) {
        e.preventDefault();
        void handleCalculate();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleCloseDetail, handleCalculate, activeTab, showWelcome]);

  if (loadError) {
    return (
      <div className="min-h-screen flex items-center justify-center p-8 bg-[#F8FAFC]">
        <div className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl p-6 max-w-md">
          <h1 className="text-[20px] font-semibold text-[#B91C1C]">Erreur technique locale</h1>
          <p className="text-[15px] text-[#475569] mt-2">{loadError}</p>
        </div>
      </div>
    );
  }

  if (!state) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F8FAFC] text-[15px] text-[#475569]">
        Chargement d’Ordo...
      </div>
    );
  }

  if (showWelcome) {
    return (
      <MotionConfig reducedMotion="user">
        <WelcomeScreen
          onContinue={() => {
            setShowWelcome(false);
            setActiveTab("needs");
          }}
        />
      </MotionConfig>
    );
  }

  const vm = busy
    ? {
        ...state.viewModel,
        planning_state: "computing" as const,
        status_headline: "Calcul en cours.",
        status_explanation:
          "Le solveur calcule le planning pour le scénario actif. Étape en cours : Planifier les maintenances.",
        status_action:
          "Patientez quelques instants pendant la résolution. Un second lancement est désactivé.",
        has_results: false,
      }
    : state.viewModel;

  const canCalculate = state.hasData && !state.manualUnvalidated;
  const canExport = vm.has_results && !busy;

  const activeCell: CellItem | null =
    detailOpen &&
    vm.has_results &&
    selectedServer >= 0 &&
    selectedPeriod >= 0 &&
    vm.cells[selectedServer]?.[selectedPeriod]
      ? vm.cells[selectedServer][selectedPeriod]
      : null;

  return (
    <MotionConfig reducedMotion="user">
      <div id="top" className="min-h-screen w-full flex flex-col bg-[#F8FAFC] text-[#0B1220]">
        <TopBar
          activeTab={activeTab}
          onTabChange={setActiveTab}
          onOpenWelcome={() => setShowWelcome(true)}
          canCalculate={canCalculate}
          canExport={canExport}
          busy={busy}
          onCalculate={handleCalculate}
          onExportReference={() => triggerZipExport("reference")}
        />

        <main className="w-full max-w-[1440px] mx-auto px-4 sm:px-8 py-5 sm:py-6 flex-1 flex flex-col gap-5">
          {activeTab === "needs" && (
            <NeedsView
              state={state}
              onStateUpdated={handleStateUpdated}
              onDataEdited={handleMarkDirty}
              onGoToPlanning={() => setActiveTab("planning")}
            />
          )}

          {activeTab === "planning" && (
            <>
              {/* En-tête Mon planning : sans préréglages de démonstration, origine et nom toujours visibles */}
              <div className="flex flex-col md:flex-row md:items-end justify-between gap-3">
                <div className="max-w-[68ch]">
                  <h1 className="text-[clamp(1.75rem,2.6vw,2.25rem)] font-semibold tracking-[-0.035em] leading-[1.08] text-[#0B1220]">
                    Mon planning
                  </h1>
                  {state.hasData ? (
                    <p className="mt-1.5 text-[15px] text-[#475569]">
                      Scénario actif : <strong className="font-semibold text-[#0B1220]">{state.scenarioName}</strong> · Origine : {state.originLabel}.
                    </p>
                  ) : (
                    <p className="mt-1.5 text-[15px] text-[#475569]">
                      Recommandation de maintenance, d’activation et de répartition CPU.
                    </p>
                  )}
                </div>

                {/* Actions mobiles (le bureau utilise l'espace réservé de la barre supérieure) */}
                {canCalculate && (
                  <div className="flex md:hidden items-center gap-3">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={handleCalculate}
                      className="focus-ring inline-flex items-center gap-2 px-4 py-2 rounded-lg text-[15px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer disabled:opacity-60"
                    >
                      {busy ? (
                        <Loader2 className="w-4 h-4 animate-spin" />
                      ) : (
                        <Play className="w-3.5 h-3.5 fill-current" />
                      )}
                      <span>{busy ? "Calcul..." : "Calculer"}</span>
                    </button>
                    {canExport && (
                      <button
                        type="button"
                        onClick={() => triggerZipExport("reference")}
                        className="focus-ring inline-flex items-center gap-1.5 text-[15px] font-medium text-[#0E4D92]"
                      >
                        <Download className="w-4 h-4" />
                        <span>Exporter ZIP</span>
                      </button>
                    )}
                  </div>
                )}
              </div>

              {calcError && (
                <div
                  role="alert"
                  className="rounded-r-xl border-l-4 border-[#B91C1C] bg-[#FEF2F2] px-5 py-3.5 text-[14px] text-[#7F1D1D]"
                >
                  {calcError}
                </div>
              )}

              {/* État 1 : Aucun scénario chargé */}
              {vm.planning_state === "empty" ? (
                <div className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-2xl px-6 py-14 flex flex-col items-center text-center gap-4">
                  <p className="text-[18px] font-semibold text-[#0B1220] max-w-[44ch]">
                    {vm.status_headline}
                  </p>
                  <p className="text-[15px] text-[#475569] max-w-[52ch]">
                    {vm.status_action}
                  </p>
                  <button
                    type="button"
                    onClick={() => setActiveTab("needs")}
                    className="focus-ring mt-2 inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-[15px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer"
                  >
                    <span>Choisir mes données</span>
                    <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              ) : (
                <>
                  <KpiCards
                    vm={vm}
                    manualUnvalidated={state.manualUnvalidated}
                    busy={busy}
                    onCalculate={handleCalculate}
                    onOpenNeeds={() => setActiveTab("needs")}
                  />

                  {/* Afficher calendrier et graphique uniquement si des résultats à jour existent */}
                  {vm.has_results && (
                    <>
                      <div className="flex flex-col lg:flex-row gap-6 items-start">
                        <ScheduleGrid
                          vm={vm}
                          needsCalculation={state.needsCalculation}
                          pipelineCalls={state.pipelineCalls}
                          selectedServer={selectedServer}
                          selectedPeriod={selectedPeriod}
                          detailOpen={detailOpen}
                          onSelectCell={handleSelectCell}
                          onSelectPeriod={handleSelectPeriod}
                          onNavigate={handleNavigate}
                        />

                        <DetailDrawer
                          open={detailOpen && activeCell !== null}
                          cell={activeCell}
                          onClose={handleCloseDetail}
                        />
                      </div>

                      <PowerChart
                        vm={vm}
                        selectedPeriod={selectedPeriod}
                        onSelectPeriod={handleSelectPeriod}
                      />
                    </>
                  )}
                </>
              )}
            </>
          )}

          {activeTab === "compare" && (
            <CompareView
              state={state}
              onStateUpdated={setState}
              onGoToPlanning={() => setActiveTab("planning")}
            />
          )}
        </main>
      </div>
    </MotionConfig>
  );
}
