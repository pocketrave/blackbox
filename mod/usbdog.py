"""v083: watchdog for the USB controller's receive channel. (v083-v085 also showed the USB state in the header; v086 took that
out again, the header has the preset name as in stock.)

The stock MIDI class waits for the bulk IN channel without a timeout: whatever stops that channel, reception is dead until
the device is plugged in again. v082 (one known way to stop it) did not help on the hardware.

NOTE (USB interrupt, stock HAL_HCD_HC_NotifyURBChange_Callback 0x0804640C): counts the notifications of IN channels. An idle
device answers every request with NAK and each NAK ends in a notification, so a living channel counts many per ms.
SOFW (USB interrupt, 1 ms, the class table's SOF entry 0x080F1E30, ends in the stock 0x08046790), receive state 4 = waiting:
  1  no notification for 5 ms and the channel is off            -> clear its old flags, start the receive again
  2  the same, channel on but with direction OUT                -> halt it; then case 1
  3  no notification for 250 ms, channel on                     -> halt it; then case 1
  4  100 ms of data toggle errors only                          -> flip the toggle, halt; then case 1
  5  100 ms of transaction errors only (device does not answer) -> halt; then case 1
  6  data ready (or a receive to start) not taken for 20 ms     -> wake the USB thread again
The halt sets the software channel state to 2 (HALTED), which the stock interrupt handler does not restart.

RAM: the HCD handle's channel records 13..15. The host library allocates pipes 0..10 only, so nothing uses them; the
handle is zeroed at boot."""
import thumb as T

HHCD = 0x2400A2A4                      # HCD handle; channel record i = +0x38 + 40 * i
STAT = HHCD + 0x38 + 13 * 40           # 120 B
CNT, LAST, SILENT, ERR, KICK, SOFT = 0, 4, 8, 12, 16, 20      # u32
REC, PKT, CAUSE, S_CH, S_HC, S_URB, S_TX, PEND = 24, 25, 26, 27, 28, 29, 30, 31   # u8
HC0 = 0x40080500
TICK = 0x24015CE4
PUT, SOF, NOTIFY_HOST = 0x08087B8E, 0x08046790, 0x08089C26

NOTE_SITE, NOTE_ORIG = 0x0804640C, bytes.fromhex("08b5d0f8c002")   # push {r3,lr} ; ldr.w r0,[r0,#0x2c0]
SOF_SLOT = 0x080F1E30

OFF_MS, SILENT_MS, ERR_MS, KICK_MS = 5, 250, 100, 20


def note(va, L):
    """(hhcd, channel, urb state)"""
    c = T.push_lo([4], lr=True)
    c += T.mov_reg(4, 0)
    c += T.lsls_imm(3, 1, 5)
    c += T.lsls_imm(1, 1, 3)
    c += T.add_reg(3, 1)
    c += T.add_reg(3, 4)
    c += T.ldrb_w(3, 3, 0x3B)                # endpoint is IN
    c += T.cmp_imm(3, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.ldr_imm32(3, STAT)
    c += T.ldr_imm(1, 3, CNT)
    c += T.adds_imm8(1, 1)
    c += T.str_imm(1, 3, CNT)
    c += T.cmp_imm(2, 1)
    c += T.b_cond(va + len(c), "ne", L.get("out", va))
    c += T.ldrb_imm(1, 3, PKT)
    c += T.adds_imm8(1, 1)
    c += T.strb_imm(1, 3, PKT)
    L["out"] = va + len(c)
    c += T.movw(0, 0x2C0)
    c += T.add_reg(0, 4)
    c += T.ldr_imm(0, 0, 0)
    c += T.bl(va + len(c), NOTIFY_HOST)
    c += T.pop_lo([4], pc=True)
    return c


def sofw(va, L):
    """(host handle). r4 = STAT, r5 = channel record, r6 = channel registers, r7 = class handle, r3 = cause."""
    c = T.push_lo([4, 5, 6, 7], lr=True)
    c += T.sub_sp_imm(4)
    c += T.str_sp(0, 0)
    c += T.ldr_imm32(4, STAT)
    c += T.ldr_imm32(1, TICK)
    c += T.ldr_imm(1, 1, 0)
    c += T.str_imm(1, 4, SOFT)
    c += T.movw(1, 0x540)
    c += T.add_reg(1, 0)
    c += T.ldr_imm(1, 1, 0)
    c += T.cmp_imm(1, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.ldr_imm(7, 1, 0x1C)
    c += T.cmp_imm(7, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.ldrb_imm(5, 7, 1)
    c += T.cmp_imm(5, 10)
    c += T.b_cond(va + len(c), "hi", L.get("out", va))
    c += T.lsls_imm(1, 5, 5)
    c += T.lsls_imm(5, 5, 3)
    c += T.ldr_imm32(6, HC0)
    c += T.add_reg(6, 1)
    c += T.add_reg(5, 1)
    c += T.ldr_imm32(1, HHCD + 0x38)
    c += T.add_reg(5, 1)
    c += T.ldrb_imm(0, 7, 0x19)              # receive state: 3 = to start, 4 = waiting
    c += T.cmp_imm(0, 3)
    c += T.b_cond(va + len(c), "eq", L.get("kick", va))
    c += T.movs_imm8(1, 0)
    c += T.cmp_imm(0, 4)
    c += T.b_cond(va + len(c), "eq", L.get("wait", va))
    c += T.str_imm(1, 4, SILENT)
    c += T.str_imm(1, 4, KICK)
    c += T.b_short(va + len(c), L.get("out", va))

    L["wait"] = va + len(c)
    c += T.ldrb_w(0, 5, 0x24)              # urb state: 1 = data ready
    c += T.cmp_imm(0, 1)
    c += T.b_cond(va + len(c), "eq", L.get("kick", va))
    c += T.str_imm(1, 4, KICK)
    c += T.ldr_imm(0, 4, CNT)
    c += T.ldr_imm(2, 4, LAST)
    c += T.cmp_reg(0, 2)
    c += T.b_cond(va + len(c), "eq", L.get("same", va))
    c += T.str_imm(0, 4, LAST)
    c += T.str_imm(1, 4, SILENT)
    c += T.ldrb_w(0, 5, 0x25)              # channel state: 8 = toggle error, 6 = transaction error
    c += T.cmp_imm(0, 8)
    c += T.b_cond(va + len(c), "eq", L.get("err", va))
    c += T.cmp_imm(0, 6)
    c += T.b_cond(va + len(c), "eq", L.get("err", va))
    c += T.str_imm(1, 4, ERR)
    c += T.b_short(va + len(c), L.get("out", va))
    L["err"] = va + len(c)
    c += T.ldr_imm(2, 4, ERR)
    c += T.adds_imm8(2, 1)
    c += T.str_imm(2, 4, ERR)
    c += T.cmp_imm(2, ERR_MS)
    c += T.b_cond(va + len(c), "cc", L.get("out", va))
    c += T.str_imm(1, 4, ERR)
    c += T.movs_imm8(3, 5)
    c += T.cmp_imm(0, 8)
    c += T.b_cond(va + len(c), "ne", L.get("kill", va))
    c += T.ldrb_imm(1, 5, 0x18)              # toggle_in ^= 1
    c += T.movs_imm8(0, 1)
    c += T.subs_reg(1, 0, 1)
    c += T.strb_imm(1, 5, 0x18)
    c += T.movs_imm8(3, 4)
    c += T.b_short(va + len(c), L.get("kill", va))

    L["same"] = va + len(c)
    c += T.ldr_imm(0, 4, SILENT)
    c += T.adds_imm8(0, 1)
    c += T.str_imm(0, 4, SILENT)
    c += T.cmp_imm(0, OFF_MS)
    c += T.b_cond(va + len(c), "cc", L.get("out", va))
    c += T.ldr_imm(1, 6, 0)                  # HCCHAR
    c += T.movs_imm8(3, 1)
    c += T.cmp_imm(1, 0)
    c += T.b_cond(va + len(c), "ge", L.get("rearm", va))      # bit 31 (enabled) = 0
    c += T.movs_imm8(3, 2)
    c += T.lsls_imm(1, 1, 16)
    c += T.b_cond(va + len(c), "pl", L.get("kill", va))       # bit 15 (IN) = 0
    c += T.movs_imm8(3, 3)
    c += T.cmp_imm(0, SILENT_MS)
    c += T.b_cond(va + len(c), "cc", L.get("out", va))

    L["kill"] = va + len(c)
    c += T.bl(va + len(c), L.get("snap", va))
    c += T.movs_imm8(0, 2)
    c += T.strb_w(0, 5, 0x25)
    c += T.ldr_imm(1, 6, 0)
    c += T.movs_imm8(2, 3)
    c += T.lsls_imm(2, 2, 30)
    c += T.orrs_reg(1, 2)
    c += T.str_imm(1, 6, 0)                  # disable | enable = halt request
    c += T.movs_imm8(0, 0)
    c += T.str_imm(0, 4, SILENT)
    c += T.b_short(va + len(c), L.get("out", va))

    L["kick"] = va + len(c)
    c += T.ldr_imm(0, 4, CNT)                # a new packet since the last look: the thread does its work
    c += T.ldr_imm(2, 4, LAST)
    c += T.cmp_reg(0, 2)
    c += T.b_cond(va + len(c), "eq", L.get("kick2", va))
    c += T.str_imm(0, 4, LAST)
    c += T.movs_imm8(0, 0)
    c += T.str_imm(0, 4, KICK)
    c += T.b_short(va + len(c), L.get("out", va))
    L["kick2"] = va + len(c)
    c += T.ldr_imm(0, 4, KICK)
    c += T.adds_imm8(0, 1)
    c += T.str_imm(0, 4, KICK)
    c += T.cmp_imm(0, KICK_MS)
    c += T.b_cond(va + len(c), "cc", L.get("out", va))
    c += T.movs_imm8(3, 6)
    c += T.bl(va + len(c), L.get("snap", va))
    c += T.b_short(va + len(c), L.get("post", va))

    L["rearm"] = va + len(c)
    c += T.bl(va + len(c), L.get("snap", va))
    c += T.movw(1, 0x7FF)
    c += T.str_imm(1, 6, 8)                  # old channel flags (a late "halted" would stop the new receive)
    c += T.movs_imm8(0, 1)
    c += T.strb_imm(0, 7, 0)                 # as the stock receive call 0x080467CC
    c += T.movs_imm8(0, 3)
    c += T.strb_imm(0, 7, 0x19)

    L["post"] = va + len(c)
    c += T.movs_imm8(0, 0)
    c += T.strb_imm(0, 4, PEND)
    c += T.str_imm(0, 4, SILENT)
    c += T.str_imm(0, 4, KICK)
    c += T.ldrb_imm(0, 4, REC)
    c += T.adds_imm8(0, 1)
    c += T.strb_imm(0, 4, REC)
    c += T.ldr_sp(0, 0)
    c += T.movw(1, 0x59C)
    c += T.add_reg(0, 1)
    c += T.ldr_imm(0, 0, 0)
    c += T.movs_imm8(1, 4)
    c += T.movs_imm8(2, 0)
    c += T.bl(va + len(c), PUT)

    L["out"] = va + len(c)
    c += T.ldr_sp(0, 0)
    c += T.bl(va + len(c), SOF)
    c += T.add_sp_imm(4)
    c += T.pop_lo([4, 5, 6, 7], pc=True)

    L["snap"] = va + len(c)                  # the state at the first detection, kept until the receive runs again
    c += T.ldrb_imm(0, 4, PEND)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "ne", L.get("snapx", va))
    c += T.movs_imm8(0, 1)
    c += T.strb_imm(0, 4, PEND)
    c += T.strb_imm(3, 4, CAUSE)
    c += T.ldr_imm(1, 6, 0)
    c += T.lsrs_imm(2, 1, 30)
    c += T.lsls_imm(2, 2, 2)                 # 8 enabled, 4 disabling
    c += T.lsls_imm(1, 1, 16)
    c += T.lsrs_imm(1, 1, 31)
    c += T.lsls_imm(1, 1, 1)                 # 2 = IN
    c += T.orrs_reg(2, 1)
    c += T.ldr_imm(1, 6, 8)
    c += T.lsls_imm(1, 1, 30)
    c += T.lsrs_imm(1, 1, 31)                # 1 = "halted" flag pending
    c += T.orrs_reg(2, 1)
    c += T.strb_imm(2, 4, S_CH)
    c += T.ldrb_w(1, 5, 0x25)
    c += T.strb_imm(1, 4, S_HC)
    c += T.ldrb_w(1, 5, 0x24)
    c += T.strb_imm(1, 4, S_URB)
    c += T.ldrb_imm(1, 7, 0x18)
    c += T.strb_imm(1, 4, S_TX)
    L["snapx"] = va + len(c)
    c += T.bx(14)
    return c
