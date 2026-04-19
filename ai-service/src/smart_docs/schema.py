"""Pydantic schemas for document classification output.

This module defines the contract between LLM output and the Paperless API.
Each value in the literals below MUST also exist in Paperless (as a tag
or document type), otherwise the API write-back in step 3 will crash.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

# -----------------------------------------------------------------------------
# Taxonomy Literals (must match Paperless 1:1)
# -----------------------------------------------------------------------------

DocumentType = Literal[
    "Abrechnung",
    "Bescheid",
    "Bescheinigung",
    "Brief",
    "Formular",
    "Gehaltsabrechnung",
    "Kontoauszug",
    "Kündigung",
    "Mahnung",
    "Police",
    "Quittung",
    "Rechnung",
    "Vertrag",
]

# System-Tags are set by the code, never by the LLM. Therefore, SystemTag does not appear
# in the DocumentClassification model below -- the LLM should not have the chance to return 'ai-processed'.
SystemTag = Literal[
    "ai-processed",
    "ai-processing-failed",
    "inbox",
    "needs-review",
    "needs-review-urgent",
]

CategoryTag = Literal[
    "versicherung",
    "gesundheit",
    "finanzen",
    "finanzamt",
    "wohnen",
    "arbeit",
    "studium",
    "auto",
    "recht",
]

StatusTag = Literal[
    "offen",
    "bezahlt",
    "wichtig",
    "steuer-relevant",
]


# -----------------------------------------------------------------------------
# Main model: The output format that the LLM must provide
# -----------------------------------------------------------------------------

class DocumentClassification(BaseModel):
    """Structured classification of a document.

    The LLM must return an object of this form. Instructor automatically validates
    against this schema. In case of validation errors, a retry is triggered with
    the error message as feedback.

    Field descriptions are not just documentation -- they are sent by Instructor

    as part of the prompt sent to the LLM. Each description is an
    instruction, not an academic definition.
    """

    # --- Classification (required) ---

    document_type: DocumentType = Field(
        description=(
            "Formaler Dokumenttyp. Beschreibt was für ein Schriftstück es ist, "
            "nicht worum es inhaltlich geht. Regeln: 'Rechnung' für "
            "Zahlungsforderungen; 'Mahnung' NUR wenn Wort 'Mahnung' oder "
            "'Zahlungserinnerung' im Text; 'Police' bei Versicherungsscheinen; "
            "'Bescheid' nur für behördliche Entscheidungen mit Rechtsbehelfs"
            "belehrung; 'Abrechnung' für Nebenkosten/Strom/Gas-Jahresabrech"
            "nungen; 'Brief' als Fallback für generische Korrespondenz."
        ),
    )

    correspondent: str = Field(
        description=(
            "Absender oder Vertragspartner, der das Dokument ausgestellt hat. "
            "Nie der Empfänger. Firmenname bevorzugt, ohne Rechtsformzusatz. "
            "Beispiele: 'Allianz' statt 'Allianz Versicherungs-AG', "
            "'HUK-COBURG' statt 'HUK-COBURG Versicherung AG', "
            "'Zahnarztpraxis Dr. Lembke' statt 'Zahnarztpraxis Dr. med. dent. "
            "Martina Lembke'. Bei Behörden: 'Finanzamt Lemgo', "
            "'Familiengericht Lippstadt'."
        ),
        min_length=2,
        max_length=100,
    )

    title: str = Field(
        description=(
            "Kurzer, aussagekräftiger Titel für das Dokument. 3-8 Wörter. "
            "Format: '<Was> <Thema> <Kennzeichen>'. "
            "Beispiele: 'Zahnarztrechnung 2026-0421', "
            "'KFZ-Police LIP-JB 1996', 'Nebenkostenabrechnung 2025', "
            "'Gehaltsabrechnung März 2026'. "
            "Kein Marketing-Sprache, keine Anreden."
        ),
        min_length=5,
        max_length=200,
    )

    # --- Tag Lists (can be empty, but structurally required) ---

    categories: list[CategoryTag] = Field(
        default_factory=list,
        description=(
            "Lebensbereich-Tags. Mehrere gleichzeitig erlaubt und erwünscht "
            "wo sinnvoll. Eine Arztrechnung ist 'gesundheit'. Eine "
            "KFZ-Versicherung ist 'versicherung' UND 'auto'. Eine "
            "Gehaltsabrechnung ist 'arbeit' UND 'finanzen'. "
            "Familiengerichts-Schreiben die Miyan betreffen: 'recht' UND "
            "'miyan'. Max 5 Tags. Im Zweifel weniger, nicht mehr."
        ),
        max_length=5,
    )

    statuses: list[StatusTag] = Field(
        default_factory=list,
        description=(
            "Status-Tags. Wann welchen nehmen: "
            "'offen' = Betrag zu zahlen und Fälligkeit in der Zukunft, "
            "keine Bezahlung erwähnt. "
            "'bezahlt' = Text zeigt Zahlung (Kontoauszug-Eintrag, "
            "'Zahlung erhalten', 'beglichen'). Sonst NICHT setzen -- die "
            "Erkennung ohne Kontext ist unsicher. "
            "'wichtig' = Originaldokumente die nicht verloren gehen dürfen "
            "(Zeugnisse, Urkunden, Verträge mit Originalunterschrift). "
            "'steuer-relevant' = typische Steuererklärungs-Belege: "
            "Arztrechnungen, Spenden, Handwerker, Fortbildung, "
            "Arbeitsmittel, berufsbezogene Versicherungen."
        ),
        max_length=5,
    )

    # --- Data Fields (optional because not every document has them) ---

    document_date: date | None = Field(
        default=None,
        description=(
            "Datum des Dokuments selbst: Rechnungsdatum, Ausstellungsdatum, "
            "Briefdatum. NICHT das Fälligkeitsdatum. Bei mehreren Daten im "
            "Dokument das Datum nehmen das die Erstellung markiert. "
            "Format YYYY-MM-DD."
        ),
    )

    due_date: date | None = Field(
        default=None,
        description=(
            "Zahlungs- oder Aktionsfrist. Typische Formulierungen: "
            "'zahlbar bis', 'fällig am', 'bis spätestens', 'innerhalb von "
            "X Tagen bis'. Bei Verträgen/Policen: Hauptfälligkeit oder "
            "erste Beitragsabbuchung. Nur setzen wenn explizit im Text. "
            "Wenn unsicher: null. Format YYYY-MM-DD."
        ),
    )

    valid_until: date | None = Field(
        default=None,
        description=(
            "Letzter Tag an dem Gültigkeit/Anspruch/Vertrag besteht. "
            "Für Verträge: Vertragsende oder Laufzeitende. Für Policen: "
            "Versicherungsablauf. Für Angebote: Angebots-Gültigkeit. "
            "Für Bescheinigungen: Ablaufdatum. Nur setzen wenn explizit "
            "genannt. Format YYYY-MM-DD."
        ),
    )

    # --- Financial Fields (optional) ---

    amount: Decimal | None = Field(
        default=None,
        description=(
            "Zu zahlender Gesamtbetrag in Euro als Dezimalzahl (Beispiel: "
            "256.08). Bei mehreren Summen im Dokument: IMMER den finalen "
            "zu zahlenden Endbetrag, niemals Zwischensummen. "
            "Bei Rechnungen: 'Rechnungsbetrag' oder 'Gesamtbetrag'. "
            "Bei Mahnungen: Gesamtsumme inklusive Mahngebühren. "
            "Bei Nebenkostenabrechnungen: die NACHZAHLUNG (nicht die "
            "Gesamtkosten des Hauses). "
            "Bei Gehaltsabrechnungen: das Netto. "
            "Niemals negative Beträge, niemals erfinden."
        ),
        ge=0,
    )

    iban: str | None = Field(
        default=None,
        description=(
            "IBAN des Zahlungsempfängers. MUSS wörtlich im Text stehen. "
            "Niemals raten, niemals aus BIC/Kontonummer rekonstruieren. "
            "Wenn mehrere IBANs im Dokument (Abbuchungs-IBAN und "
            "Empfänger-IBAN): die Empfänger-IBAN nehmen, also die unter "
            "'Empfänger', 'Zahlungsempfänger' oder im Überweisungsblock. "
            "Format: DE gefolgt von 20 Ziffern, mit oder ohne Leerzeichen."
        ),
    )

    invoice_number: str | None = Field(
        default=None,
        description=(
            "Rechnungs-, Vertrags-, Bescheid- oder Abrechnungsnummer. "
            "Nur wenn explizit als solche im Text gekennzeichnet "
            "('Rechnungsnr.', 'Vertragsnummer', 'Az.', 'Geschäftszeichen'). "
            "Kundennummern sind KEINE Rechnungsnummern."
        ),
        max_length=50,
    )

    # --- Meta-Fields (LLM-Self-assessment, required) ---

    confidence: float = Field(
        description=(
            "Deine eigene Sicherheit über diese Klassifikation, 0.0 bis 1.0. "
            "Sei ehrlich, nicht höflich. "
            "0.9+ = Document Type eindeutig, alle Hauptfelder klar "
            "extrahiert, keine Ambiguitäten. "
            "0.7-0.9 = Document Type sicher, aber einzelne Felder unsicher "
            "(z.B. mehrere mögliche Beträge, unklare Fälligkeit). "
            "0.5-0.7 = Document Type unsicher ODER mehrere Pflichtfelder "
            "nicht eindeutig extrahierbar. "
            "unter 0.5 = du rätst mehr als dass du extrahierst. "
            "Wenn du unter 0.7 landest, erkläre im reasoning-Feld was "
            "konkret unsicher ist."
        ),
        ge=0.0,
        le=1.0,
    )

    reasoning: str = Field(
        description=(
            "2-3 Sätze: Welche Signale im Text haben zu dieser "
            "Klassifikation geführt? Was war eindeutig, was unsicher? "
            "Bei niedriger Confidence: was genau ist das Problem? "
            "Wird nur geloggt, nicht dem User angezeigt -- hier darfst "
            "du technisch sein."
        ),
        min_length=10,
        max_length=500,
    )

    # -------------------------------------------------------------------------
    # Custom Validators -- After type checks, values can be normalized
    # or additional constraints enforced. If a ValueError is raised,
    # Instructor has the LLM try again.
    # -------------------------------------------------------------------------

    @field_validator("iban")
    @classmethod
    def validate_iban(cls, v: str | None) -> str | None:
        # TODO: Schwifty after MVP
        if v is None:
            return None
        cleaned = v.replace(" ", "").upper()
        if not cleaned.startswith("DE"):
            raise ValueError(
                f"IBAN '{v}' muss mit 'DE' beginnen. "
                "Andere Länder-IBANs sind nicht vorgesehen."
            )
        if len(cleaned) != 22:
            raise ValueError(
                f"Deutsche IBAN muss 22 Zeichen haben (DE + 20 Ziffern), "
                f"gefunden wurden {len(cleaned)}."
            )
        if not cleaned[2:].isdigit():
            raise ValueError(
                f"IBAN '{v}' enthält nach 'DE' Nicht-Ziffern. "
                "Nur deutsche Bank-IBANs erlaubt."
            )
        return cleaned

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, v: Decimal | None) -> Decimal | None:
        # Important because of the "." and "," confusion in German number formatting
        if v is None:
            return None
        if v > Decimal("100000"):
            raise ValueError(
                f"Betrag {v} € ist unplausibel hoch für ein Privatdokument. "
                "Prüfe ob Komma und Punkt verwechselt wurden "
                "(deutsches Format: 1.234,56 = 1234.56)."
            )
        return v