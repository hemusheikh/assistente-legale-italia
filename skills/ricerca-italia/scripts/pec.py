#!/usr/bin/env python3
"""pec.py: reader of Italian PEC receipts and envelopes, and communications register, for ricerca-italia.

Purpose
  Reads a PEC receipt (ricevuta) or the envelope of a received PEC (busta di trasporto), given as the .eml
  downloaded from the mailbox (RFC 822, usually multipart/signed with daticert.xml and smime.p7s attached)
  or as a bare daticert.xml. It extracts the receipt type, the errore attribute, date and time with zone,
  sender, recipients (certificato or esterno), subject, identificativo, msgid, gestore emittente, consegna
  address and errore esteso, plus the PEC headers of the .eml (X-Ricevuta, X-Trasporto,
  X-Riferimento-Message-ID, X-TipoRicevuta and the Subject prefixes). When daticert.xml and the headers
  disagree, the field is reported as "IN CONFLITTO" with every value: one version is never silently picked.
  The receipt type is mapped to the send states of references/azione.md; every output carries the note
  "Una ricevuta di accettazione o di consegna non è una notifica né un deposito".
  With --registro the receipt is appended to a communications register; `stato` derives the current send
  state of an outgoing message from all the receipts registered for its Message-ID.

Usage
  python3 pec.py parse <file.eml|daticert.xml> [--registro <dir>/registro-comunicazioni.json] [--ora <ISO>]
  python3 pec.py stato --registro <dir>/registro-comunicazioni.json --msgid "<message-id>"
  JSON on stdout (UTF-8, indent 2, sorted keys); --testo prints a short human summary instead.

Send states (references/azione.md)
  accettazione -> INVIATA; avvenuta-consegna -> CONSEGNATA; errore-consegna and preavviso-errore-consegna ->
  MANCATA CONSEGNA; non-accettazione -> RESPINTA; posta-certificata -> RICEVUTA (incoming message); anything
  else -> SCONOSCIUTA (presa-in-carico, rilevazione-virus and anomalia-messaggio are recognised but prove no
  send state by themselves). `stato`: CONSEGNATA beats INVIATA; MANCATA CONSEGNA and RESPINTA are reported
  alongside ("anche"); no receipt -> SCONOSCIUTA, never treated as sent.

Communications register
  {"versione": 1, "voci": [{"id": "C001", "direzione": "uscita"|"entrata", "canale": "PEC", "sha256": ...,
  <extracted fields>, "effetti_giuridici": []}]}. direzione is "uscita" for receipts about our message and
  "entrata" for posta-certificata (and anomalia-messaggio). effetti_giuridici is left empty for the human or
  the assistant to fill: legal effects are never inferred here. A file whose SHA-256 is already registered
  adds no entry. The register is written only where the user points; a path inside the plugin directory is
  refused (exit 2) unless ILCC_ALLOW_PLUGIN_WRITE=1 (tests only).

Exit codes
  parse  0 receipt read, type recognised, no conflict
         1 read with flags: a field IN CONFLITTO, type not recognised, daticert.xml missing or unreadable in
           an .eml ("solo intestazioni, daticert assente": type and fields from X-Ricevuta, X-Trasporto,
           X-Riferimento-Message-ID and the Subject prefix, solo_intestazioni true), several daticert.xml,
           errore attribute incoherent with the type
         2 usage or input error: file missing or unreadable, malformed bare XML, DTD entity declarations,
           neither a PEC .eml nor a daticert.xml, malformed register, register path inside the plugin
  stato  0 state proved by registered receipts (INVIATA, CONSEGNATA, MANCATA CONSEGNA, RESPINTA), no flags
         1 SCONOSCIUTA (no receipt), or a related receipt IN CONFLITTO, or contradictory receipts
         2 usage or input error

Specs and NOT VERIFIED items
  - .eml parsed with email (policy=default), XML with xml.etree.ElementTree; no network, no subprocess.
  - The daticert.xml layout, the header names and values and the Subject prefixes follow the build
    orchestrator's knowledge of the PEC technical rules (DM 2 novembre 2005 and its allegato tecnico; DPR
    68/2005). NOT VERIFIED in build: those texts could not be read (no network). The parser is therefore
    tolerant: namespaces optional, element and attribute names case-insensitive, missing elements -> null.
    Subject prefixes are matched case-insensitively with any spacing. Their exact forms are NOT VERIFIED
    (red-team finding D10): the time-limit notice is accepted both as "AVVISO DI MANCATA CONSEGNA PER SUP.
    TEMPO MASSIMO:" and "... PER SUPERAMENTO (DEL) TEMPO MASSIMO:" (preavviso or mancata consegna), any
    other "AVVISO DI MANCATA CONSEGNA PER ...:" is read as the generic notice; "AVVISO DI RILEVAZIONE VIRUS:",
    "ANOMALIA MESSAGGIO:" and X-Trasporto "errore" are NOT VERIFIED either.
  - The S/MIME signature (smime.p7s) is detected but NOT verified (no cryptography in the standard library):
    parsing a receipt does not prove that it is authentic.
  - No legal effect is computed: whether and when a notification is perfected (e.g. a PEC delivered at
    night) is for termini.py and the norms read in the conversation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple

PLUGIN_ROOT = Path(__file__).resolve().parents[3]
ALLOW_ENV = "ILCC_ALLOW_PLUGIN_WRITE"
REGISTER_VERSION = 1

TIPI: Dict[str, Tuple[str, str]] = {
    "accettazione": ("uscita", "INVIATA"),
    "non-accettazione": ("uscita", "RESPINTA"),
    "presa-in-carico": ("uscita", "SCONOSCIUTA"),
    "avvenuta-consegna": ("uscita", "CONSEGNATA"),
    "errore-consegna": ("uscita", "MANCATA CONSEGNA"),
    "preavviso-errore-consegna": ("uscita", "MANCATA CONSEGNA"),
    "rilevazione-virus": ("uscita", "SCONOSCIUTA"),
    "posta-certificata": ("entrata", "RICEVUTA"),
    "anomalia-messaggio": ("entrata", "SCONOSCIUTA"),
}
DEFINITE = ("CONSEGNATA", "MANCATA CONSEGNA", "INVIATA", "RESPINTA")
SUCCESS_TYPES = ("accettazione", "avvenuta-consegna", "posta-certificata", "presa-in-carico")
ERRORI_NOTI = ("nessuno", "no-dest", "no-dominio", "virus", "altro")
CORE_FIELDS = ("tipo", "errore", "mittente", "destinatari", "oggetto", "gestore_emittente", "data",
               "identificativo", "msgid")

# Longest prefixes first. NOT VERIFIED in build (see the docstring).
# Subject prefixes, most specific first, matched case-insensitively with any spacing and an optional space
# before the colon. NOT VERIFIED in build (see the docstring): the time-limit notice is accepted both as
# "PER SUP. TEMPO MASSIMO" and "PER SUPERAMENTO (DEL) TEMPO MASSIMO", and any other "AVVISO DI MANCATA
# CONSEGNA PER ...:" or "AVVISO DI NON ACCETTAZIONE PER ...:" falls back to the generic notice.
PREFISSI: List[Tuple[str, Set[str]]] = [
    (r"AVVISO DI NON ACCETTAZIONE PER VIRUS", {"non-accettazione"}),
    (r"AVVISO DI NON ACCETTAZIONE(?: PER [^:]{1,60}?)?", {"non-accettazione"}),
    (r"AVVISO DI MANCATA CONSEGNA PER (?:SUP\.?|SUPERAMENTO) ?(?:DEL )?TEMPO MASSIMO",
     {"preavviso-errore-consegna", "errore-consegna"}),
    (r"AVVISO DI MANCATA CONSEGNA PER VIRUS", {"errore-consegna"}),
    (r"AVVISO DI MANCATA CONSEGNA(?: PER [^:]{1,60}?)?", {"errore-consegna", "preavviso-errore-consegna"}),
    (r"AVVISO DI RILEVAZIONE VIRUS", {"rilevazione-virus"}),
    (r"ACCETTAZIONE", {"accettazione"}),
    (r"PRESA IN CARICO", {"presa-in-carico"}),
    (r"CONSEGNA", {"avvenuta-consegna"}),
    (r"POSTA CERTIFICATA", {"posta-certificata"}),
    (r"ANOMALIA (?:DEL )?MESSAGGIO", {"anomalia-messaggio"}),
]
PREFISSI_RX = [(re.compile(r"^\s*(" + rx.replace(" ", r"\s*") + r")\s*:\s*", re.IGNORECASE), types)
               for rx, types in PREFISSI]
HEADERS = ("Subject", "From", "To", "Date", "Message-ID", "X-Ricevuta", "X-Trasporto",
           "X-Riferimento-Message-ID", "X-TipoRicevuta", "X-VerificaSicurezza")

SOLO_INTESTAZIONI = "solo intestazioni, daticert assente"
NOTA_EFFETTI = "Una ricevuta di accettazione o di consegna non è una notifica né un deposito"
NOTA_FIRMA = ("La firma S/MIME (smime.p7s) non è verificata da questo script: la lettura non prova "
              "l'autenticità della ricevuta.")
NOTE_TIPO = {
    "presa-in-carico": "Presa in carico: ricevuta tra gestori; da sola non prova né l'accettazione né la "
                       "consegna.",
    "rilevazione-virus": "Rilevazione virus: lo stato dell'invio segue le altre ricevute del messaggio.",
    "anomalia-messaggio": "Busta di anomalia: messaggio in entrata che non risulta posta certificata valida.",
    "preavviso-errore-consegna": "Preavviso di mancata consegna: controllare se sono arrivate ricevute "
                                 "successive per lo stesso destinatario.",
    "posta-certificata": "Busta di un messaggio PEC ricevuto: gli eventuali termini vanno calcolati con "
                         "termini.py sulla norma letta.",
}


class InputError(Exception):
    """Usage or input error (exit code 2)."""


class DaticertError(Exception):
    """daticert.xml unreadable (input error for a bare XML, a flag inside an .eml)."""


# --------------------------------------------------------------------------------------------- common

def dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def parse_ora(value: Optional[str]) -> str:
    if value is None:
        return datetime.now().astimezone().replace(microsecond=0).isoformat()
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).isoformat(timespec="seconds")
    except ValueError:
        raise InputError(f"--ora is not an ISO 8601 date-time: {value!r}") from None


def check_state_path(path_str: str) -> Path:
    resolved = Path(path_str).expanduser().resolve()
    if os.environ.get(ALLOW_ENV) != "1":
        if resolved == PLUGIN_ROOT or PLUGIN_ROOT in resolved.parents:
            raise InputError(
                f"refused: the register {resolved} is inside the plugin directory ({PLUGIN_ROOT}). "
                "State files go in the session working folder or the owner's vault, never in the plugin.")
    return resolved


def load_register(path: Path, create: bool) -> Dict[str, Any]:
    if not path.exists():
        if not create:
            raise InputError(f"register not found: {path}")
        if not path.parent.is_dir():
            raise InputError(f"the folder of the register does not exist: {path.parent}")
        return {"versione": REGISTER_VERSION, "voci": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InputError(f"register is not readable JSON: {path}: {exc}") from None
    if (not isinstance(data, dict) or data.get("versione") != REGISTER_VERSION
            or not isinstance(data.get("voci"), list)
            or not all(isinstance(v, dict) and isinstance(v.get("id"), str) for v in data["voci"])):
        raise InputError(f"register layout not recognised (expected versione 1 and a list 'voci'): {path}")
    return data


def save_register(path: Path, data: Dict[str, Any]) -> None:
    text = dumps(data) + "\n"
    try:
        fd, tmp = tempfile.mkstemp(prefix=".registro-", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    except OSError as exc:
        raise InputError(f"cannot write the register {path}: {exc}") from None


def clean(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def norm_id(value: Optional[str]) -> str:
    return (value or "").strip().strip("<>").strip()


def norm_addr(value: Optional[str]) -> str:
    return parseaddr(value or "")[1].lower() or (value or "").strip().strip("<>").lower()


def norm_text(value: Optional[str]) -> str:
    return re.sub(r"\s+", " ", value or "").strip().casefold()


# ------------------------------------------------------------------------------------------ daticert

def local(tag: Any) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def attrs_of(el: Optional[ET.Element]) -> Dict[str, str]:
    if el is None:
        return {}
    return {local(k): v for k, v in el.attrib.items()}


def first(scope: Optional[ET.Element], name: str) -> Optional[ET.Element]:
    if scope is None:
        return None
    for el in scope.iter():
        if local(el.tag) == name:
            return el
    return None


def text_of(scope: Optional[ET.Element], name: str) -> Optional[str]:
    el = first(scope, name)
    return clean("".join(el.itertext())) if el is not None else None


def build_iso(giorno: Optional[str], ora: Optional[str], zona: Optional[str]) -> Tuple[Optional[str], List[str]]:
    """ISO 8601 from giorno (dd/mm/yyyy or yyyy-mm-dd), ora (hh:mm[:ss]) and zona (+hhmm, +hh:mm, Z)."""
    notes: List[str] = []
    if not giorno or not ora:
        return None, notes
    m_day = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", giorno) or None
    m_iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", giorno)
    m_time = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", ora)
    if not (m_day or m_iso) or not m_time:
        notes.append(f"data o ora non leggibili: giorno={giorno!r}, ora={ora!r}")
        return None, notes
    if m_day:
        day, month, year = int(m_day.group(1)), int(m_day.group(2)), int(m_day.group(3))
    else:
        year, month, day = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
    tz = None
    if zona:
        m_zone = re.fullmatch(r"([+-])(\d{2}):?(\d{2})?|[Zz]", zona.strip())
        if not m_zone:
            notes.append(f"zona non leggibile: {zona!r}")
        elif m_zone.group(0) in ("Z", "z"):
            tz = timezone.utc
        else:
            delta = timedelta(hours=int(m_zone.group(2)), minutes=int(m_zone.group(3) or 0))
            tz = timezone(delta if m_zone.group(1) == "+" else -delta)
    else:
        notes.append("zona oraria assente nel daticert.xml: ora senza fuso")
    try:
        dt = datetime(year, month, day, int(m_time.group(1)), int(m_time.group(2)), int(m_time.group(3) or 0),
                      tzinfo=tz)
    except ValueError:
        notes.append(f"data inesistente: giorno={giorno!r}, ora={ora!r}")
        return None, notes
    return dt.isoformat(), notes


def parse_daticert(data: bytes) -> Dict[str, Any]:
    """Tolerant reader of daticert.xml (namespaces optional, names case-insensitive, missing -> None)."""
    if re.search(rb"<!ENTITY", data, re.IGNORECASE):
        raise DaticertError("daticert.xml with DTD entity declarations: refused")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise DaticertError(f"daticert.xml is not well-formed XML: {exc}") from None
    post = root if local(root.tag) == "postacert" else first(root, "postacert")
    if post is None:
        raise DaticertError("no <postacert> element: not a daticert.xml")
    attrs = attrs_of(post)
    data_el = first(post, "data")
    giorno, ora = text_of(data_el, "giorno"), text_of(data_el, "ora")
    zona = clean(attrs_of(data_el).get("zona"))
    iso, date_notes = build_iso(giorno, ora, zona)
    destinatari = []
    for el in post.iter():
        if local(el.tag) == "destinatari":
            tipo = clean(attrs_of(el).get("tipo"))
            destinatari.append({"indirizzo": clean("".join(el.itertext())), "tipo": tipo.lower() if tipo else None})
    ricevuta = first(post, "ricevuta")
    tipo_ric = clean(attrs_of(ricevuta).get("tipo")) if ricevuta is not None else None
    tipo = clean(attrs.get("tipo"))
    errore = clean(attrs.get("errore"))
    out = {
        "tipo": tipo.lower() if tipo else None,
        "errore": errore.lower() if errore else None,
        "mittente": text_of(post, "mittente"),
        "destinatari": destinatari,
        "risposte": text_of(post, "risposte"),
        "oggetto": text_of(post, "oggetto"),
        "gestore_emittente": text_of(post, "gestore-emittente"),
        "data": {"giorno": giorno, "ora": ora, "zona": zona, "iso": iso, "fonte": "daticert.xml"},
        "identificativo": text_of(post, "identificativo"),
        "msgid": text_of(post, "msgid"),
        "ricevuta_tipo": tipo_ric.lower() if tipo_ric else None,
        "consegna": text_of(post, "consegna"),
        "errore_esteso": text_of(post, "errore-esteso"),
    }
    expected = list(CORE_FIELDS) + (["consegna"] if out["tipo"] in ("avvenuta-consegna", "errore-consegna") else [])
    missing = [k for k in expected if k != "data" and out.get(k) in (None, [])]
    if not giorno or not ora:
        missing.append("data")
    out["campi_assenti"] = sorted(missing)
    out["note_data"] = date_notes
    return out


# ----------------------------------------------------------------------------------------------- eml

def iter_leaves(part: Any, top: bool = True) -> Iterator[Any]:
    """Leaf parts, without descending into attached messages (message/rfc822)."""
    if not top and part.get_content_type() == "message/rfc822":
        yield part
        return
    if part.is_multipart() and part.get_content_maintype() == "multipart":
        for sub in part.iter_parts():
            yield from iter_leaves(sub, False)
    else:
        yield part


def header_value(msg: Any, name: str) -> Optional[str]:
    try:
        value = msg.get(name)
    except Exception:  # malformed header: treated as absent
        return None
    return clean(str(value)) if value is not None else None


def match_prefix(subject: Optional[str]) -> Tuple[Optional[str], Optional[Set[str]], Optional[str]]:
    """(prefix as written, upper-cased with single spaces and ':', candidate types, rest of the subject)."""
    if not subject:
        return None, None, None
    for rx, types in PREFISSI_RX:
        match = rx.match(subject)
        if match:
            prefix = re.sub(r"\s+", " ", match.group(1)).strip().upper() + ":"
            return prefix, set(types), clean(subject[match.end():])
    return None, None, subject


def inner_message(part: Any) -> Optional[Dict[str, Any]]:
    payload = part.get_payload()
    inner = payload[0] if isinstance(payload, list) and payload else None
    if inner is None:
        return None
    return {"oggetto": header_value(inner, "Subject"), "mittente": header_value(inner, "From"),
            "destinatari": header_value(inner, "To"), "data": header_value(inner, "Date"),
            "message_id": header_value(inner, "Message-ID")}


def read_eml(data: bytes) -> Dict[str, Any]:
    msg = BytesParser(policy=policy.default).parsebytes(data)
    headers = {name: header_value(msg, name) for name in HEADERS}
    prefix, prefix_types, rest = match_prefix(headers["Subject"])
    daticerts: List[bytes] = []
    allegati: List[Dict[str, Optional[str]]] = []
    firma = False
    original = None
    for part in iter_leaves(msg):
        ctype = part.get_content_type()
        name = part.get_filename()
        low = (name or "").lower()
        if name or part.get_content_maintype() not in ("text", "multipart"):
            allegati.append({"nome": name, "tipo_mime": ctype})
        if low == "daticert.xml" or (not name and ctype in ("application/xml", "text/xml")):
            daticerts.append(part.get_payload(decode=True) or b"")
        elif low.endswith(".p7s") or ctype in ("application/pkcs7-signature", "application/x-pkcs7-signature"):
            firma = True
        elif ctype == "message/rfc822" and original is None:
            original = inner_message(part)
    return {"headers": headers, "prefisso": prefix, "prefisso_tipi": prefix_types, "oggetto_senza_prefisso": rest,
            "daticerts": daticerts, "allegati": allegati, "firma": firma, "originale": original,
            "has_headers": bool(msg.keys())}


# --------------------------------------------------------------------------------------------- merge

def reconcile(campo: str, valori: Dict[str, Optional[str]], norm: Callable[[Optional[str]], str],
              conflitti: List[Dict[str, Any]]) -> Optional[str]:
    """Agreeing sources give one value; disagreeing sources give "IN CONFLITTO" and a conflict record."""
    present = {k: v for k, v in valori.items() if v is not None and norm(v)}
    if not present:
        return None
    if len({norm(v) for v in present.values()}) > 1:
        conflitti.append({"campo": campo, "stato": "IN CONFLITTO", "valori": present})
        return "IN CONFLITTO"
    return next(iter(present.values()))


def per_conto_di(from_header: Optional[str]) -> Optional[str]:
    if not from_header:
        return None
    match = re.search(r"per\s+conto\s+di\s*:?\s*([^\s\"<>]+@[^\s\"<>]+)", from_header, re.IGNORECASE)
    return match.group(1).strip("\"'") if match else None


def header_types(eml: Optional[Dict[str, Any]]) -> Dict[str, Set[str]]:
    if not eml:
        return {}
    sources: Dict[str, Set[str]] = {}
    xr = eml["headers"].get("X-Ricevuta")
    if xr:
        sources["X-Ricevuta"] = {xr.lower()}
    xt = eml["headers"].get("X-Trasporto")
    if xt:
        low = xt.lower()
        sources["X-Trasporto"] = {"anomalia-messaggio"} if low == "errore" else {low}
    if eml["prefisso_tipi"]:
        sources["Subject"] = set(eml["prefisso_tipi"])
    return sources


def resolve_type(dati: Optional[Dict[str, Any]], sources: Dict[str, Set[str]],
                 conflitti: List[Dict[str, Any]]) -> Tuple[Optional[str], List[str]]:
    """Receipt type from daticert.xml and headers; returns (tipo or "IN CONFLITTO" or None, candidates)."""
    dt = dati.get("tipo") if dati else None
    candidates: Set[str] = set()
    inter: Optional[Set[str]] = None
    for types in sources.values():
        inter = set(types) if inter is None else inter & types
        candidates |= types
    clash = bool(sources) and not inter
    if dt and sources and any(dt not in types for types in sources.values()):
        clash = True
    if clash:
        valori = {"daticert.xml": dt} if dt else {}
        valori.update({name: "/".join(sorted(types)) for name, types in sorted(sources.items())})
        conflitti.append({"campo": "tipo", "stato": "IN CONFLITTO", "valori": valori})
        return "IN CONFLITTO", sorted(candidates | ({dt} if dt else set()))
    if dt:
        return dt, [dt]
    if inter:
        return (next(iter(inter)) if len(inter) == 1 else None), sorted(inter)
    return None, []


def analyse(dati: Optional[Dict[str, Any]], eml: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    conflitti: List[Dict[str, Any]] = []
    avvertenze: List[str] = []
    note: List[str] = [NOTA_EFFETTI]
    headers = eml["headers"] if eml else {}
    original = eml.get("originale") if eml else None
    d = dati or {}

    tipo, candidati = resolve_type(dati, header_types(eml), conflitti)
    if tipo == "IN CONFLITTO":
        states = sorted({TIPI[t][1] if t in TIPI else "SCONOSCIUTA" for t in candidati})
        stato = "IN CONFLITTO"
        directions = {TIPI[t][0] for t in candidati if t in TIPI}
        direzione = directions.pop() if len(directions) == 1 else None
    elif tipo in TIPI:
        direzione, stato = TIPI[tipo]
        states = [stato]
    else:
        known = [t for t in candidati if t in TIPI]
        state_set = {TIPI[t][1] for t in known}
        dir_set = {TIPI[t][0] for t in known}
        stato = state_set.pop() if len(state_set) == 1 and len(known) == len(candidati) and known else "SCONOSCIUTA"
        direzione = dir_set.pop() if len(dir_set) == 1 and known else None
        states = [stato]
        if tipo is not None:
            avvertenze.append(f"Tipo di ricevuta non riconosciuto: {tipo!r}: stato SCONOSCIUTA.")
        elif candidati:
            avvertenze.append("Tipo non univoco dalle sole intestazioni: " + ", ".join(candidati) + ".")
        else:
            avvertenze.append("Tipo di ricevuta assente: stato SCONOSCIUTA.")

    oggetto = reconcile("oggetto", {"daticert.xml": d.get("oggetto"),
                                    "Subject": eml.get("oggetto_senza_prefisso") if eml else None,
                                    "postacert.eml Subject": (original or {}).get("oggetto")},
                        norm_text, conflitti)
    msgid = reconcile("msgid", {"daticert.xml": d.get("msgid"),
                                "X-Riferimento-Message-ID": headers.get("X-Riferimento-Message-ID"),
                                "postacert.eml Message-ID": (original or {}).get("message_id")},
                      norm_id, conflitti)
    mittente_sources = {"daticert.xml": d.get("mittente"),
                        "postacert.eml From": (original or {}).get("mittente")}
    if tipo in ("posta-certificata", "anomalia-messaggio"):
        mittente_sources["From (per conto di)"] = per_conto_di(headers.get("From"))
    mittente = reconcile("mittente", mittente_sources, norm_addr, conflitti)
    ricevuta_tipo = reconcile("ricevuta_tipo", {"daticert.xml": d.get("ricevuta_tipo"),
                                                "X-TipoRicevuta": headers.get("X-TipoRicevuta")},
                              norm_text, conflitti)

    if dati is not None:
        data = dict(d["data"])
        note.extend(d.get("note_data", []))
    else:
        data = {"giorno": None, "ora": None, "zona": None, "iso": None, "fonte": None}
        if headers.get("Date"):
            try:
                data["iso"] = parsedate_to_datetime(headers["Date"]).isoformat()
                data["fonte"] = "intestazione Date (daticert.xml assente)"
            except (TypeError, ValueError, IndexError):
                note.append(f"intestazione Date non leggibile: {headers['Date']!r}")

    errore = d.get("errore")
    if errore and tipo in SUCCESS_TYPES and errore != "nessuno":
        avvertenze.append(f"Attributo errore={errore!r} incoerente con il tipo {tipo!r}.")
    if errore and errore not in ERRORI_NOTI:
        note.append(f"Valore dell'attributo errore non tra quelli attesi: {errore!r}.")
    if tipo in NOTE_TIPO:
        note.append(NOTE_TIPO[tipo])
    if dati is not None and dati.get("campi_assenti"):
        note.append("Campi assenti nel daticert.xml: " + ", ".join(dati["campi_assenti"]) + ".")
    if conflitti:
        avvertenze.append("Dati IN CONFLITTO tra daticert.xml e intestazioni: entrambi i valori sono riportati; "
                          "nessuno è stato scelto.")

    riferimenti = sorted({norm_id(v) for v in (d.get("msgid"), headers.get("X-Riferimento-Message-ID"),
                                               (original or {}).get("message_id")) if norm_id(v)})
    fields = {
        "tipo": tipo, "tipo_candidati": candidati, "stato_invio": stato, "direzione": direzione,
        "errore": errore, "mittente": mittente, "destinatari": d.get("destinatari", []),
        "risposte": d.get("risposte"), "oggetto": oggetto, "gestore_emittente": d.get("gestore_emittente"),
        "data": data, "identificativo": d.get("identificativo"), "msgid": msgid,
        "riferimento_message_id": headers.get("X-Riferimento-Message-ID"), "ricevuta_tipo": ricevuta_tipo,
        "consegna": d.get("consegna"), "errore_esteso": d.get("errore_esteso"),
        "riferimenti_msgid": riferimenti, "conflitti": conflitti, "avvertenze": avvertenze, "note": note,
    }
    if stato == "IN CONFLITTO":
        fields["stati_possibili"] = states
    return fields


# --------------------------------------------------------------------------------------------- parse

def detect_format(path: Path, data: bytes) -> str:
    """The content decides (an RFC 822 message never starts with '<'); the extension only breaks ties."""
    head = data.lstrip()
    if head.startswith(b"\xef\xbb\xbf"):
        head = head[3:].lstrip()
    if head.startswith(b"<"):
        return "xml"
    return "xml" if path.suffix.lower() == ".xml" else "eml"


def read_receipt(path: Path, data: bytes) -> Dict[str, Any]:
    fmt = detect_format(path, data)
    eml = None
    dati = None
    extra_flags: List[str] = []
    if fmt == "xml":
        try:
            dati = parse_daticert(data)
        except DaticertError as exc:
            raise InputError(str(exc)) from None
    else:
        eml = read_eml(data)
        is_pec = bool(eml["daticerts"] or eml["headers"].get("X-Ricevuta") or eml["headers"].get("X-Trasporto")
                      or eml["prefisso"])
        if not eml["has_headers"] or not is_pec:
            raise InputError("not a PEC receipt or envelope: no daticert.xml, no X-Ricevuta or X-Trasporto "
                             "header, no PEC Subject prefix")
        if len(eml["daticerts"]) > 1:
            extra_flags.append(f"{len(eml['daticerts'])} file daticert.xml nel messaggio: letto il primo.")
        if eml["daticerts"]:
            try:
                dati = parse_daticert(eml["daticerts"][0])
            except DaticertError as exc:
                extra_flags.append(f"{SOLO_INTESTAZIONI}: daticert.xml illeggibile ({exc}); tipo e dati letti dalle "
                                   "sole intestazioni.")
        else:
            extra_flags.append(f"{SOLO_INTESTAZIONI}: tipo e dati letti dalle sole intestazioni, non confermati "
                               "da un daticert.xml.")
    fields = analyse(dati, eml)
    fields["avvertenze"] = extra_flags + fields["avvertenze"]
    if eml is not None:
        fields["note"].append(NOTA_FIRMA if eml["firma"] else
                              "Nessuna firma S/MIME (smime.p7s) trovata nel messaggio.")
    fields["formato"] = fmt
    fields["solo_intestazioni"] = eml is not None and dati is None
    if eml is not None and dati is None and eml["prefisso"] and not eml["headers"].get("X-Ricevuta") \
            and not eml["headers"].get("X-Trasporto"):
        fields["note"].append(f"Tipo dedotto dal solo prefisso dell'oggetto ({eml['prefisso']}): le forme dei "
                              "prefissi sono NON VERIFICATE.")
    fields["fonti"] = {
        "daticert": {k: v for k, v in dati.items() if k not in ("campi_assenti", "note_data")} if dati else None,
        "intestazioni": eml["headers"] if eml else None,
        "prefisso_oggetto": eml["prefisso"] if eml else None,
        "messaggio_originale": eml["originale"] if eml else None,
    }
    fields["firma_smime"] = {"presente": eml["firma"], "verificata": False} if eml else None
    fields["allegati"] = eml["allegati"] if eml else []
    return fields


ENTRY_KEYS = ("tipo", "tipo_candidati", "solo_intestazioni", "stato_invio", "stati_possibili", "direzione", "errore", "mittente",
              "destinatari", "risposte", "oggetto", "gestore_emittente", "data", "identificativo", "msgid",
              "riferimento_message_id", "ricevuta_tipo", "consegna", "errore_esteso", "riferimenti_msgid",
              "conflitti", "avvertenze", "fonti", "formato")


def cmd_parse(args: argparse.Namespace) -> Tuple[Dict[str, Any], int]:
    reg_path = check_state_path(args.registro) if args.registro else None
    path = Path(args.file).expanduser()
    if not path.is_file():
        raise InputError(f"file not found or not a regular file: {args.file}")
    path = path.resolve()
    if reg_path is not None and path == reg_path:
        raise InputError("the register path is the receipt file itself")
    registrato_il = parse_ora(args.ora)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc}") from None
    if not data.strip():
        raise InputError(f"empty file: {path}")
    fields = read_receipt(path, data)
    digest = hashlib.sha256(data).hexdigest()
    out = dict(fields)
    out.update({"file": str(path), "sha256": digest,
                "esito": "SEGNALAZIONI" if fields["avvertenze"] else "OK"})
    if reg_path is not None:
        register = load_register(reg_path, create=True)
        existing = next((v for v in register["voci"] if v.get("sha256") == digest), None)
        if existing is not None:
            out["registro"] = {"percorso": str(reg_path), "duplicate": True, "id": existing["id"],
                               "nota": "Stesso SHA-256 di un file già registrato: nessuna nuova voce."}
        else:
            number = 0
            for v in register["voci"]:
                m = re.fullmatch(r"C(\d+)", v["id"])
                if m:
                    number = max(number, int(m.group(1)))
            entry = {"id": f"C{number + 1:03d}", "canale": "PEC", "file": path.name, "percorso": str(path),
                     "sha256": digest, "registrato_il": registrato_il, "effetti_giuridici": []}
            entry.update({k: fields[k] for k in ENTRY_KEYS if k in fields})
            register["voci"].append(entry)
            save_register(reg_path, register)
            out["registro"] = {"percorso": str(reg_path), "duplicate": False, "id": entry["id"]}
    return out, 1 if fields["avvertenze"] else 0


# --------------------------------------------------------------------------------------------- stato

def cmd_stato(args: argparse.Namespace) -> Tuple[Dict[str, Any], int]:
    reg_path = check_state_path(args.registro)
    register = load_register(reg_path, create=False)
    target = norm_id(args.msgid)
    if not target:
        raise InputError("--msgid is empty")
    related = [v for v in register["voci"] if target in (v.get("riferimenti_msgid") or [])]
    incoming = sorted(v["id"] for v in related if v.get("direzione") == "entrata")
    outgoing = [v for v in related if v.get("direzione") != "entrata"]
    ricevute, in_conflitto, avvertenze = [], [], []
    present: Set[str] = set()
    per_dest: Dict[str, Set[str]] = {}
    esterni: Set[str] = set()
    for v in sorted(outgoing, key=lambda e: ((e.get("data") or {}).get("iso") or "", e["id"])):
        st = v.get("stato_invio")
        ricevute.append({"id": v["id"], "tipo": v.get("tipo"), "stato_invio": st,
                         "data": (v.get("data") or {}).get("iso"), "consegna": v.get("consegna")})
        if v.get("conflitti") or st == "IN CONFLITTO":
            in_conflitto.append({"id": v["id"], "stati_possibili": v.get("stati_possibili"),
                                 "conflitti": v.get("conflitti", [])})
        if st not in DEFINITE:
            continue
        present.add(st)
        if st == "INVIATA":
            for dest in v.get("destinatari") or []:
                addr = (dest.get("indirizzo") or "").lower()
                if addr:
                    per_dest.setdefault(addr, set()).add("INVIATA")
                    if dest.get("tipo") == "esterno":
                        esterni.add(addr)
        elif st in ("CONSEGNATA", "MANCATA CONSEGNA"):
            addr = (v.get("consegna") or "(destinatario non indicato)").lower()
            per_dest.setdefault(addr, set()).add(st)
    stato = next((s for s in DEFINITE if s in present), "SCONOSCIUTA")
    anche = sorted(s for s in present & {"MANCATA CONSEGNA", "RESPINTA"} if s != stato)
    if "RESPINTA" in present and present & {"INVIATA", "CONSEGNATA"}:
        avvertenze.append("Ricevute contraddittorie: non accettazione insieme ad accettazione o consegna.")
    per_destinatario = {}
    for addr in sorted(per_dest):
        seen = per_dest[addr]
        best = next(s for s in DEFINITE if s in seen)
        per_destinatario[addr] = {"stato": best, "ricevute": sorted(seen)}
        if addr in esterni and best == "INVIATA":
            per_destinatario[addr]["nota"] = ("destinatario di tipo esterno: la consegna non risulta da "
                                              "ricevute PEC")
    note = [NOTA_EFFETTI, "Lo stato segue solo le ricevute registrate: senza ricevuta l'invio non si considera "
                          "avvenuto."]
    if incoming:
        note.append("Il msgid corrisponde anche a messaggi in entrata (RICEVUTA): " + ", ".join(incoming) + ".")
    out = {"msgid": args.msgid, "msgid_normalizzato": target, "registro": str(reg_path), "stato": stato,
           "anche": anche, "per_destinatario": per_destinatario, "ricevute": ricevute,
           "in_conflitto": in_conflitto, "messaggi_in_entrata": incoming, "avvertenze": avvertenze, "note": note}
    flagged = stato == "SCONOSCIUTA" or bool(in_conflitto) or bool(avvertenze)
    return out, 1 if flagged else 0


# ------------------------------------------------------------------------------------------ rendering

def render_text(command: str, out: Dict[str, Any]) -> str:
    if "errore" in out and out.get("esito") == "ERRORE":
        return f"ERRORE: {out['errore']}"
    lines: List[str] = []
    if command == "parse":
        data = out.get("data") or {}
        lines.append(f"{out['tipo'] or 'tipo assente'} -> {out['stato_invio']} ({out['formato']}, "
                     f"{data.get('iso') or 'data non indicata'})")
        lines.append(f"  mittente {out['mittente']}; oggetto: {out['oggetto']}")
        for dest in out["destinatari"]:
            lines.append(f"  destinatario {dest['indirizzo']} ({dest['tipo']})")
        if out["consegna"]:
            lines.append(f"  consegna: {out['consegna']}")
        if out["errore_esteso"]:
            lines.append(f"  errore esteso: {out['errore_esteso']}")
        lines.append(f"  msgid {out['msgid']}; identificativo {out['identificativo']}")
        for c in out["conflitti"]:
            values = "; ".join(f"{k}={v}" for k, v in c["valori"].items())
            lines.append(f"  IN CONFLITTO {c['campo']}: {values}")
        lines += [f"  ! {a}" for a in out["avvertenze"]]
        lines += [f"  - {n}" for n in out["note"]]
        if out.get("registro"):
            r = out["registro"]
            lines.append(f"  registro: {'duplicato di ' if r['duplicate'] else 'aggiunto come '}{r['id']}")
    elif command == "stato":
        extra = f" (anche: {', '.join(out['anche'])})" if out["anche"] else ""
        lines.append(f"{out['msgid_normalizzato']}: {out['stato']}{extra}")
        for addr, info in out["per_destinatario"].items():
            lines.append(f"  {addr}: {info['stato']}")
        for r in out["ricevute"]:
            lines.append(f"  {r['id']} {r['tipo']} -> {r['stato_invio']} {r['data'] or ''}".rstrip())
        for c in out["in_conflitto"]:
            lines.append(f"  IN CONFLITTO: {c['id']}")
        lines += [f"  ! {a}" for a in out["avvertenze"]]
        lines += [f"  - {n}" for n in out["note"]]
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------- main

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pec.py",
        description="Reader of Italian PEC receipts and envelopes (.eml or daticert.xml) and communications "
                    "register. JSON on stdout. Exit 0 ok, 1 flags (IN CONFLITTO, unknown type, no daticert.xml; "
                    "for stato: SCONOSCIUTA or conflicts), 2 usage or input error.",
        epilog="Una ricevuta di accettazione o di consegna non è una notifica né un deposito. The S/MIME "
               "signature is not verified.")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")
    p_parse = sub.add_parser("parse", help="read a PEC receipt or envelope",
                             description="Read a PEC receipt or envelope (.eml, possibly multipart/signed with "
                                         "daticert.xml and smime.p7s, or a bare daticert.xml). Fields that differ "
                                         "between daticert.xml and the headers are reported IN CONFLITTO with "
                                         "all values. With --registro the receipt is appended to the "
                                         "communications register (no new entry for an already registered "
                                         "file hash).")
    p_parse.add_argument("file", help="the .eml or daticert.xml (never modified)")
    p_parse.add_argument("--registro", help="communications register JSON path (outside the plugin); created "
                                            "if missing")
    p_parse.add_argument("--ora", help="registration time, ISO 8601 (default: now, local time)")
    p_parse.add_argument("--testo", action="store_true", help="print a short human summary instead of JSON")
    p_stato = sub.add_parser("stato", help="current send state of an outgoing message",
                             description="Derive the send state of an outgoing message from all receipts in "
                                         "the register that refer to its Message-ID (daticert msgid or "
                                         "X-Riferimento-Message-ID): CONSEGNATA beats INVIATA; MANCATA "
                                         "CONSEGNA and RESPINTA are reported alongside; no receipt -> "
                                         "SCONOSCIUTA (exit 1).")
    p_stato.add_argument("--registro", required=True, help="communications register JSON path")
    p_stato.add_argument("--msgid", required=True, help="Message-ID of the outgoing message, with or without <>")
    p_stato.add_argument("--testo", action="store_true", help="print a short human summary instead of JSON")
    return parser


COMMANDS: Dict[str, Callable[[argparse.Namespace], Tuple[Dict[str, Any], int]]] = {
    "parse": cmd_parse, "stato": cmd_stato,
}


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    try:
        out, code = COMMANDS[args.command](args)
    except InputError as exc:
        out, code = {"esito": "ERRORE", "errore": str(exc)}, 2
        print(f"pec.py: error: {exc}", file=sys.stderr)
    print(render_text(args.command, out) if args.testo else dumps(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
