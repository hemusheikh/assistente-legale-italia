#!/usr/bin/env python3
"""citazioni.py — citation gate before an Italian legal text is declared sendable (ricerca-italia, core section 2).

Python standard library only, no network. The script never reads a source: it checks that every citation
in a draft has a reading recorded in letture.json (references/fonti.md) and that every literal quotation
attributed to a norm or decision is found in a saved TESTO INTEGRALE.

Usage
  citazioni.py --bozza <draft.txt> --letture <letture.json> [--testo] [--out <report.json>]
               [--anno-corrente YYYY]
    --bozza    the draft (UTF-8 plain text); never modified.
    --letture  letture.json of the session or the matter (a list, or {"letture": [...]}); omitted = no
               readings, so every citation blocks.
    --testo    a short Italian summary instead of the JSON report.
    --out      also write the JSON report to this file (never inside the plugin directory; never over an
               input file).
    --anno-corrente  the current year used to read two-digit years (default: env ILCC_ANNO_CORRENTE, else
               the system date); for tests and for reproducing an old run.
  Exit codes: 0 = inviabile (no blocking reason); 1 = blocked; 2 = usage or input error.

Rules implemented (core section 2, rules 1, 3, 7, 8; references/fonti.md "Reading states and letture.json")
- Every norm, decision or circolare found in the draft needs a reading whose "chiave" normalises to the same
  canonical key. No reading, or NON LETTO -> BLOCCA. For norms and circolari: ESTRATTO MEDIATO -> allowed,
  marked "estratto mediato"; LETTO SOLO SU BROCARDI -> allowed, marked "testo letto su Brocardi, non
  confermato su Normattiva".
- Decisions (Cass., Corte cost., Cons. Stato, TAR, CGUE, Trib., App.) pass ONLY with a valid TESTO INTEGRALE
  (the decision, or a page reproducing it in full): ESTRATTO MEDIATO or LETTO SOLO SU BROCARDI -> BLOCCA
  "estremi di una decisione solo dal testo integrale" (golden rule n. 3: a massima or a summary is not the
  decision; better no judgment than a doubtful one).
- TESTO INTEGRALE needs "testo" (path relative to the folder of letture.json) and "sha256" of that file;
  missing file, missing hash or hash mismatch -> that reading counts as NON LETTO and is reported.
- Several readings of one key: the best valid state wins (TESTO INTEGRALE > ESTRATTO MEDIATO > LETTO SOLO SU
  BROCARDI > NON LETTO), then the latest "letto_il", then the first in the file.
- Decisions: court, number and year make the identity; Sezioni Unite, branch (civ./pen.), section, type
  (sent./ord.) and date written in the draft must agree with the reading's key when both state them (rule 3:
  extremes only from the decision). A draft that omits "SU" of an SU reading passes with a note; a draft that
  says "SU" against a non-SU reading blocks.
- A citation of a whole act ("legge n. 241 del 1990", "D.Lgs. 150/2011") passes only with a reading of the
  WHOLE act (a key without article). If only some of its articles were read -> BLOCCA "citare l'articolo
  letto, non l'intero atto" (rule 1: every norm cited must have been read).
- Incomplete citations block: an article without its act ("art. 2963": "codice mancante"), an act named only
  by reference ("dello stesso decreto"), an act without number and year, a decision without number or year,
  a circolare without issuing body or year.
- Quotations: text between «...», “...” or "..." is attributed to the citation in the same sentence (the
  closest one before it, otherwise the first one after it) or, failing that, to a citation that ends within
  200 characters before it in the same paragraph, unless words of a counterpart introduce the quotation
  ("Lei", "Sua", "lettera", "si legge", "afferma"...). It passes only if a valid TESTO INTEGRALE of that
  citation contains it (whitespace collapsed, typographic quotes and apostrophes unified, omission marks
  "[...]" "(...)" "..." split the quotation into fragments that must appear in order, trailing .,;: ignored;
  otherwise case-sensitive, except the first letter of each fragment, since a quotation may start
  mid-sentence). With ESTRATTO MEDIATO or Brocardi only -> BLOCCA "citazione letterale non
  ammessa: parafrasare". Quotations with no citation nearby -> "non attribuita" (information only).
  A quotation preceded by "c.d." / "cosiddetto" is a name, not a quotation.
- A citation that sits inside a quotation (e.g. a counterpart's letter quoted in the draft) is still checked:
  it appears in the text that is sent. It is marked "dentro_virgolette" and never attributes quotations.
- References to contract clauses ("art. 5 del contratto", "art. 3 del CCNL"), to the document's own
  articles ("Art. 1 - Oggetto", "art. 3 che precede") and generic mentions of case law ("giurisprudenza
  costante") are not citations: they are reported as information.

Canonical grammar (the same function normalises the draft and every "chiave" of letture.json, so any
equivalent spelling of a key in letture.json is accepted)
  NORMA     := "art. " NUM " " ATTO                 "art. 155 c.p.c.", "art. 6 D.Lgs. 150/2011"
  NUM       := CIFRE ["." CIFRE] ["-" LATINO]        "9.1", "10-bis", "2-quater"
  ATTO      := CODICE | TIPO " " N "/" ANNO | UE " " A "/" B | SIGLA
  CODICE    := c.c. | c.p.c. | c.p. | c.p.p. | c.p.a. | disp. att. c.c. | disp. att. c.p.c. | disp. att. c.p.p.
             | Cost. | CdS | CAD | Cod. consumo | GDPR | TULPS | St. lav. | CEDU
  TIPO      := L. | L.R. | D.Lgs. | D.L. | D.P.R. | D.P.C.M. | D.M. | R.D.   (date-form acts without a
               number keep the date: "D.M. 10 marzo 2014")
  UE        := Reg. UE | Reg. CE | Reg. CEE | Dir. UE | Dir. CE | Dir. CEE
  SIGLA     := an all-capital acronym not in the table (e.g. TUIR, TFUE): kept literally, reported.
  ATTO alone (no article) := the whole act, e.g. "L. 241/1990".
  DECISIONE := CORTE [" SU" | " Ad. plen."] " n. " N "/" ANNO | "CGUE C-" N "/" AA | "Trib. UE T-" N "/" AA
  CORTE     := Cass. | Corte cost. | Cons. Stato | TAR <Regione> | Trib. <Città> | App. <Città>
  CIRCOLARE := ("circ." | "msg." | "ris." | "risp. interpello") " " ENTE " n. " N ["/" LETTERA] "/" ANNO
               ENTE := INPS | INAIL | INL | AdE | AdER | ADM | MEF | Min. Interno | Min. Lavoro | ...
  Details (comma, lettera, numero, paragrafo, "e ss.") are kept in "dettaglio", never in the key.
  "artt. X e Y" -> two keys; a range "artt. 27-28" -> every article of the range (at most 30, else the ends).
  Two-digit years: pivot = (current year % 100) + 1, computed at run time (--anno-corrente or env
  ILCC_ANNO_CORRENTE override it): yy <= pivot -> 20yy, otherwise 19yy (R.D. always 19xx); always reported
  as a warning ("scrivere l'anno per esteso").
  Code abbreviations are recognised with or without dots and spaces and in any case ("cpc", "c.p.c",
  "C. P. C."). Numbered acts that are codes map to the code's key: D.Lgs. 82/2005 = CAD, D.Lgs. 285/1992 =
  CdS, D.Lgs. 206/2005 = Cod. consumo, Reg. UE 2016/679 = GDPR, R.D. 773/1931 = TULPS, L. 300/1970 = St. lav.

NOT VERIFIED in build (no network: no source could be read)
- The identities of the code aliases above come from the build's general knowledge, not from a reading.
- The script checks letture.json, not the law: vigenza, the version in force at the facts and whether the
  norm says what the draft claims stay with the model and the round table (core sections 2 and 4).
Limitations: citations written in forms not listed above are not recognised (and so not checked); a list
of articles followed by a second act ("artt. 1341 c.c. e 33 Cod. consumo") is read up to the first act;
sentence detection is heuristic; TAR keys do not carry the sede (Roma/Latina...).
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
ALLOW_ENV = "ILCC_ALLOW_PLUGIN_WRITE"
ANNO_ENV = "ILCC_ANNO_CORRENTE"
_ANNO_CORRENTE: Optional[int] = None  # set by main() from --anno-corrente; None = env, else the system date


def anno_corrente() -> int:
    """Current year for two-digit years: --anno-corrente, else env ILCC_ANNO_CORRENTE, else the system date."""
    if _ANNO_CORRENTE is not None:
        return _ANNO_CORRENTE
    v = os.environ.get(ANNO_ENV, "").strip()
    if re.fullmatch(r"[0-9]{4}", v):
        return int(v)
    return date.today().year


def perno() -> int:
    """Two-digit years up to this value are 20xx: (current year % 100) + 1."""
    return anno_corrente() % 100 + 1

TI, EM, BR, NL_ = "TESTO INTEGRALE", "ESTRATTO MEDIATO", "LETTO SOLO SU BROCARDI", "NON LETTO"
STATI = (TI, EM, BR, NL_)
RANGO = {TI: 3, EM: 2, BR: 1, NL_: 0}
MARCA_RIGA = {TI: "TESTO INTEGRALE", EM: "ESTRATTO MEDIATO",
              BR: "testo letto su Brocardi, non confermato su Normattiva"}
MARCA_ESITO = {TI: None, EM: "estratto mediato", BR: "testo letto su Brocardi, non confermato su Normattiva"}


class InputError(Exception):
    """Usage or input error (exit 2)."""


# ------------------------------------------------------------------ regex building blocks
I = re.IGNORECASE
NLE = r"(?![a-zà-ÿ])"          # not followed by a letter
PLE = r"(?<![a-zà-ÿ0-9])"      # not preceded by a letter or digit
DASH = r"[-‐‑–]"
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
        "ottobre", "novembre", "dicembre"]
MESI_RE = "|".join(MESI)
LATINO = ("quinquiesdecies|sexiesdecies|septiesdecies|octiesdecies|noviesdecies|quaterdecies|terdecies|"
          "duodecies|undecies|quinquies|sexies|septies|octies|novies|nonies|decies|vicies|quater|bis|ter")
N_ = r"(?:n\.|nr\.|n°|num\.|numero)\s*"


def _dots(*letters: str) -> str:
    """'c','p','c' -> pattern for c.p.c. with optional dots and spaces."""
    return r"\s?\.?\s?".join(letters) + r"\.?" + NLE


_CPC = r"(?:" + _dots("c", "p", "c") + r"|cod(?:\.|ice)\s*(?:di\s+)?proc(?:\.|edura)\s*civ(?:\.|ile" + NLE + r"))"
_CPP = r"(?:" + _dots("c", "p", "p") + r"|cod(?:\.|ice)\s*(?:di\s+)?proc(?:\.|edura)\s*pen(?:\.|ale" + NLE + r"))"
_CPA = (r"(?:" + _dots("c", "p", "a") + r"|cod(?:\.|ice)\s*(?:del\s+)?proc(?:\.|esso)\s*amm(?:\.|inistrativo"
        + NLE + r"))")
_CP = r"(?:" + _dots("c", "p") + r"|cod(?:\.|ice)\s*pen(?:\.|ale" + NLE + r"))"
_CC = r"(?:" + _dots("c", "c") + r"|cod(?:\.|ice)\s*civ(?:\.|ile" + NLE + r"))"
_DISPATT = r"disp(?:\.|osizioni)\s*(?:di\s+)?att(?:\.|uazione)\s*(?:(?:del|al)\s+)?"
CODICI: List[Tuple[str, str]] = [
    ("disp. att. c.p.c.", _DISPATT + _CPC),
    ("disp. att. c.p.p.", _DISPATT + _CPP),
    ("disp. att. c.c.", _DISPATT + _CC),
    ("c.p.c.", _CPC),
    ("c.p.p.", _CPP),
    ("c.p.a.", _CPA),
    ("c.p.", _CP),
    ("c.c.", _CC),
    ("CdS", r"(?:" + _dots("c", "d", "s") + r"|(?:nuovo\s+)?cod(?:\.|ice)\s*(?:della\s+)?strada" + NLE + r")"),
    ("CAD", r"(?:" + _dots("c", "a", "d") + r"|codice\s+dell['’]\s?amministrazione\s+digitale" + NLE + r")"),
    ("Cod. consumo", r"(?:cod(?:\.|ice)\s*(?:del\s+)?cons(?:\.|umo" + NLE + r")|c\.\s?cons\.)"),
    ("GDPR", r"(?:(?:gdpr|rgpd)" + NLE + r"|regolamento\s+generale\s+(?:sulla|per\s+la)\s+protezione\s+dei\s+dati"
             r"(?:\s+personali)?)"),
    ("TULPS", r"(?:" + _dots("t", "u", "l", "p", "s") + r"|testo\s+unico\s+delle\s+leggi\s+di\s+pubblica\s+sicurezza)"),
    ("St. lav.", r"(?:st(?:\.|atuto)\s*(?:dei\s+)?lav(?:\.|oratori" + NLE + r")|stat\.\s*lav\.)"),
    ("CEDU", r"(?:" + _dots("c", "e", "d", "u") + r"|convenzione\s+europea\s+(?:per\s+la\s+salvaguardia\s+)?dei"
             r"\s+diritti\s+dell['’]\s?uomo(?:\s+e\s+delle\s+libert[aà]\s+fondamentali)?)"),
    ("Cost.", r"(?:costituzione" + NLE + r"|cost\.|cost" + NLE + r"|carta\s+costituzionale)"),
]
CODICI_RE = [(k, re.compile(p, I)) for k, p in CODICI]

TIPI_ATTO: List[Tuple[str, str]] = [
    ("L.R.", r"(?:l\.\s?r\.|legge\s+regionale)"),
    ("D.Lgs.", r"(?:d\.?\s?lgs\.?|d\.\s?lg\.|d\.\s?l(?:eg)?\.?\s?vo\.?|decreto\s+legislativo)"),
    ("D.L.", r"(?:d\.\s?l\.|dl" + NLE + r"|decreto[\s-]+legge)"),
    ("D.P.R.", r"(?:d\.?\s?p\.?\s?r\.?" + NLE + r"|decreto\s+del\s+presidente\s+della\s+repubblica)"),
    ("D.P.C.M.", r"(?:d\.?\s?p\.?\s?c\.?\s?m\.?" + NLE + r"|decreto\s+del\s+presidente\s+del\s+consiglio\s+dei"
                 r"\s+ministri)"),
    ("D.M.", r"(?:d\.\s?m\.|dm" + NLE + r"|decreto\s+ministeriale)"),
    ("R.D.", r"(?:r\.\s?d\.|regio\s+decreto)"),
    ("L.", r"(?:l\.|legge" + NLE + r")"),
]
TIPI_RE = [(k, re.compile(p + r"$", I)) for k, p in TIPI_ATTO]
_TIPO_ALT = r"(?P<tipo>" + "|".join("(?:%s)" % p for _, p in TIPI_ATTO) + r")"
_NUMERAZIONE = (
    r"\s*,?\s*(?:"
    r"(?P<g>[0-9]{1,2})\s*(?:°|º)?\s+(?P<mese>" + MESI_RE + r")\s+(?P<a3>[0-9]{4})"
    r"(?:\s*,?\s*" + N_ + r"(?P<n3>[0-9]{1,5}))?"
    r"|(?:" + N_ + r")?(?P<n1>[0-9]{1,5})\s*(?:/\s*(?P<a1>[0-9]{4}|[0-9]{2})(?![0-9/])"
    r"|,?\s+del(?:l['’]anno)?\s+(?P<a2>[0-9]{4})(?![0-9]))"
    r")")
NUMERATO_RE = re.compile(PLE + _TIPO_ALT + _NUMERAZIONE, I)
TIPO_SOLO_RE = re.compile(_TIPO_ALT, I)
UE_RE = re.compile(
    PLE + r"(?P<eut>reg(?:\.|olament[oi]" + NLE + r")|dir(?:\.|ettiv[ae]" + NLE + r"))\s*(?:\(\s*)?"
    r"(?:(?P<eu1>cee|ce|ue|u\.e\.)" + NLE + r")?\s*(?:\)\s*)?(?:" + N_ + r")?(?P<ea>[0-9]{1,4})\s*/\s*"
    r"(?P<eb>[0-9]{1,4})(?:\s*/\s*(?P<eu2>cee|ce|ue)" + NLE + r")?(?![0-9])", I)
ALIAS_ATTI = {"D.Lgs. 82/2005": "CAD", "D.Lgs. 285/1992": "CdS", "D.Lgs. 206/2005": "Cod. consumo",
              "Reg. UE 2016/679": "GDPR", "R.D. 773/1931": "TULPS", "L. 300/1970": "St. lav."}

ART_HEAD = re.compile(PLE + r"(?:artt\.?|art\.|articol[oi]|art(?=\s*[0-9]))\s*(?=[0-9])", I)
ITEM = re.compile(r"(?P<n>[0-9]{1,5})(?:\.(?P<sub>[0-9]{1,3})(?![0-9]))?"
                  r"(?:\s*" + DASH + r"?\s*(?P<lat>" + LATINO + r")" + NLE + r")?", I)
SEP = re.compile(r"\s*(?P<sep>,|" + DASH + r"|\bed?\b)\s*(?=[0-9])", I)
_NUMLAT = r"[0-9]{1,3}(?:\s*" + DASH + r"?\s*(?:" + LATINO + r")" + NLE + r")?"
DETTAGLIO = re.compile(
    r"\s*,?\s*(?:"
    r"(?:co\.|commi|comma|c\.(?=\s*[0-9]))\s*" + _NUMLAT + r"(?:\s*(?:,|e|" + DASH + r")\s*" + _NUMLAT + r")*"
    r"|(?:primo|secondo|terzo|quarto|quinto|sesto|settimo|ottavo|nono|decimo|ultimo|penultimo)\s+(?:comma|periodo)"
    r"|(?:lett\.|lettera|lettere)\s*[a-z]{1,3}\)?(?:\s*(?:,|e)\s*[a-z]{1,3}\))*"
    r"|(?:nn?\.|numer[oi])\s*[0-9]{1,3}(?![0-9])(?!\s*/)(?:\s*(?:,|e)\s*[0-9]{1,3}(?![0-9])(?!\s*/))*"
    r"|(?:parr?\.|paragraf[oi]|§)\s*[0-9]{1,3}(?:\s*(?:,|e)\s*[0-9]{1,3})*"
    r"|periodo\s+[0-9]{1,2}"
    r"|(?:e\s+)?(?:ss\.|segg\.|sgg\.|seguenti" + NLE + r")"
    r")", I)
CONNETTORE = re.compile(r"\s*,?\s*(?:(?:del|della|dello|dei|degli|delle|nel|nella|nello|nei|negli|nelle|ex"
                        r"|di\s+cui\s+al(?:la|lo)?)\s+|(?:dell|nell|di\s+cui\s+all)['’]\s*)?", I)
AGGETTIVO = re.compile(r"(?:(?:vigente|nuovo|novellato|attuale|citat[oa]|predett[oa]|richiamat[oa]|medesim[oa]"
                       r"|menzionat[oa])\s+)?", I)
ESCLUSO_RE = re.compile(
    r"(?:present[ei]\s+)?(?:contratt[oi](?!\s+collettiv)|accordo|statuto|regolamento\s+(?:condominiale|contrattuale"
    r"|aziendale|interno|di\s+condominio)|ccnl|c\.c\.n\.l\.|contratto\s+collettivo|capitolato|bando|disciplinare"
    r"|convenzione(?!\s+europea)|polizza|condizioni\s+generali|atto\s+costitutivo|patto|scrittura\s+privata"
    r"|delibera|preliminare|lettera)" + NLE, I)
IMPLICITO_RE = re.compile(
    r"(?:(?:stess[oa]|medesim[oa]|citat[oa]|predett[oa]|suddett[oa]|richiamat[oa]|menzionat[oa])\s+"
    r"(?:decreto|legge|codice|testo|regolamento|norma|provvedimento|atto|d\.?\s?lgs\.?|t\.\s?u\.)"
    r"|cit\.|ibid(?:em|\.)?|ivi" + NLE + r"|(?:decreto|legge|codice|regolamento|testo\s+unico|t\.\s?u\.)" + NLE + r")",
    I)
INTERNO_RE = re.compile(r"\s*,?\s*(?:che\s+precede|che\s+segue|precedente|seguente|successivo|supra|infra"
                        r"|sopra\s+citato|del\s+presente" + NLE + r")", I)
SIGLA_RE = re.compile(r"(?P<s>[A-Z]{2,8})(?![A-Za-zÀ-ÿ0-9])")
SIGLE_NO = {"CCNL", "UE", "IVA", "IRPEF", "PEC", "SPA", "SRL", "RG"}
INVERSO_RE = re.compile(r"(?:" + _TIPO_ALT + _NUMERAZIONE + r")\s*,\s*(?:(?:all|l)['’]\s*|e\s+)?$", I)

REGIONI = {"lazio": "Lazio", "lombardia": "Lombardia", "campania": "Campania", "sicilia": "Sicilia",
           "piemonte": "Piemonte", "veneto": "Veneto", "emilia romagna": "Emilia-Romagna", "toscana": "Toscana",
           "puglia": "Puglia", "calabria": "Calabria", "sardegna": "Sardegna", "liguria": "Liguria",
           "marche": "Marche", "abruzzo": "Abruzzo", "friuli venezia giulia": "Friuli-Venezia Giulia",
           "trentino alto adige": "Trentino-Alto Adige", "umbria": "Umbria", "basilicata": "Basilicata",
           "molise": "Molise", "valle d'aosta": "Valle d'Aosta"}
_REG_ALT = "|".join(re.escape(k).replace(r"\ ", r"[\s-]+").replace("'", "['’]\\s?")
                    for k in sorted(REGIONI, key=len, reverse=True))
REGIONE_RE = re.compile(r"\s*,?\s*(?:per\s+(?:il|la)\s+|per\s+l['’]\s*|del\s+|della\s+|dell['’]\s*|di\s+)?"
                        r"(?P<reg>" + _REG_ALT + r")" + NLE, I)
SEDE_RE = re.compile(r"\s*(?:,|" + DASH + r")\s*(?:sede\s+(?:di\s+)?|sez(?:\.|ione)\s+staccata\s+di\s+)?"
                     r"(?P<sede>[A-ZÀ-Ý][a-zà-ÿ]+)(?=\s*[,;])")
CITTA_RE = re.compile(r"\s*,?\s*(?:di\s+)?(?P<citta>[A-ZÀ-Ý][a-zà-ÿ]+(?:\s+(?!Sez|Sent|Ord|Decr|Ud)[A-ZÀ-Ý][a-zà-ÿ]+)?)")
CORTE_RE = re.compile(
    PLE + r"(?:"
    r"(?P<cass>(?:(?:suprema\s+)?corte\s+(?:suprema\s+)?di\s+cassazione|cassazione|cass\.?)" + NLE + r")"
    r"|(?P<cost>corte\s+cost(?:\.|ituzionale" + NLE + r")|c\.\s?cost\.)"
    r"|(?P<cds>cons(?:\.|iglio)\s*(?:di\s+)?st(?:\.|ato" + NLE + r")|c\.\s?d\.\s?s\.(?=\s*,?\s*(?:sez|ad\.|adunanza|n\.)))"
    r"|(?P<tar>t\.\s?a\.\s?r\.|tar" + NLE + r"|tribunale\s+amministrativo\s+regionale)"
    r"|(?P<cgue>(?:c\.?\s?g\.?\s?u\.?\s?e\.?" + NLE + r"|corte\s+(?:di\s+)?giust(?:\.|izia" + NLE + r")"
    r"(?:\s*(?:ue|u\.e\.|ce|dell['’]\s?unione\s+europea|delle\s+comunit[aà]\s+europee|europea)" + NLE + r")?))"
    r"|(?P<trib>trib(?:\.|unale" + NLE + r"))"
    r"|(?P<app>corte\s+d['’]\s?appello|c\.\s?app\.|app\.)"
    r")", I)
Q_LEAD = re.compile(r"\s*[,;]?\s*(?:\(\s*)?")
Q_SU = re.compile(r"(?-i:S\.\s?U\.|SS\.\s?UU\.|S\.U(?![A-Za-z])|SU(?![A-Za-z])|SSUU(?![A-Za-z]))"
                  r"|sez(?:\.|ioni|ione)?\s*u(?:n(?:\.|ite" + NLE + r")|\.|" + NLE + r")"
                  r"(?:\s*(?:civ(?:\.|ili" + NLE + r")|pen(?:\.|ali" + NLE + r")))?", I)
Q_ADPLEN = re.compile(r"ad(?:\.|unanza)\s*plen(?:\.|aria" + NLE + r")", I)
Q_RAMO = re.compile(r"(?P<ramo>civ(?:\.|ile" + NLE + r"|" + NLE + r")|pen(?:\.|ale" + NLE + r"|" + NLE + r"))", I)
Q_SEZ = re.compile(r"sez(?:\.|ione" + NLE + r")\s*(?P<sez>lav(?:\.|oro" + NLE + r"|" + NLE + r")|trib(?:\.|utaria"
                   + NLE + r"|" + NLE + r")|[ivx]{1,5}(?:\s*" + DASH + r"\s*(?:[0-9]|l|t|bis|ter|quater)" + NLE
                   + r")?" + NLE + r"|[0-9]{1,2}(?:\s*" + DASH + r"\s*[0-9a-z])?(?![0-9])|[lt]" + NLE + r")", I)
Q_LAV = re.compile(r"(?P<sl>lav(?:\.|oro" + NLE + r")|trib(?:\.|utaria" + NLE + r"))", I)
Q_GRANDE = re.compile(r"grande\s+sez(?:\.|ione" + NLE + r")", I)
Q_TIPO = re.compile(r"(?P<tipo>ord(?:\.|inanza" + NLE + r")(?:\s*interl(?:\.|ocutoria" + NLE + r"))?|sent(?:\.|enza"
                    + NLE + r")|decr(?:\.|eto" + NLE + r")(?!\s+ingiuntivo)|interlocutoria" + NLE + r")", I)
Q_DATA = re.compile(r"(?:(?:del|dell['’]|in\s+data|dep(?:\.|ositata" + NLE + r")(?:\s+il)?|ud(?:\.|ienza"
                    + NLE + r")(?:\s+del)?|pubbl(?:\.|icata" + NLE + r")(?:\s+il)?)\s*)?"
                    r"(?:(?P<dg>[0-9]{1,2})\s*[./-]\s*(?P<dm>[0-9]{1,2})\s*[./-]\s*(?P<da>[0-9]{4}|[0-9]{2})(?![0-9/])"
                    r"|(?P<tg>[0-9]{1,2})\s*(?:°|º)?\s+(?P<tm>" + MESI_RE + r")\s+(?P<ta>[0-9]{4})(?![0-9]))", I)
Q_NUM = re.compile(r"(?:n\.|nr\.|num\.|numero|n°)\s*(?P<num>[0-9]{1,6})(?:\s*/\s*(?P<ny>[0-9]{4}|[0-9]{2})(?![0-9/]))?"
                   r"(?:\s*,?\s*(?:del(?:l['’]anno)?|anno)\s+(?P<ny2>[0-9]{4})(?![0-9/.\-]))?", I)
Q_NUDO = re.compile(r"(?P<num>[0-9]{1,6})\s*/\s*(?P<ny>[0-9]{4})(?![0-9/])")
Q_CAUSA = re.compile(r"(?:(?:causa|cause|caso|proc(?:\.|edimento" + NLE + r"))\s*)?(?P<cl>[ct])\s*" + DASH
                     + r"\s*(?P<cn>[0-9]{1,4})\s*/\s*(?P<cy>[0-9]{2})(?![0-9])", I)
Q_RUOLO = re.compile(r"(?:decreto\s+ingiuntivo|d\.\s?i\.|r\.\s?g\.|rg" + NLE + r"|n\.\s?r\.|ruolo|proc(?:\.|edimento"
                     + NLE + r")|ricorso|causa|fascicolo|cron(?:\.|ologico" + NLE + r")|rep(?:\.|ertorio" + NLE + r"))", I)
RUOLO_DOPO = re.compile(r"\s*,?\s*(?:r\.\s?g\.|rg" + NLE + r"|r\.\s?g\.\s?n\.\s?r\.)", I)

CIRC_RE = re.compile(PLE + r"(?P<ct>circolare" + NLE + r"|circ\.|messaggio" + NLE + r"|mess\.|msg\.|risoluzione"
                     + NLE + r"|ris\.|risposta\s+(?:a\s+|ad\s+)?interpello" + NLE + r"|risp\.\s*(?:a\s+)?interpello"
                     + NLE + r"|interpello" + NLE + r")", I)
ENTI: List[Tuple[str, str]] = [
    ("INPS", r"inps|i\.n\.p\.s\.|istituto\s+nazionale\s+(?:della\s+)?previdenza\s+sociale"),
    ("INAIL", r"inail"),
    ("INL", r"inl|ispettorato\s+nazionale\s+del\s+lavoro"),
    ("AdER", r"agenzia\s+(?:delle\s+)?entrate[\s-]+riscossione|ader"),
    ("AdE", r"agenzia\s+(?:delle\s+)?entrate|ade|a\.\s?d\.\s?e\.|a\.\s?e\."),
    ("ADM", r"agenzia\s+delle\s+dogane(?:\s+e\s+dei\s+monopoli)?|adm"),
    ("MEF", r"mef|ministero\s+dell['’]\s?economia(?:\s+e\s+delle\s+finanze)?"),
    ("Min. Interno", r"ministero\s+dell['’]\s?interno|min\.\s*interno"),
    ("Min. Lavoro", r"ministero\s+del\s+lavoro(?:\s+e\s+delle\s+politiche\s+sociali)?|min\.\s*lav(?:oro|\.)"),
    ("Min. Salute", r"ministero\s+della\s+salute"),
    ("Min. Istruzione", r"ministero\s+dell['’]\s?istruzione(?:\s+e\s+del\s+merito)?|mim|miur"),
    ("Garante privacy", r"garante(?:\s+(?:privacy|per\s+la\s+protezione\s+dei\s+dati\s+personali))?"),
    ("Funzione Pubblica", r"(?:dipartimento\s+della\s+)?funzione\s+pubblica"),
    ("Banca d'Italia", r"banca\s+d['’]\s?italia"),
    ("ANAC", r"anac"), ("AGCM", r"agcm"), ("IVASS", r"ivass"), ("CONSOB", r"consob"),
]
ENTI_RE = [(k, re.compile(r"(?:" + p + r")" + NLE + r"$", I)) for k, p in ENTI]
_ENTE_ALT = r"(?P<ente>" + "|".join("(?:%s)" % p for _, p in ENTI) + r")" + NLE
CIRC_CORPO = re.compile(
    r"\s*,?\s*(?:(?:dell['’]\s*|del\s+|della\s+)?" + _ENTE_ALT + r")?\s*,?\s*" + N_
    + r"(?P<num>[0-9]{1,5})(?:\s*/\s*(?P<let>[A-Z])(?![A-Za-z]))?(?:\s*/\s*(?P<y>[0-9]{4})(?![0-9]))?"
    r"(?:\s*,?\s*del(?:l['’]anno)?\s+(?:[0-9]{1,2}\s*(?:°|º)?\s+(?:" + MESI_RE + r")\s+)?(?P<y2>[0-9]{4})(?![0-9/])"
    r"|\s*,?\s*del\s+[0-9]{1,2}[./-][0-9]{1,2}[./-](?P<y3>[0-9]{4}))?", I)
CIRC_ENTE_DOPO = re.compile(r"\s*,?\s*(?:dell['’]\s*|del\s+|della\s+|dello\s+)" + _ENTE_ALT, I)
TIPO_CIRC = {"circolare": "circ.", "circ.": "circ.", "messaggio": "msg.", "mess.": "msg.", "msg.": "msg.",
             "risoluzione": "ris.", "ris.": "ris."}
GIUR_GENERICA = re.compile(
    r"(?:giurisprudenza|orientamento)\s+(?:costante|consolidat[oa]|maggioritari[oa]|prevalente|unanime"
    r"|di\s+legittimit[aà])|(?:la|le)\s+(?:cassazione|suprema\s+corte|sezioni\s+unite)\s+(?:ha|hanno)\s+"
    r"(?:chiarito|affermato|stabilito|ribadito|precisato)", I)

VIRGOLETTE = [re.compile(r"«((?:(?!\n[ \t]*\n)[^«»])*)»"), re.compile(r"“((?:(?!\n[ \t]*\n)[^“”])*)”"),
              re.compile(r"\"((?:(?!\n[ \t]*\n)[^\"])*)\"")]
CD_RE = re.compile(r"(?:c\.\s?d\.|cd\.|cosiddett[oaie]|così\s+dett[oaie]|denominat[oaie])\s*$", I)
CONTROPARTE_RE = re.compile(
    r"(?<![a-zà-ÿ])(?:lei|sua|suo|vostra|vostro|controparte|si\s+legge|scrive|scritto|afferma|sostiene|lamenta"
    r"|contesta|dichiara|lettera|missiva|e-?mail|pec|messaggio)(?![a-zà-ÿ])", I)
OMISSIONE_RE = re.compile(r"\[\s*\.\.\.\s*\]|\(\s*\.\.\.\s*\)|\.\.\.")
ABBR_NO_FINE = {"art", "artt", "n", "nn", "co", "sez", "ord", "sent", "cass", "civ", "pen", "lav", "trib", "cons",
                "st", "l", "lgs", "d", "p", "r", "m", "reg", "dir", "cfr", "pag", "pagg", "lett", "par", "parr",
                "dott", "sig", "sigg", "avv", "prof", "ing", "geom", "rag", "spett", "rif", "prot", "all", "es",
                "cod", "proc", "disp", "att", "ad", "plen", "dep", "ud", "nr", "num", "vs", "c", "app", "circ",
                "ris", "msg", "mess", "dott.ssa", "sig.ra", "egr", "gent", "ill", "on", "v"}


# ------------------------------------------------------------------ data structures
@dataclass
class Trovata:
    """One citation (or reference) found in a text; norms with several articles carry several keys."""
    tipo: str                  # norma | atto | decisione | circolare | incompleta | esclusa | generica
    inizio: int
    fine: int
    testo: str
    chiavi: List[str] = field(default_factory=list)
    dettaglio: str = ""
    problema: str = ""
    qual: Dict[str, str] = field(default_factory=dict)
    avvisi: List[str] = field(default_factory=list)
    dentro_virgolette: bool = False


@dataclass
class Lettura:
    indice: int
    chiave: str
    chiavi: List[str]
    qual: Dict[str, str]
    fonte: str
    url: str
    letto_il: str
    metodo: str
    stato: str            # declared
    effettivo: str        # after hash / file checks
    testo_path: str
    testo_norm: Optional[str]
    problemi: List[str] = field(default_factory=list)


# ------------------------------------------------------------------ helpers
def _anno(s: str, tipo: str = "") -> Tuple[str, bool]:
    """Expand a 2-digit year (pivot perno(); R.D. always 19xx). Returns (year, was_two_digits)."""
    if len(s) == 4:
        return s, False
    v = int(s)
    if tipo == "R.D.":
        return str(1900 + v), True
    return (str(2000 + v) if v <= perno() else str(1900 + v)), True


def _ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _num_art(n: str, sub: Optional[str], lat: Optional[str]) -> str:
    out = str(int(n))
    if sub:
        out += "." + str(int(sub))
    if lat:
        out += "-" + lat.lower()
    return out


def _tipo_canonico(s: str) -> str:
    s2 = _ws(s)
    for key, rx in TIPI_RE:
        if rx.match(s2):
            return key
    return s2


def _ente_canonico(s: str) -> str:
    s2 = _ws(s)
    for key, rx in ENTI_RE:
        if rx.match(s2):
            return key
    return s2


def _parse_atto(text: str, pos: int) -> Optional[Tuple[int, Optional[str], str, List[str]]]:
    """Parse an act at pos. Returns (end, key or None, kind, warnings); kind: codice|numerato|senza_numero."""
    for key, rx in CODICI_RE:
        m = rx.match(text, pos)
        if m:
            return m.end(), key, "codice", []
    m = UE_RE.match(text, pos)
    if m and (m.group("eu1") or m.group("eu2")):
        eu = (m.group("eu1") or m.group("eu2")).upper().replace(".", "")
        t = "Reg." if m.group("eut").lower().startswith("reg") else "Dir."
        key = f"{t} {eu} {int(m.group('ea'))}/{int(m.group('eb'))}"
        return m.end(), ALIAS_ATTI.get(key, key), "numerato", []
    m = NUMERATO_RE.match(text, pos)
    if m:
        key, avv = _chiave_numerato(m)
        return m.end(), key, "numerato", avv
    m = TIPO_SOLO_RE.match(text, pos)
    if m and (pos == 0 or not re.match(r"[a-zà-ÿ]", text[pos - 1], I)):
        return m.end(), None, "senza_numero", []
    return None


def _chiave_numerato(m: "re.Match[str]") -> Tuple[str, List[str]]:
    tipo = _tipo_canonico(m.group("tipo"))
    avv: List[str] = []
    if m.group("a3"):
        if m.group("n3"):
            key = f"{tipo} {int(m.group('n3'))}/{m.group('a3')}"
        else:
            key = f"{tipo} {int(m.group('g'))} {m.group('mese').lower()} {m.group('a3')}"
    else:
        raw = m.group("a1") or m.group("a2")
        anno, due = _anno(raw, tipo)
        if due:
            avv.append(f"anno a due cifre '{raw}' letto come {anno} (fino a {perno():02d} = 20xx, anno corrente "
                       f"{anno_corrente()}): scrivere l'anno per esteso")
        key = f"{tipo} {int(m.group('n1'))}/{anno}"
    return ALIAS_ATTI.get(key, key), avv


def _sovrapposto(spans: List[Tuple[int, int]], a: int, b: int) -> bool:
    return any(not (b <= s or a >= e) for s, e in spans)


# ------------------------------------------------------------------ extraction
def _scan_articoli(text: str) -> List[Trovata]:
    out: List[Trovata] = []
    for h in ART_HEAD.finditer(text):
        if out and h.start() < out[-1].fine:
            continue
        pos = h.end()
        im = ITEM.match(text, pos)
        if not im:
            continue
        voci: List[Tuple[str, Optional[str], Optional[str]]] = [(im.group("n"), im.group("sub"), im.group("lat"))]
        intervalli: List[int] = []
        pos = im.end()
        while True:
            sm = SEP.match(text, pos)
            if not sm:
                break
            im2 = ITEM.match(text, sm.end())
            if not im2:
                break
            if re.fullmatch(DASH, sm.group("sep")):
                intervalli.append(len(voci))
            voci.append((im2.group("n"), im2.group("sub"), im2.group("lat")))
            pos = im2.end()
        dettagli: List[str] = []
        while True:
            dm = DETTAGLIO.match(text, pos)
            if not dm or dm.end() == pos:
                break
            dettagli.append(_ws(dm.group(0).strip(" ,\n\t")))
            pos = dm.end()
        fine_num = pos
        cm = CONNETTORE.match(text, pos)
        p2 = cm.end()
        p3 = AGGETTIVO.match(text, p2).end()
        avvisi: List[str] = []
        numeri = _espandi(voci, intervalli, avvisi)
        atto = _parse_atto(text, p3)
        inizio = h.start()
        if atto is None and p3 != p2:
            atto = _parse_atto(text, p2)
        if atto and atto[1]:
            fine, key, kind, avv = atto
            avvisi += avv
            dm2 = re.compile(r"\s*,\s*(?:co\.|comma|commi)\s*" + _NUMLAT, I).match(text, fine)
            if dm2:
                dettagli.append(_ws(dm2.group(0).strip(" ,")))
                fine = dm2.end()
            out.append(Trovata("norma", inizio, fine, text[inizio:fine], [f"art. {n} {key}" for n in numeri],
                               "; ".join(dettagli), avvisi=avvisi))
            continue
        if atto and atto[2] == "senza_numero":
            fine = atto[0]
            out.append(Trovata("incompleta", inizio, fine, text[inizio:fine], [], "; ".join(dettagli),
                               problema="atto senza numero e anno: citare l'atto per esteso (es. D.Lgs. n/anno)"))
            continue
        if ESCLUSO_RE.match(text, p2) or ESCLUSO_RE.match(text, p3):
            em = ESCLUSO_RE.match(text, p3) or ESCLUSO_RE.match(text, p2)
            out.append(Trovata("esclusa", inizio, em.end(), text[inizio:em.end()], [],
                               problema="riferimento a un contratto o a un atto privato, non a una norma"))
            continue
        im3 = IMPLICITO_RE.match(text, p3) or IMPLICITO_RE.match(text, p2)
        if im3:
            out.append(Trovata("incompleta", inizio, im3.end(), text[inizio:im3.end()], [], "; ".join(dettagli),
                               problema="atto indicato solo per rinvio ('" + _ws(im3.group(0))
                               + "'): citare l'atto per esteso"))
            continue
        inv = INVERSO_RE.search(text[max(0, inizio - 120):inizio])
        if inv:
            base = max(0, inizio - 120)
            key, avv = _chiave_numerato(inv)
            out.append(Trovata("norma", base + inv.start(), fine_num, text[base + inv.start():fine_num],
                               [f"art. {n} {key}" for n in numeri], "; ".join(dettagli), avvisi=avvisi + avv))
            continue
        if INTERNO_RE.match(text, fine_num) or _intestazione(text, inizio, fine_num):
            out.append(Trovata("esclusa", inizio, fine_num, text[inizio:fine_num], [],
                               problema="riferimento interno al documento (articolo del testo stesso)"))
            continue
        sm2 = SIGLA_RE.match(text, p3)
        if sm2 and sm2.group("s") not in SIGLE_NO and not re.fullmatch(r"[IVXLCDM]+", sm2.group("s")):
            fine = sm2.end()
            out.append(Trovata("norma", inizio, fine, text[inizio:fine],
                               [f"art. {n} {sm2.group('s')}" for n in numeri], "; ".join(dettagli),
                               avvisi=avvisi + [f"sigla '{sm2.group('s')}' non in tabella: chiave letterale"]))
            continue
        out.append(Trovata("incompleta", inizio, fine_num, text[inizio:fine_num], [], "; ".join(dettagli),
                           problema="codice mancante: indicare l'atto (es. c.c., c.p.c., D.Lgs. n/anno)"))
    return out


def _espandi(voci: List[Tuple[str, Optional[str], Optional[str]]], intervalli: List[int],
             avvisi: List[str]) -> List[str]:
    numeri: List[str] = []
    for i, (n, sub, lat) in enumerate(voci):
        if i in intervalli:
            pn, psub, plat = voci[i - 1]
            a, b = int(pn), int(n)
            if not (psub or plat or sub or lat) and b > a:
                if b - a <= 30:
                    for k in range(a + 1, b):
                        numeri.append(str(k))
                else:
                    avvisi.append(f"intervallo artt. {a}-{b} troppo ampio: controllati solo gli estremi")
        numeri.append(_num_art(n, sub, lat))
    seen: List[str] = []
    for x in numeri:
        if x not in seen:
            seen.append(x)
    return seen


def _intestazione(text: str, inizio: int, fine_num: int) -> bool:
    """'Art. 1 - Oggetto' (capital A, at the start of a line): an article of the document itself."""
    ls = text.rfind("\n", 0, inizio) + 1
    if text[ls:inizio].strip() or not text[inizio:inizio + 1].isupper():
        return False
    return bool(re.match(r"[ \t]*(?:[-–—:.)]|\n|$)", text[fine_num:fine_num + 3] or "\n"))


def _scan_decisioni(text: str, presi: List[Tuple[int, int]]) -> List[Trovata]:
    out: List[Trovata] = []
    for h in CORTE_RE.finditer(text):
        if _sovrapposto(presi, h.start(), h.end()) or (out and h.start() < out[-1].fine):
            continue
        t = _parse_decisione(text, h)
        if t:
            out.append(t)
    return out


def _parse_decisione(text: str, h: "re.Match[str]") -> Optional[Trovata]:
    kind = h.lastgroup
    pos = h.end()
    q: Dict[str, str] = {}
    if kind == "cass":
        corte = "Cass."
    elif kind == "cost":
        corte = "Corte cost."
    elif kind == "cds":
        corte = "Cons. Stato"
    elif kind == "cgue":
        corte = "CGUE"
    elif kind == "tar":
        rm = REGIONE_RE.match(text, pos)
        if not rm:
            return None
        reg = re.sub(r"[\s-]+", " ", rm.group("reg").lower()).replace("’", "'").replace("' ", "'")
        corte = "TAR " + REGIONI.get(reg, rm.group("reg"))
        pos = rm.end()
        sm = SEDE_RE.match(text, pos)
        if sm:
            q["sede"] = sm.group("sede")
            pos = sm.end()
    else:
        cm = CITTA_RE.match(text, pos)
        if not cm:
            return None
        corte = ("Trib. " if kind == "trib" else "App. ") + cm.group("citta")
        pos = cm.end()
    num = anno = None
    for _ in range(10):
        lead = Q_LEAD.match(text, pos)
        p = lead.end()
        m = Q_NUM.match(text, p)
        if m:
            num = m.group("num")
            anno = m.group("ny") or m.group("ny2")
            pos = m.end()
            dm = Q_DATA.match(text, Q_LEAD.match(text, pos).end())
            if dm and not q.get("data"):
                q["data"] = _data_q(dm)
                anno = anno or _anno_data(dm)
                pos = dm.end()
            break
        if kind == "cgue":
            m = Q_CAUSA.match(text, p)
            if m:
                corte = "CGUE" if m.group("cl").lower() == "c" else "Trib. UE"
                num = f"{m.group('cl').upper()}-{int(m.group('cn'))}/{m.group('cy')}"
                pos = m.end()
                break
        if Q_RUOLO.match(text, p):
            return None
        m = Q_DATA.match(text, p)
        if m:
            q["data"] = _data_q(m)
            q["_anno_data"] = _anno_data(m)
            pos = m.end()
            continue
        if kind != "cgue":
            m = Q_NUDO.match(text, p)
            if m:
                num, anno = m.group("num"), m.group("ny")
                pos = m.end()
                break
        matched = False
        for rx, name in ((Q_SU, "su"), (Q_ADPLEN, "adplen"), (Q_SEZ, "sez"), (Q_RAMO, "ramo"), (Q_TIPO, "tipo"),
                         (Q_GRANDE, "grande"), (Q_LAV, "sl")):
            if name in ("su",) and kind != "cass":
                continue
            if name == "adplen" and kind != "cds":
                continue
            if name in ("ramo", "sl") and kind != "cass":
                continue
            m = rx.match(text, p)
            if m:
                if name == "su":
                    q["su"] = "SU"
                elif name == "adplen":
                    q["su"] = "Ad. plen."
                elif name == "sez":
                    q["sez"] = _sez(m.group("sez"))
                elif name == "sl":
                    q["sez"] = _sez(m.group("sl"))
                elif name == "ramo":
                    q["ramo"] = "civ." if m.group("ramo").lower().startswith("c") else "pen."
                elif name == "tipo":
                    q["tipo"] = _tipo_dec(m.group("tipo"))
                pos = m.end()
                tail = re.match(r"\s*\)", text[pos:pos + 3])
                if tail and "(" in lead.group(0):
                    pos += tail.end()
                matched = True
                break
        if not matched:
            break
    anno_data = q.pop("_anno_data", None)
    inizio = h.start()
    if num is None:
        if q.get("tipo") or q.get("data"):
            return Trovata("incompleta", inizio, pos, text[inizio:pos], [],
                           problema="decisione senza numero: indicare numero e anno dalla decisione letta")
        if q:
            return Trovata("generica", inizio, pos, text[inizio:pos], [],
                           problema="riferimento alla giurisprudenza senza estremi")
        return None
    if RUOLO_DOPO.match(text, pos):
        return None
    if kind == "cgue" or corte == "Trib. UE":
        key = f"{corte} {num}"
        q["base"] = key
        return Trovata("decisione", inizio, pos, text[inizio:pos], [key], qual=q)
    avvisi: List[str] = []
    anno = anno or anno_data
    if not anno:
        return Trovata("incompleta", inizio, pos, text[inizio:pos], [],
                       problema="decisione senza anno: indicare numero e anno dalla decisione letta")
    anno, due = _anno(anno)
    if due:
        avvisi.append(f"anno a due cifre letto come {anno}: scrivere l'anno per esteso")
    base = f"{corte} n. {int(num)}/{anno}"
    key = f"{corte} {q['su']} n. {int(num)}/{anno}" if q.get("su") else base
    q["base"] = base
    return Trovata("decisione", inizio, pos, text[inizio:pos], [key], qual=q, avvisi=avvisi)


def _sez(s: str) -> str:
    s = _ws(s).lower().rstrip(".")
    if s.startswith("lav") or s == "l":
        return "lav."
    if s.startswith("trib") or s == "t":
        return "trib."
    return re.sub(r"\s*" + DASH + r"\s*", "-", s).upper().replace("BIS", "bis").replace("TER", "ter")


def _tipo_dec(s: str) -> str:
    s = s.lower()
    if s.startswith("ord") or s.startswith("interl"):
        return "ord."
    if s.startswith("sent"):
        return "sent."
    return "decr."


def _data_q(m: "re.Match[str]") -> str:
    if m.group("dg"):
        a, _ = _anno(m.group("da"))
        return f"{int(m.group('dg'))}/{int(m.group('dm'))}/{a}"
    return f"{int(m.group('tg'))}/{MESI.index(m.group('tm').lower()) + 1}/{m.group('ta')}"


def _anno_data(m: "re.Match[str]") -> str:
    return _anno(m.group("da"))[0] if m.group("dg") else m.group("ta")


def _scan_circolari(text: str, presi: List[Tuple[int, int]]) -> List[Trovata]:
    out: List[Trovata] = []
    for h in CIRC_RE.finditer(text):
        if _sovrapposto(presi, h.start(), h.end()):
            continue
        m = CIRC_CORPO.match(text, h.end())
        if not m:
            continue
        fine = m.end()
        ente = m.group("ente")
        if not ente:
            em = CIRC_ENTE_DOPO.match(text, fine)
            if em:
                ente = em.group("ente")
                fine = em.end()
        ct = _ws(h.group("ct")).lower()
        tipo = TIPO_CIRC.get(ct, "risp. interpello")
        inizio = h.start()
        if not ente:
            if tipo == "msg.":
                continue
            out.append(Trovata("incompleta", inizio, fine, text[inizio:fine], [],
                               problema="circolare senza ente emittente: indicarlo (es. INPS, AdE)"))
            continue
        anno = m.group("y") or m.group("y2") or m.group("y3")
        if not anno:
            out.append(Trovata("incompleta", inizio, fine, text[inizio:fine], [],
                               problema="circolare senza anno: indicare numero e anno"))
            continue
        let = "/" + m.group("let").upper() if m.group("let") else ""
        key = f"{tipo} {_ente_canonico(ente)} n. {int(m.group('num'))}{let}/{anno}"
        out.append(Trovata("circolare", inizio, fine, text[inizio:fine], [key]))
    return out


def _scan_atti(text: str, presi: List[Tuple[int, int]]) -> List[Trovata]:
    out: List[Trovata] = []
    cands: List[Tuple[int, int, str, List[str]]] = []
    for m in NUMERATO_RE.finditer(text):
        key, avv = _chiave_numerato(m)
        cands.append((m.start(), m.end(), key, avv))
    for m in UE_RE.finditer(text):
        if m.group("eu1") or m.group("eu2"):
            r = _parse_atto(text, m.start())
            if r and r[1]:
                cands.append((m.start(), r[0], r[1], []))
    cands.sort()
    for a, b, key, avv in cands:
        if _sovrapposto(presi, a, b) or any(not (b <= t.inizio or a >= t.fine) for t in out):
            continue
        out.append(Trovata("atto", a, b, text[a:b], [key], avvisi=avv))
    return out


def estrai(text: str) -> List[Trovata]:
    """Every citation and reference in text, sorted by position."""
    trov = _scan_articoli(text)
    presi = [(t.inizio, t.fine) for t in trov]
    for scan in (_scan_decisioni, _scan_circolari, _scan_atti):
        nuove = scan(text, presi)
        trov += nuove
        presi += [(t.inizio, t.fine) for t in nuove]
    for m in GIUR_GENERICA.finditer(text):
        if not _sovrapposto(presi, m.start(), m.end()):
            trov.append(Trovata("generica", m.start(), m.end(), m.group(0), [],
                                problema="riferimento generico alla giurisprudenza senza estremi"))
    trov.sort(key=lambda t: (t.inizio, t.fine))
    return trov


def normalizza(chiave: str) -> Tuple[List[str], Dict[str, str]]:
    """Canonical keys (and decision qualifiers) of a letture.json "chiave"; the draft uses the same parser."""
    keys: List[str] = []
    qual: Dict[str, str] = {}
    for t in estrai(chiave):
        if t.tipo in ("norma", "atto", "decisione", "circolare"):
            for k in t.chiavi:
                if k not in keys:
                    keys.append(k)
            if t.tipo == "decisione" and not qual:
                qual = dict(t.qual)
    if not keys:
        keys = [_ws(chiave)]
    return keys, qual


# ------------------------------------------------------------------ quotations and sentences
def norm_testo(s: str) -> str:
    """Normalisation shared by quotations and saved texts: quotes, apostrophes, spaces, ellipsis."""
    s = s.replace("­", "")
    s = re.sub(r"[“”„‟«»″]", '"', s)
    s = re.sub(r"[’‘‚‛ʼ′`]", "'", s)
    s = s.replace("…", "...")
    s = re.sub(r"[  -​  　]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def frammenti(quote: str) -> List[str]:
    q = norm_testo(quote)
    parts = [p.strip().strip(".,;: ").strip() for p in OMISSIONE_RE.split(q)]
    return [p for p in parts if p]


def contiene(testo_norm: str, quote: str) -> bool:
    """True if every fragment of the quotation appears, in order, in the saved text. Case-sensitive, except
    the first letter of each fragment (a quotation may start mid-sentence: «la parte...» for "La parte...")."""
    fr = frammenti(quote)
    if not fr:
        return False
    pos = 0
    for f in fr:
        hits = [i for i in (testo_norm.find(f, pos), testo_norm.find(f[0].swapcase() + f[1:], pos)) if i >= 0]
        if not hits:
            return False
        pos = min(hits) + len(f)
    return True


def confini_frase(text: str) -> List[int]:
    """Offsets where a new sentence starts (heuristic, abbreviation-aware)."""
    out = set()
    n = len(text)
    for m in re.finditer(r"[.!?]+(?=\s)", text):
        j = m.end()
        while j < n and text[j].isspace():
            j += 1
        if j >= n:
            continue
        ch = text[j]
        if not (ch.isupper() or ch in "«“\"("):
            continue
        if m.group(0)[0] == "." and len(m.group(0)) == 1:
            w = re.search(r"([A-Za-zÀ-ÿ.'’]+)$", text[max(0, m.start() - 25):m.start()])
            word = w.group(1) if w else ""
            last = re.split(r"['’]", word)[-1]
            if "." not in last and (last.lower() in ABBR_NO_FINE or (len(last) == 1 and last.isupper())):
                continue
        out.add(j)
    for m in re.finditer(r"\n[ \t]*\n\s*", text):
        out.add(m.end())
    for m in re.finditer(r"\n", text):
        k = m.start() - 1
        while k >= 0 and text[k] in " \t":
            k -= 1
        if k < 0 or text[k] == "\n":
            continue
        j = m.end()
        while j < n and text[j] in " \t":
            j += 1
        if j < n and (text[j].isupper() or text[j] in "«“\"") and (text[k].isalnum() or text[k] in ")»”\""):
            out.add(j)
    return sorted(out)


def confini_paragrafo(text: str) -> List[int]:
    return sorted(m.end() for m in re.finditer(r"\n[ \t]*\n\s*", text))


@dataclass
class Virgolettato:
    inizio: int
    fine: int
    testo: str
    denominazione: bool = False


def trova_virgolette(text: str) -> List[Virgolettato]:
    out: List[Virgolettato] = []
    for rx in VIRGOLETTE:
        for m in rx.finditer(text):
            a, b = m.start(), m.end()
            if any(not (b <= v.inizio or a >= v.fine) for v in out):
                continue
            inner = m.group(1)
            if len(inner.strip()) < 2:
                continue
            den = bool(CD_RE.search(text[max(0, a - 20):a]))
            out.append(Virgolettato(a, b, inner, den))
    out.sort(key=lambda v: v.inizio)
    return out


# ------------------------------------------------------------------ letture.json
def carica_letture(path: Optional[Path]) -> List[Lettura]:
    if path is None:
        return []
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise InputError(f"letture.json non trovato: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"letture.json non leggibile: {path} ({exc.__class__.__name__})")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"letture.json non è JSON valido: riga {exc.lineno}, colonna {exc.colno}")
    if isinstance(data, dict):
        data = data.get("letture")
    if not isinstance(data, list):
        raise InputError("letture.json deve essere una lista di letture o {\"letture\": [...]}")
    base = path.resolve().parent
    out: List[Lettura] = []
    for i, e in enumerate(data):
        if not isinstance(e, dict):
            raise InputError(f"lettura #{i + 1}: deve essere un oggetto JSON")
        chiave = e.get("chiave")
        if not isinstance(chiave, str) or not chiave.strip():
            raise InputError(f"lettura #{i + 1}: 'chiave' mancante o vuota")
        stato_raw = e.get("stato")
        stato = _ws(stato_raw).upper() if isinstance(stato_raw, str) else ""
        if stato not in STATI:
            raise InputError(f"lettura #{i + 1} ({chiave}): 'stato' deve essere uno di {', '.join(STATI)}")
        for k in ("fonte", "url", "letto_il", "metodo", "testo", "sha256"):
            if e.get(k) is not None and not isinstance(e.get(k), str):
                raise InputError(f"lettura #{i + 1} ({chiave}): '{k}' deve essere una stringa")
        chiavi, qual = normalizza(chiave)
        lt = Lettura(i + 1, chiave, chiavi, qual, e.get("fonte") or "", e.get("url") or "", e.get("letto_il") or "",
                     e.get("metodo") or "", stato, stato, e.get("testo") or "", None)
        if stato == TI:
            _verifica_testo(lt, base, (e.get("sha256") or "").strip().lower())
        out.append(lt)
    return out


def _verifica_testo(lt: Lettura, base: Path, sha: str) -> None:
    """TESTO INTEGRALE: the saved file must exist and match sha256, else the reading counts as NON LETTO."""
    def degrada(motivo: str) -> None:
        lt.effettivo = NL_
        lt.problemi.append(motivo + ": la lettura conta come NON LETTO")
    if not lt.testo_path:
        return degrada("TESTO INTEGRALE senza 'testo' (file salvato)")
    p = base / lt.testo_path
    try:
        data = p.read_bytes()
    except FileNotFoundError:
        return degrada(f"file di testo mancante: {lt.testo_path}")
    except OSError:
        return degrada(f"file di testo non leggibile: {lt.testo_path}")
    if not sha:
        return degrada("TESTO INTEGRALE senza sha256")
    if hashlib.sha256(data).hexdigest() != sha:
        return degrada(f"sha256 non coincide con il file {lt.testo_path}")
    try:
        lt.testo_norm = norm_testo(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        return degrada(f"file {lt.testo_path} non in UTF-8")


# ------------------------------------------------------------------ matching
@dataclass
class Esito:
    stato: str
    esito: str
    marcatura: Optional[str]
    motivo: Optional[str]
    nota: Optional[str]
    letture: List[Lettura]       # usable (valid) readings, best first


def _ordina(ls: List[Lettura]) -> List[Lettura]:
    """Best state first, then the latest letto_il, then file order (stable sorts)."""
    out = sorted(ls, key=lambda x: x.indice)
    out.sort(key=lambda x: x.letto_il, reverse=True)
    out.sort(key=lambda x: RANGO[x.effettivo], reverse=True)
    return out


def _compatibile(dq: Dict[str, str], lq: Dict[str, str]) -> Tuple[bool, str, str]:
    """Draft decision qualifiers vs reading's: (compatible, conflict, note)."""
    if dq.get("su") and dq.get("su") != lq.get("su"):
        return False, f"nella bozza '{dq['su']}', nella lettura no", ""
    nota = f"nella bozza manca '{lq['su']}'" if lq.get("su") and not dq.get("su") else ""
    for k, nome in (("ramo", "ramo"), ("sez", "sezione"), ("tipo", "tipo di provvedimento"), ("data", "data"),
                    ("sede", "sede")):
        if dq.get(k) and lq.get(k) and dq[k] != lq[k]:
            return False, f"{nome} diversa (bozza: {dq[k]}, lettura: {lq[k]})", ""
    return True, "", nota


def valuta(t: Trovata, key: str, letture: List[Lettura]) -> Esito:
    nota = None
    conflitto = None
    if t.tipo == "decisione":
        cands = []
        for lt in letture:
            if lt.qual.get("base") == t.qual.get("base") or key in lt.chiavi:
                ok, conf, n = _compatibile(t.qual, lt.qual)
                if ok:
                    cands.append(lt)
                    nota = nota or (n or None)
                else:
                    conflitto = conflitto or conf
    else:
        cands = [lt for lt in letture if key in lt.chiavi]
        if not cands and t.tipo == "atto":
            arts = [lt for lt in letture if lt.effettivo != NL_
                    and any(k.startswith("art. ") and k.endswith(" " + key) for k in lt.chiavi)]
            if arts:
                lette = ", ".join(sorted({k for lt in arts for k in lt.chiavi if k.endswith(" " + key)}))
                return Esito(NL_, "BLOCCA", None, f"{key}: citare l'articolo letto, non l'intero atto "
                             f"(letto solo: {lette})", None, [])
    if not cands:
        if conflitto:
            return Esito(NL_, "BLOCCA", None, f"{key}: estremi non coincidenti con la lettura ({conflitto})", None, [])
        return Esito(NL_, "BLOCCA", None, f"{key}: nessuna lettura in letture.json", None, [])
    ordinate = _ordina(cands)
    best = ordinate[0]
    valide = [lt for lt in ordinate if lt.effettivo != NL_]
    if best.effettivo == NL_:
        probl = "; ".join(p for lt in ordinate for p in lt.problemi)
        motivo = f"{key}: lettura NON LETTO" + (f" ({probl})" if probl else "")
        return Esito(NL_, "BLOCCA", None, motivo, nota, [])
    if t.tipo == "decisione" and best.effettivo != TI:
        return Esito(best.effettivo, "BLOCCA", None,
                     f"{key}: estremi di una decisione solo dal testo integrale (regola d'oro n. 3: una massima o "
                     f"un riassunto non è la decisione); lettura disponibile: {best.effettivo}", nota, [])
    return Esito(best.effettivo, "AMMESSA", MARCA_ESITO[best.effettivo], None, nota, valide)


# ------------------------------------------------------------------ report
class Righe:
    def __init__(self, text: str) -> None:
        self.starts = [0] + [m.end() for m in re.finditer(r"\n", text)]

    def pos(self, off: int) -> Dict[str, int]:
        i = bisect.bisect_right(self.starts, off) - 1
        return {"riga": i + 1, "colonna": off - self.starts[i] + 1, "offset": off}


def _data_it(s: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s or "")
    if m:
        return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
    return s or "data non indicata"


def riga_fonte(lt: Lettura, nome: str) -> str:
    """One "Fonti verificate" line in the format of references/consegna.md."""
    fonte = ", ".join(x for x in (lt.fonte, lt.url) if x) or "fonte non indicata"
    return f"{nome} — {fonte} — letto il {_data_it(lt.letto_il)} — {MARCA_RIGA[lt.effettivo]}"


def _nome_fonte(t: Trovata, key: str, lt: Lettura) -> str:
    """Decisions: the reading's own extremes; norms and acts: the canonical key that matched."""
    return _ws(lt.chiave) if t.tipo == "decisione" else key


def analizza(text: str, letture: List[Lettura]) -> Dict[str, Any]:
    righe = Righe(text)
    trov = estrai(text)
    virg = trova_virgolette(text)
    for t in trov:
        t.dentro_virgolette = any(v.inizio < t.inizio and t.fine <= v.fine for v in virg)
    citazioni: List[Dict[str, Any]] = []
    motivi: Dict[str, List[int]] = {}
    avvisi: List[str] = []
    fonti: List[str] = []
    esiti_per_t: Dict[int, List[Tuple[str, Esito]]] = {}

    def blocca(motivo: str, riga: int) -> None:
        motivi.setdefault(motivo, [])
        if riga not in motivi[motivo]:
            motivi[motivo].append(riga)

    for idx, t in enumerate(trov):
        p = righe.pos(t.inizio)
        if t.tipo in ("esclusa", "generica"):
            avvisi.append(f"riga {p['riga']}: «{_ws(t.testo)}» — {t.problema} (non controllato)")
            continue
        for a in t.avvisi:
            avvisi.append(f"riga {p['riga']}: {_ws(t.testo)} — {a}")
        base = {"testo_originale": _ws(t.testo), "tipo": t.tipo, "posizione": p, "dettaglio": t.dettaglio or None,
                "dentro_virgolette": t.dentro_virgolette}
        if t.tipo == "incompleta":
            mot = f"«{_ws(t.testo)}»: {t.problema}"
            citazioni.append({**base, "chiave": None, "stato_lettura": "N/D", "esito": "BLOCCA", "marcatura": None,
                              "motivo": t.problema, "nota": None})
            blocca(mot, p["riga"])
            esiti_per_t[idx] = []
            continue
        esiti_per_t[idx] = []
        for key in t.chiavi:
            es = valuta(t, key, letture)
            esiti_per_t[idx].append((key, es))
            motivo = es.motivo
            if motivo and t.dentro_virgolette:
                motivo += " (citata dentro un testo virgolettato: compare comunque nel testo inviato)"
            citazioni.append({**base, "chiave": key, "stato_lettura": es.stato, "esito": es.esito,
                              "marcatura": es.marcatura, "motivo": motivo, "nota": es.nota})
            if es.esito == "BLOCCA":
                blocca(motivo or key, p["riga"])
            else:
                if es.nota:
                    avvisi.append(f"riga {p['riga']}: {key} — {es.nota}")
                if es.letture:
                    r = riga_fonte(es.letture[0], _nome_fonte(t, key, es.letture[0]))
                    if r not in fonti:
                        fonti.append(r)

    letterali = _valuta_virgolette(text, trov, virg, esiti_per_t, righe, blocca)
    for lt in letture:
        for pr in lt.problemi:
            avvisi.append(f"lettura #{lt.indice} ({lt.chiave}): {pr}")
    mot_list = [m + (f" (righe {', '.join(map(str, r))})" if len(r) > 1 else f" (riga {r[0]})")
                for m, r in motivi.items()]
    return {
        "citazioni": citazioni,
        "citazioni_letterali": letterali,
        "fonti_verificate": fonti,
        "inviabile": not motivi,
        "motivi": mot_list,
        "avvisi": avvisi,
        "nota": ("citazioni.py controlla le letture registrate in letture.json e le citazioni letterali; "
                 "non verifica il contenuto, la vigenza o l'applicabilità delle norme"),
    }


def _valuta_virgolette(text: str, trov: List[Trovata], virg: List[Virgolettato],
                       esiti: Dict[int, List[Tuple[str, Esito]]], righe: Righe, blocca: Any) -> List[Dict[str, Any]]:
    frasi = confini_frase(text)
    par = confini_paragrafo(text)
    out: List[Dict[str, Any]] = []
    cit = [(i, t) for i, t in enumerate(trov) if i in esiti and not t.dentro_virgolette]
    for v in virg:
        p = righe.pos(v.inizio)
        rec: Dict[str, Any] = {"testo": _ws(v.testo), "posizione": p, "attribuita_a": None, "stato_lettura": None,
                               "esito": None, "motivo": None}
        if v.denominazione:
            rec.update(esito="DENOMINAZIONE", motivo="nome introdotto da 'c.d.': non è una citazione letterale")
            out.append(rec)
            continue
        if any(t.inizio <= v.inizio and v.fine <= t.fine for _, t in cit):
            rec.update(esito="NON ATTRIBUITA", motivo="virgolette dentro una citazione")
            out.append(rec)
            continue
        scelta, perche = _attribuisci(text, v, cit, frasi, par)
        if scelta is None:
            rec.update(esito="NON ATTRIBUITA", motivo=perche + " (informativa, non blocca)")
            out.append(rec)
            continue
        i, t = scelta
        rec["attribuita_a"] = t.chiavi or [_ws(t.testo)]
        if t.tipo == "incompleta":
            rec.update(stato_lettura="N/D", esito="BLOCCA",
                       motivo="citazione letterale attribuita a una citazione incompleta")
        else:
            ti = [lt for _, es in esiti[i] for lt in es.letture if lt.effettivo == TI]
            stati = [es.stato for _, es in esiti[i]]
            best = max(stati, key=lambda s: RANGO[s]) if stati else NL_
            if any(lt.testo_norm is not None and contiene(lt.testo_norm, v.testo) for lt in ti):
                rec.update(stato_lettura=TI, esito="OK", motivo=None)
            elif ti:
                rec.update(stato_lettura=TI, esito="BLOCCA",
                           motivo="testo virgolettato non trovato nel testo integrale salvato")
            elif best in (EM, BR):
                rec.update(stato_lettura=best, esito="BLOCCA", motivo="citazione letterale non ammessa: parafrasare")
            else:
                rec.update(stato_lettura=NL_, esito="BLOCCA",
                           motivo="citazione letterale attribuita a una fonte non letta")
        if rec["esito"] == "BLOCCA":
            q = _ws(v.testo)
            q = q if len(q) <= 60 else q[:57] + "..."
            blocca(f"«{q}» ({', '.join(rec['attribuita_a'])}): {rec['motivo']}", p["riga"])
        out.append(rec)
    return out


def _attribuisci(text: str, v: Virgolettato, cit: List[Tuple[int, Trovata]], frasi: List[int],
                 par: List[int]) -> Tuple[Optional[Tuple[int, Trovata]], str]:
    """The citation a quotation is attributed to, or (None, why not)."""
    altrui = "introdotta da parole di altri (lettera, controparte): non attribuita alla norma"
    def fr(o: int) -> int:
        return bisect.bisect_right(frasi, o)

    def pa(o: int) -> int:
        return bisect.bisect_right(par, o)

    fq, pq = fr(v.inizio), pa(v.inizio)
    stessa = [(i, t) for i, t in cit if fr(t.inizio) == fq or fr(max(t.inizio, t.fine - 1)) == fq]
    prima = [(i, t) for i, t in stessa if t.fine <= v.inizio]
    dopo = [(i, t) for i, t in stessa if t.inizio >= v.fine]
    inizio_frase = frasi[fq - 1] if fq > 0 else 0
    if prima:
        i, t = max(prima, key=lambda x: x[1].fine)
        if not CONTROPARTE_RE.search(text[t.fine:v.inizio]):
            return (i, t), ""
        return None, altrui
    if dopo:
        if CONTROPARTE_RE.search(text[inizio_frase:v.inizio]):
            return None, altrui
        return min(dopo, key=lambda x: x[1].inizio), ""
    vicine = [(i, t) for i, t in cit if t.fine <= v.inizio and v.inizio - t.fine <= 200 and pa(t.inizio) == pq]
    if vicine:
        i, t = max(vicine, key=lambda x: x[1].fine)
        if not CONTROPARTE_RE.search(text[max(t.fine, inizio_frase):v.inizio]):
            return (i, t), ""
        return None, altrui
    if CONTROPARTE_RE.search(text[inizio_frase:v.inizio]):
        return None, altrui
    return None, "nessuna citazione vicina"


def testo_sintesi(r: Dict[str, Any]) -> str:
    out = ["citazioni.py — controllo delle citazioni (non verifica il contenuto delle norme)",
           "Esito: " + ("INVIABILE" if r["inviabile"] else "NON INVIABILE: bloccato")]
    chiavi = {c["chiave"] for c in r["citazioni"] if c["chiave"]}
    out.append(f"Citazioni trovate: {len(r['citazioni'])} (chiavi distinte: {len(chiavi)}); "
               f"citazioni letterali: {len(r['citazioni_letterali'])}")
    for c in r["citazioni"]:
        nome = c["chiave"] or c["testo_originale"]
        stato = c["esito"] + (f" ({c['marcatura']})" if c["marcatura"] else "")
        extra = f" — {c['motivo']}" if c["motivo"] else ""
        out.append(f"  riga {c['posizione']['riga']}: {nome} — {c['stato_lettura']} — {stato}{extra}")
    for q in r["citazioni_letterali"]:
        txt = q["testo"] if len(q["testo"]) <= 50 else q["testo"][:47] + "..."
        out.append(f"  riga {q['posizione']['riga']}: «{txt}» — {q['esito']}"
                   + (f" — {q['motivo']}" if q["motivo"] else ""))
    if r["motivi"]:
        out.append("Motivi di blocco:")
        out += [f"  {i}. {m}" for i, m in enumerate(r["motivi"], 1)]
    if r["fonti_verificate"]:
        out.append("Fonti verificate:")
        out += [f"  {f}" for f in r["fonti_verificate"]]
    if r["avvisi"]:
        out.append("Avvisi:")
        out += [f"  {a}" for a in r["avvisi"]]
    return "\n".join(out)


# ------------------------------------------------------------------ CLI
def _dentro_plugin(p: Path) -> bool:
    rp = p.resolve()
    return rp == PLUGIN_ROOT or PLUGIN_ROOT in rp.parents


def _leggi_bozza(path: Path) -> str:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise InputError(f"bozza non trovata: {path}")
    except IsADirectoryError:
        raise InputError(f"la bozza è una cartella: {path}")
    except OSError as exc:
        raise InputError(f"bozza non leggibile: {path} ({exc.__class__.__name__})")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError(f"la bozza non è testo UTF-8: {path}")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="citazioni.py",
        description=("Citation gate for an Italian legal draft: extracts every norm, decision and circolare, "
                     "normalises each to a canonical key, matches it against letture.json and checks literal "
                     "quotations against the saved TESTO INTEGRALE. Offline; it checks recorded readings, "
                     "not the law."),
        epilog=("Exit codes: 0 inviabile (no blocking reason), 1 blocked, 2 usage or input error. "
                "Reading states: TESTO INTEGRALE (needs 'testo' and 'sha256'), ESTRATTO MEDIATO, "
                "LETTO SOLO SU BROCARDI, NON LETTO. See the module docstring for the canonical key grammar."))
    p.add_argument("--bozza", required=True, help="draft to check (UTF-8 plain text); never modified")
    p.add_argument("--letture", help="letture.json (list or {\"letture\": [...]}); omitted = no readings")
    p.add_argument("--testo", action="store_true", help="print a short Italian summary instead of JSON")
    p.add_argument("--out", help="also write the JSON report here (refused inside the plugin directory)")
    p.add_argument("--anno-corrente", type=int, metavar="YYYY",
                   help="current year for reading two-digit years (default: env ILCC_ANNO_CORRENTE, else the "
                        "system date); pivot = YYYY %% 100 + 1")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    global _ANNO_CORRENTE
    try:
        return _main(argv)
    finally:
        _ANNO_CORRENTE = None   # --anno-corrente applies to one run only


def _main(argv: Optional[Sequence[str]]) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code or 0)
    global _ANNO_CORRENTE
    try:
        if args.anno_corrente is not None:
            if not 1900 <= args.anno_corrente <= 2999:
                raise InputError("--anno-corrente deve essere un anno di quattro cifre (1900-2999)")
            _ANNO_CORRENTE = args.anno_corrente
        env = os.environ.get(ANNO_ENV)
        if env is not None and args.anno_corrente is None and not re.fullmatch(r"[0-9]{4}", env.strip()):
            raise InputError(f"{ANNO_ENV} deve essere un anno di quattro cifre")
        bozza = Path(args.bozza)
        letture_p = Path(args.letture) if args.letture else None
        out_p = Path(args.out) if args.out else None
        if out_p is not None:
            if _dentro_plugin(out_p) and os.environ.get(ALLOW_ENV) != "1":
                raise InputError(f"rifiutato: --out dentro la cartella del plugin ({out_p}); "
                                 "scrivere nella cartella di lavoro della sessione o nel vault")
            ins = [bozza.resolve()] + ([letture_p.resolve()] if letture_p else [])
            if out_p.resolve() in ins:
                raise InputError("rifiutato: --out coincide con un file di input (gli input non si modificano)")
            if not out_p.resolve().parent.is_dir():
                raise InputError(f"cartella di --out inesistente: {out_p.parent}")
        text = _leggi_bozza(bozza)
        letture = carica_letture(letture_p)
        report = analizza(text, letture)
    except InputError as exc:
        print(f"errore: {exc}", file=sys.stderr)
        return 2
    js = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if out_p is not None:
        try:
            out_p.write_text(js + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"errore: impossibile scrivere {out_p} ({exc.__class__.__name__})", file=sys.stderr)
            return 2
    print(testo_sintesi(report) if args.testo else js)
    return 0 if report["inviabile"] else 1


if __name__ == "__main__":
    sys.exit(main())
