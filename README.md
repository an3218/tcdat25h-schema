# TCDAT25h-schema

En egen schemasida för TCDAT25h (civilingenjör datateknik, Malmö universitet).
Data kommer från en iCal-prenumeration i TimeEdit.

- `build.py` hämtar flödet och bygger `site/index.html` (bara Pythons standardbibliotek).
- `template.html` är sidan. Schemat bakas in som JSON vid bygget.
- `.github/workflows/update.yml` bygger om och publicerar på GitHub Pages var 30:e minut.

## Köra lokalt

```bash
echo 'https://cloud.timeedit.net/se_mau/web/student/....ics' > .ics-url
python3 build.py
xdg-open site/index.html
```

## GitHub Pages

1. Lägg prenumerationslänken som repo-hemlighet `TIMEEDIT_ICS_URL`.
2. Settings → Pages → Source: GitHub Actions.

Prenumerationslänken är en nyckel till schemat: lägg den aldrig i koden.
Kursnamn läggs till i `COURSES` i `build.py` när nya kurser dyker upp.

## Wordle-topplista

`wordle/Code.gs` är ett Google Apps Script som sparar resultat i ett Google Kalkylark.
Klistra in det i kalkylarkets Apps Script, byt `GROUP_CODE`, kör `setup` en gång och
distribuera som webbapp (Kör som: jag, Åtkomst: alla). Lägg webbappens adress i
`WORDLE_API` i `build.py`. Gruppkoden ligger bara i Apps Script, aldrig i det här repot.
