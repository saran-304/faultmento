from app.services.log_parser import parse_log, summarize

from .conftest import fixture_log


def test_esp32_brownout():
    pf = parse_log(fixture_log("esp32_brownout.txt"), "ESP32")
    assert pf.mcu_detected == "ESP32"
    assert pf.fault_type == "brownout"
    assert pf.reset_reason == "SW_CPU_RESET"
    assert pf.registers == {}
    assert pf.backtrace == []
    assert pf.quality == "full"
    assert "brownout" in summarize(pf)


def test_esp32_guru_meditation():
    pf = parse_log(fixture_log("esp32_guru_loadprohibited.txt"))
    assert pf.mcu_detected == "ESP32"
    assert pf.fault_type == "guru_meditation"
    assert pf.cause == "LoadProhibited"
    assert pf.core == 1
    assert pf.registers["PC"] == "0x400d7b12"
    assert pf.registers["EXCVADDR"] == "0x00000000"
    assert pf.registers["A15"] == "0x00000000"
    assert pf.registers["EXCCAUSE"] == "0x0000001c"
    assert pf.backtrace[0].pc == "0x400d7b0f" and pf.backtrace[0].sp == "0x3ffbc5e0"
    assert len(pf.backtrace) == 3
    assert pf.quality == "full"


def test_esp32_stack_canary():
    pf = parse_log(fixture_log("esp32_stack_canary.txt"))
    assert pf.fault_type == "stack_canary"
    assert pf.task == "mqtt_task"
    assert pf.core == 0


def test_stm32_hardfault():
    pf = parse_log(fixture_log("stm32_hardfault.txt"), "STM32")
    assert pf.mcu_detected == "STM32"
    assert pf.fault_type == "hardfault"
    assert pf.registers["PC"] == "0x08004A3C"
    assert pf.registers["LR"] == "0x08004A11"
    assert pf.registers["CFSR"] == "0x00008200"
    assert pf.registers["HFSR"] == "0x40000000"
    assert "PRECISERR" in pf.cfsr_flags and "BFARVALID" in pf.cfsr_flags
    assert "HFSR.FORCED" in pf.cfsr_flags
    assert "MMFAR" not in pf.registers  # not in the log -> not filled


def test_stm32_without_cfsr_has_no_flags():
    pf = parse_log("HardFault detected\nPC = 0x08001234\n")
    assert pf.fault_type == "hardfault"
    assert pf.cfsr_flags == []
    assert "CFSR" not in pf.registers and "HFSR" not in pf.registers


def test_unknown_log_accepted():
    pf = parse_log(fixture_log("unknown.txt"), "ESP32")
    assert pf.quality == "unparsed"
    assert pf.fault_type is None
    assert any("raw text" in n for n in pf.notes)


def test_mcu_mismatch_is_a_note():
    pf = parse_log(fixture_log("stm32_hardfault.txt"), "ESP32")
    assert pf.mcu_detected == "STM32"
    assert any("double-check" in n for n in pf.notes)


def test_empty_log():
    pf = parse_log("", "ESP32")
    assert pf.quality == "unparsed"
