# ApexMacro : mode d'emploi

Un agent construit sur la recherche universitaire. Il trade **7 devises contre le dollar**, tout seul, et change
surtout de position **une fois par mois**.

**À savoir avant de commencer.** Sur 2010-2025, après les frais, son résultat attendu est proche de **zéro** : une
année sur une démo de 25 000 $ finit le plus souvent entre -1 100 $ et +1 200 $, et une année sur deux est positive.
Il est réservé à un compte démo.

## Ses quatre cerveaux

| Cerveau | Son idée |
|---|---|
| Momentum | Acheter les devises qui montent le plus depuis un mois, vendre les plus faibles |
| Trend | Suivre la direction des 12 derniers mois |
| Carry | Acheter les devises qui rapportent le plus d'intérêts, vendre celles qui en rapportent le moins. Il s'écarte quand le marché s'affole |
| Dollar | Acheter ou vendre toutes les devises selon que le dollar rapporte moins ou plus qu'elles |

Le conseil donne à chacun la même part de risque.

## Installer

1. Ouvre un **nouveau compte démo** : 25 000 $, en dollars, avec l'option **couverture (hedge)**. Ne prends pas un
   compte surveillé par RiskGuard : l'agent refuserait de démarrer.
2. Sur le VPS, remplace l'ancien dossier `RiskGuard` dans `MQL5/Experts` par le nouveau.
3. Ouvre `ApexMacro.mq5` et clique sur **Compiler**. Il faut **0 errors**.
4. Dans MT5, Navigateur > clic droit sur **Expert Advisors** > **Actualiser**.
5. Fais glisser **ApexMacro** sur un graphique. Coche **Autoriser le trading algo** et écris le numéro du compte
   démo dans `InpAccount`.
6. Clique sur **Trading Algo** en haut : il doit être vert.

Il ne trade que de 9 h à 17 h, heure de Paris (3 h à 11 h à New York), quand les frais sont bas.

## Ses freins

- Chaque position a un stop d'urgence très large. S'il est touché, la devise est laissée tranquille jusqu'au mois suivant.
- Si le compte perd **10 %** depuis son plus haut, il ferme tout et s'arrête pour de bon.
- Il refuse un compte réel, un compte qui a déjà perdu plus de 2 % et un compte surveillé par RiskGuard.

## Ce que tu dois faire

Une fois par mois, vérifie les taux des banques centrales dans `InpRates`, puis mets la date du jour dans
`InpRatesChecked`. Après deux mois sans vérification, il te le rappelle.

Ne mets pas ApexAgent sur le même compte : les deux se gêneraient.
