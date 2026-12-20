# Qualité & Suivi des Rebuts — module Odoo `mrp_quality_scrap`

Mini-projet ERP (5ᵉ année Génie Industriel & Mécatronique) — **Odoo 18 Community, on-premise Windows**.
Le module enregistre les **non-conformités** sur les **ordres de fabrication (OF)**, décide du sort des pièces
(rebut / retouche / dérogation) et calcule les **taux de défauts**, le **FPY**, le **coût des rebuts** et un **Pareto**.

> Compatible Odoo 17 en remplaçant les balises `<list>` par `<tree>` et `list` par `tree` dans les `view_mode` (voir *Notes de version*).

## Fonctionnalités
| Fonction | Détail |
|---|---|
| Non-conformités | Modèle `quality.nonconformity` (n° auto `NC/2026/0001`, chatter, statuts Brouillon → Confirmée → Clôturée) |
| Types de défauts | Modèle `quality.defect.type` avec gravité (mineur / majeur / critique), 6 types fournis |
| Décision | Rebut / retouche / dérogation ; quantité rebutée calculée, coût = qté × coût standard |
| Rebut de stock | Bouton « Créer le rebut de stock » → `stock.scrap` lié à l'OF (brouillon, à valider) |
| KPI sur l'OF | Onglet **Qualité** : taux de défauts, FPY, qté rebutée, bouton intelligent |
| Alerte (gateway) | Si taux d'un OF > seuil (5 % par défaut) : note sur l'OF + activité d'analyse des causes |
| Tableau de bord | *Fabrication › Qualité › Taux de défauts et rebuts* : par produit + Pareto + contrôle croisé SQL |
| Analyse | Vues pivot / graphique sur les non-conformités |

**Formules** : `taux de défauts (%) = Σ qté défectueuse / Σ qté produite × 100` · `FPY = 100 − taux` · `coût = Σ qté rebutée × coût standard`.
Périmètre du tableau de bord : OF *Terminés* dont la date de fin est dans la période, non-conformités *Confirmées/Clôturées*.

## Structure du dépôt
```
odoo-custom-addons/
├── mrp_quality_scrap/        # module Odoo (manifest, models, views, security, data, tests)
├── scripts/seed_data.py      # données de démonstration (Phase 2)
├── odoo.conf.example         # fichier de configuration modèle
└── README.md
```

## Installation (Windows)
1. Installer **Odoo 18 Community** (installateur Windows, options par défaut, PostgreSQL inclus).
2. Cloner ce dépôt dans `C:\odoo-custom-addons` :
   ```bat
   git clone https://github.com/<votre-compte>/odoo-custom-addons.git C:\odoo-custom-addons
   mkdir C:\odoo-data
   copy C:\odoo-custom-addons\odoo.conf.example C:\odoo-custom-addons\odoo.conf
   ```
   Puis ouvrir `odoo.conf` et corriger `addons_path` (dossier `server\odoo\addons` de votre installation Odoo 18).
3. Arrêter le service Windows *Odoo Server* (`services.msc`) pour libérer la base, puis lancer :
   ```bat
   "C:\Program Files\Odoo 18.0.XXXXXXXX\python\python.exe" "C:\Program Files\Odoo 18.0.XXXXXXXX\server\odoo-bin" -c C:\odoo-custom-addons\odoo.conf
   ```
4. Ouvrir http://localhost:8070 → créer la base `test` (sans données de démo).
5. *Apps* → installer **Fabrication** (MRP) et **Inventaire**. Activer le mode développeur → *Apps › Mettre à jour la liste des apps* → rechercher **Qualité & Suivi des Rebuts** → *Activer*.
6. *Paramètres › Utilisateurs* : donner à `admin` le droit **Fabrication : Administrateur**, puis se reconnecter.

## Données de test (5 produits, 2 partenaires, 8 OF, 10 non-conformités)
Dans une invite de commandes **cmd** (pas PowerShell), sur une seule ligne :
```bat
"C:\Program Files\Odoo 18.0.XXXXXXXX\python\python.exe" "C:\Program Files\Odoo 18.0.XXXXXXXX\server\odoo-bin" shell -c C:\odoo-custom-addons\odoo.conf -d test < C:\odoo-custom-addons\scripts\seed_data.py
```
(Odoo doit être arrêté pendant cette commande.)

## Validation
Avec les données du script, le tableau de bord (période : 120 derniers jours) doit afficher :

| Produit | Qté produite | Qté défectueuse | Qté rebutée | Taux de défauts | Coût rebuts |
|---|---:|---:|---:|---:|---:|
| Arbre de transmission | 170 | 11 | 9 | 6,47 % | 585 |
| Carter moteur aluminium | 430 | 24 | 19 | 5,58 % | 798 |
| Support de palier | 350 | 16 | 14 | 4,57 % | 252 |
| **Total** | **950** | **51** | **42** | **5,37 %** (FPY 94,63 %) | **1 635** |

Pareto : Dimension 23 (45,1 %) → Soudure 10 → Matière 7 → Assemblage 6 → Rayure 5.
Le bloc *Vérification* du tableau de bord recompte la quantité défectueuse par une requête SQL indépendante (`✔ Cohérent`).

Tests automatiques :
```bat
"...\python.exe" "...\odoo-bin" -c C:\odoo-custom-addons\odoo.conf -d test_unit -i mrp_quality_scrap --test-tags mrp_quality_scrap --stop-after-init
```

## Réglage du seuil d'alerte
*Paramètres › Technique › Paramètres système* → clé `mrp_quality_scrap.defect_threshold` (valeur par défaut `5.0`).

## Notes de version
- Odoo 18 : `<list>` / `view_mode = list`, attributs `invisible="expr"`.
- Odoo 17 : remplacer `<list>` par `<tree>` et `list` par `tree` (fichiers `views/*.xml`, `mrp_production.py`).
- Les dates du tableau de bord sont interprétées en UTC.
