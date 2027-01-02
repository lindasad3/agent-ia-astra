# L'agent APEX : mode d'emploi

Il trade **tout seul**, sur un **compte démo**. Il apprend à chaque démarrage sur les anciens prix, puis
après chaque nouvelle bougie d'une heure.

**À savoir avant de commencer.** Sur les prix de 2018 à 2026, il perd encore un peu après les frais : environ
265 $ par an sur une démo de 25 000 $. Il sert à apprendre et à s'améliorer. Il refuse tout compte à qui il
reste moins de 500 $ de marge, donc ton compte à 400 $.

## Installer

1. Sur le VPS, remplace l'ancien dossier `RiskGuard` dans `MQL5/Experts` par le nouveau.
2. Ouvre `RiskGuard.mq5`, clique sur **Compiler**. Fais pareil avec `ApexAgent.mq5`. Il faut **0 errors**.
3. Dans MT5, ouvre un **compte démo de 25 000 $**, avec la case couverture (hedge) cochée si elle existe.
   Note son numéro.
4. Navigateur > clic droit sur **Expert Advisors** > **Actualiser**.
5. **Premier graphique :** fais glisser **RiskGuard**. Coche **Autoriser le trading algo** et choisis **Enforce**.
6. **Deuxième graphique :** fais glisser **ApexAgent**. Coche **Autoriser le trading algo** et écris le numéro du
   compte démo dans `InpAccount`.
7. Clique sur **Trading Algo** en haut : il doit être vert.

Le deuxième graphique affiche d'abord `Loading the price history...`, puis le classement des cerveaux. Il peut
se passer plusieurs heures, parfois une journée, avant le premier trade. C'est normal.

## Ce qu'il fait

- Il regarde l'euro, la livre, le yen et l'or, une fois par heure.
- Il ouvre surtout entre l'ouverture de Londres et l'après-midi à New York.
- Chaque trade a un stop et un objectif deux fois plus loin.
- Il ferme après deux jours, et toujours avant le week-end.
- Il ne trade pas 45 minutes avant ou après une grosse annonce économique.
- RiskGuard fixe le risque : 20 $ par trade au plus, 50 $ de perte par jour au plus.

## Les deux modes

| `InpMode` | Ce qu'il trade |
|---|---|
| Learn | Les cerveaux qui marchent le mieux en ce moment, environ 3 trades par jour |
| Proof | Seulement ce qui est prouvé statistiquement, environ 2 trades par mois |

## Suivre ses progrès

Le panneau et un message par jour donnent le nombre de trades, le résultat et un verdict. Avant 200 trades, le
résultat ne veut rien dire, en bien comme en mal.

Il n'y a pas de bouton pour l'arrêter en douceur : enlève **ApexAgent** de son graphique. Ses trades ouverts
gardent leur stop et leur objectif, mais plus personne ne les fermera avant le week-end.
