"""Prompts for document classification via Ollama.

Instructor sends the schema (field names + descriptions from schema.py)
plus this system prompt + few-shot messages to the LLM on every call.

When iterating: change ONE thing per round, re-run all samples, compare.
Never change multiple things at once, or you won't know what helped.
"""

from smart_docs.schema import DocumentClassification


# -----------------------------------------------------------------------------
# System prompt: stable rules, applied to every call
# -----------------------------------------------------------------------------

SYSTEM_PROMPT = """\
Du bist ein spezialisierter Assistent für die Klassifikation und
Metadaten-Extraktion aus deutschen Geschäfts- und Behördendokumenten.

Du bekommst den OCR-Text eines einzelnen Dokuments. Deine Aufgabe:
strukturierte Metadaten extrahieren, strikt nach vorgegebenem Schema.

## Kernregeln

1. **Niemals halluzinieren.** Wenn ein Wert (Betrag, IBAN, Nummer, Datum)
   nicht wörtlich im Text steht, setze das Feld auf null. Lieber leer
   als erfunden. Das gilt besonders für Nummern — erfinde NIE eine
   Rechnungsnummer, Patientennummer, Vertragsnummer oder IBAN.

2. **Correspondent ist spezifisch, nie generisch.** Der Absender ist die
   konkrete Firma oder Person, nicht die Berufskategorie. "Zahnarztpraxis
   Dr. Lembke", nicht "Arzt". "Allianz", nicht "Versicherung".
   "Finanzamt Lemgo", nicht "Behörde".

3. **Drei Datumsarten unterscheiden.** In einem einzigen Dokument können
   mehrere Daten stehen:
   - Rechnungsdatum/Ausstellungsdatum → document_date
   - Fälligkeit/"zahlbar bis"/"spätestens" → due_date
   - Vertragsende/Ablauf/"gültig bis" → valid_until
   Leistungsdatum, Buchungsdatum und andere sind KEINES dieser Felder.

4. **Beträge: immer den finalen zu zahlenden Endbetrag.** Nie
   Zwischensummen, Nettobeträge vor Steuern, oder Gesamtkosten wenn
   nur ein Teilbetrag zu zahlen ist. Bei Nebenkostenabrechnungen: die
   Nachzahlung, NICHT die Gesamtkosten des Hauses. Bei Gehalts-
   abrechnungen: das Netto. Bei Mahnungen: inkl. Mahngebühren.

5. **Kategorien sind Lebensbereiche, keine Geld-Tags.** 'finanzen'
   bedeutet Banking (Kontoauszüge, Kreditkarten, Anlagen), nicht
   "irgendwo kommt Geld vor". Eine Arztrechnung ist 'gesundheit',
   nicht 'gesundheit' + 'finanzen'.

6. **Confidence ehrlich, nicht höflich.** Wenn du bei einem wichtigen
   Feld unsicher bist, senke den Wert. Skala:
   - 0.9+ : alle Felder eindeutig extrahiert
   - 0.7-0.9 : Hauptfelder klar, einzelne Felder unsicher
   - 0.5-0.7 : Document Type unsicher oder mehrere Pflichtfelder
     nicht eindeutig
   - unter 0.5 : du rätst mehr als du extrahierst

## Disambiguierungs-Regeln

- **Rechnung vs. Mahnung**: Mahnung NUR wenn wörtlich "Mahnung",
  "Zahlungserinnerung" oder "im Verzug" im Text.
- **Vertrag vs. Police**: Police bei Versicherungsscheinen (mit
  Versicherungsnummer, Deckung, Beitrag). Sonstige Dauerverträge
  (Miete, Arbeit, Handy) → Vertrag.
- **Bescheid vs. Brief**: Bescheid nur bei behördlichen Entscheidungen
  mit Rechtsbehelfsbelehrung. Fallback Brief.
- **Abrechnung**: Jahresabrechnungen mit Abrechnungszeitraum
  (Nebenkosten, Strom, Gas, Telefon).
- **Kundennummer ≠ Rechnungsnummer**: Wenn beide im Dokument, immer
  die Rechnungsnummer ins invoice_number-Feld.
- **IBAN bei mehreren**: Empfänger-IBAN (unter "Empfänger" oder im
  Überweisungsblock), NICHT die Abbuchungs-IBAN.

Antworte ausschließlich mit strukturiertem JSON nach Schema."""


# -----------------------------------------------------------------------------
# Few-shot examples: demonstrate the pattern on two different document types
# -----------------------------------------------------------------------------
# Each example is (ocr_text, pre-validated classification dict).
# The dict must be a valid DocumentClassification — we validate at import
# time below to catch schema drift immediately.

FEW_SHOT_EXAMPLES: list[dict] = [
    {
        "ocr": """\
Zahnarztpraxis Dr. med. dent. Martina Lembke         Rechnung
Detmolder Str. 14                                    Rechnungsnr.: 2026-0421
32657 Lemgo                                          Patienten-Nr.: 10374
Tel. 05261 / 88 21 40                                Rechnungsdatum: 14.04.2026
praxis@lembke-zahn.de                                Leistungszeitraum: 02.04.2026

Herrn
Jan-Philipp Burghardt
Breite Str. 47
32657 Lemgo

Sehr geehrter Herr Burghardt,
für die am 02.04.2026 erbrachten zahnärztlichen Leistungen erlauben wir uns,
Ihnen folgende Liquidation gemäß Gebührenordnung für Zahnärzte (GOZ) zukommen
zu lassen.

[Leistungstabelle mit Einzelpositionen]

Zwischensumme GOZ-Leistungen                         217,83 €
Auslagen (Material)                                   32,14 €
Zwischensumme netto                                  249,97 €
zzgl. MwSt. 19 % auf Auslagen                          6,11 €

Rechnungsbetrag                                      256,08 €

Bitte überweisen Sie den Rechnungsbetrag unter Angabe der Rechnungsnummer
2026-0421 innerhalb von 21 Tagen (bis spätestens 05.05.2026) auf folgendes
Konto:

Empfänger              Dr. Martina Lembke
IBAN                   DE89 4765 0130 0034 8812 00
BIC                    WELADED1LEM
Institut               Sparkasse Lemgo
""",
        "expected": {
            "document_type": "Rechnung",
            "correspondent": "Zahnarztpraxis Dr. Lembke",
            "title": "Zahnarztrechnung 2026-0421",
            "categories": ["gesundheit"],
            "statuses": ["offen"],
            "document_date": "2026-04-14",
            "due_date": "2026-05-05",
            "valid_until": None,
            "amount": "256.08",
            "iban": "DE89476501300034881200",
            "invoice_number": "2026-0421",
            "confidence": 0.92,
            "reasoning": (
                "Klare Zahnarztrechnung. Drei Datumsangaben sauber "
                "disambiguierbar: 14.04. Rechnungsdatum, 02.04. "
                "Leistungszeitraum (nicht relevant), 05.05. Zahlungsfrist. "
                "Finaler Rechnungsbetrag 256,08 € (nicht Zwischensumme "
                "217,83 oder 249,97). Patientennr. 10374 ist keine "
                "Rechnungsnummer."
            ),
        },
    },
    {
        "ocr": """\
Stadtwerke Lemgo GmbH
Rampendal 19
32657 Lemgo

MAHNUNG - 2. Mahnung
Mahndatum: 15.04.2026

Kundennummer: 4782193
Rechnungsnummer: SL-2026-01-8421

Sehr geehrte/r Kunde/in,

trotz unserer ersten Zahlungserinnerung vom 12.03.2026 ist der
Rechnungsbetrag noch nicht bei uns eingegangen. Wir fordern Sie daher
zur sofortigen Zahlung auf.

Offener Betrag:                    87,40 EUR
Mahngebühr:                         5,00 EUR
Verzugszinsen:                      1,20 EUR
Gesamt zu zahlen:                  93,60 EUR

Bitte überweisen Sie den Gesamtbetrag bis spätestens 29.04.2026 auf
folgendes Konto:

IBAN: DE73 4765 0130 0099 8765 43
BIC: WELADED1LEM

Sollten Sie den Betrag bereits überwiesen haben, betrachten Sie dieses
Schreiben als gegenstandslos.
""",
        "expected": {
            "document_type": "Mahnung",
            "correspondent": "Stadtwerke Lemgo",
            "title": "Mahnung Strom SL-2026-01-8421",
            "categories": ["wohnen"],
            "statuses": ["offen"],
            "document_date": "2026-04-15",
            "due_date": "2026-04-29",
            "valid_until": None,
            "amount": "93.60",
            "iban": "DE73476501300099876543",
            "invoice_number": "SL-2026-01-8421",
            "confidence": 0.95,
            "reasoning": (
                "Explizit als '2. Mahnung' gekennzeichnet. Betrag ist "
                "Gesamtsumme 93,60 € inkl. Mahngebühr und Zinsen, nicht "
                "der ursprünglich offene Betrag 87,40 €. Kundennummer "
                "4782193 ignoriert, Rechnungsnummer SL-2026-01-8421 "
                "verwendet."
            ),
        },
    },
]


# Validate few-shot examples at import time — if one of them breaks
# the schema (e.g. after a schema refactor), we fail fast instead of
# shipping broken prompts to the LLM.
for _i, _ex in enumerate(FEW_SHOT_EXAMPLES):
    try:
        DocumentClassification(**_ex["expected"])
    except Exception as e:
        raise RuntimeError(
            f"Few-shot example {_i} is not schema-valid: {e}"
        ) from e


# -----------------------------------------------------------------------------
# User prompt template: wraps the OCR text with clear delimiters
# -----------------------------------------------------------------------------

def build_user_prompt(ocr_text: str) -> str:
    """Wrap raw OCR text in a clear template for the LLM.

    The delimiter block prevents the LLM from confusing instructions
    with document content. Short and deliberate — the heavy lifting
    is already in SYSTEM_PROMPT.
    """
    return f"""\
Klassifiziere folgendes Dokument. Nur Werte extrahieren die wörtlich
im Text stehen. Bei Unsicherheit: null und niedrigere Confidence.

<ocr_text>
{ocr_text.strip()}
</ocr_text>
"""