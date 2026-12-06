# Ordo — Projet de Recherche Opérationnelle (INSAT · RT3)

Application de bureau Windows (**100 % hors ligne**) dédiée à l’aide à la décision pour l’exploitation énergétique et la maintenance d’un centre de données. Elle enchaîne trois modèles d’optimisation mathématique couvrant les trois classes de la programmation linéaire sous **Python** et **Gurobi 14.0** :

1. **Module 1 — PLNE (`selection.py`)** : planification des fenêtres continues de maintenance préventive (disponibilité $a_{s,t}$).
2. **Module 2 — PLM (`scheduling.py`)** : allumage des serveurs et cœurs CPU ouverts minimisant le coût électrique total en DT ($u^*_{s,t}$).
3. **Module 3 — PL (`allocation.py`)** : répartition continue des charges applicatives sur les serveurs actifs minimisant les pénalités d’affinité ($x^*_{s,w,t}$).

---

## Équipe de réalisation (INSAT · Filière RT3)

- **Mohamed Aziz Guesmi** — *Team Leader & Integration*
- **Mabrouki Mohamed Yassine** — *PLNE Specialist*
- **Hakim Saidi** — *PLM Specialist*
- **Ilyes Zouari** — *PL Specialist*
- **Yassin Drissi** — *Data & Backend Developer*
- **Amine Hamad** — *UI & Visualization Developer*

---

## Prérequis

- **Python 3.11 à 3.13** (testé sous Python 3.13 sur Windows 10/11).
- **Gurobi (`gurobipy`)** : la licence restreinte intégrée (2 000 variables et 2 000 contraintes par modèle) suffit pour tous les jeux fournis et les tests. Le module PL atteint cette limite le premier, car il compte une variable par triplet serveur × charge × période (par exemple 20 serveurs × 5 charges × 24 périodes = 2 400 variables). Au-delà, configurez une licence académique locale (`GRB_LICENSE_FILE`) ; sans elle, Ordo signale une erreur de licence.
- **Windows WebView2** : déjà intégré à Windows 10/11. *(Node.js n’est pas nécessaire : le frontend est déjà compilé dans `desktop/dist/`.)*

---

## Installation et lancement d’Ordo

Depuis la racine `Projet_RO` dans PowerShell :

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\desktop\Lancer_RO_Desktop.cmd
```

Si `python` ouvre le Microsoft Store ou est introuvable, remplacez la première commande par `py -m venv .venv` (lanceur Python officiel pour Windows).

Les fois suivantes, un simple **double-clic sur `desktop\Lancer_RO_Desktop.cmd`** ouvre directement la fenêtre **Ordo** hors ligne.

---

## Jeu de référence et résultats attendus

Les données d’entrée sont fournies aux formats **JSON** (`exemples/exemple_commun.json`) et **4 fichiers CSV** (`data/servers.csv`, `periods.csv`, `workloads.csv`, `allocation_preferences.csv`).

| Scénario | Statut | Score PLNE | Énergie | Coût électrique | Score PL |
|---|---|---:|---:|---:|---:|
| **Référence** (`W1/T3 = 5`) | `optimal` | `14` | `0,746 kWh` | `0,2238 DT` | `19` |
| **Hausse en T3** (`W1/T3 = 9`) | `optimal` | `18` | `0,884 kWh` | `0,2652 DT` | `27` |
| **Surcharge en T3** (`W1/T3 = 22`) | `infeasible` | — | Indisponible | Indisponible | — |
| **Tarif électricité +50 %** | `optimal` | `14` | `0,746 kWh` | `0,3357 DT` | `19` |

---

## Reproduire les tests automatisés

Depuis la racine `Projet_RO` :

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe verifier.py
```

`pytest` exécute les 80 tests (`tests/` pour les modules et le backend, `desktop/tests/` pour l’application, configuration dans `pytest.ini`). `verifier.py` rejoue la chaîne réelle sur les trois scénarios W1/T3 du tableau ci-dessus (5, 9 et 22 cœurs), vérifie leurs valeurs et leur export ZIP, puis affiche `OK` pour chacun.

---

## Organisation de l’archive

```text
Projet_RO/
├── Rapport_Projet_RO.pdf       # Compte rendu académique complet (PDF)
├── README.md                   # Documentation et instructions d’exécution
├── .gitignore                  # Règles d’exclusion Git
├── requirements.txt            # Dépendances Python (Flask, pywebview, Gurobi, pytest)
├── selection.py                # Module 1 — PLNE (maintenances préventives)
├── scheduling.py               # Module 2 — PLM (allumage et coût électrique)
├── allocation.py               # Module 3 — PL (répartition des charges CPU)
├── pipeline.py                 # Orchestrateur séquentiel PLNE → PLM → PL
├── data_handler.py             # Import JSON/CSV, validation, scénarios, export ZIP
├── pytest.ini                  # Configuration des tests (chemins, dossiers)
├── exemples/                   # Jeu de référence JSON, chargeable dans Ordo
├── data/                       # Même jeu en 4 CSV + durée de période + sortie PLNE de référence
├── desktop/                    # Application de bureau Windows Ordo (hors ligne)
│   ├── Lancer_RO_Desktop.cmd   # Lanceur Windows double-clic
│   ├── main.py                 # Fenêtre native pywebview + serveur Flask
│   ├── assets/ordo.ico         # Icône 3D de l’application
│   ├── ro_desktop/             # Serveur Flask, validation et présentateur
│   ├── dist/                   # Bundle frontend compilé (100 % hors ligne)
│   ├── frontend/               # Code source React / TypeScript
│   └── tests/test_desktop.py   # Tests automatisés de l’application bureau
├── verifier.py                 # Vérification rapide de la chaîne Gurobi réelle
└── tests/                      # Tests unitaires (3 modules, backend) et d’intégration
```
