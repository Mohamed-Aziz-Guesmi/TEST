import { Download, Loader2, Play } from "lucide-react";
import type { ActiveTab } from "../types";
import { OrdoLogo } from "./OrdoLogo";

interface TopBarProps {
  activeTab: ActiveTab;
  onTabChange: (tab: ActiveTab) => void;
  onOpenWelcome: () => void;
  canCalculate: boolean;
  canExport: boolean;
  busy: boolean;
  onCalculate: () => void;
  onExportReference: () => void;
}

const TABS: { id: ActiveTab; label: string }[] = [
  { id: "needs", label: "Mes besoins" },
  { id: "planning", label: "Mon planning" },
  { id: "compare", label: "Comparer" },
];

export function TopBar({
  activeTab,
  onTabChange,
  onOpenWelcome,
  canCalculate,
  canExport,
  busy,
  onCalculate,
  onExportReference,
}: TopBarProps) {
  return (
    <header className="sticky top-0 z-30 w-full bg-[#FFFFFF]/95 backdrop-blur-sm border-b border-[#DDE4EE]">
      {/* Grille 3 colonnes (1fr auto 1fr) : les onglets centraux gardent exactement les mêmes coordonnées sur les 3 écrans */}
      <div className="max-w-[1440px] mx-auto px-3 sm:px-8 h-[60px] grid grid-cols-[auto_1fr] md:grid-cols-[1fr_auto_1fr] items-center gap-2 md:gap-4">
        {/* Gauche : logo et nom Ordo */}
        <div className="flex items-center justify-self-start">
          <button
            type="button"
            onClick={onOpenWelcome}
            className="focus-ring inline-flex items-center gap-2 rounded-lg py-1 pr-1 sm:pr-2 text-[17px] sm:text-[18px] font-semibold tracking-[-0.03em] text-[#0B1220] hover:text-[#0E4D92] transition-colors duration-150 cursor-pointer"
          >
            <OrdoLogo size={24} />
            <span>Ordo</span>
          </button>
        </div>

        {/* Centre : navigation 3 onglets à coordonnées fixes (poids constant pour éviter tout décalage en px) */}
        <nav
          aria-label="Navigation principale"
          data-testid="main-nav"
          className="flex items-center justify-self-end md:justify-self-center gap-3.5 sm:gap-8 h-full"
        >
          {TABS.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                data-tab={tab.id}
                aria-current={active ? "page" : undefined}
                onClick={() => onTabChange(tab.id)}
                className={`focus-ring relative h-full inline-flex items-center px-0.5 sm:px-1 text-[13.5px] sm:text-[15px] font-medium whitespace-nowrap transition-colors duration-150 cursor-pointer ${
                  active ? "text-[#0B1220]" : "text-[#475569] hover:text-[#0B1220]"
                }`}
              >
                {tab.label}
                {active && (
                  <span className="absolute bottom-0 left-0 right-0 h-[2px] bg-[#0E4D92]" />
                )}
              </button>
            );
          })}
        </nav>

        {/* Droite : espace réservé pour les actions de la page (sans décaler le centre) */}
        <div className="hidden md:flex items-center justify-self-end gap-4 min-w-[210px] justify-end">
          {activeTab === "planning" && canExport && (
            <button
              type="button"
              onClick={onExportReference}
              className="focus-ring inline-flex items-center gap-1.5 text-[14px] font-medium text-[#0E4D92] hover:text-[#0B3D75] whitespace-nowrap transition-colors duration-150 cursor-pointer"
            >
              <Download className="w-4 h-4 shrink-0" />
              <span>Exporter ZIP</span>
            </button>
          )}

          {activeTab === "planning" && canCalculate && (
            <button
              type="button"
              disabled={busy}
              onClick={onCalculate}
              className="focus-ring inline-flex items-center gap-2 px-4 py-2 rounded-lg text-[14px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] whitespace-nowrap transition-colors duration-150 cursor-pointer disabled:opacity-60 disabled:cursor-wait"
            >
              {busy ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Play className="w-3.5 h-3.5 fill-current" />
              )}
              <span>{busy ? "Calcul..." : "Calculer"}</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
