"""Customer / driver / dispatcher message drafts. Deterministic templates: every time and number is
taken from the engine, and estimated times are always labelled as estimates."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

WAW = ZoneInfo("Europe/Warsaw")


def fmt(ts: str | datetime | None) -> str:
    if ts is None:
        return "—"
    d = datetime.fromisoformat(ts) if isinstance(ts, str) else ts
    return d.astimezone(WAW).strftime("%d.%m %H:%M")


def customer_email(lang: str, contact: str, ref: str, kind: str, planned: str, estimated: str,
                   action_type: str, customer_name: str) -> dict:
    kind_pl = "odbiór" if kind == "pickup" else "dostawa"
    kind_de = "Abholung" if kind == "pickup" else "Zustellung"
    kind_en = "pickup" if kind == "pickup" else "delivery"
    p, e = fmt(planned), fmt(estimated)
    if lang == "pl":
        action = {"reassign_shipment": "Aby ograniczyć opóźnienie, przydzieliliśmy do zlecenia inny pojazd.",
                  "reschedule_appointments": f"Prosimy o potwierdzenie nowego terminu: {e}.",
                  "absorb_delay": "Monitorujemy sytuację i poinformujemy o każdej zmianie."}[action_type]
        return {"subject": f"Aktualizacja zlecenia {ref} – zmiana godziny ({kind_pl})",
                "body": (f"Dzień dobry {contact},\n\nz powodu nieprzewidzianego zdarzenia operacyjnego {kind_pl} zlecenia "
                         f"{ref} nie odbędzie się o planowanej godzinie {p}. Szacowany nowy czas: {e} "
                         f"(szacunek, nie potwierdzony).\n{action}\n\nPrzepraszamy za utrudnienia.\n"
                         f"Dział dyspozycji FreightDesk (demo)")}
    if lang == "de":
        action = {"reassign_shipment": "Um die Verspätung zu begrenzen, haben wir ein anderes Fahrzeug eingesetzt.",
                  "reschedule_appointments": f"Bitte bestätigen Sie das neue Zeitfenster: {e}.",
                  "absorb_delay": "Wir beobachten die Lage und informieren Sie über jede Änderung."}[action_type]
        return {"subject": f"Update zu Auftrag {ref} – geänderte Zeit ({kind_de})",
                "body": (f"Guten Tag {contact},\n\naufgrund eines unvorhergesehenen betrieblichen Ereignisses erfolgt die "
                         f"{kind_de} für Auftrag {ref} nicht wie geplant um {p}. Voraussichtliche neue Zeit: {e} "
                         f"(Schätzung, nicht bestätigt).\n{action}\n\nWir entschuldigen uns für die Unannehmlichkeiten.\n"
                         f"FreightDesk Disposition (Demo)")}
    action = {"reassign_shipment": "To limit the delay we have assigned a different vehicle to this order.",
              "reschedule_appointments": f"Please confirm the new time slot: {e}.",
              "absorb_delay": "We are monitoring the situation and will update you on any change."}[action_type]
    return {"subject": f"Update on order {ref} – revised {kind_en} time",
            "body": (f"Hello {contact},\n\ndue to an unexpected operational incident, the {kind_en} for order {ref} "
                     f"will not happen at the planned time {p}. Estimated new time: {e} (estimate, not confirmed).\n"
                     f"{action}\n\nWe apologise for the inconvenience.\nFreightDesk Dispatch (demo)")}


def driver_instruction(lang: str, name: str, lines: list[str]) -> str:
    head = {"pl": f"Cześć {name}, nowe instrukcje od dyspozytora:",
            "de": f"Hallo {name}, neue Anweisungen der Disposition:",
            "en": f"Hi {name}, new instructions from dispatch:"}.get(lang, f"Hi {name}, new instructions from dispatch:")
    return head + "\n" + "\n".join(f"• {l}" for l in lines)


def driver_lines(lang: str, role: str, refs: list[str], location: str | None, stops: list[dict]) -> list[str]:
    seq = [f"{s['kind']} {s['shipment_reference']} @ {s['location_name']} ~{fmt(s['estimated_arrival'])}" for s in stops]
    if role == "replacement":
        first = {"pl": f"Przejmujesz zlecenia {', '.join(refs)}.", "de": f"Sie übernehmen {', '.join(refs)}.",
                 "en": f"You are taking over {', '.join(refs)}."}.get(lang)
    elif role == "handover":
        first = {"pl": f"Zlecenia {', '.join(refs)} przejmuje inny pojazd" + (f" ({location})." if location else "."),
                 "de": f"{', '.join(refs)} wird von einem anderen Fahrzeug übernommen.",
                 "en": f"{', '.join(refs)} will be taken over by another vehicle" + (f" ({location})." if location else ".")}.get(lang)
    else:
        first = {"pl": "Plan bez zmian pojazdu – jedź według zaktualizowanych godzin.",
                 "de": "Keine Fahrzeugänderung – bitte nach aktualisierten Zeiten fahren.",
                 "en": "No vehicle change – continue with the updated times."}.get(lang)
    return [first or ""] + seq + [{"pl": "Godziny są szacunkowe.", "de": "Zeiten sind Schätzungen.",
                                   "en": "Times are estimates."}.get(lang, "Times are estimates.")]
