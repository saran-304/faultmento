"""Crash-log parser for ESP32 (ESP-IDF) and STM32 / Cortex-M fault logs.

Rules:
- Never fill a field that is not literally present in the log.
- Accept any text; unknown formats yield quality="unparsed" plus a note.
- An MCU mismatch with the user's selection is a note, never an error.

ESP-IDF formats follow
https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-guides/fatal-errors.html
"""
from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field


class BacktraceFrame(BaseModel):
    pc: str
    sp: str


class ParsedFault(BaseModel):
    mcu_detected: Optional[str] = None
    fault_type: Optional[str] = None
    cause: Optional[str] = None
    core: Optional[int] = None
    registers: dict[str, str] = Field(default_factory=dict)
    backtrace: list[BacktraceFrame] = Field(default_factory=list)
    reset_reason: Optional[str] = None
    task: Optional[str] = None
    cfsr_flags: list[str] = Field(default_factory=list)
    quality: str = "unparsed"
    notes: list[str] = Field(default_factory=list)


HEX = r"0x[0-9a-fA-F]+"

ESP32_MARKERS = [
    r"Guru Meditation Error",
    r"Brownout detector was triggered",
    r"\brst:0x[0-9a-fA-F]+",
    r"\bets [A-Z][a-z]{2}\s+\d",
    r"Stack canary watchpoint triggered",
    r"CORRUPT HEAP",
    r"task_wdt",
    r"Task watchdog got triggered",
    r"\bESP-IDF\b",
    r"\besp_",
    r"^[IWE] \(\d+\) ",
    r"Backtrace:\s*0x[0-9a-fA-F]+:0x",
    r"\bESP32\b",
]
STM32_MARKERS = [
    r"\bHard ?Fault",
    r"\bUsage ?Fault",
    r"\bBus ?Fault",
    r"\bMemManage",
    r"\bCFSR\b",
    r"\bHFSR\b",
    r"\bSTM32",
    r"\bCortex-M",
]

# ARMv7-M Configurable Fault Status Register bit layout (ARMv7-M ARM, B3.2.15).
CFSR_BITS = {
    0: "IACCVIOL", 1: "DACCVIOL", 3: "MUNSTKERR", 4: "MSTKERR", 5: "MLSPERR", 7: "MMARVALID",
    8: "IBUSERR", 9: "PRECISERR", 10: "IMPRECISERR", 11: "UNSTKERR", 12: "STKERR", 13: "LSPERR", 15: "BFARVALID",
    16: "UNDEFINSTR", 17: "INVSTATE", 18: "INVPC", 19: "NOCP", 24: "UNALIGNED", 25: "DIVBYZERO",
}
# HardFault Status Register (ARMv7-M ARM, B3.2.16).
HFSR_BITS = {1: "VECTTBL", 30: "FORCED", 31: "DEBUGEVT"}

ESP_REG_RE = re.compile(rf"\b(PC|PS|A1[0-5]|A[0-9]|SAR|EXCCAUSE|EXCVADDR|LBEG|LEND|LCOUNT)\s*:\s*({HEX})")
ARM_REG_RE = re.compile(rf"\b(R1[0-2]|R[0-9]|PC|LR|SP|MSP|PSP|xPSR|PSR|CFSR|HFSR|MMFAR|BFAR|AFSR|DFSR|SHCSR)\s*[:=]\s*({HEX})", re.IGNORECASE)


def _detect(text: str, markers: list[str]) -> int:
    return sum(1 for m in markers if re.search(m, text, re.MULTILINE))


def _decode_bits(value_hex: str, table: dict[int, str]) -> list[str]:
    try:
        value = int(value_hex, 16)
    except ValueError:
        return []
    return [name for bit, name in sorted(table.items()) if value & (1 << bit)]


def parse_log(text: str, selected_mcu: Optional[str] = None) -> ParsedFault:
    text = text or ""
    pf = ParsedFault()
    if not text.strip():
        pf.notes.append("No log text was provided.")
        if selected_mcu:
            pf.notes.append(f"MCU taken from the form selection ({selected_mcu}); not detected from a log.")
        return pf

    esp_score = _detect(text, ESP32_MARKERS)
    arm_score = _detect(text, STM32_MARKERS)
    if esp_score or arm_score:
        pf.mcu_detected = "ESP32" if esp_score >= arm_score else "STM32"

    if pf.mcu_detected == "ESP32":
        _parse_esp32(text, pf)
    elif pf.mcu_detected == "STM32":
        _parse_cortex_m(text, pf)

    # Quality
    structural = bool(pf.registers or pf.backtrace or pf.reset_reason)
    if pf.fault_type and structural:
        pf.quality = "full"
    elif pf.fault_type or structural:
        pf.quality = "partial"
        pf.notes.append("Automatic parsing was partial; the remaining text is analysed as raw text.")
    else:
        pf.quality = "unparsed"
        pf.notes.append("Automatic parsing was limited; analysed as raw text.")

    if selected_mcu and pf.mcu_detected and selected_mcu.upper() != pf.mcu_detected:
        pf.notes.append(
            f"The form says {selected_mcu} but the log looks like {pf.mcu_detected}. Please double-check the MCU selection."
        )
    return pf


def _parse_esp32(text: str, pf: ParsedFault) -> None:
    m = re.search(r"Guru Meditation Error:\s*Core\s+(\d+)\s+panic'ed\s+\(([^)]*(?:\([^)]*\))?[^)]*)\)", text)
    canary = re.search(r"Stack canary watchpoint triggered\s*\(([^)]+)\)", text)
    smashing = re.search(r"Stack smashing protect failure!", text)
    heap = re.search(r"CORRUPT HEAP:\s*(.+)", text)
    brownout = re.search(r"Brownout detector was triggered", text)
    # The ESP-IDF docs give no exact task-watchdog string; match loosely.
    task_wdt = re.search(r"Task watchdog got triggered|task_wdt", text, re.IGNORECASE)
    abort = re.search(rf"abort\(\) was called at PC ({HEX}) on core (\d+)", text)

    if m:
        pf.core = int(m.group(1))
        pf.cause = m.group(2).strip()
        cause_l = pf.cause.lower()
        if canary:
            pf.fault_type = "stack_canary"
        elif cause_l.startswith("interrupt wdt timeout"):
            pf.fault_type = "int_wdt"
        elif cause_l.startswith("cache"):
            pf.fault_type = "cache_error"
        else:
            pf.fault_type = "guru_meditation"
    elif canary:
        pf.fault_type = "stack_canary"
    elif smashing:
        pf.fault_type = "stack_smashing"
    elif heap:
        pf.fault_type = "heap_corruption"
    elif brownout:
        pf.fault_type = "brownout"
    elif task_wdt:
        pf.fault_type = "task_wdt"
    elif abort:
        pf.fault_type = "abort"

    if canary:
        pf.task = canary.group(1).strip()
    if heap and not pf.cause:
        pf.cause = heap.group(1).strip()
    if abort:
        pf.registers.setdefault("ABORT_PC", abort.group(1))
        if pf.core is None:
            pf.core = int(abort.group(2))
    if brownout and pf.fault_type != "brownout":
        pf.notes.append("The log also contains a brownout detector message.")

    for name, val in ESP_REG_RE.findall(text):
        pf.registers.setdefault(name, val)

    bt = re.search(r"Backtrace:\s*((?:0x[0-9a-fA-F]+:0x[0-9a-fA-F]+\s*)+)", text)
    if bt:
        for pc, sp in re.findall(r"(0x[0-9a-fA-F]+):(0x[0-9a-fA-F]+)", bt.group(1)):
            pf.backtrace.append(BacktraceFrame(pc=pc, sp=sp))

    rst = re.search(r"\brst:0x[0-9a-fA-F]+\s*\(([A-Z0-9_]+)\)", text)
    if rst:
        pf.reset_reason = rst.group(1)


def _parse_cortex_m(text: str, pf: ParsedFault) -> None:
    kinds = [
        ("hardfault", r"\bHard ?Fault"),
        ("usagefault", r"\bUsage ?Fault"),
        ("busfault", r"\bBus ?Fault"),
        ("memmanage", r"\bMemManage"),
    ]
    first = None
    for kind, rx in kinds:
        mm = re.search(rx, text, re.IGNORECASE)
        if mm and (first is None or mm.start() < first[1]):
            first = (kind, mm.start())
    if first:
        pf.fault_type = first[0]

    for name, val in ARM_REG_RE.findall(text):
        key = name.upper() if name.lower() != "xpsr" else "xPSR"
        pf.registers.setdefault(key, val)

    if "CFSR" in pf.registers:
        pf.cfsr_flags = _decode_bits(pf.registers["CFSR"], CFSR_BITS)
    if "HFSR" in pf.registers:
        pf.cfsr_flags += [f"HFSR.{b}" for b in _decode_bits(pf.registers["HFSR"], HFSR_BITS)]
    if pf.cfsr_flags:
        pf.cause = ", ".join(pf.cfsr_flags)


FAULT_LABELS = {
    "brownout": "brownout detector triggered",
    "guru_meditation": "Guru Meditation panic",
    "stack_canary": "stack canary watchpoint triggered",
    "stack_smashing": "stack smashing protect failure",
    "heap_corruption": "heap corruption detected",
    "task_wdt": "task watchdog triggered",
    "int_wdt": "interrupt watchdog timeout",
    "cache_error": "cache error panic",
    "abort": "abort() called",
    "hardfault": "HardFault",
    "usagefault": "UsageFault",
    "busfault": "BusFault",
    "memmanage": "MemManage fault",
}


def summarize(pf: ParsedFault) -> str:
    """Plain-English summary using only parsed fields."""
    if not pf.fault_type and not pf.registers:
        return "Log could not be parsed automatically (raw text only)."
    parts = []
    if pf.fault_type:
        parts.append(FAULT_LABELS.get(pf.fault_type, pf.fault_type))
    if pf.cause:
        parts.append(f"cause {pf.cause}")
    if pf.core is not None:
        parts.append(f"core {pf.core}")
    if pf.task:
        parts.append(f"task {pf.task}")
    if pf.reset_reason:
        parts.append(f"reset reason {pf.reset_reason}")
    for reg in ("PC", "EXCVADDR", "LR", "CFSR", "HFSR", "BFAR", "MMFAR"):
        if reg in pf.registers:
            parts.append(f"{reg}={pf.registers[reg]}")
    if pf.backtrace:
        parts.append(f"backtrace starts at {pf.backtrace[0].pc}")
    return "; ".join(parts) + "."
