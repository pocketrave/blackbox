"""v082: USB host channel halt keeps the channel direction (the fix ST made in the STM32H7 HAL V1.10.1).

Stock USB_HC_Halt (0x08083E0C) clears EPDIR (HCCHAR bit 15) when the USB request queue is full. It runs on every NAK of
the bulk IN channel, so an IN channel halted at that moment turns into an OUT channel: the next interrupt takes the OUT
handler, the channel is not restarted, and nothing arrives from the USB device until it is plugged in again.
Both `bic r3, r3, #0x8000` become `nop.w`; the store after each writes back the value just read.
"""
SITES = (0x08083E4E, 0x08083EAA)               # control / bulk, interrupt / isochronous
ORIG = bytes.fromhex("23f40043")               # bic r3, r3, #0x8000
NEW = bytes.fromhex("aff30080")                # nop.w
