import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FileJson,
  FilePlus2,
  FileSpreadsheet,
  FolderOpen,
  Plus,
  Trash2,
  Upload,
} from "lucide-react";
import {
  ApiValidationError,
  postCreateBlank,
  postImportCsv,
  postImportJson,
  postImportManual,
  postLoadExample,
} from "../api";
import type {
  AppStatePayload,
  RawData,
  RawPeriodRow,
  RawPreferenceRow,
  RawServerRow,
  RawWorkloadRow,
  ValidationErrorItem,
} from "../types";

interface NeedsViewProps {
  state: AppStatePayload;
  onStateUpdated: (next: AppStatePayload) => void;
  onDataEdited: () => void;
  onGoToPlanning: () => void;
}

type EntryMode = "blank" | "import" | "example";
type ImportFormat = "json" | "csv";
type ManualTableTab = "servers" | "periods" | "workloads" | "preferences";

const CSV_REQUIRED = [
  "servers.csv",
  "periods.csv",
  "workloads.csv",
  "allocation_preferences.csv",
] as const;

function cloneData(d: RawData): RawData {
  return {
    period_duration_hours: d.period_duration_hours || 1,
    servers: d.servers.map((r) => ({ ...r })),
    periods: d.periods.map((r) => ({ ...r })),
    workloads: d.workloads.map((r) => ({ ...r })),
    allocation_preferences: d.allocation_preferences.map((r) => ({ ...r })),
  };
}

export function NeedsView({
  state,
  onStateUpdated,
  onDataEdited,
  onGoToPlanning,
}: NeedsViewProps) {
  const [entryMode, setEntryMode] = useState<EntryMode>(
    state.originKind === "example"
      ? "example"
      : state.originKind === "json" || state.originKind === "csv"
      ? "import"
      : "blank"
  );
  const [importFormat, setImportFormat] = useState<ImportFormat>("json");
  const [activeTable, setActiveTable] = useState<ManualTableTab>("servers");

  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [validationErrors, setValidationErrors] = useState<ValidationErrorItem[]>([]);

  // Import JSON / CSV
  const [jsonName, setJsonName] = useState("");
  const [jsonText, setJsonText] = useState("");
  const [csvFiles, setCsvFiles] = useState<Record<string, string>>({});
  const [csvDuration, setCsvDuration] = useState(1);

  // Saisie manuelle : 4 tableaux éditables + durée commune
  const [draft, setDraft] = useState<RawData>(() => cloneData(state.rawData));
  const [scenarioNameInput, setScenarioNameInput] = useState(
    state.scenarioName || "Mon scénario"
  );
  const [editorVisible, setEditorVisible] = useState(
    state.hasData || state.originKind === "manual"
  );
  const [needsValidation, setNeedsValidation] = useState(state.manualUnvalidated);
  const dirtyNotifiedRef = useRef(state.manualUnvalidated);

  useEffect(() => {
    setDraft(cloneData(state.rawData));
    if (state.scenarioName) {
      setScenarioNameInput(state.scenarioName);
    }
    if (state.hasData || state.originKind === "manual") {
      setEditorVisible(true);
    }
    setNeedsValidation(state.manualUnvalidated);
    dirtyNotifiedRef.current = state.manualUnvalidated;
  }, [state.rawData, state.scenarioName, state.hasData, state.originKind, state.manualUnvalidated]);

  const existingServerIds = useMemo(
    () => draft.servers.map((s) => s.server_id).filter((id) => id.trim() !== ""),
    [draft.servers]
  );
  const existingPeriodIds = useMemo(
    () => draft.periods.map((p) => p.period_id).filter((id) => id.trim() !== ""),
    [draft.periods]
  );
  const existingWorkloadIds = useMemo(() => {
    const seen = new Set<string>();
    const out: string[] = [];
    for (const w of draft.workloads) {
      const id = w.workload_id.trim();
      if (id && !seen.has(id)) {
        seen.add(id);
        out.push(id);
      }
    }
    return out;
  }, [draft.workloads]);

  const mutateDraft = (updater: (prev: RawData) => RawData) => {
    setDraft((prev) => updater(prev));
    setNeedsValidation(true);
    setFeedback(null);
    if (!dirtyNotifiedRef.current && (state.hasData || state.viewModel.has_results)) {
      dirtyNotifiedRef.current = true;
      onDataEdited();
    }
  };

  const handleApiError = (err: unknown, fallback: string) => {
    if (err instanceof ApiValidationError) {
      setValidationErrors(err.errors);
      setFeedback({ kind: "error", text: err.message });
    } else {
      setValidationErrors([]);
      setFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : fallback,
      });
    }
  };

  const handleStartBlank = async () => {
    setEntryMode("blank");
    setBusy(true);
    setFeedback(null);
    setValidationErrors([]);
    try {
      const next = await postCreateBlank();
      onStateUpdated(next);
      setDraft({
        period_duration_hours: 1,
        servers: [
          {
            server_id: "S1",
            cpu_capacity: 8,
            idle_power_w: 40,
            max_power_w: 80,
            maintenance_periods: 0,
          },
        ],
        periods: [
          {
            period_id: "T1",
            electricity_price_dt_kwh: 0.3,
            max_parallel_maintenance: 1,
          },
        ],
        workloads: [{ workload_id: "W1", period_id: "T1", cpu_demand: 4 }],
        allocation_preferences: [{ server_id: "S1", workload_id: "W1", penalty: 1 }],
      });
      setScenarioNameInput("Nouveau scénario");
      setEditorVisible(true);
      setNeedsValidation(true);
      dirtyNotifiedRef.current = true;
      setActiveTable("servers");
    } catch (err) {
      handleApiError(err, "Impossible de créer un scénario vierge.");
    } finally {
      setBusy(false);
    }
  };

  const handleLoadExample = async (filename: string) => {
    setBusy(true);
    setFeedback(null);
    setValidationErrors([]);
    try {
      const next = await postLoadExample(filename);
      onStateUpdated(next);
      setEditorVisible(true);
      setNeedsValidation(false);
      dirtyNotifiedRef.current = false;
      setFeedback({
        kind: "ok",
        text: `Exemple « exemples/${filename} » chargé et validé. Examinez ses données ci-dessous puis lancez le calcul dans « Mon planning ».`,
      });
    } catch (err) {
      handleApiError(err, "Impossible de charger l’exemple.");
    } finally {
      setBusy(false);
    }
  };

  const handleImportJsonFile = async (file: File | null) => {
    if (!file) return;
    setJsonName(file.name);
    setJsonText(await file.text());
    setFeedback(null);
    setValidationErrors([]);
  };

  const handleSubmitJson = async () => {
    if (!jsonText.trim()) return;
    setBusy(true);
    setFeedback(null);
    setValidationErrors([]);
    try {
      const next = await postImportJson(jsonText, jsonName || "import.json");
      onStateUpdated(next);
      setEditorVisible(true);
      setNeedsValidation(false);
      dirtyNotifiedRef.current = false;
      setFeedback({
        kind: "ok",
        text: `Fichier « ${jsonName || "import.json"} » importé et validé. Examinez ses données ci-dessous avant le calcul.`,
      });
    } catch (err) {
      handleApiError(err, "Import JSON invalide.");
    } finally {
      setBusy(false);
    }
  };

  const handlePickCsv = async (filename: string, file: File | null) => {
    if (!file) return;
    const text = await file.text();
    setCsvFiles((prev) => ({ ...prev, [filename]: text }));
    setFeedback(null);
    setValidationErrors([]);
  };

  const handleSubmitCsv = async () => {
    setBusy(true);
    setFeedback(null);
    setValidationErrors([]);
    try {
      const next = await postImportCsv(csvFiles, csvDuration);
      onStateUpdated(next);
      setEditorVisible(true);
      setNeedsValidation(false);
      dirtyNotifiedRef.current = false;
      setFeedback({
        kind: "ok",
        text: "Les quatre fichiers CSV ont été importés et validés. Examinez les tableaux ci-dessous avant le calcul.",
      });
    } catch (err) {
      handleApiError(err, "Import CSV invalide.");
    } finally {
      setBusy(false);
    }
  };

  const handleValidateManual = async () => {
    setBusy(true);
    setFeedback(null);
    setValidationErrors([]);
    try {
      const next = await postImportManual(draft, scenarioNameInput);
      onStateUpdated(next);
      setNeedsValidation(false);
      dirtyNotifiedRef.current = false;
      setFeedback({
        kind: "ok",
        text: "Données validées. Vous pouvez maintenant lancer le calcul dans « Mon planning ».",
      });
    } catch (err) {
      handleApiError(err, "Des erreurs empêchent la validation.");
    } finally {
      setBusy(false);
    }
  };

  // Helpers d'ajout / suppression de lignes sur les 4 tableaux
  const addServerRow = () =>
    mutateDraft((d) => ({
      ...d,
      servers: [
        ...d.servers,
        {
          server_id: `S${d.servers.length + 1}`,
          cpu_capacity: 8,
          idle_power_w: 50,
          max_power_w: 100,
          maintenance_periods: 0,
        },
      ],
    }));

  const removeServerRow = (idx: number) =>
    mutateDraft((d) => ({ ...d, servers: d.servers.filter((_, i) => i !== idx) }));

  const updateServer = (idx: number, patch: Partial<RawServerRow>) =>
    mutateDraft((d) => ({
      ...d,
      servers: d.servers.map((r, i) => (i === idx ? { ...r, ...patch } : r)),
    }));

  const addPeriodRow = () =>
    mutateDraft((d) => ({
      ...d,
      periods: [
        ...d.periods,
        {
          period_id: `T${d.periods.length + 1}`,
          electricity_price_dt_kwh: 0.3,
          max_parallel_maintenance: 1,
        },
      ],
    }));

  const removePeriodRow = (idx: number) =>
    mutateDraft((d) => ({ ...d, periods: d.periods.filter((_, i) => i !== idx) }));

  const updatePeriod = (idx: number, patch: Partial<RawPeriodRow>) =>
    mutateDraft((d) => ({
      ...d,
      periods: d.periods.map((r, i) => (i === idx ? { ...r, ...patch } : r)),
    }));

  const addWorkloadRow = () =>
    mutateDraft((d) => ({
      ...d,
      workloads: [
        ...d.workloads,
        {
          workload_id: existingWorkloadIds[0] || "W1",
          period_id: existingPeriodIds[0] || "",
          cpu_demand: 0,
        },
      ],
    }));

  const removeWorkloadRow = (idx: number) =>
    mutateDraft((d) => ({ ...d, workloads: d.workloads.filter((_, i) => i !== idx) }));

  const updateWorkload = (idx: number, patch: Partial<RawWorkloadRow>) =>
    mutateDraft((d) => ({
      ...d,
      workloads: d.workloads.map((r, i) => (i === idx ? { ...r, ...patch } : r)),
    }));

  const addPreferenceRow = () =>
    mutateDraft((d) => ({
      ...d,
      allocation_preferences: [
        ...d.allocation_preferences,
        {
          server_id: existingServerIds[0] || "",
          workload_id: existingWorkloadIds[0] || "",
          penalty: 0,
        },
      ],
    }));

  const removePreferenceRow = (idx: number) =>
    mutateDraft((d) => ({
      ...d,
      allocation_preferences: d.allocation_preferences.filter((_, i) => i !== idx),
    }));

  const updatePreference = (idx: number, patch: Partial<RawPreferenceRow>) =>
    mutateDraft((d) => ({
      ...d,
      allocation_preferences: d.allocation_preferences.map((r, i) =>
        i === idx ? { ...r, ...patch } : r
      ),
    }));

  return (
    <div className="flex flex-col gap-6">
      {/* Titre et résumé du scénario actif */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 border-b border-[#DDE4EE] pb-5">
        <div className="max-w-[68ch]">
          <h1 className="text-[clamp(1.75rem,2.6vw,2.25rem)] font-semibold tracking-[-0.035em] leading-[1.08] text-[#0B1220]">
            Mes besoins
          </h1>
          <p className="mt-1.5 text-[15px] text-[#475569]">
            {state.hasData
              ? `Scénario actif : ${state.scenarioName} (${state.originLabel}).`
              : "Créez un scénario vierge, importez vos fichiers JSON ou CSV, ou essayez un exemple fourni."}
          </p>
        </div>

        {state.hasData && !needsValidation && (
          <button
            type="button"
            onClick={onGoToPlanning}
            className="focus-ring inline-flex items-center gap-2 px-4 py-2 rounded-lg text-[15px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer shrink-0 self-start md:self-auto"
          >
            <span>Ouvrir Mon planning</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* Trois entrées claires */}
      <section aria-label="Mode d’entrée du scénario" className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <button
          type="button"
          disabled={busy}
          onClick={handleStartBlank}
          className={`focus-ring text-left rounded-xl border p-5 transition-colors duration-150 cursor-pointer flex flex-col gap-2 ${
            entryMode === "blank"
              ? "bg-[#FFFFFF] border-[#0E4D92] ring-1 ring-[#0E4D92]/25"
              : "bg-[#FFFFFF] border-[#DDE4EE] hover:border-[#94A3B8]"
          }`}
        >
          <div className="flex items-center gap-2.5 text-[15px] font-semibold text-[#0B1220]">
            <FilePlus2 className="w-5 h-5 text-[#0E4D92] shrink-0" />
            <span>Créer un scénario vierge</span>
          </div>
          <p className="text-[13px] text-[#475569]">
            Saisissez vos serveurs, périodes, demandes CPU et préférences directement dans les quatre tableaux.
          </p>
        </button>

        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setEntryMode("import");
            setFeedback(null);
            setValidationErrors([]);
          }}
          className={`focus-ring text-left rounded-xl border p-5 transition-colors duration-150 cursor-pointer flex flex-col gap-2 ${
            entryMode === "import"
              ? "bg-[#FFFFFF] border-[#0E4D92] ring-1 ring-[#0E4D92]/25"
              : "bg-[#FFFFFF] border-[#DDE4EE] hover:border-[#94A3B8]"
          }`}
        >
          <div className="flex items-center gap-2.5 text-[15px] font-semibold text-[#0B1220]">
            <Upload className="w-5 h-5 text-[#0E4D92] shrink-0" />
            <span>Importer JSON ou CSV</span>
          </div>
          <p className="text-[13px] text-[#475569]">
            Chargez un fichier JSON complet ou les quatre fichiers CSV. La vérification est immédiate.
          </p>
        </button>

        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setEntryMode("example");
            setFeedback(null);
            setValidationErrors([]);
          }}
          className={`focus-ring text-left rounded-xl border p-5 transition-colors duration-150 cursor-pointer flex flex-col gap-2 ${
            entryMode === "example"
              ? "bg-[#FFFFFF] border-[#0E4D92] ring-1 ring-[#0E4D92]/25"
              : "bg-[#FFFFFF] border-[#DDE4EE] hover:border-[#94A3B8]"
          }`}
        >
          <div className="flex items-center gap-2.5 text-[15px] font-semibold text-[#0B1220]">
            <FolderOpen className="w-5 h-5 text-[#0E4D92] shrink-0" />
            <span>Essayer un exemple</span>
          </div>
          <p className="text-[13px] text-[#475569]">
            Chargez un jeu de données prêt à l’emploi pour découvrir Ordo.
          </p>
        </button>
      </section>

      {/* Panneau spécifique au mode Import JSON/CSV */}
      {entryMode === "import" && (
        <section className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl p-5 flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-[18px] font-semibold text-[#0B1220]">Importer des données</h2>
            <div className="inline-flex rounded-lg bg-[#F1F5F9] p-1 border border-[#DDE4EE]">
              <button
                type="button"
                onClick={() => setImportFormat("json")}
                className={`focus-ring inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-[13px] font-medium cursor-pointer transition-colors duration-150 ${
                  importFormat === "json"
                    ? "bg-[#FFFFFF] text-[#0B1220] shadow-xs"
                    : "text-[#475569] hover:text-[#0B1220]"
                }`}
              >
                <FileJson className="w-4 h-4" />
                <span>Fichier JSON</span>
              </button>
              <button
                type="button"
                onClick={() => setImportFormat("csv")}
                className={`focus-ring inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-[13px] font-medium cursor-pointer transition-colors duration-150 ${
                  importFormat === "csv"
                    ? "bg-[#FFFFFF] text-[#0B1220] shadow-xs"
                    : "text-[#475569] hover:text-[#0B1220]"
                }`}
              >
                <FileSpreadsheet className="w-4 h-4" />
                <span>Quatre CSV</span>
              </button>
            </div>
          </div>

          {importFormat === "json" ? (
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-4">
              <label className="flex-1 flex flex-col items-center justify-center gap-1.5 p-5 rounded-xl border border-dashed border-[#94A3B8] hover:border-[#0E4D92] hover:bg-[#F8FAFC] transition-colors duration-150 cursor-pointer">
                <Upload className="w-5 h-5 text-[#0E4D92]" />
                <span className="text-[15px] font-medium text-[#0B1220]">
                  {jsonName || "Choisir un fichier JSON"}
                </span>
                <span className="text-[13px] text-[#475569]">
                  Format UTF-8 contenant serveurs, périodes, demandes CPU, préférences et durée.
                </span>
                <input
                  type="file"
                  accept=".json,application/json"
                  className="hidden"
                  onChange={(e) => handleImportJsonFile(e.target.files?.[0] ?? null)}
                />
              </label>
              <button
                type="button"
                disabled={busy || !jsonText}
                onClick={handleSubmitJson}
                className="focus-ring px-5 py-3 rounded-lg text-[15px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer disabled:opacity-45 shrink-0"
              >
                Importer et vérifier
              </button>
            </div>
          ) : (
            <div className="flex flex-col gap-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                {CSV_REQUIRED.map((fname) => (
                  <label
                    key={fname}
                    className="flex flex-col gap-1.5 px-3.5 py-3 rounded-lg border border-[#DDE4EE] hover:border-[#0E4D92] cursor-pointer bg-[#F8FAFC] transition-colors duration-150"
                  >
                    <span className="text-[13px] font-semibold text-[#0B1220]">{fname}</span>
                    <span
                      className={`text-[13px] ${
                        csvFiles[fname] ? "text-[#046C4E] font-medium" : "text-[#475569]"
                      }`}
                    >
                      {csvFiles[fname] ? "Fichier prêt" : "Cliquer pour choisir"}
                    </span>
                    <input
                      type="file"
                      accept=".csv,text/csv"
                      className="hidden"
                      onChange={(e) => handlePickCsv(fname, e.target.files?.[0] ?? null)}
                    />
                  </label>
                ))}
              </div>
              <div className="flex flex-wrap items-end justify-between gap-4">
                <label className="flex flex-col gap-1">
                  <span className="text-[13px] font-medium text-[#475569]">
                    Durée d’une période (h)
                  </span>
                  <input
                    type="number"
                    min={0.1}
                    step={0.5}
                    value={csvDuration}
                    onChange={(e) => setCsvDuration(Number(e.target.value))}
                    className="focus-ring w-32 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-lg px-3 py-2 text-[15px]"
                  />
                </label>
                <button
                  type="button"
                  disabled={busy || CSV_REQUIRED.some((f) => !csvFiles[f])}
                  onClick={handleSubmitCsv}
                  className="focus-ring px-5 py-2.5 rounded-lg text-[15px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer disabled:opacity-45"
                >
                  Importer et vérifier les 4 CSV
                </button>
              </div>
            </div>
          )}
        </section>
      )}

      {/* Panneau spécifique au mode Exemple (depuis exemples/) */}
      {entryMode === "example" && (
        <section className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl p-5 flex flex-col gap-3">
          <h2 className="text-[18px] font-semibold text-[#0B1220]">Exemples disponibles</h2>
          <p className="text-[14px] text-[#475569]">
            Choisissez un exemple : ses données s’affichent ci-dessous et vous pouvez les modifier avant le calcul.
          </p>
          {state.examples.length === 0 ? (
            <p className="text-[14px] text-[#9A4A06]">
              Aucun fichier JSON trouvé dans le dossier exemples/.
            </p>
          ) : (
            <div className="flex flex-wrap gap-3">
              {state.examples.map((ex) => (
                <button
                  key={ex.filename}
                  type="button"
                  disabled={busy}
                  onClick={() => handleLoadExample(ex.filename)}
                  className="focus-ring inline-flex items-center gap-2.5 px-4 py-2.5 rounded-lg border border-[#0E4D92] bg-[#EAF2FA] hover:bg-[#DCEBFA] text-[14px] font-semibold text-[#0A3666] transition-colors duration-150 cursor-pointer disabled:opacity-50"
                >
                  <FileJson className="w-4 h-4 shrink-0" />
                  <span>Charger {ex.label}</span>
                  <span className="text-[13px] font-normal text-[#475569]">
                    ({ex.relativePath})
                  </span>
                </button>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Retours de validation et erreurs structurées */}
      {feedback && (
        <div
          role={feedback.kind === "error" ? "alert" : "status"}
          className={`rounded-r-xl border-l-4 px-5 py-3.5 text-[14px] flex flex-col gap-3 ${
            feedback.kind === "ok"
              ? "bg-[#ECFDF5] border-[#046C4E] text-[#064E3B]"
              : "bg-[#FEF2F2] border-[#B91C1C] text-[#7F1D1D]"
          }`}
        >
          <div className="flex items-start gap-2.5">
            {feedback.kind === "ok" ? (
              <CheckCircle2 className="w-5 h-5 text-[#046C4E] shrink-0 mt-0.5" />
            ) : (
              <AlertTriangle className="w-5 h-5 text-[#B91C1C] shrink-0 mt-0.5" />
            )}
            <span className="font-medium">{feedback.text}</span>
          </div>

          {validationErrors.length > 0 && (
            <div className="bg-[#FFFFFF] border border-[#FECACA] rounded-lg overflow-x-auto text-[#0B1220]">
              <table className="w-full text-[13px] text-left">
                <thead className="bg-[#FEF2F2] text-[#7F1D1D] border-b border-[#FECACA]">
                  <tr>
                    {validationErrors.some((e) => e.file) && (
                      <th className="py-2 px-3 font-semibold">Fichier</th>
                    )}
                    <th className="py-2 px-3 font-semibold">Tableau</th>
                    <th className="py-2 px-3 font-semibold">Ligne / Identifiant</th>
                    <th className="py-2 px-3 font-semibold">Champ</th>
                    <th className="py-2 px-3 font-semibold">Correction attendue</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#FEE2E2]">
                  {validationErrors.map((err, idx) => (
                    <tr key={idx}>
                      {validationErrors.some((e) => e.file) && (
                        <td className="py-2 px-3 font-medium whitespace-nowrap">
                          {err.file || "Saisie"}
                        </td>
                      )}
                      <td className="py-2 px-3 font-medium whitespace-nowrap">{err.table}</td>
                      <td className="py-2 px-3 tabular-nums whitespace-nowrap">
                        {[
                          err.row ? `Ligne ${err.row}` : "",
                          err.row_id ? err.row_id : "",
                        ]
                          .filter(Boolean)
                          .join(" · ") || "Général"}
                      </td>
                      <td className="py-2 px-3 whitespace-nowrap">{err.field}</td>
                      <td className="py-2 px-3">{err.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Éditeur complet des 4 tableaux + durée commune */}
      {editorVisible && (
        <section className="bg-[#FFFFFF] border border-[#DDE4EE] rounded-xl p-5 flex flex-col gap-5">
          <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 border-b border-[#EDF1F7] pb-4">
            <div className="flex flex-wrap items-end gap-4">
              <label className="flex flex-col gap-1">
                <span className="text-[13px] font-medium text-[#475569]">Nom du scénario</span>
                <input
                  type="text"
                  value={scenarioNameInput}
                  onChange={(e) => {
                    setScenarioNameInput(e.target.value);
                    setNeedsValidation(true);
                  }}
                  className="focus-ring w-56 bg-[#FFFFFF] border border-[#CBD5E1] rounded-lg px-3 py-1.5 text-[14px]"
                />
              </label>

              <label className="flex flex-col gap-1">
                <span className="text-[13px] font-medium text-[#475569]">
                  Durée commune d’une période (h)
                </span>
                <input
                  type="number"
                  min={0.1}
                  step={0.5}
                  value={draft.period_duration_hours}
                  onChange={(e) =>
                    mutateDraft((d) => ({
                      ...d,
                      period_duration_hours: Number(e.target.value),
                    }))
                  }
                  className="focus-ring w-32 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-lg px-3 py-1.5 text-[14px]"
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {needsValidation && (
                <span className="text-[13px] font-medium text-[#9A4A06]">
                  Modifications non validées
                </span>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={handleValidateManual}
                className="focus-ring px-4 py-2 rounded-lg text-[14px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer disabled:opacity-50"
              >
                Valider mes données
              </button>
            </div>
          </div>

          {/* Onglets des 4 tableaux */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div
              role="tablist"
              aria-label="Tableaux du scénario"
              className="inline-flex flex-wrap rounded-lg bg-[#F1F5F9] p-1 border border-[#DDE4EE] gap-0.5"
            >
              {(
                [
                  ["servers", `Serveurs (${draft.servers.length})`],
                  ["periods", `Périodes (${draft.periods.length})`],
                  ["workloads", `Demandes CPU (${draft.workloads.length})`],
                  ["preferences", `Préférences (${draft.allocation_preferences.length})`],
                ] as [ManualTableTab, string][]
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  aria-selected={activeTable === id}
                  onClick={() => setActiveTable(id)}
                  className={`focus-ring px-3 py-1.5 rounded-md text-[13px] font-medium transition-colors duration-150 cursor-pointer ${
                    activeTable === id
                      ? "bg-[#FFFFFF] text-[#0B1220] shadow-xs"
                      : "text-[#475569] hover:text-[#0B1220]"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {activeTable === "servers" && (
              <button
                type="button"
                onClick={addServerRow}
                className="focus-ring inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#0E4D92] hover:text-[#0B3D75] cursor-pointer"
              >
                <Plus className="w-4 h-4" />
                <span>Ajouter un serveur</span>
              </button>
            )}
            {activeTable === "periods" && (
              <button
                type="button"
                onClick={addPeriodRow}
                className="focus-ring inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#0E4D92] hover:text-[#0B3D75] cursor-pointer"
              >
                <Plus className="w-4 h-4" />
                <span>Ajouter une période</span>
              </button>
            )}
            {activeTable === "workloads" && (
              <button
                type="button"
                onClick={addWorkloadRow}
                className="focus-ring inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#0E4D92] hover:text-[#0B3D75] cursor-pointer"
              >
                <Plus className="w-4 h-4" />
                <span>Ajouter une demande CPU</span>
              </button>
            )}
            {activeTable === "preferences" && (
              <button
                type="button"
                onClick={addPreferenceRow}
                className="focus-ring inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#0E4D92] hover:text-[#0B3D75] cursor-pointer"
              >
                <Plus className="w-4 h-4" />
                <span>Ajouter une préférence</span>
              </button>
            )}
          </div>

          {/* Tableau 1 : Serveurs */}
          {activeTable === "servers" && (
            <div className="overflow-x-auto border border-[#DDE4EE] rounded-lg">
              <table className="w-full text-[14px] text-left">
                <thead className="bg-[#F8FAFC] text-[13px] text-[#475569] border-b border-[#DDE4EE]">
                  <tr>
                    <th className="py-2.5 px-3 font-medium">Serveur</th>
                    <th className="py-2.5 px-3 font-medium text-right">Capacité CPU (cœurs)</th>
                    <th className="py-2.5 px-3 font-medium text-right">Puissance repos (W)</th>
                    <th className="py-2.5 px-3 font-medium text-right">Puissance max (W)</th>
                    <th className="py-2.5 px-3 font-medium text-right">Maintenance (périodes)</th>
                    <th className="py-2.5 px-3 font-medium text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF1F7]">
                  {draft.servers.map((row, idx) => (
                    <tr key={idx}>
                      <td className="py-2 px-3">
                        <input
                          type="text"
                          value={row.server_id}
                          onChange={(e) => updateServer(idx, { server_id: e.target.value })}
                          className="focus-ring w-28 bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <input
                          type="number"
                          min={0}
                          step={1}
                          value={row.cpu_capacity}
                          onChange={(e) =>
                            updateServer(idx, { cpu_capacity: Number(e.target.value) })
                          }
                          className="focus-ring w-24 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <input
                          type="number"
                          min={0}
                          step={1}
                          value={row.idle_power_w}
                          onChange={(e) =>
                            updateServer(idx, { idle_power_w: Number(e.target.value) })
                          }
                          className="focus-ring w-24 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <input
                          type="number"
                          min={0}
                          step={1}
                          value={row.max_power_w}
                          onChange={(e) =>
                            updateServer(idx, { max_power_w: Number(e.target.value) })
                          }
                          className="focus-ring w-24 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <input
                          type="number"
                          min={0}
                          step={1}
                          value={row.maintenance_periods}
                          onChange={(e) =>
                            updateServer(idx, { maintenance_periods: Number(e.target.value) })
                          }
                          className="focus-ring w-24 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <button
                          type="button"
                          aria-label={`Supprimer le serveur ${row.server_id || idx + 1}`}
                          onClick={() => removeServerRow(idx)}
                          className="focus-ring p-1.5 rounded-md text-[#475569] hover:text-[#B91C1C] hover:bg-[#FEF2F2] cursor-pointer"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {draft.servers.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-4 px-3 text-center text-[13px] text-[#475569]">
                        Aucun serveur. Cliquez sur « Ajouter un serveur ».
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Tableau 2 : Périodes */}
          {activeTable === "periods" && (
            <div className="overflow-x-auto border border-[#DDE4EE] rounded-lg">
              <table className="w-full text-[14px] text-left">
                <thead className="bg-[#F8FAFC] text-[13px] text-[#475569] border-b border-[#DDE4EE]">
                  <tr>
                    <th className="py-2.5 px-3 font-medium">Période</th>
                    <th className="py-2.5 px-3 font-medium text-right">Tarif (DT/kWh)</th>
                    <th className="py-2.5 px-3 font-medium text-right">
                      Max. maintenances simultanées
                    </th>
                    <th className="py-2.5 px-3 font-medium text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF1F7]">
                  {draft.periods.map((row, idx) => (
                    <tr key={idx}>
                      <td className="py-2 px-3">
                        <input
                          type="text"
                          value={row.period_id}
                          onChange={(e) => updatePeriod(idx, { period_id: e.target.value })}
                          className="focus-ring w-28 bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <input
                          type="number"
                          min={0}
                          step={0.01}
                          value={row.electricity_price_dt_kwh}
                          onChange={(e) =>
                            updatePeriod(idx, {
                              electricity_price_dt_kwh: Number(e.target.value),
                            })
                          }
                          className="focus-ring w-28 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <input
                          type="number"
                          min={0}
                          step={1}
                          value={row.max_parallel_maintenance}
                          onChange={(e) =>
                            updatePeriod(idx, {
                              max_parallel_maintenance: Number(e.target.value),
                            })
                          }
                          className="focus-ring w-24 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <button
                          type="button"
                          aria-label={`Supprimer la période ${row.period_id || idx + 1}`}
                          onClick={() => removePeriodRow(idx)}
                          className="focus-ring p-1.5 rounded-md text-[#475569] hover:text-[#B91C1C] hover:bg-[#FEF2F2] cursor-pointer"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {draft.periods.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-4 px-3 text-center text-[13px] text-[#475569]">
                        Aucune période. Cliquez sur « Ajouter une période ».
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Tableau 3 : Demandes CPU (sélection des périodes existantes) */}
          {activeTable === "workloads" && (
            <div className="overflow-x-auto border border-[#DDE4EE] rounded-lg">
              <table className="w-full text-[14px] text-left">
                <thead className="bg-[#F8FAFC] text-[13px] text-[#475569] border-b border-[#DDE4EE]">
                  <tr>
                    <th className="py-2.5 px-3 font-medium">Tâche</th>
                    <th className="py-2.5 px-3 font-medium">Période</th>
                    <th className="py-2.5 px-3 font-medium text-right">Demande CPU (cœurs)</th>
                    <th className="py-2.5 px-3 font-medium text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF1F7]">
                  {draft.workloads.map((row, idx) => (
                    <tr key={idx}>
                      <td className="py-2 px-3">
                        <input
                          type="text"
                          value={row.workload_id}
                          onChange={(e) => updateWorkload(idx, { workload_id: e.target.value })}
                          className="focus-ring w-32 bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3">
                        <select
                          value={row.period_id}
                          onChange={(e) => updateWorkload(idx, { period_id: e.target.value })}
                          className="focus-ring bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        >
                          <option value="">Sélectionner...</option>
                          {existingPeriodIds.map((pid) => (
                            <option key={pid} value={pid}>
                              {pid}
                            </option>
                          ))}
                          {row.period_id && !existingPeriodIds.includes(row.period_id) && (
                            <option value={row.period_id}>{row.period_id} (inconnu)</option>
                          )}
                        </select>
                      </td>
                      <td className="py-2 px-3 text-right">
                        <input
                          type="number"
                          min={0}
                          step={0.5}
                          value={row.cpu_demand}
                          onChange={(e) =>
                            updateWorkload(idx, { cpu_demand: Number(e.target.value) })
                          }
                          className="focus-ring w-28 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <button
                          type="button"
                          aria-label={`Supprimer la demande ${row.workload_id} / ${row.period_id}`}
                          onClick={() => removeWorkloadRow(idx)}
                          className="focus-ring p-1.5 rounded-md text-[#475569] hover:text-[#B91C1C] hover:bg-[#FEF2F2] cursor-pointer"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {draft.workloads.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-4 px-3 text-center text-[13px] text-[#475569]">
                        Aucune demande CPU. Cliquez sur « Ajouter une demande CPU ».
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}

          {/* Tableau 4 : Préférences d'allocation (sélection serveurs + tâches existants) */}
          {activeTable === "preferences" && (
            <div className="overflow-x-auto border border-[#DDE4EE] rounded-lg">
              <table className="w-full text-[14px] text-left">
                <thead className="bg-[#F8FAFC] text-[13px] text-[#475569] border-b border-[#DDE4EE]">
                  <tr>
                    <th className="py-2.5 px-3 font-medium">Serveur</th>
                    <th className="py-2.5 px-3 font-medium">Tâche</th>
                    <th className="py-2.5 px-3 font-medium text-right">Pénalité d’allocation</th>
                    <th className="py-2.5 px-3 font-medium text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#EDF1F7]">
                  {draft.allocation_preferences.map((row, idx) => (
                    <tr key={idx}>
                      <td className="py-2 px-3">
                        <select
                          value={row.server_id}
                          onChange={(e) => updatePreference(idx, { server_id: e.target.value })}
                          className="focus-ring bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        >
                          <option value="">Sélectionner...</option>
                          {existingServerIds.map((sid) => (
                            <option key={sid} value={sid}>
                              {sid}
                            </option>
                          ))}
                          {row.server_id && !existingServerIds.includes(row.server_id) && (
                            <option value={row.server_id}>{row.server_id} (inconnu)</option>
                          )}
                        </select>
                      </td>
                      <td className="py-2 px-3">
                        <select
                          value={row.workload_id}
                          onChange={(e) => updatePreference(idx, { workload_id: e.target.value })}
                          className="focus-ring bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        >
                          <option value="">Sélectionner...</option>
                          {existingWorkloadIds.map((wid) => (
                            <option key={wid} value={wid}>
                              {wid}
                            </option>
                          ))}
                          {row.workload_id && !existingWorkloadIds.includes(row.workload_id) && (
                            <option value={row.workload_id}>{row.workload_id} (inconnu)</option>
                          )}
                        </select>
                      </td>
                      <td className="py-2 px-3 text-right">
                        <input
                          type="number"
                          min={0}
                          step={0.5}
                          value={row.penalty}
                          onChange={(e) =>
                            updatePreference(idx, { penalty: Number(e.target.value) })
                          }
                          className="focus-ring w-28 text-right tabular-nums bg-[#FFFFFF] border border-[#CBD5E1] rounded-md px-2.5 py-1 text-[14px]"
                        />
                      </td>
                      <td className="py-2 px-3 text-right">
                        <button
                          type="button"
                          aria-label={`Supprimer la préférence ${row.server_id} / ${row.workload_id}`}
                          onClick={() => removePreferenceRow(idx)}
                          className="focus-ring p-1.5 rounded-md text-[#475569] hover:text-[#B91C1C] hover:bg-[#FEF2F2] cursor-pointer"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {draft.allocation_preferences.length === 0 && (
                    <tr>
                      <td colSpan={4} className="py-4 px-3 text-center text-[13px] text-[#475569]">
                        Aucune préférence. Cliquez sur « Ajouter une préférence ».
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
