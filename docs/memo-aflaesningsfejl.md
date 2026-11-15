# Memo: Udsving i fjernvarme-aflæsninger

Analyse 15/11-2026 af Home Assistant-historik for `sensor.fjernvarme_*` (12/11 kl. 20:00 – 13/11 kl. 23:00 UTC).

## Symptom

`sensor.fjernvarme_2` godkendte den 13/11 kl. 01:19 UTC værdien **4027** i stedet for 40270, altså en faktor 10 for lidt. Bagefter blev de rigtige værdier afvist som "increase larger than 3", indtil 02:12.

| Tid (UTC) | Rå aflæsning | Status |
|---|---|---|
| 01:09 | `004027` (6 cifre) | Rejected: lower than last reading (40270) |
| 01:12 | `004027` | Confidence too low |
| 01:16 | `004027` | Rejected: lower than last reading |
| **01:19** | **`004027`** | **OK** → `fjernvarme_2 = 4027` |
| 01:22 | `0040274` | Rejected: increase larger than 3 |
| 01:39–02:06 | `40270` / `40272` / `40273` | Rejected: increase larger than 3 |
| 02:12 | `0040273` (3. gang i træk) | OK |

## Årsag (bekræftet i koden)

I `espmeter/app/main.py` står `ACCEPT_AFTER_REPEATS = 3`. `_check()` godkender en afvist værdi, hvis den samme værdi er læst 3 gange i træk. Aflæsninger med for lav confidence nulstiller ikke tælleren.

Forløbet var: afvist kl. 01:09 (tæller 1), for lav confidence kl. 01:12 (tæller uændret), afvist kl. 01:16 (tæller 2), og kl. 01:19 blev tælleren 3, så `004027` blev godkendt.

Det giver ikke mening at stole på gentagelser her, fordi OCR-fejlene er systematiske: det samme billede giver den samme fejl. Reglen godkender også værdier, der er lavere end den sidste.

## OCR-fejl i loggen (114 rå aflæsninger)

- 7 havde 6 cifre (`004027`, `004028`, `004029`, `004036`), hvilket giver en faktor 10 for lidt.
- 9 havde 8 cifre (`00402947`, `00403044` …), hvilket giver en faktor 10 for meget.
- Derudover enkelte forkerte cifre (`8040314`, `0040377`) og et sidste ciffer, der skifter mellem 0/2 og 2/4.
- Sandsynligvis ligger ROI'ens højre kant lige på et ciffer.

## Andet

"+3"-grænsen (`max_increase`) er fast og afhænger ikke af tiden. Den afviste fx 40304 efter 47 minutter uden en godkendt værdi (sidst godkendt: 40300), og når værdien hænger fast på den måde, ender gentagelsesreglen med at godkende den alligevel.

## Planlagte rettelser

1. Afvis aflæsninger med forkert antal cifre (antallet sættes som indstilling, 7 for denne måler).
2. Godkend aldrig en lavere værdi. Ved målerskift nulstilles den sidste værdi manuelt.
3. Lad den tilladte stigning afhænge af tiden siden sidste godkendte værdi.
4. Fjern gentagelsesreglen, eller brug den kun på værdier med korrekt antal cifre, der ligger højere end den sidste godkendte og inden for et rimeligt interval.
5. Juster ROI'en, så der er luft omkring de 7 cifre.
