---
name: pec
description: Analyze Italian certified-email receipts without asserting legal notification or delivery effects.
---

# Analisi delle ricevute PEC

Non è consulenza legale. Usa esclusivamente ricevute fornite dall'utente. Distingui accettazione, consegna, mancata consegna e stati non riconosciuti; segnala conflitti fra intestazioni e dati. Non affermare che una ricevuta provi notifica, deposito o accoglimento. La presenza di una firma non equivale alla verifica della firma.

Lo strumento locale `python3 "${CLAUDE_PLUGIN_ROOT}/skills/ricerca-italia/scripts/pec.py" --help` legge file EML o XML senza rete. Prima di ogni risultato spiega che il parser è euristico, non verifica la firma S/MIME e non accerta effetti giuridici. Non inoltrare né inviare la comunicazione.
