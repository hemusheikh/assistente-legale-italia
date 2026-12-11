---
name: verifica-fonti
description: Verify Italian legal citations against actually consulted sources and flag unread or conflicting material.
---

# Verifica delle fonti

Non è consulenza legale. Per ogni affermazione separa la fonte primaria dalla prassi e dai commenti. Registra tipo di fonte, collegamento realmente aperto, data di lettura, versione temporale e passaggio pertinente. Non attribuire a una sentenza ciò che risulta solo da una massima. Un testo citato ma non letto resta NON VERIFICATO; una ricerca web non equivale alla lettura della fonte. Conserva i documenti locali solo nel luogo scelto dall'utente.

Il controllo euristico locale è `python3 "${CLAUDE_PLUGIN_ROOT}/skills/ricerca-italia/scripts/citazioni.py" --help`. Può individuare riferimenti e confrontarli con letture fornite dall'utente, ma non apre le fonti e non dimostra l'esattezza o la vigenza delle norme. Per il formato dei dati consulta `skills/ricerca-italia/references/fonti.md` nel plugin.
