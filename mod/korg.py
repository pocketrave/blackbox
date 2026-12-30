"""v076: control from a Korg nanoKONTROL2 (any controller) on the USB port.

KIN (audioTask, EngineBlock 0x0804CB88, after the MIDI reader) takes the control notes of the USB port on ANY MIDI
channel before stock sees them. They are swallowed: no pad, no sequence, no Global In action, and no USB thru, so a
synth on MIDI OUT never plays them. Everything else (CC, other notes, the TRS port) runs the stock path unchanged.
KDR does the same in the drain loop that runs during a preset load (note-ons are dropped, note-offs are served).

  notes 111-118  S 1-8   launch / stop column 1-8 in the selected row   (as v043)
  notes 103-110  M 1-8   launch / stop column 1-8 in the row below      (as v075)
  notes 0-7      R 1-8   stop column 1-8
  notes 8 / 9            frame 2 rows up / down
  notes 10 / 11          frame 1 row up / down
  note 12                stop all columns
  note 13 (held)         FILL on all columns
  notes 14 / 15 / 16     STOP / PLAY / REC, the same events as the front-panel buttons
  notes 101 / 102        previous / next preset

audioTask never touches the UI: S / M count in prod[] (midi.py), R sets a bit in STOPM (LDREXB / STREXB, both tasks
write it), frame moves add to FPROD. KCON (defaultTask, in front of MCONS) serves one column stop per pass and the
whole pending frame move. Buttons go through the two queues of the stock button scan, which runs in the same task.

v077 LEDs (the Korg scene must have LED mode = External): KLED (audioTask, in front of the stock MIDI OUT service
0x08044AD8) sends note-on / note-off back to the Korg over USB. S / M are lit where the cell of the frame holds MIDI
notes, R is always lit. v078: the button of a clip that plays blinks. KECHO returns the transport buttons' own notes, so that they still light while they are held.
Only a device with the USB ids of the nanoKONTROL2 gets these notes.

v079: all of this only while TOOLS > Main > Ctrl Surface is nanoKONTROL2 (settings.tml ctrlsurface="1", default 0 =
None). KCON copies the setting to a mod state byte that the audioTask caves read. None: USB notes run the stock path
(and the older launch notes 101-126 on the Global channel, as any keyboard), all LEDs are switched off once.

v080: the faders (CC 16 on channels 1-8) go on as CC 0-7 on channel 16.

v081: knobs (CC 40 on channels 1-8) and faders are sent to MIDI OUT by KCC and taken from stock, so they leave with
every setting of TOOLS > MIDI > MIDI Out, once, and never on the channel of the selected clip (MIDI Seq).

v085: every other CC of a device with the USB ids of the nanoKONTROL2, any number and channel, goes the same way unchanged
(own Korg firmware with free assignments).

v087: the PLAY button (note 15 on channel 16) is lit while the blackbox runs and sends MIDI clock. KCLK stands at the two
stock calls that send Start / clock and Stop, KPLAY looks at the result once per LED cycle. KECHO leaves this button alone."""
import thumb as T
import phase5 as P5
import launch as LA
import midi as MI
import midiind as MD
import paint as PT
import hdrsel as HS
import colmenu as CM
import touch as TC
import trig as TR

STOPM_OFF, FPROD_OFF, FSEEN_OFF = 2208, 2209, 2210       # mod state: u8 stop mask, u8 frame steps produced / taken

R_LO, R_HI = 0, 7
UP2, DOWN2, UP1, DOWN1 = 8, 9, 10, 11
STOPALL, FILL, N_STOP, N_PLAY, N_REC = 12, 13, 14, 15, 16
LOW_HI = N_REC                                           # 0..16
HIGH_LO, HIGH_HI = MI.PRESET_PREV, MI.NOTE_HI            # 101..118

KIN_SITE, KIN_ORIG = 0x0804CB88, bytes.fromhex("2846f8f738f8")   # mov r0,r5 ; bl 0x08044BFE
KIN_BACK, KIN_NEXT = 0x0804CB8E, 0x0804CB7A              # status switch / read the next message
KDR_SITE, KDR_ORIG = 0x0804D0EA, bytes.fromhex("f7f788fd")   # bl 0x08044BFE (drain loop, r0 = r6 = message)
KDR_BACK, KDR_NEXT = 0x0804D0EE, 0x0804D0D8
GETTYPE = 0x08044BFE                                     # (msg) -> status without the channel
BTN_OBJ, UIDX, EIDX, EQ = 0x240021BC, 0x604, 0xC0C, 0x608    # button object: two 64 x 24 B queues
INC = 0x08040BAC                                         # (counter*): dmb ; ++ (r3)
BTN_REC, BTN_STOP, BTN_PLAY = (0xF4, 8), (0xF6, 9), (0xF7, 10)     # press code, entry in the scan table 0x24009AB0
REC_UP = 0xF5
MODE_SEQS = CM.MODE_SEQS

# v077 LEDs. Mod state: u8 sent[3] (bit k = lit, S / M / R), u8 slot 0..23, u8 cycle, u8 last tick / 4
LED_OFF, LED_LEN = 89, 6
L_SLOT, L_CYC, L_TICK = 3, 4, 5
LED_SITE, SERVICE = 0x0804CED8, 0x08044AD8               # bl: USB ring -> TX buffers, then the two TRS ports (r0 = port)
# v078: u8 plays[2] (bit k = column k plays the clip of the upper / lower framed row), u8 next column. KCON writes them
PLAYS_OFF = 2317
# v079: the setting, and its copy in the mod state (1 = nanoKONTROL2)
SURF_ID, SURF_SLOT = 0x196, 0x080EED2C               # free descriptor id ; first free entry of the Main page list
SURF_LABEL, SURF_TAG = b"Ctrl Surface\0", b"ctrlsurface\0"
SURF_NAMES = (b"None\0", b"nanoKONTROL2\0")
SURF_OFF = 2320
SETTINGS, GETPARAM = 0x24020088 + 0x8C90, 0x08093E9C  # the live settings owner of the Tools page
# v087: u8, bits 0-6 = LED cycles (96 ms) until the clock counts as gone, bit 7 = PLAY is lit on the Korg. audioTask only
PLAYB_OFF, CLK_CYCLES, LIT = 2211, 3, 0x80
CLK_SITES = (0x0804D20A, 0x0804D1E2)                 # bl SENDMSG: FA / F8 ; FC
FADER_CC = 16                                        # v080: CC of every Korg fader, on the channel of its column
KNOB_CC, THRUSEND = 40, 0x080449CC                   # v081: CC of every Korg knob ; (port, msg*, 0) -> TRS OUT, as the stock thru
PORT, SENDMSG = 0x24002E88, 0x08044A0E                   # (port, msg*, r2 = to TRS, r3 = to USB)
TXPOP_OFF = 0x6880                                       # port: u32 USB TX buffers taken (SOF irq), +4: filled
HUSB, VID_OFF, HOST_CLASS = 0x24009CFC, 0x32E, 0xB       # USB host handle: u8 state, u16 idVendor, u16 idProduct
KORG_VID, NK2_PID = 0x0944, 0x0117
REFRESH = 7                                              # every 8th cycle (24 x 4 ms) resends all: a replugged Korg


def kpost(va, L):
    """(r0 = code, r1 = entry): queue a front-panel button event as the scan 0x080437D4 does (UI + engine queues).
    audioTask only. Clobbers r0-r3."""
    c = T.push_lo([4, 5, 6, 7], lr=True)
    c += T.sub_sp_imm(4)
    c += T.mov_reg(6, 0)
    c += T.mov_reg(7, 1)
    c += T.ldr_imm32(4, BTN_OBJ)
    for idx, base in ((UIDX, 0), (EIDX, EQ)):
        c += T.movw(5, idx)
        c += T.add_reg(5, 4)                 # r5 = &counter
        c += T.ldr_imm(0, 5, 0)
        c += T.movs_imm8(1, 63)
        c += T.ands_reg(0, 1)
        c += T.movs_imm8(1, 24)
        c += T.muls(0, 1)
        c += T.add_reg(0, 4)
        if base:
            c += T.movw(1, base)
            c += T.add_reg(0, 1)             # r0 = entry
        c += T.movs_imm8(1, 0)
        c += T.strh_imm(6, 0, 0)
        c += T.strh_imm(1, 0, 8)
        c += T.str_imm(7, 0, 0xC)
        c += T.str_imm(1, 0, 0x10)
        c += T.str_imm(1, 0, 0x14)
        c += T.mov_reg(0, 5)
        c += T.bl(va + len(c), INC)
    c += T.add_sp_imm(4)
    c += T.pop_lo([4, 5, 6, 7], pc=True)
    return c


def kact(va, L, kpost_va):
    """(r0 = note, r1 = 1 press / 0 release) -> r0 = 1: a control note (swallow it), 0: not ours. audioTask.
    Clobbers r0-r3."""
    c = T.push_lo([4, 5, 6], lr=True)        # 16 B
    c += T.mov_reg(5, 0)                     # r5 = note
    c += T.cmp_imm(5, LOW_HI)
    c += T.b_cond(va + len(c), "ls", L.get("ours", va))
    c += T.cmp_imm(5, HIGH_LO)
    c += T.b_cond(va + len(c), "cc", L.get("no", va))
    c += T.cmp_imm(5, HIGH_HI)
    c += T.b_cond(va + len(c), "ls", L.get("ours", va))
    L["no"] = va + len(c)
    c += T.movs_imm8(0, 0)
    c += T.pop_lo([4, 5, 6], pc=True)
    L["ours"] = va + len(c)
    c += T.ldr_imm32(4, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(4, 4, 0)
    c += T.cmp_imm(4, 0)
    c += T.b_cond_w(va + len(c), "eq", L.get("done", va))
    c += T.ldr_imm32(0, LA.STATE_OFF)
    c += T.add_reg(4, 0)                     # r4 = mod state
    c += T.ldr_imm32(0, MD.TICK)             # the top-bar "M" (v070), as MIDIT
    c += T.ldr_imm(0, 0, 0)
    c += T.movs_imm8(2, 1)
    c += T.orrs_reg(0, 2)
    c += T.movw(2, MD.T_OFF)
    c += T.add_reg(2, 4)
    c += T.str_imm(0, 2, 0)
    c += T.cmp_imm(1, 0)
    c += T.b_cond(va + len(c), "ne", L.get("press", va))
    # ---- release: only FILL and REC care
    c += T.cmp_imm(5, FILL)
    c += T.b_cond(va + len(c), "ne", L.get("rrec", va))
    c += T.movs_imm8(1, 0)
    c += T.b_short(va + len(c), L.get("fill", va))
    L["rrec"] = va + len(c)
    c += T.cmp_imm(5, N_REC)
    c += T.b_cond_w(va + len(c), "ne", L.get("done", va))
    c += T.movs_imm8(0, REC_UP)
    c += T.movs_imm8(1, BTN_REC[1])
    c += T.b_short(va + len(c), L.get("post", va))
    # ---- press
    L["press"] = va + len(c)
    c += T.cmp_imm(5, HIGH_LO)
    c += T.b_cond_w(va + len(c), "cs", L.get("high", va))
    c += T.cmp_imm(5, R_HI)
    c += T.b_cond(va + len(c), "hi", L.get("notr", va))
    c += T.movs_imm8(1, 1)
    c += T.mov_reg(0, 5)
    c += _lsls_reg(1, 0)                     # r1 = 1 << column
    c += T.b_short(va + len(c), L.get("stop", va))
    L["notr"] = va + len(c)
    c += T.cmp_imm(5, STOPALL)
    c += T.b_cond(va + len(c), "ne", L.get("notall", va))
    c += T.movs_imm8(1, 0xFF)
    L["stop"] = va + len(c)
    c += T.movw(2, STOPM_OFF)
    c += T.add_reg(2, 4)
    L["ex"] = va + len(c)
    c += T.ldrexb(0, 2)
    c += T.orrs_reg(0, 1)
    c += T.strexb(3, 0, 2)
    c += T.cmp_imm(3, 0)
    c += T.b_cond(va + len(c), "ne", L.get("ex", va))
    c += T.b_short(va + len(c), L.get("done", va))
    L["notall"] = va + len(c)
    c += T.cmp_imm(5, FILL)
    c += T.b_cond(va + len(c), "ne", L.get("notfill", va))
    c += T.movs_imm8(1, 0xFF)
    L["fill"] = va + len(c)
    c += T.movw(2, TR.MIDI_OFF)
    c += T.add_reg(2, 4)
    c += T.strb_imm(1, 2, 0)
    c += T.b_short(va + len(c), L.get("done", va))
    L["notfill"] = va + len(c)
    for n, (code, entry) in ((N_STOP, BTN_STOP), (N_PLAY, BTN_PLAY), (N_REC, BTN_REC)):
        c += T.cmp_imm(5, n)
        c += T.b_cond(va + len(c), "ne", L.get("n%d" % n, va))
        c += T.movs_imm8(0, code)
        c += T.movs_imm8(1, entry)
        c += T.b_short(va + len(c), L.get("post", va))
        L["n%d" % n] = va + len(c)
    # frame: UP2, DOWN2, UP1, DOWN1 = 8..11 -> -2, +2, -1, +1
    c += T.movs_imm8(1, 2)
    c += T.cmp_imm(5, UP1)
    c += T.b_cond(va + len(c), "cc", L.get("two", va))
    c += T.movs_imm8(1, 1)
    L["two"] = va + len(c)
    c += T.movw(2, FPROD_OFF)
    c += T.add_reg(2, 4)
    c += T.ldrb_imm(0, 2, 0)
    c += T.lsls_imm(3, 5, 31)                # odd = down
    c += T.b_cond(va + len(c), "ne", L.get("down", va))
    c += T.subs_reg(0, 0, 1)
    c += T.b_short(va + len(c), L.get("fst", va))
    L["down"] = va + len(c)
    c += T.adds_reg(0, 0, 1)
    L["fst"] = va + len(c)
    c += T.strb_imm(0, 2, 0)
    c += T.b_short(va + len(c), L.get("done", va))
    L["post"] = va + len(c)
    c += T.bl(va + len(c), kpost_va)
    L["done"] = va + len(c)
    c += T.movs_imm8(0, 1)
    c += T.pop_lo([4, 5, 6], pc=True)
    # ---- 101..118
    L["high"] = va + len(c)
    c += T.cmp_imm(5, MI.ROW2_LO)
    c += T.b_cond(va + len(c), "cs", L.get("launch", va))
    c += T.mov_reg(0, 5)
    c += T.subs_imm8(0, HIGH_LO - 1)         # 1 previous, 2 next (cave B's mailbox)
    c += T.ldr_imm32(2, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(2, 2, 0)
    c += T.movw(1, P5.SCRATCH_OFF)
    c += T.add_reg(2, 1)
    c += T.str_imm(0, 2, 4)
    c += T.b_short(va + len(c), L.get("done", va))
    L["launch"] = va + len(c)
    c += T.movw(2, MI.PROD_OFF)
    c += T.add_reg(2, 4)
    c += T.cmp_imm(5, MI.NOTE_LO)
    c += T.b_cond(va + len(c), "cs", L.get("sel", va))
    c += T.subs_imm8(5, MI.ROW2_LO)
    c += T.add_reg(2, 5)
    c += T.ldrb_imm(0, 2, 0)
    c += T.adds_imm8(0, 0x10)
    c += T.strb_imm(0, 2, 0)
    c += T.b_short(va + len(c), L.get("done", va))
    L["sel"] = va + len(c)
    c += T.subs_imm8(5, MI.NOTE_LO)
    c += T.add_reg(2, 5)
    c += T.ldrb_imm(0, 2, 0)
    c = MI._lo_inc(c, va, L, 0, 1, "p")
    c += T.strb_imm(0, 2, 0)
    c += T.b_short(va + len(c), L.get("done", va))
    return c


def _lsls_reg(rdn, rm):
    """LSLS T2: rdn <<= rm (low registers)."""
    import struct
    return struct.pack("<H", 0x4080 | rm << 3 | rdn)


def _note(c, va, L, msg, stock):
    """r0 = note, r1 = 1 on / 0 off of the message at r<msg>; not a note -> stock. Uses r0-r2."""
    c += T.ldrb_imm(2, msg, 0)
    c += T.lsrs_imm(2, 2, 4)
    c += T.ldrb_imm(0, msg, 1)
    c += T.movs_imm8(1, 0)
    c += T.cmp_imm(2, 8)
    c += T.b_cond(va + len(c), "eq", L.get("go", va))
    c += T.cmp_imm(2, 9)
    c += T.b_cond(va + len(c), "ne", L.get(stock, va))
    c += T.ldrb_imm(2, msg, 2)
    c += T.cmp_imm(2, 0)
    c += T.b_cond(va + len(c), "eq", L.get("go", va))
    c += T.movs_imm8(1, 1)
    L["go"] = va + len(c)
    return c


def _cc(c, va, L, msg, kident_va):
    """The Korg's CCs -> label "cc" (sent to MIDI OUT, taken from stock). On channel 1..8 a fader (CC 16) becomes CC 0..7 on
    channel 16 (v080: the stock Korg has one channel per group, so it cannot send its faders on 16 and its knobs on 1-8) and
    a knob (CC 40) stays, from any USB device. v085: all other CCs unchanged, from the nanoKONTROL2 only: another
    controller's CCs still reach stock. Uses r0-r2."""
    c += T.ldrb_imm(2, msg, 0)
    c += T.lsrs_imm(0, 2, 4)
    c += T.cmp_imm(0, 0xB)
    c += T.b_cond(va + len(c), "ne", L.get("nocc", va))
    c += T.cmp_imm(2, 0xB8)
    c += T.b_cond(va + len(c), "cs", L.get("anycc", va))
    c += T.ldrb_imm(0, msg, 1)
    c += T.cmp_imm(0, KNOB_CC)
    c += T.b_cond(va + len(c), "eq", L.get("cc", va))
    c += T.cmp_imm(0, FADER_CC)
    c += T.b_cond(va + len(c), "ne", L.get("anycc", va))
    c += T.lsls_imm(2, 2, 29)
    c += T.lsrs_imm(2, 2, 29)
    c += T.strb_imm(2, msg, 1)
    c += T.movs_imm8(0, 0xBF)
    c += T.strb_imm(0, msg, 0)
    c += T.b_short(va + len(c), L.get("cc", va))
    L["anycc"] = va + len(c)
    c += T.bl(va + len(c), kident_va)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "ne", L.get("cc", va))
    L["nocc"] = va + len(c)
    return c


def kcc(va, L):
    """v081 (r0 = message): to TRS MIDI OUT, the same call as the stock USB thru, and the top-bar "M" (v070). audioTask.
    Clobbers r0-r3."""
    c = T.push_lo([4], lr=True)
    c += T.mov_reg(1, 0)
    c += T.ldr_imm32(2, P5.DESC_ARRAY_PTR)
    c += T.ldr_imm(2, 2, 0)                  # not 0: _from_usb read the setting through it
    c += T.ldr_imm32(0, LA.STATE_OFF + MD.T_OFF)
    c += T.add_reg(2, 0)
    c += T.ldr_imm32(0, MD.TICK)
    c += T.ldr_imm(0, 0, 0)
    c += T.movs_imm8(3, 1)
    c += T.orrs_reg(0, 3)
    c += T.str_imm(0, 2, 0)
    c += T.ldr_imm32(0, PORT)
    c += T.movs_imm8(2, 0)
    c += T.bl(va + len(c), THRUSEND)
    c += T.pop_lo([4], pc=True)
    return c


def _from_usb(c, va, L, off, stock):
    c += T.ldr_imm32(3, P5.DESC_ARRAY_PTR)   # v079: Ctrl Surface = None -> stock
    c += T.ldr_imm(3, 3, 0)
    c += T.cmp_imm(3, 0)
    c += T.b_cond(va + len(c), "eq", L.get(stock, va))
    c += T.ldr_imm32(2, LA.STATE_OFF + SURF_OFF)
    c += T.add_reg(3, 2)
    c += T.ldrb_imm(3, 3, 0)
    c += T.cmp_imm(3, 0)
    c += T.b_cond(va + len(c), "eq", L.get(stock, va))
    c += T.mov_reg(3, 13)
    c += T.adds_imm8(3, off)
    c += T.ldrb_imm(3, 3, 0)                 # source: 0 TRS, 1 USB
    c += T.cmp_imm(3, 1)
    c += T.b_cond(va + len(c), "ne", L.get(stock, va))
    return c


def kident(va, L):
    """-> r0 = 1 while a nanoKONTROL2 is up on the USB port, else 0. Clobbers r1, r2."""
    c = T.ldr_imm32(1, HUSB)
    c += T.ldrb_imm(2, 1, 0)
    c += T.movs_imm8(0, 0)
    c += T.cmp_imm(2, HOST_CLASS)
    c += T.b_cond(va + len(c), "ne", L.get("ret", va))
    for off, want in ((VID_OFF, KORG_VID), (VID_OFF + 2, NK2_PID)):
        c += T.ldr_imm32(2, HUSB + off)
        c += T.ldrh_imm(2, 2, 0)
        c += T.movw(1, want)
        c += T.cmp_reg(2, 1)
        c += T.b_cond(va + len(c), "ne", L.get("ret", va))
    c += T.movs_imm8(0, 1)
    L["ret"] = va + len(c)
    c += T.bx(14)
    return c


def kclk(va, L):
    """(port, msg*, r2 = to TRS, r3 = to USB) = the stock call; then: Start / clock that went out -> PLAYB = CLK_CYCLES, Stop
    -> 0. With Clock Send = Off (r2 = r3 = 0) nothing goes out; with a Thru setting stock never gets here. audioTask."""
    c = T.push_lo([4, 5, 6], lr=True)
    c += T.mov_reg(4, 2)
    c += T.orrs_reg(4, 3)
    c += T.ldrb_imm(5, 1, 0)
    c += T.bl(va + len(c), SENDMSG)
    c += T.cmp_imm(4, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c = TC._state(c, va, L, 6, "out")
    c += T.movw(0, PLAYB_OFF)
    c += T.add_reg(6, 0)
    c += T.ldrb_imm(0, 6, 0)
    c += T.lsrs_imm(0, 0, 7)
    c += T.lsls_imm(0, 0, 7)                 # keep LIT
    c += T.cmp_imm(5, 0xFC)
    c += T.b_cond(va + len(c), "eq", L.get("st", va))
    c += T.adds_imm8(0, CLK_CYCLES)
    L["st"] = va + len(c)
    c += T.strb_imm(0, 6, 0)
    L["out"] = va + len(c)
    c += T.pop_lo([4, 5, 6], pc=True)
    return c


def kplay(va, L):
    """(mod state, port, new cycle number): the PLAY LED, once per LED cycle; sent if it changed or in a refresh cycle.
    Ctrl Surface = None: dark. Clobbers r0-r3."""
    c = T.push_lo([4, 5, 6, 7], lr=True)
    c += T.sub_sp_imm(12)                    # [sp] message
    c += T.mov_reg(5, 1)
    c += T.mov_reg(6, 2)
    c += T.movw(1, SURF_OFF)
    c += T.add_reg(1, 0)
    c += T.ldrb_imm(3, 1, 0)                 # r3 = Ctrl Surface on
    c += T.movw(1, PLAYB_OFF)
    c += T.add_reg(1, 0)
    c += T.mov_reg(4, 1)                     # r4 = &PLAYB
    c += T.ldrb_imm(7, 4, 0)                 # r7 = PLAYB
    c += T.movs_imm8(2, 0)                   # r2 = wanted 0 / 1
    c += T.lsls_imm(0, 7, 25)
    c += T.b_cond(va + len(c), "eq", L.get("w", va))
    c += T.subs_imm8(7, 1)
    c += T.strb_imm(7, 4, 0)
    c += T.cmp_imm(3, 0)
    c += T.b_cond(va + len(c), "eq", L.get("w", va))
    c += T.movs_imm8(2, 1)
    L["w"] = va + len(c)
    c += T.lsrs_imm(0, 7, 7)                 # what the Korg shows
    c += T.cmp_reg(0, 2)
    c += T.b_cond(va + len(c), "ne", L.get("send", va))
    c += T.cmp_imm(3, 0)                     # None: no refresh
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.lsls_imm(0, 6, 29)                # & REFRESH
    c += T.b_cond(va + len(c), "ne", L.get("out", va))
    L["send"] = va + len(c)
    c += T.lsls_imm(0, 7, 25)
    c += T.lsrs_imm(0, 0, 25)
    c += T.lsls_imm(1, 2, 7)
    c += T.orrs_reg(0, 1)
    c += T.strb_imm(0, 4, 0)
    c += T.add_rd_sp(3, 0)                   # 9F 0F 7F lit, 8F 0F 00 dark
    c += T.lsls_imm(0, 2, 4)
    c += T.adds_imm8(0, 0x8F)
    c += T.strb_imm(0, 3, 0)
    c += T.movs_imm8(0, N_PLAY)
    c += T.strb_imm(0, 3, 1)
    c += T.subs_reg(0, 1, 2)                 # 127 / 0
    c += T.strb_imm(0, 3, 2)
    c += T.movs_imm8(0, 0)
    c += T.strb_imm(0, 3, 3)
    c += T.movs_imm8(0, 3)
    c += T.strb_imm(0, 3, 4)
    c += T.mov_reg(0, 5)
    c += T.mov_reg(1, 3)
    c += T.movs_imm8(2, 0)
    c += T.movs_imm8(3, 1)
    c += T.bl(va + len(c), SENDMSG)
    L["out"] = va + len(c)
    c += T.add_sp_imm(12)
    c += T.pop_lo([4, 5, 6, 7], pc=True)
    return c


def kecho(va, L, kident_va):
    """(r0 = message of a control note just taken): a note of the transport block goes back to the Korg as it is, so
    the button is lit while it is held. S / M / R belong to KLED, PLAY to KPLAY (v087). audioTask. Clobbers r0-r3."""
    c = T.push_lo([4, 5, 6], lr=True)
    c += T.mov_reg(5, 0)
    c += T.ldrb_imm(1, 5, 1)
    c += T.cmp_imm(1, R_HI)
    c += T.b_cond(va + len(c), "ls", L.get("out", va))
    c += T.cmp_imm(1, N_PLAY)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.cmp_imm(1, MI.ROW2_LO)
    c += T.b_cond(va + len(c), "cs", L.get("out", va))
    c += T.bl(va + len(c), kident_va)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.ldr_imm32(0, PORT)
    c += T.mov_reg(1, 5)
    c += T.movs_imm8(2, 0)
    c += T.movs_imm8(3, 1)
    c += T.bl(va + len(c), SENDMSG)
    L["out"] = va + len(c)
    c += T.pop_lo([4, 5, 6], pc=True)
    return c


def kled(va, L, kident_va, l3map_va, kplay_va):
    """bl from 0x0804CED8 (r0 = port), every audioTask pass; ends in the stock call. Every 4 ms one of the 24 LEDs
    (S 1-8, M 1-8, R 1-8) is looked at and sent if it changed or if this is a refresh cycle. Nothing is queued while
    a USB buffer is waiting, so the LEDs never fill the queue that the stock notes use."""
    c = T.push_lo([4, 5, 6, 7], lr=True)
    c += T.sub_sp_imm(12)                    # [sp] message, [sp+8] wanted
    c += T.mov_reg(7, 0)                     # r7 = port
    c = TC._state(c, va, L, 4, "out")
    c += T.mov_reg(5, 4)
    c += T.adds_imm8(5, LED_OFF)             # r5 = LED fields
    c += T.ldr_imm32(0, MD.TICK)
    c += T.ldr_imm(0, 0, 0)
    c += T.lsls_imm(0, 0, 22)
    c += T.lsrs_imm(0, 0, 24)                # (tick / 4) & 0xFF
    c += T.ldrb_imm(1, 5, L_TICK)
    c += T.cmp_reg(0, 1)
    c += T.b_cond_w(va + len(c), "eq", L.get("out", va))
    c += T.strb_imm(0, 5, L_TICK)
    c += T.bl(va + len(c), kident_va)
    c += T.cmp_imm(0, 0)
    c += T.b_cond_w(va + len(c), "eq", L.get("out", va))
    c += T.movw(1, TXPOP_OFF)
    c += T.add_reg(1, 7)
    c += T.ldr_imm(0, 1, 0)
    c += T.ldr_imm(1, 1, 4)
    c += T.cmp_reg(0, 1)
    c += T.b_cond_w(va + len(c), "ne", L.get("out", va))
    c += T.ldrb_imm(6, 5, L_SLOT)
    c += T.cmp_imm(6, 24)
    c += T.b_cond(va + len(c), "cc", L.get("slot", va))
    c += T.movs_imm8(6, 0)
    L["slot"] = va + len(c)                  # r6 = slot
    c += T.movw(1, SURF_OFF)                 # v079: off -> every LED that is lit goes dark, then silence
    c += T.add_reg(1, 4)
    c += T.ldrb_imm(1, 1, 0)
    c += T.cmp_imm(1, 0)
    c += T.b_cond(va + len(c), "ne", L.get("on", va))
    c += T.ldrb_imm(0, 5, 0)
    c += T.ldrb_imm(1, 5, 1)
    c += T.orrs_reg(0, 1)
    c += T.ldrb_imm(1, 5, 2)
    c += T.orrs_reg(0, 1)
    c += T.b_cond_w(va + len(c), "eq", L.get("out", va))
    c += T.movs_imm8(2, 0)
    c += T.b_short(va + len(c), L.get("want", va))
    L["on"] = va + len(c)
    # ---- r2 = wanted 0 / 1
    c += T.movs_imm8(2, 1)
    c += T.cmp_imm(6, 16)
    c += T.b_cond(va + len(c), "cs", L.get("want", va))
    c += T.movs_imm8(2, 0)
    c += T.mov_reg(3, 4)
    c += T.adds_imm8(3, TC.SEL_OFF)
    c += T.ldrb_imm(0, 3, 1)                 # the selected row
    c += T.cmp_imm(0, 0xFF)
    c += T.b_cond(va + len(c), "ne", L.get("rowok", va))
    c += T.ldrb_imm(0, 3, HS.LAST_OFF - TC.SEL_OFF)      # a header is selected: the clip row left behind
    L["rowok"] = va + len(c)
    c += T.lsrs_imm(1, 6, 3)
    c += T.adds_reg(0, 0, 1)                 # + 1 for M
    c += T.cmp_imm(0, 9)
    c += T.b_cond(va + len(c), "hi", L.get("want", va))
    c += T.lsls_imm(1, 6, 29)
    c += T.lsrs_imm(1, 1, 29)                # k
    c += T.movs_imm8(3, 10)
    c += T.muls(1, 3)
    c += T.adds_reg(0, 0, 1)
    c += T.lsls_imm(0, 0, 1)
    c += T.ldr_imm32(1, l3map_va)
    c += T.add_reg(1, 0)
    c += T.ldrh_imm(0, 1, 0)                 # record offset
    c += T.ldr_imm32(1, LA.SESSION)
    c += T.add_reg(1, 0)
    c += T.ldr_imm(0, 1, 0x1C)               # number of notes
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("want", va))
    c += T.movs_imm8(2, 1)
    c += T.movw(1, PLAYS_OFF)                # v078: does this clip play?
    c += T.add_reg(1, 4)
    c += T.lsrs_imm(0, 6, 3)
    c += T.add_reg(1, 0)
    c += T.ldrb_imm(0, 1, 0)
    c += T.lsls_imm(1, 6, 29)
    c += T.lsrs_imm(1, 1, 29)
    c += T.lsrs_reg(0, 1)
    c += T.lsls_imm(0, 0, 31)
    c += T.b_cond(va + len(c), "eq", L.get("want", va))
    c += T.ldrb_imm(2, 5, L_CYC)             # blink: 4 cycles dark, 4 lit (0.38 s each)
    c += T.lsls_imm(2, 2, 29)
    c += T.lsrs_imm(2, 2, 31)
    L["want"] = va + len(c)
    # ---- changed, or a refresh cycle?
    c += T.lsrs_imm(3, 6, 3)
    c += T.add_reg(3, 5)                     # r3 = &sent[row]
    c += T.lsls_imm(1, 6, 29)
    c += T.lsrs_imm(1, 1, 29)                # r1 = k
    c += T.ldrb_imm(0, 3, 0)
    c += T.lsrs_reg(0, 1)
    c += T.lsls_imm(0, 0, 31)
    c += T.lsrs_imm(0, 0, 31)                # what the Korg shows
    c += T.cmp_reg(0, 2)
    c += T.b_cond(va + len(c), "ne", L.get("send", va))
    c += T.ldrb_imm(0, 5, L_CYC)
    c += T.lsls_imm(0, 0, 29)                # & REFRESH
    c += T.b_cond(va + len(c), "ne", L.get("next", va))
    L["send"] = va + len(c)
    c += T.movs_imm8(0, 1)
    c += _lsls_reg(0, 1)                     # bit k
    c += T.str_sp(2, 8)
    c += T.ldrb_imm(2, 3, 0)
    c += _bics(2, 0)
    c += T.mov_reg(14, 2)
    c += T.ldr_sp(2, 8)
    c += _lsls_reg(2, 1)
    c += T.mov_reg(0, 14)
    c += T.orrs_reg(0, 2)
    c += T.strb_imm(0, 3, 0)                 # sent[row] bit k = wanted
    # message: 90+k note 7F lit, 80+k note 00 dark
    c += T.add_rd_sp(3, 0)
    c += T.ldr_sp(2, 8)
    c += T.lsls_imm(0, 2, 4)
    c += T.adds_imm8(0, 0x80)
    c += T.adds_reg(0, 0, 1)
    c += T.strb_imm(0, 3, 0)
    c += T.lsls_imm(0, 2, 7)
    c += T.subs_reg(0, 0, 2)                 # 127 / 0
    c += T.strb_imm(0, 3, 2)
    c += T.movs_imm8(0, 0)
    c += T.strb_imm(0, 3, 3)
    c += T.movs_imm8(0, 3)
    c += T.strb_imm(0, 3, 4)
    c += T.movs_imm8(0, MI.NOTE_LO)          # S
    c += T.cmp_imm(6, 8)
    c += T.b_cond(va + len(c), "cc", L.get("note", va))
    c += T.movs_imm8(0, MI.ROW2_LO)          # M
    c += T.cmp_imm(6, 16)
    c += T.b_cond(va + len(c), "cc", L.get("note", va))
    c += T.movs_imm8(0, R_LO)                # R
    L["note"] = va + len(c)
    c += T.adds_reg(0, 0, 1)
    c += T.strb_imm(0, 3, 1)
    c += T.mov_reg(0, 7)
    c += T.mov_reg(1, 3)
    c += T.movs_imm8(2, 0)
    c += T.movs_imm8(3, 1)
    c += T.bl(va + len(c), SENDMSG)
    L["next"] = va + len(c)
    c += T.adds_imm8(6, 1)
    c += T.cmp_imm(6, 24)
    c += T.b_cond(va + len(c), "cc", L.get("store", va))
    c += T.movs_imm8(6, 0)
    c += T.ldrb_imm(0, 5, L_CYC)
    c += T.adds_imm8(0, 1)
    c += T.strb_imm(0, 5, L_CYC)
    c += T.mov_reg(2, 0)                     # v087
    c += T.mov_reg(0, 4)
    c += T.mov_reg(1, 7)
    c += T.bl(va + len(c), kplay_va)
    L["store"] = va + len(c)
    c += T.strb_imm(6, 5, L_SLOT)
    L["out"] = va + len(c)
    c += T.mov_reg(0, 7)
    c += T.bl(va + len(c), SERVICE)
    c += T.add_sp_imm(12)
    c += T.pop_lo([4, 5, 6, 7], pc=True)
    return c


def kin(va, L, kact_va, kecho_va, kcc_va, kident_va):
    """b.w from 0x0804CB88 (r5 = message, [sp+0x28] = source; r0-r3 free)."""
    c = _from_usb(b"", va, L, 0x28, "st")
    c = _cc(c, va, L, 5, kident_va)
    c = _note(c, va, L, 5, "st")
    c += T.bl(va + len(c), kact_va)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("st", va))
    c += T.mov_reg(0, 5)
    c += T.bl(va + len(c), kecho_va)
    c += T.bw(va + len(c), KIN_NEXT)
    L["cc"] = va + len(c)
    c += T.mov_reg(0, 5)
    c += T.bl(va + len(c), kcc_va)
    c += T.bw(va + len(c), KIN_NEXT)
    L["st"] = va + len(c)
    c += T.mov_reg(0, 5)
    c += T.bl(va + len(c), GETTYPE)
    c += T.bw(va + len(c), KIN_BACK)
    return c


def kdr(va, L, kact_va, kecho_va, kcc_va, kident_va):
    """b.w from 0x0804D0EA (r6 = message, [sp+0x30] = source): preset load running."""
    c = _from_usb(b"", va, L, 0x30, "st")
    c = _cc(c, va, L, 6, kident_va)
    c = _note(c, va, L, 6, "st")
    c += T.cmp_imm(1, 0)
    c += T.b_cond(va + len(c), "eq", L.get("rel", va))
    c += T.cmp_imm(0, LOW_HI)                # a press: dropped
    c += T.b_cond_w(va + len(c), "ls", KDR_NEXT)
    c += T.cmp_imm(0, HIGH_LO)
    c += T.b_cond(va + len(c), "cc", L.get("st", va))
    c += T.cmp_imm(0, HIGH_HI)
    c += T.b_cond_w(va + len(c), "ls", KDR_NEXT)
    c += T.b_short(va + len(c), L.get("st", va))
    L["rel"] = va + len(c)
    c += T.bl(va + len(c), kact_va)          # a release: FILL off / REC up
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("st", va))
    c += T.mov_reg(0, 6)
    c += T.bl(va + len(c), kecho_va)
    c += T.bw(va + len(c), KDR_NEXT)
    L["cc"] = va + len(c)
    c += T.mov_reg(0, 6)
    c += T.bl(va + len(c), kcc_va)
    c += T.bw(va + len(c), KDR_NEXT)
    L["st"] = va + len(c)
    c += T.mov_reg(0, 6)
    c += T.bl(va + len(c), GETTYPE)
    c += T.bw(va + len(c), KDR_BACK)
    return c


# ---------------------------------------------------------------- defaultTask
def settop(va, L):
    """(r0 = SEQS view, r1 = selected row 0..9): scroll so that the row and the row below it are visible. Writes the
    BR value object directly (position + the middle of its raw range). v075 fed raw units to the stock update
    0x080B0B74, whose +-10 hysteresis swallowed single steps, so the view lagged one row behind. Clobbers r0-r3."""
    c = T.movw(2, TC.BR_OBJ)
    c += T.add_reg(0, 2)                     # r0 = value object
    c += T.ldr_imm(2, 0, 0xC)                # top
    c += T.cmp_reg(1, 2)
    c += T.b_cond(va + len(c), "lt", L.get("set", va))
    c += T.subs_imm(1, 1, TC.VISIBLE - 2)    # the top that puts row + 1 on the last line
    c += T.cmp_reg(1, 2)
    c += T.b_cond(va + len(c), "le", L.get("ret", va))
    c += T.cmp_imm(1, TC.VISIBLE)
    c += T.b_cond(va + len(c), "le", L.get("set", va))
    c += T.movs_imm8(1, TC.VISIBLE)
    L["set"] = va + len(c)
    c += T.str_imm(1, 0, 0xC)
    c += T.ldr_imm(2, 0, 8)                  # raw units per step
    c += T.muls(1, 2)
    c += T.lsrs_imm(2, 2, 1)
    c += T.adds_reg(1, 1, 2)
    c += T.str_imm(1, 0, 0)
    c += T.movs_imm8(2, 0)
    c += T.str_imm(2, 0, 4)
    L["ret"] = va + len(c)
    c += T.bx(14)
    return c


def frame(va, L, settop_va, selclip_va, dirty_va):
    """(r0 = signed rows): move the selection (the two-row frame) on rows 1-9, column kept. Only while the SEQS grid
    is on screen: the editors keep the clip they show. From a header: down -> row 1.., up -> nothing."""
    c = T.push_lo([4, 5, 6], lr=True)
    c += T.mov_reg(5, 0)
    c += T.ldr_imm32(0, LA.SESSION + CM.MODE_OFF)
    c += T.ldrb_imm(0, 0, 0)
    c += T.cmp_imm(0, MODE_SEQS)
    c += T.b_cond(va + len(c), "ne", L.get("out", va))
    c = TC._state(c, va, L, 4, "out")
    c += T.adds_imm8(4, TC.SEL_OFF)          # r4 = &sel
    c += T.ldrb_imm(1, 4, 1)
    c += T.cmp_imm(1, 0xFF)
    c += T.b_cond(va + len(c), "ne", L.get("row", va))
    c += T.subs_imm(1, 5, 1)                 # header: -1 + d
    c += T.b_cond(va + len(c), "ge", L.get("hi", va))
    c += T.b_short(va + len(c), L.get("out", va))
    L["row"] = va + len(c)
    c += T.cmp_imm(1, 9)                     # row 10 (knob only): down = nothing
    c += T.b_cond(va + len(c), "ne", L.get("add", va))
    c += T.cmp_imm(5, 0)
    c += T.b_cond(va + len(c), "ge", L.get("out", va))
    L["add"] = va + len(c)
    c += T.adds_reg(1, 1, 5)
    L["hi"] = va + len(c)
    c = TC._clamp(c, va, L, "n", 1, 8)
    c += T.strb_imm(1, 4, 1)
    c += T.ldr_imm32(0, TC.ROOT_PTR)
    c += T.ldr_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("nov", va))
    c += T.ldr_imm32(2, TC.VIEW_OFF)
    c += T.add_reg(0, 2)
    c += T.bl(va + len(c), settop_va)
    L["nov"] = va + len(c)
    c += T.bl(va + len(c), selclip_va)
    c += T.bl(va + len(c), dirty_va)
    L["out"] = va + len(c)
    c += T.pop_lo([4, 5, 6], pc=True)
    return c


def kcon(va, L, frame_va, colstate_va, dirty_va, mcons_va):
    """defaultTask pass, called by FILLSYNC in front of MCONS: the pending frame move, then at most one column stop
    (a column that neither plays nor waits is skipped: no needless preset-modified flag), then MCONS."""
    c = T.push_lo([4, 5, 6], lr=True)
    c = TC._state(c, va, L, 4, "out")
    # v079: the setting; when it goes off, a held FILL is released (its note-off no longer comes to us)
    c += T.ldr_imm32(0, SETTINGS)
    c += T.movw(1, SURF_ID)
    c += T.bl(va + len(c), GETPARAM)
    c += T.movs_imm8(1, 1)
    c += T.cmp_imm(0, 1)
    c += T.b_cond(va + len(c), "eq", L.get("surf", va))
    c += T.movs_imm8(1, 0)
    L["surf"] = va + len(c)
    c += T.movw(2, SURF_OFF)
    c += T.add_reg(2, 4)
    c += T.ldrb_imm(0, 2, 0)
    c += T.cmp_reg(0, 1)
    c += T.b_cond(va + len(c), "eq", L.get("same", va))
    c += T.strb_imm(1, 2, 0)
    c += T.cmp_imm(1, 0)
    c += T.b_cond(va + len(c), "ne", L.get("same", va))
    c += T.movw(2, TR.MIDI_OFF)
    c += T.add_reg(2, 4)
    c += T.strb_imm(1, 2, 0)
    L["same"] = va + len(c)
    # v078: which framed clips play, one column per pass. PAINT refreshes COLSTATE on the SEQS page only.
    c += T.ldr_imm32(0, PT.CORE_PTR)         # COLSTATE follows this pointer; this runs from the first pass after boot
    c += T.ldr_imm(0, 0, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("noplay", va))
    c += T.movw(5, PLAYS_OFF)
    c += T.add_reg(5, 4)
    c += T.ldrb_imm(6, 5, 2)
    c += T.lsls_imm(6, 6, 29)
    c += T.lsrs_imm(6, 6, 29)                # r6 = column
    c += T.adds_imm(0, 6, 1)
    c += T.strb_imm(0, 5, 2)
    c += T.mov_reg(0, 6)
    c += T.bl(va + len(c), colstate_va)
    c += T.lsls_imm(1, 6, 2)
    c += T.adds_imm8(1, PT.COL_OFF)
    c += T.add_reg(1, 4)
    c += T.ldrb_imm(0, 1, 0)                 # r0 = row that plays, 0xFE / 0xFF none
    c += T.mov_reg(3, 4)
    c += T.adds_imm8(3, TC.SEL_OFF)
    c += T.ldrb_imm(1, 3, 1)                 # r1 = upper framed row, as KLED
    c += T.cmp_imm(1, 0xFF)
    c += T.b_cond(va + len(c), "ne", L.get("prow", va))
    c += T.ldrb_imm(1, 3, HS.LAST_OFF - TC.SEL_OFF)
    L["prow"] = va + len(c)
    c += T.movs_imm8(2, 1)
    c += _lsls_reg(2, 6)                     # r2 = bit
    for i in (0, 1):
        c += T.ldrb_imm(3, 5, i)
        c += _bics(3, 2)
        c += T.cmp_reg(0, 1)
        c += T.b_cond(va + len(c), "ne", L.get("p%d" % i, va))
        c += T.orrs_reg(3, 2)
        L["p%d" % i] = va + len(c)
        c += T.strb_imm(3, 5, i)
        if i == 0:
            c += T.adds_imm8(1, 1)
    L["noplay"] = va + len(c)
    c += T.movw(5, STOPM_OFF)
    c += T.add_reg(5, 4)                     # r5 = &STOPM
    c += T.ldrb_imm(0, 5, FPROD_OFF - STOPM_OFF)
    c += T.ldrb_imm(1, 5, FSEEN_OFF - STOPM_OFF)
    c += T.cmp_reg(0, 1)
    c += T.b_cond(va + len(c), "eq", L.get("noframe", va))
    c += T.strb_imm(0, 5, FSEEN_OFF - STOPM_OFF)
    c += T.subs_reg(0, 0, 1)
    c += _sxtb(0, 0)
    c += T.bl(va + len(c), frame_va)
    L["noframe"] = va + len(c)
    c += T.ldr_imm(0, 4, 0)
    c += T.cmp_imm(0, 0)                     # a request is waiting for LAUNCH: next pass
    c += T.b_cond(va + len(c), "ne", L.get("out", va))
    c += T.ldrb_imm(0, 5, 0)
    c += T.cmp_imm(0, 0)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.movs_imm8(6, 0)                   # r6 = lowest column in the mask
    c += T.movs_imm8(1, 1)
    L["bit"] = va + len(c)
    c += T.mov_reg(2, 0)
    c += T.ands_reg(2, 1)
    c += T.b_cond(va + len(c), "ne", L.get("ex", va))
    c += T.lsls_imm(1, 1, 1)
    c += T.adds_imm8(6, 1)
    c += T.b_short(va + len(c), L.get("bit", va))
    L["ex"] = va + len(c)
    c += T.ldrexb(0, 5)
    c += _bics(0, 1)
    c += T.strexb(3, 0, 5)
    c += T.cmp_imm(3, 0)
    c += T.b_cond(va + len(c), "ne", L.get("ex", va))
    c += T.mov_reg(0, 6)
    c += T.bl(va + len(c), colstate_va)
    c += T.lsls_imm(1, 6, 2)
    c += T.adds_imm8(1, PT.COL_OFF)
    c += T.add_reg(1, 4)
    c += T.ldrh_imm(0, 1, 0)                 # play_n | mark << 8
    c += T.movw(1, 0xFFFF)
    c += T.cmp_reg(0, 1)
    c += T.b_cond(va + len(c), "eq", L.get("out", va))
    c += T.lsls_imm(0, 6, 8)
    c += T.ldr_imm32(3, LA.REQ_STOP)
    c += T.orrs_reg(0, 3)
    c += T.str_imm(0, 4, 0)
    c += T.bl(va + len(c), dirty_va)
    L["out"] = va + len(c)
    c += T.ldr_sp(0, 12)
    c += T.mov_reg(14, 0)
    c += T.pop_lo([4, 5, 6])
    c += T.add_sp_imm(4)
    c += T.bw(va + len(c), mcons_va)
    return c


def _sxtb(rd, rm):
    import struct
    return struct.pack("<H", 0xB240 | rm << 3 | rd)


def _bics(rdn, rm):
    import struct
    return struct.pack("<H", 0x4380 | rm << 3 | rdn)
