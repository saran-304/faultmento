import brownout from './esp32_brownout_wifi.txt?raw'
import guru from './esp32_guru_loadprohibited.txt?raw'
import canary from './esp32_stack_canary.txt?raw'
import hardfault from './stm32_hardfault.txt?raw'
import unknown from './unknown_format.txt?raw'
import type { IncidentForm } from '../types'

export interface Sample { name: string; form: IncidentForm }

export const SAMPLES: Sample[] = [
  { name: 'ESP32 brownout during Wi-Fi connect', form: { title: 'Brownout during Wi-Fi connect', mcu: 'ESP32', board_rev: 'C', fw_version: '1.4.2', conditions: 'Bench power supply, Wi-Fi station connecting to lab AP', observations: 'Resets every time it reaches the Wi-Fi auth state', raw_log: brownout } },
  { name: 'ESP32 Guru Meditation LoadProhibited', form: { title: 'Crash after sensor init', mcu: 'ESP32', board_rev: 'B', fw_version: '1.3.2', conditions: 'Bench, unit without optional I2C sensor', observations: 'Crash right after sensor init', raw_log: guru } },
  { name: 'ESP32 stack canary watchpoint', form: { title: 'Panic in MQTT task', mcu: 'ESP32', board_rev: 'C', fw_version: '1.4.1', conditions: 'Bench, MQTT over TLS', observations: 'Panic during TLS handshake', raw_log: canary } },
  { name: 'STM32 HardFault (PC, LR, CFSR, HFSR)', form: { title: 'HardFault while streaming UART', mcu: 'STM32', board_rev: 'A', fw_version: '2.0.0', conditions: 'Bench, UART RX via DMA', observations: 'Fault within seconds of streaming', raw_log: hardfault } },
  { name: 'Unknown format (free text)', form: { title: 'Device stops responding', mcu: 'ESP32', board_rev: 'C', fw_version: '1.4.2', conditions: 'Bench soak', observations: '', raw_log: unknown } },
]

export const EMPTY_FORM: IncidentForm = { title: '', mcu: 'ESP32', board_rev: '', fw_version: '', conditions: '', observations: '', raw_log: '' }
