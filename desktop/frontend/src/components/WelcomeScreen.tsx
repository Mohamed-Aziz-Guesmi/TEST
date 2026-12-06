import { ArrowRight } from "lucide-react";
import { OrdoLogo } from "./OrdoLogo";

interface WelcomeScreenProps {
  onContinue: () => void;
}

export function WelcomeScreen({ onContinue }: WelcomeScreenProps) {
  return (
    <div className="min-h-screen w-full bg-[#F8FAFC] text-[#0B1220] flex items-center justify-center px-6 sm:px-12 py-12">
      <div className="w-full max-w-[1040px] grid grid-cols-1 md:grid-cols-12 gap-10 md:gap-12 items-center">
        {/* Colonne gauche : identité Ordo et logo */}
        <div className="md:col-span-5 flex flex-col items-start md:border-r md:border-[#DDE4EE] md:pr-10">
          <div className="flex items-center gap-4">
            <OrdoLogo size={64} />
            <span className="text-[clamp(2rem,3.6vw,2.75rem)] font-semibold tracking-[-0.04em] leading-none text-[#0B1220]">
              Ordo
            </span>
          </div>

          {/* Schéma minimaliste de planning (sans texte décoratif superflu) */}
          <div
            aria-hidden="true"
            className="mt-10 w-full max-w-[290px] bg-[#FFFFFF] border border-[#DDE4EE] rounded-2xl p-5 flex flex-col gap-3"
          >
            <div className="grid grid-cols-4 gap-2">
              <div className="h-3 rounded-full bg-[#0E4D92]" />
              <div className="h-3 rounded-full bg-[#0E4D92]" />
              <div className="col-span-2 h-3 rounded-full bg-[#E69B38]" />
            </div>
            <div className="grid grid-cols-4 gap-2">
              <div className="h-3 rounded-full bg-[#2B6CB0]" />
              <div className="h-3 rounded-full bg-[#2B6CB0]/60" />
              <div className="h-3 rounded-full bg-[#2B6CB0]" />
              <div className="h-3 rounded-full bg-[#2B6CB0]/80" />
            </div>
            <div className="grid grid-cols-4 gap-2">
              <div className="h-3 rounded-full bg-[#5A8FC2]" />
              <div className="h-3 rounded-full bg-[#E2E8F0]" />
              <div className="h-3 rounded-full bg-[#E2E8F0]" />
              <div className="h-3 rounded-full bg-[#E2E8F0]" />
            </div>
          </div>
        </div>

        {/* Colonne droite : texte validé et bouton Continuer */}
        <div className="md:col-span-7 flex flex-col items-start max-w-[52ch]">
          <h1 className="text-[clamp(2rem,3.6vw,2.85rem)] font-semibold tracking-[-0.04em] leading-[1.08] text-[#0B1220]">
            Bienvenue dans Ordo
          </h1>
          <p className="mt-5 text-[18px] leading-[1.55] text-[#475569]">
            Planifiez la maintenance de vos serveurs, assurez la continuité du service et limitez
            vos coûts d’électricité.
          </p>
          <button
            type="button"
            onClick={onContinue}
            className="focus-ring mt-9 inline-flex items-center gap-2.5 px-6 py-3 rounded-xl text-[15px] font-semibold text-white bg-[#0E4D92] hover:bg-[#0B3D75] transition-colors duration-150 cursor-pointer"
          >
            <span>Continuer</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
